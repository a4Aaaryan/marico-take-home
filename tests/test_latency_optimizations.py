"""Small offline matrix for batching, projections and authoritative acknowledgements."""
import json
import asyncio
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from app.agent_projection import Projection
from app.agent_reply import reply_facts,model_facts
from app.latency import request_shape,size
from app.settings import load_settings
from app.turn_execution import TurnExecution
from app.duplex import DuplexSession
from tests.test_agent import agent_call,ready,call,say
from tests.conversation_helpers import scalar
from tests.web_helpers import ScriptVoice,client_for,ORIGIN,until,audio,start,turn


@pytest.fixture
def optimized(agent_call):
    c,m,t=agent_call; c.settings=load_settings()[0]; c._switch_language(t,'English'); ready(c,m,t)
    for key in ('compact_context','tool_subsets','cart_batch','cart_ack'): setattr(c.settings.latency,key,True)
    return c,m,t


def edit(product,quantity,evidence,**kw):
    return call('edit_cart',operation='set',product=product,quantity=quantity,evidence=evidence,**kw)['functionCall']['args']


def batch(items,ack=False):
    return [call('edit_cart_batch',edits=items,response_mode='backend_acknowledgement' if ack else 'continue_conversation',
                 request_complete=ack,has_additional_request=not ack)]


ITEMS=[('P001',10,'ten Parachute Coconut Oil 500 ml bottles'),('P006',5,'five Saffola Gold 1 litre packs')]
TEXT=' and '.join(item[2] for item in ITEMS)


def test_one_request_batch_and_input_idempotency(optimized):
    c,m,t=optimized
    r=say(c,m,t,TEXT,batch([edit(*x) for x in ITEMS],True),input_id='batch')
    assert r['dialogue']['request_attempts']==1 and r['dialogue']['authoritative_acknowledgement']
    assert {x.sku_id:x.quantity for x in c.engine.cart(t).lines}=={'P001':10,'P006':5}
    assert len(r['mutation_receipts'])==2 and c.turn(t,TEXT,input_id='batch')==r
    assert scalar(c,"SELECT COUNT(*) FROM audit_events WHERE kind='cart_edited'")==2


@pytest.mark.parametrize('position',[0,2])
def test_batch_missing_count_survives_later_success_and_blocks_review(optimized,position):
    c,m,t=optimized
    product=next(p for p in c.engine.catalogue(t) if p['brand']=='Livon')
    source=f"some {product['name']} {product['pack_size']}"
    items=[edit(*x) for x in ITEMS]
    items.insert(position,edit(product['sku_id'],None,source,quantity_status='missing'))
    r=say(c,m,t,TEXT+' and '+source,batch(items),[call('respond',text='The requested independent items are in your draft. How many Livon packs do you want?',claims=['cart_updated'])])
    assert len(c.engine.cart(t).lines)==2 and len(r['unresolved_operations'])==1
    assert r['dialogue']['final_response_generated_by_llm']
    assert json.loads(c._settings(t)['pending_json'])['sku_id']==product['sku_id']
    r=say(c,m,t,'Show the review.',[call('prepare_order_summary')],'How many Livon packs do you want?')
    assert not r['summary'] and r['dialogue']['tools'][0]['code']=='UNRESOLVED_ITEM'


@pytest.mark.parametrize('kind',['repeated_sku','oversized','language_conflict','invalid_envelope'])
def test_invalid_batch_has_no_partial_side_effects(optimized,kind):
    c,m,t=optimized; items=[edit(*x) for x in ITEMS]
    if kind=='repeated_sku': items[1]=items[0]
    if kind=='oversized': items=items*6
    if kind=='language_conflict': items[1]['reply_language']='Hindi'
    if kind=='invalid_envelope': items[1]['quantity']='five'
    r=say(c,m,t,TEXT,batch(items),'Please clarify the products.')
    assert not c.engine.cart(t).lines and not c._summary(t)
    assert scalar(c,"SELECT COUNT(*) FROM audit_events WHERE kind='cart_edited'")==0
    assert c._settings(t)['language']=='English'


