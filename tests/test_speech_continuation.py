"""Bound speech fragments and enforce semantic call-ending checks; no live APIs."""
import asyncio
import json
from contextlib import suppress
from threading import Event
from types import SimpleNamespace

from app.duplex import DuplexSession
from app.settings import load_settings
from app.turn_execution import TurnExecution
from tests.test_agent import agent_call,ready,say,call
from tests.web_helpers import ScriptVoice


def test_unanswered_speech_is_joined_with_receipts_and_original_start(agent_call):
    c,m,t=agent_call
    session=DuplexSession(None,SimpleNamespace(controller=c,voice=SimpleNamespace(),settings=load_settings()[0]))
    old={'id':'first','text':'Saffola Active 1 litre 5 packs, Parachute 10 packs.',
         'started_at':10.,'ended_at':20.}
    receipt={'mutation_id':'M1','sku_id':'P006'}
    session.remember_unanswered(old,{'mutation_receipts':[receipt]})
    fragment={'id':'second','text':'और बस।','started_at':20.1,'ended_at':22.}
    joined=session.continue_speech(fragment)
    assert joined['text']==old['text']+'\nऔर बस।'
    assert joined['started_at']==10. and joined['id']=='second'
    assert joined['continuation']=={'latest_text':'और बस।','prior_receipts':[receipt]}
    assert session.continue_speech({**fragment,'started_at':24.})['text']=='और बस।'


def test_list_completion_cannot_end_call_even_if_actor_proposes_it(agent_call):
    c,m,t=agent_call;ready(c,m,t)
    m.verifier_queue=[{'decision':'finish_request','reason':'Completes the preceding item list.'}]
    result=say(c,m,t,'और बस।',[call('end_call',reason='ended')],
               'Parachute Coconut Oil का कौन सा पैक चाहिए?')
    assert result['state']!='CLOSED'
    assert any(x['code']=='CALL_END_NOT_AUTHORIZED' for x in result['dialogue']['tools'])
    assert any(x['purpose']=='call_end_verification' for x in result['dialogue']['requests'])


def test_explicit_call_end_is_still_allowed(agent_call):
    c,m,t=agent_call
    m.verifier_queue=[{'decision':'end_call','reason':'Explicit request to stop this call.'}]
    result=say(c,m,t,'Please end this call now.',[call('end_call',reason='ended')])
    assert result['state']=='CLOSED'


def test_worker_preserves_order_when_list_tail_interrupts_inference(agent_call,monkeypatch):
    c,m,t=agent_call;ready(c,m,t);c.settings=load_settings()[0]
    entered,release=Event(),Event();original_generate=m.generate;blocked=False
    def generate(*args):
        nonlocal blocked
        result=original_generate(*args)
        if not blocked:
            blocked=True;entered.set()
            if not release.wait(5):raise RuntimeError('Unreleased fixture')
        return result
    monkeypatch.setattr(m,'generate',generate)
    text='Five Parachute Coconut Oil 500 ml bottles.'
    edit=call('edit_cart',operation='set',product='P001',quantity=5,evidence=text,quantity_expression='Five')
    async def scenario():
        session=DuplexSession(None,SimpleNamespace(controller=c,voice=ScriptVoice(),settings=c.settings,clear_streams=lambda:None))
        session.token=t;m.queue=[[edit]]
        await session.turns.put({'id':'spoken-list','text':text,'started_at':10.,'ended_at':20.})
        task=asyncio.create_task(session.agent_worker())
        try:
            assert await asyncio.to_thread(entered.wait,3)
            await session.interrupt()
            m.queue=[[edit],'Five bottles are in your draft.']
            await session.turns.put({'id':'spoken-tail','text':'और बस।','started_at':20.5,'ended_at':22.})
            release.set();await asyncio.wait_for(session.turns.join(),5)
            assert c.engine.cart(t).lines[0].quantity==5 and session.unanswered is None
            payloads=[json.loads(messages[0]['parts'][0]['text']) for messages in m.seen]
            assert any(p.get('retailer')==text+'\nऔर बस।' for p in payloads)
        finally:
            release.set();task.cancel()
            with suppress(asyncio.CancelledError):await task
    asyncio.run(scenario())


def test_carried_increment_is_not_repeated_but_fresh_correction_is_allowed(agent_call):
    c,m,t=agent_call;ready(c,m,t)
    original='Add five Parachute Coconut Oil 500 ml bottles.'
    result=say(c,m,t,original,[call('edit_cart',operation='add',product='P001',quantity=5,
        evidence=original,quantity_expression='five')],'Five bottles are in your draft.')
    receipts=result['mutation_receipts']
    context=TurnExecution('continued-list',0,speech_continuation={'latest_text':'और बस।','prior_receipts':receipts})
    m.queue=[[call('edit_cart',operation='add',product='P001',quantity=5,evidence=original,quantity_expression='five')],
             'Five bottles remain in your draft.']
    c.turn(t,original+'\nऔर बस।',input_id=context.input_id,execution=context)
    assert c.engine.cart(t).lines[0].quantity==5
    correction='Make Parachute Coconut Oil 500 ml seven bottles instead.'
    context=TurnExecution('fresh-correction',0,speech_continuation={'latest_text':correction,'prior_receipts':receipts})
    m.queue=[[call('edit_cart',operation='set',product='P001',quantity=7,evidence=correction,quantity_expression='seven')],
             'Seven bottles are in your draft.']
    c.turn(t,original+'\n'+correction,input_id=context.input_id,execution=context)
    assert c.engine.cart(t).lines[0].quantity==7
