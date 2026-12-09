"""Original live utterances/rejected prose and verdicts; offline actors only.

We deliberately inject the observed verifier failures. These checks prove
business recovery/evidence contracts, not live model semantic accuracy.
"""
import json
from pathlib import Path

import pytest

from app.contracts import SummaryPlayback
from app.database import connection
from app.orders import OrderError
from tests.test_multilingual import multi
from tests.test_agent import call,say
from tests.conversation_helpers import scalar

LOGS=json.loads((Path(__file__).parent/'data/live_call_regressions.json').read_text(encoding='utf-8'))


def original(case,n): return LOGS[case]['turns'][n-1]


def reject(m,case,n):
    source=next(item for item in original(case,n)['verification'] if item['result']=='not_verified')
    m.verifier_queue=[{'supported':False,'reason':source['verdict_reason'],'detail':source['detail'][:590]}]
    return original(case,n)['rejected_replies'][0]['text']


def opened(c,m,case,language='Hindi'):
    name={'kirana':'Modern Kirana Store','om':'Om General Store','balaji':'Balaji Traders'}[case]
    with connection(c.engine.database) as conn:
        contact=conn.execute('SELECT contact_id FROM retailers WHERE name=?',(name,)).fetchone()[0]
    token=c.start_call(contact,language=language)['token']
    if case=='kirana':
        say(c,m,token,original(case,1)['retailer'],[call('update_call_access',identity='confirmed')],original(case,1)['assistant'])
        say(c,m,token,original(case,2)['retailer'],[call('update_call_access',permission='granted')],original(case,2)['assistant'])
    else:
        say(c,m,token,original(case,1)['retailer'],[call('update_call_access',identity='confirmed',permission='granted')],original(case,1)['assistant'])
    return token


def om_items():
    return [call('edit_cart',operation='set',product='P001',quantity=10,evidence='Parachute Coconut Oil 500 ml के 10 bottle',quantity_expression='10'),
            call('edit_cart',operation='set',product='P006',quantity=5,evidence='5 pack Saffola Gold 1 litre',quantity_expression='5')]


def review(c,m,token):
    result=say(c,m,token,'Please show the complete order review.',[call('prepare_order_summary')])
    assert c.engine.review_displayed(token,SummaryPlayback.model_validate(result['summary']))
    return result


def test_original_kirana_sixteen_turn_replay_preserves_seven_and_completes_order(multi):
    c,m,s=multi; m.settings.max_requests_per_call=100; token=opened(c,m,'kirana')
    say(c,m,token,original('kirana',3)['retailer'],[call('get_account_overview')],original('kirana',3)['rejected_replies'][0]['text'])
    payload=json.loads(next(messages[0]['parts'][0]['text'] for messages,tools in reversed(list(zip(m.seen,m.seen_tools)))
        if tools=={'check_reply'}))
    assert any('सस्ते brands' in item['text'] and not item['independently_verified'] for item in payload['conversation_evidence']['previous_exchanges'])
    say(c,m,token,original('kirana',4)['retailer'],[call('get_products',queries=['Parachute Coconut Oil 200 ml','Parachute Coconut Oil 500 ml'])],original('kirana',4)['assistant'])
    say(c,m,token,original('kirana',5)['retailer'],[call('get_products',query='Parachute Coconut Oil')],original('kirana',5)['assistant'])
    say(c,m,token,original('kirana',6)['retailer'],[call('respond',text=original('kirana',6)['assistant'],claims=[],focus_products=['P002'],awaiting='quantity')])
    for n,op,quantity in [(7,'set',5),(8,'add',2)]:
        wording=reject(m,'kirana',n)
        result=say(c,m,token,original('kirana',n)['retailer'],[call('edit_cart',operation=op,product='P002',quantity=quantity,
            quantity_expression=str(quantity),evidence=original('kirana',n)['retailer'])],wording)
        assert result['dialogue']['authoritative_acknowledgement'] and not result['dialogue']['repair_attempted']
        assert result['cart']['lines'][0]['quantity']==(5 if n==7 else 7)
    result=say(c,m,token,original('kirana',9)['retailer'],[call('edit_cart',operation='add',product='P002',quantity=2,
        evidence=original('kirana',9)['retailer'],quantity_expression='2')],'The earlier two bottles were already added. Do you want another two?')
    assert result['cart']['lines'][0]['quantity']==7 and result['dialogue']['tools'][0]['code']=='RECONCILE_INCREMENT'
    say(c,m,token,original('kirana',10)['retailer'],[call('edit_cart',operation='set',product='P002',quantity=7,
        evidence=original('kirana',10)['retailer'],quantity_expression='7')],original('kirana',10)['assistant'])
    result=say(c,m,token,original('kirana',11)['retailer'],[call('prepare_order_summary')])
    assert c.engine.review_displayed(token,SummaryPlayback.model_validate(result['summary']))
    result=say(c,m,token,original('kirana',12)['retailer'],[call('confirm_order',assent='affirmative')])
    receipt=result['outcome']['receipt']
    assert receipt['total_paise']==58800 and receipt['lines'][0]['quantity']==7
    assert result['dialogue']['request_attempts']==2
    for n in range(13,17):
        say(c,m,token,original('kirana',n)['retailer'],[call('get_order_receipt')],'Your recorded order remains unchanged.')
    assert scalar(c,'SELECT COUNT(*) FROM orders')==1
    assert c._agent_requests[token]<100 and c.snapshot(token)['outcome']['receipt']==receipt
    result=say(c,m,token,'That is all. End the call.',[call('end_call',reason='ended')])
    assert result['termination_reason']=='ended' and result['code']=='CALL_ENDED'
    assert result['outcome']['receipt']==receipt and not result['conversation_open']