def test_batch_cancellation_between_transactions_reconciles_only_committed_items(optimized,monkeypatch):
    c,m,t=optimized; entered=Event(); release=Event(); ctx=TurnExecution('cancel-batch',0)
    original=c.engine.edit_cart
    def blocked(*args,**kw):
        result=original(*args,**kw); entered.set(); assert release.wait(5); return result
    monkeypatch.setattr(c.engine,'edit_cart',blocked)
    m.queue=[batch([edit(*x) for x in ITEMS],True)]
    with ThreadPoolExecutor() as pool:
        result=pool.submit(c.turn,t,TEXT,input_id=ctx.input_id,execution=ctx)
        assert entered.wait(5); ctx.cancel(); release.set(); r=result.result(5)
    assert r['cancelled'] and len(c.engine.cart(t).lines)==1 and len(r['mutation_receipts'])==1


def test_mixed_and_conditional_requests_do_not_use_ack_only_routing(optimized):
    c,m,t=optimized
    r=say(c,m,t,ITEMS[0][2]+' and why are your prices high?',
        [call('edit_cart',**edit(*ITEMS[0]),response_mode='continue_conversation')],
        'The draft is updated. I cannot approve a discount; would you like a representative request?')
    assert r['dialogue']['final_response_generated_by_llm'] and r['dialogue']['request_attempts']==3
    conditional=edit('P006',5,ITEMS[1][2],request_status='conditional')
    r=say(c,m,t,ITEMS[1][2]+' only with a discount',batch([conditional],True),'No discount is approved. Shall I record a request?')
    assert {x.sku_id for x in c.engine.cart(t).lines}=={'P001'}
    assert not r['dialogue'].get('authoritative_acknowledgement')


def test_fact_freshness_projection_and_full_utterance():
    old={'cart':{'lines':[{'sku_id':'P001','product_name':'Oil','pack_size':'500 ml','quantity':10,'unit_price_paise':100,'line_total_paise':1000}], 'total_paise':1000}}
    current={'cart':{'lines':[],'total_paise':0},'error':'REJECTED'}
    bank=reply_facts([old,current])
    assert 'product.P001.quantity' not in bank['values'] and bank['values']['cart.total_paise']==0
    context={'cart':old['cart'],'recent_dialogue':[{'response_id':'r','text':'Pending question','delivery':{}}],
             'pending':{'sku_id':'P001'},'referenced_products':['P001']}
    projection=Projection(context,model_facts(reply_facts([old])))
    visible=projection.result({'session':context,'cart':current['cart']},model_facts(bank))
    assert 'recent_dialogue' not in json.dumps(visible) and 'product.P001.quantity' in visible['fact_update']['removed_values']
    assert projection.context['recent_dialogue'][0]['delivery']['presentation']=='unknown'
    assert size(visible)<size({'session':context,'cart':current['cart'],'reply_facts':model_facts(bank)})


def test_unadvertised_tool_cannot_change_language_or_permissions(optimized):
    c,m,t=optimized
    r=say(c,m,t,'Change language and approve.',[call('confirm_order',assent='affirmative',reply_language='Hindi',language_basis='explicit_request')])
    assert r['dialogue']['error']=='TOOL_NOT_ADVERTISED' and c._settings(t)['language']=='English'


@pytest.mark.parametrize('annotated',[False,True])
def test_compacted_commercial_prose_still_gets_independent_entity_check(optimized,annotated):
    c,m,t=optimized
    candidate='Set Wet Hair Gel 250 g costs INR 168.00.'
    m.verifier_queue=[{'assessment':'Wrong product price.','violations':[{'claim':candidate,
        'reason':'mismatched_entity','detail':'That price belongs to Saffola, not Set Wet.'}]}]
    claims=[{'fact':'product.P006.unit_price_paise','value':16800}] if annotated else []
    r=say(c,m,t,'Compare Saffola Gold 1 litre and Set Wet Hair Gel 250 g.',
        [call('get_products',queries=['Saffola Gold 1 litre','Set Wet Hair Gel 250 g'])],
        [call('respond',text=candidate,claims=[],commercial_claims=claims)],'Let me use the correct product price.')
    assert r['dialogue']['verification'][0]['result']=='not_verified'
    assert r['dialogue']['rejected_replies'][0]['reason']=='REPLY_VERIFICATION_REJECTED'
    assert candidate not in r['reply']


def test_queued_ack_suppression_preserves_receipt_and_reports_cost_once(optimized):
    c,m,t=optimized; ctx=TurnExecution('queued-ack',0)
    args=edit(*ITEMS[0]); args.update(response_mode='backend_acknowledgement',request_complete=True,has_additional_request=False)
    m.queue=[[call('edit_cart',**args)]]
    response=c.turn(t,ITEMS[0][2],input_id=ctx.input_id,execution=ctx)
    events=[]
    class Socket:
        async def send_json(self,event): events.append(event)
    s=DuplexSession(Socket(),SimpleNamespace(controller=c,voice=ScriptVoice(),settings=c.settings,streams={}))
    s.token=t
    async def scenario():
        assert await s.publish(response,execution=ctx)
        ctx.cancel(); s.epoch+=1
        writer=asyncio.create_task(s.writer())
        await asyncio.wait_for(s.outgoing.join(),5)
        writer.cancel(); await asyncio.gather(writer,return_exceptions=True)
        await s.recover_undelivered(response)
    asyncio.run(scenario())
    assert not any(x['type']=='response' for x in events)
    assert len([x for x in events if x['type']=='turn_cancelled'])==1
    assert len(c.engine.recovered_mutations(t))==1
    assert scalar(c,"SELECT COUNT(*) FROM audit_events WHERE kind='mutation_ack_recovered'")==1
    assert events[0]['response']['dialogue']['requests'][0]['superseded']


@pytest.mark.parametrize('tts',[False,True])
def test_ptt_fast_ack_delivery_and_interrupted_increment_retry(optimized,tts):
    c,m,t=optimized
    voice=ScriptVoice(['I run this shop and can talk.','Add ten Parachute Coconut Oil 500 ml bottles.',
                       'Retry ten Parachute Coconut Oil 500 ml bottles.'])
    with client_for(c,voice) as client:
        client.app.state.runtime.settings.tts_enabled=tts
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            ws.send_json({'type':'start','contact_id':'TEST-0063','language':'English'})
            def reply():
                event=until(ws,'audio_reply' if tts else 'text_reply')
                if tts: ws.receive_bytes()
                until(ws,'ready'); return event
            opened=reply()
            m.queue=[[call('update_call_access',identity='confirmed',permission='granted')],'What do you need?']
            audio(ws,1); reply()
            args=edit('P001',10,'Add ten Parachute Coconut Oil 500 ml bottles.')
            args.update(operation='add',response_mode='backend_acknowledgement',request_complete=True,has_additional_request=False)
            m.queue=[[call('edit_cart',**args)]]; audio(ws,2); edited=reply()['response']
            assert edited['dialogue']['request_attempts']==1
            receipt=edited['mutation_receipts'][0]
            # No display/playback acknowledgement: the next turn must observe recovery.
            ws.send_json({'type':'stop'}); until(ws,'stopped')
            args.update(evidence='Retry ten Parachute Coconut Oil 500 ml bottles.',increment_intent='retry_previous',
                        retry_mutation_id=receipt['mutation_id'],response_mode='continue_conversation')
            m.queue=[[call('edit_cart',**args)],'The earlier increment is already recorded.']
            audio(ws,3); reconciled=reply()['response']
            assert reconciled['cart']['lines'][0]['quantity']==10
            assert scalar(c,"SELECT COUNT(*) FROM audit_events WHERE kind='cart_edited'")==1
            ws.send_json({'type':'reply_displayed','audio_id':reconciled['response_id'],'session_id':reconciled['session_id']})
            until(ws,'reply_presented')
            assert c.delivery.get(reconciled['response_id'])['displayed']
            ws.send_json({'type':'end'}); until(ws,'ended')