@pytest.mark.parametrize('partial',[False,True])
def test_om_original_false_rejection_recovers_every_success_and_partial_item(multi,partial):
    c,m,s=multi; token=opened(c,m,'om')
    steps=om_items(); text=original('om',2)['retailer']
    if partial:
        text+=' और Livon Serum भी भेजिए।'
        steps.append(call('edit_cart',operation='set',product='Livon Serum',quantity=None,quantity_status='missing',evidence='Livon Serum',quantity_expression=''))
    wording=reject(m,'om',2)
    result=say(c,m,token,text,steps,wording,input_id='om-two')
    assert result['cart']['total_paise']==260000 and len(result['mutation_receipts'])==2
    assert {item['new_quantity'] for item in result['mutation_receipts']}=={10,5}
    assert 'Parachute' in result['reply'] and 'Saffola' in result['reply'] and '2600.00' in result['reply']
    assert result['code']==('CART_PARTIAL' if partial else 'CART_UPDATED')
    assert len(result['unresolved_operations'])==int(partial)
    assert c.turn(token,text,input_id='om-two')==result
    assert scalar(c,"SELECT COUNT(*) FROM audit_events WHERE kind='cart_edited'")==2
    payload=json.loads(next(messages[0]['parts'][0]['text'] for messages,tools in zip(m.seen,m.seen_tools)
        if tools=={'check_reply'} and 'current_operations' in messages[0]['parts'][0]['text'] and 'mutation_id' in messages[0]['parts'][0]['text']))
    receipts=[item['receipt'] for item in payload['current_operations'] if item.get('status')=='succeeded']
    assert len(receipts)==2 and all(not item['order_committed'] for item in receipts)


def test_om_five_ml_clarification_has_current_and_prior_evidence(multi):
    c,m,s=multi; token=opened(c,m,'om')
    say(c,m,token,original('om',2)['retailer'],om_items(),'Both products are in your draft.')
    wording=reject(m,'om',3)
    result=say(c,m,token,original('om',3)['retailer'],[call('get_products',query='Parachute Coconut Oil 5 ml')],wording)
    assert result['code']=='CLARIFY_PRODUCT' and result['cart']['total_paise']==260000
    assert '500 ml' in result['reply'] and not result['dialogue']['repair_attempted']
    payload=json.loads(m.seen[-1][0]['parts'][0]['text'])
    assert '5 ml' in payload['conversation_evidence']['current_utterance']['text']
    assert any('500 ml' in item['text'] for item in payload['conversation_evidence']['previous_exchanges'])
    assert payload['unmatched_queries'][0]['reason']=='no_catalogue_match'
    assert {p['pack_size'] for p in payload['catalogue_results'] if p['name']=='Parachute Coconut Oil'}=={'200 ml','500 ml','1 litre'}


def test_retry_reconciliation_is_not_global_deduplication(multi):
    c,m,s=multi; token=opened(c,m,'kirana')
    say(c,m,token,'Parachute Coconut Oil 200 ml की 5 bottles चाहिए।',
        [call('edit_cart',operation='set',product='P002',quantity=5,evidence='Parachute Coconut Oil 200 ml की 5 bottles',quantity_expression='5')],'Five bottles are in your draft.')
    wording=reject(m,'kirana',8)
    result=say(c,m,token,original('kirana',8)['retailer'],[call('edit_cart',operation='add',product='P002',quantity=2,
        evidence=original('kirana',8)['retailer'],quantity_expression='2')],wording)
    receipt=result['mutation_receipts'][0]
    result=say(c,m,token,original('kirana',9)['retailer'],[call('edit_cart',operation='add',product='P002',quantity=2,
        evidence=original('kirana',9)['retailer'],quantity_expression='2',increment_intent='retry_previous',retry_mutation_id=receipt['mutation_id'])],'The earlier request succeeded. You still have seven bottles.')
    assert result['cart']['lines'][0]['quantity']==7 and not result['mutation_receipts']
    result=say(c,m,token,'अब 2 और बोतलें जोड़िए।',[call('edit_cart',operation='add',product='P002',quantity=2,
        evidence='अब 2 और बोतलें जोड़िए',quantity_expression='2',increment_intent='new_increment')],'You now have nine bottles.')
    assert result['cart']['lines'][0]['quantity']==9


@pytest.mark.parametrize('language',['Hindi','Tamil'])
def test_ticket_detour_conditional_approval_and_insight_preserve_order_flow(multi,language):
    c,m,s=multi; token=opened(c,m,'om',language)
    say(c,m,token,original('om',2)['retailer'],om_items(),'Both products are in your draft.')
    review(c,m,token)
    result=say(c,m,token,original('om',6)['retailer'],[call('escalate',kind='commercial_request')],
        'I cannot approve a discount. A simulated request is recorded; would you like to proceed at current prices?')
    ticket=result['outcome']['ticket_id']
    assert result['state']=='AWAITING_CONFIRMATION' and result['conversation_open']
    assert scalar(c,'SELECT COUNT(*) FROM call_outcomes')==0
    m.verifier_queue=[{'decision':'uncertain','scope':'none','matches_target':False,'reason':'Yes could answer the discount question.'}]
    result=say(c,m,token,'Yes.',[call('confirm_order',assent='affirmative')],'Please explicitly confirm the reviewed order at the existing prices.')
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0
    say(c,m,token,'Place it only if I get ten percent off.',[call('confirm_order',assent='conditional')],'A discount is unapproved; the order remains a draft.')
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0
    result=say(c,m,token,'Check the discount for next time.',[call('escalate',kind='commercial_request')],'The simulated request remains open; there is no approved discount.')
    assert result['outcome']['ticket_id']==ticket and scalar(c,'SELECT COUNT(*) FROM escalations')==1
    result=say(c,m,token,'Customers buy competing oil with a free bottle.',[call('record_insight')],'Your reported feedback has been recorded. We can continue the order.')
    assert result['state']=='DISCOVERY' and result['conversation_open']
    say(c,m,token,'Proceed at current prices; make Parachute Coconut Oil 500 ml fifteen bottles.',
        [call('edit_cart',operation='set',product='P001',quantity=15,evidence='Parachute Coconut Oil 500 ml fifteen bottles',quantity_expression='fifteen')],'The draft now has fifteen bottles.')
    summary=review(c,m,token); assert summary['cart']['total_paise']==348000
    result=say(c,m,token,'Approve this exact reviewed order at current prices.',[call('confirm_order',assent='affirmative')])
    assert result['outcome']['receipt']['total_paise']==348000 and result['language']==language
    assert any(event.get('ticket_id')==ticket for event in result['events'])
    assert any(event['kind']=='insight' for event in c.snapshot(token)['events'])
    assert scalar(c,'SELECT COUNT(*) FROM orders')==1


def test_balaji_original_corrections_and_box_guard(multi):
    c,m,s=multi; token=opened(c,m,'balaji','English')
    say(c,m,token,original('balaji',2)['retailer'],[call('get_products',query='Parachute Coconut Oil 200 ml')],original('balaji',2)['assistant'])
    result=say(c,m,token,original('balaji',3)['retailer'],[call('edit_cart',operation='set',product='P002',quantity=2,
        unit='boxes',evidence=original('balaji',3)['retailer'],quantity_expression='two')],'How many individual bottles do you want?')
    assert not result['cart']['lines']
    say(c,m,token,original('balaji',4)['retailer'],original('balaji',4)['assistant'])
    say(c,m,token,original('balaji',5)['retailer'],original('balaji',5)['assistant'])
    for n,quantity,expression in [(6,10,'ten'),(7,15,'fifteen'),(8,12,'12')]:
        wording=reject(m,'balaji',n) if original('balaji',n)['rejected_replies'] else original('balaji',n)['assistant']
        say(c,m,token,original('balaji',n)['retailer'],[call('edit_cart',operation='set',product='P002',quantity=quantity,
            evidence=original('balaji',n)['retailer'],quantity_expression=expression)],wording)
    summary=review(c,m,token); assert summary['cart']['total_paise']==100800
    result=say(c,m,token,original('balaji',10)['retailer'],[call('confirm_order',assent='affirmative')])
    assert result['outcome']['receipt']['total_paise']==100800


def test_low_budget_reserves_semantic_approval_and_stops_repeated_paid_attempts(multi):
    c,m,s=multi; token=opened(c,m,'om')
    say(c,m,token,original('om',2)['retailer'],om_items(),'Both items are in your draft.'); review(c,m,token)
    m.settings.max_requests_per_call=6; c._agent_requests[token]=4
    result=say(c,m,token,'Approve this exact reviewed order.',[call('confirm_order',assent='affirmative')])
    assert result['code']=='ORDER_CAPTURED' and result['request_budget']['remaining']==0
    assert [r['purpose'] for r in result['dialogue']['requests']]==['initial_interpretation','approval_verification']
    assert c.snapshot(token)['outcome']['receipt']==result['outcome']['receipt']
    token2=opened(c,m,'kirana'); m.settings.max_requests_per_call=100
    say(c,m,token2,'Parachute Coconut Oil 200 ml ten bottles.',[call('edit_cart',operation='set',product='P002',quantity=10,
        evidence='Parachute Coconut Oil 200 ml ten bottles',quantity_expression='ten')],'Ten bottles are in your draft.'); review(c,m,token2)
    m.settings.max_requests_per_call=6; c._agent_requests[token2]=5
    before=len(m.seen)
    for _ in range(3):
        result=c.turn(token2,'Please approve this order.')
        assert result['code']=='AGENT_BUDGET_EXHAUSTED' and result['state']=='AWAITING_CONFIRMATION'
    assert len(m.seen)==before and c._agent_requests[token2]==5
    assert scalar(c,'SELECT COUNT(*) FROM orders')==1
    c.tools.do_not_call(token2)
    with connection(c.engine.database) as conn:
        assert conn.execute("SELECT do_not_call FROM preferences JOIN retailers USING(retailer_id) WHERE name='Modern Kirana Store'").fetchone()[0]==1


def test_read_queries_and_failed_edits_cannot_reuse_old_mutation_success(multi):
    from app.catalogue import search_products,resolve_products
    c,m,s=multi; token=opened(c,m,'om')
    products=c.engine.catalogue(token)
    found,missing=search_products(['Parachute Coconut Oil 200 ml and 500 ml'],products)
    assert {p['sku_id'] for p in found}=={'P001','P002'} and not missing
    assert not resolve_products('Parachute Coconut Oil 200 ml and 500 ml',products)
    assert search_products(['hair care'],products)[0]
    say(c,m,token,original('om',2)['retailer'],om_items(),'Both are in your draft.')
    result=say(c,m,token,'Set Parachute Coconut Oil 500 ml to 100000 bottles.',
        [call('edit_cart',operation='set',product='P001',quantity=100000,evidence='Parachute Coconut Oil 500 ml to 100000 bottles',quantity_expression='100000')],
        'That exceeds distributor availability. The draft remains unchanged.')
    assert not result['mutation_receipts'] and result['cart']['total_paise']==260000
    payload=json.loads(m.seen[-1][0]['parts'][0]['text'])
    assert 'cart_updated' not in payload['authoritative_facts']['verified_events']
    assert any(item.get('error')=='INSUFFICIENT_STOCK' for item in payload['current_operations'])
