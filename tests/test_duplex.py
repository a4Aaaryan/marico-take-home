"""Deterministic cancellation barriers and offline duplex contracts. No paid APIs."""
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import perf_counter as monotonic
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.contracts import SummaryPlayback
from app.duplex import DuplexSession
from app.settings import load_settings
from app.turn_execution import TurnExecution,execution_scope,TurnCancelled
from app.web_protocol import DuplexEnd
from tests.test_agent import agent_call,ready,call,say
from tests.conversation_helpers import scalar
from tests.web_helpers import ScriptVoice


@pytest.fixture
def duplex_ready(agent_call):
    c,m,t=agent_call; c.settings=load_settings()[0]; c._switch_language(t,'English'); ready(c,m,t)
    return c,m,t


def run(c,m,t,text,*steps,context=None):
    ctx=context or TurnExecution(uuid4().hex,0)
    m.queue=list(steps)
    return c.turn(t,text,input_id=ctx.input_id,execution=ctx)


def review(c,m,t):
    run(c,m,t,'Ten Parachute Coconut Oil 500 ml bottles.',[call('edit_cart',operation='set',product='P001',quantity=10,
        evidence='Ten Parachute Coconut Oil 500 ml bottles',quantity_expression='Ten')],'Ten bottles are in your draft.')
    r=run(c,m,t,'Show the complete order review.',[call('prepare_order_summary')])
    playback=SummaryPlayback.model_validate(r['summary'])
    assert c.engine.review_displayed(t,playback)
    c.delivery.update(r['response_id'],displayed=True)
    return r,playback


def test_interruption_after_first_cart_commit_preserves_it_and_blocks_second(duplex_ready,monkeypatch):
    c,m,t=duplex_ready; entered=Event(); release=Event(); ctx=TurnExecution('partial-race',0)
    original=c.engine.edit_cart
    def blocked(*a,**kw):
        cart=original(*a,**kw); entered.set(); assert release.wait(5); return cart
    monkeypatch.setattr(c.engine,'edit_cart',blocked)
    m.queue=[[call('edit_cart',operation='set',product='P001',quantity=10,evidence='Ten Parachute Coconut Oil 500 ml bottles',quantity_expression='Ten'),
        call('edit_cart',operation='set',product='P017',quantity=5,evidence='five Nihar Naturals Coconut Oil 200 ml bottles',quantity_expression='five')]]
    with ThreadPoolExecutor() as pool:
        job=pool.submit(c.turn,t,'Ten Parachute Coconut Oil 500 ml bottles and five Nihar Naturals Coconut Oil 200 ml bottles.',input_id=ctx.input_id,execution=ctx)
        assert entered.wait(5); ctx.cancel(); release.set(); response=job.result(5)
    assert response['cancelled'] and len(response['mutation_receipts'])==1
    assert {p.sku_id:p.quantity for p in c.engine.cart(t).lines}=={'P001':10}
    assert c.turn(t,'Ten Parachute Coconut Oil 500 ml bottles and five Nihar Naturals Coconut Oil 200 ml bottles.',input_id=ctx.input_id)==response
    assert scalar(c,"SELECT COUNT(*) FROM audit_events WHERE kind='cart_edited'")==1


@pytest.mark.parametrize('position',['verification','before_commit','after_commit'])
def test_order_interruptions_have_a_single_commit_boundary(duplex_ready,monkeypatch,position):
    c,m,t=duplex_ready; review(c,m,t); entered=Event(); release=Event(); ctx=TurnExecution('commit-race',0)
    if position=='verification':
        original=m.generate
        def generate(messages,tools,system):
            result=original(messages,tools,system)
            if {p['name'] for p in tools}=={'check_approval'}: entered.set(); assert release.wait(5)
            return result
        monkeypatch.setattr(m,'generate',generate)
    else:
        original=c.engine.confirm
        def confirm(*a,**kw):
            if position=='before_commit': entered.set(); assert release.wait(5)
            result=original(*a,**kw)
            if position=='after_commit': entered.set(); assert release.wait(5)
            return result
        monkeypatch.setattr(c.engine,'confirm',confirm)
    m.queue=[[call('confirm_order',assent='affirmative')]]
    with ThreadPoolExecutor() as pool:
        job=pool.submit(c.turn,t,'Record this exact reviewed order at current prices.',input_id=ctx.input_id,execution=ctx)
        assert entered.wait(5); ctx.cancel(); release.set(); response=job.result(5)
    assert response['cancelled']
    assert scalar(c,'SELECT COUNT(*) FROM orders')==int(position=='after_commit')
    if position=='after_commit': assert response['outcome']['receipt']['total_paise']==176000


def test_cancel_waits_for_admitted_transaction_then_blocks_all_new_transactions(duplex_ready):
    c,m,t=duplex_ready; ctx=TurnExecution('admission',0); admitted=Event(); finish=Event(); cancelling=Event(); accepted=Event()
    def transaction():
        with execution_scope(ctx),c.engine._transaction() as conn:
            conn.execute("INSERT INTO audit_events(session_id,retailer_id,kind,payload_json,created_at) SELECT session_id,retailer_id,'admission_test','{}',created_at FROM sessions LIMIT 1")
            admitted.set(); assert finish.wait(5)
    def cancel(): cancelling.set(); ctx.cancel(); accepted.set()
    with ThreadPoolExecutor() as pool:
        first=pool.submit(transaction); assert admitted.wait(5)
        second=pool.submit(cancel); assert cancelling.wait(5); assert not accepted.is_set()
        finish.set(); first.result(5); second.result(5)
    assert accepted.is_set()
    with execution_scope(ctx),pytest.raises(TurnCancelled):
        with c.engine._transaction(): pytest.fail('Cancelled transaction admitted')


def test_speech_before_display_cannot_approve_but_fresh_speech_can(duplex_ready):
    c,m,t=duplex_ready; r,p=review(c,m,t)
    early=TurnExecution('early',0,speech_started_at=c.delivery.get(r['response_id'])['presented_at']-.01)
    result=run(c,m,t,'Yes, approve this exact order.',[call('confirm_order',assent='affirmative')],
        'Please approve the review with a fresh answer.',context=early)
    assert result['dialogue']['tools'][0]['code']=='APPROVAL_STARTED_TOO_EARLY' and scalar(c,'SELECT COUNT(*) FROM orders')==0
    result=run(c,m,t,'Yes, approve this exact reviewed order.',[call('confirm_order',assent='affirmative')])
    assert result['code']=='ORDER_CAPTURED' and result['dialogue']['request_attempts']==2


def test_audio_only_review_requires_completion_before_speech_started(duplex_ready):
    c,m,t=duplex_ready; r,p=review(c,m,t); c.settings.order_review_mode='audio'
    early=TurnExecution('early-audio',0)
    c.delivery.update(r['response_id'],completed=True)
    result=run(c,m,t,'Yes, book this order.',[call('confirm_order',assent='affirmative')],
        'Please give a fresh answer after the full audio review.',context=early)
    assert scalar(c,'SELECT COUNT(*) FROM orders')==0
    assert result['dialogue']['tools'][0]['code']=='APPROVAL_STARTED_TOO_EARLY'


@pytest.mark.parametrize('scope',['callback','preference'])
def test_proposal_freshness_uses_presentation_not_stt_finalization(duplex_ready,scope):
    c,m,t=duplex_ready
    if scope=='preference':
        from app.memory import RetailerMemory
        c.memory=RetailerMemory(c.engine,c.settings.memory_policy)
        tool=call('propose_preference',style='short')
    else: tool=call('propose_callback',at='2026-11-21T18:00:00+05:30')
    r=run(c,m,t,'Save brief replies in future.' if scope=='preference' else 'Call tomorrow at six.',[tool],'Shall I save that?')
    early=TurnExecution('proposal-early',0); c.delivery.update(r['response_id'],displayed=True)
    result=run(c,m,t,'Yes, save that specific proposal.',[call('confirm_proposal',assent='affirmative',scope=scope)],
        'Please give a fresh answer to that proposal.',context=early)
    assert result['dialogue']['tools'][0]['code']=='APPROVAL_STARTED_TOO_EARLY'
    assert scalar(c,'SELECT COUNT(*) FROM callbacks' if scope=='callback' else 'SELECT COUNT(*) FROM retailer_memory')==0


def test_partial_duplicate_noise_and_queue_overflow_never_call_the_model(duplex_ready):
    c,m,t=duplex_ready; settings=c.settings.model_copy(deep=True); settings.duplex.turn_queue=1
    runtime=SimpleNamespace(controller=c,voice=ScriptVoice(),settings=settings)
    session=DuplexSession(None,runtime); session.token=t
    async def scenario():
        before=len(m.seen)
        session.utterances={0:{'id':'one','started_at':monotonic(),'ended_at':monotonic(),'voiced_ms':200},1:{'id':'two','started_at':monotonic(),'ended_at':monotonic(),'voiced_ms':200},2:{'id':'noise','started_at':monotonic(),'ended_at':monotonic(),'voiced_ms':20}}
        await session.transcript({'event':'transcript.partial','utterance_idx':0,'text':'दस बोतल'})
        assert session.turns.empty()
        for idx,text in [(0,'दस बोतल चाहिए।'),(0,'दस बोतल चाहिए।'),(2,'noise'),(1,'Please speak in English.')]:
            await session.transcript({'event':'transcript.final','utterance_idx':idx,'text':text})
        assert session.turns.qsize()==1 and len(m.seen)==before
        events=[session.outgoing.get_nowait()[2] for _ in range(session.outgoing.qsize())]
        assert any(e.get('code')=='TURN_QUEUE_FULL' for e in events)
        assert len([e for e in events if e['type']=='transcript_final' and e['queued']])==1
        from app.web_protocol import SpeechStart
        session.audio_enabled=True
        for _ in range(session.frames.maxsize): session.frames.put_nowait(('audio_input',b'x'*640))
        await asyncio.wait_for(session.control(SpeechStart(type='speech_start',v=1,utterance_id='backpressure')),1)
        assert not session.audio_enabled and session.utterances[session.current_utterance]['invalid']
    asyncio.run(scenario())


def test_realtime_contract_uses_documented_events_and_deduplicates_finals():
    from app.sarvam_realtime import SarvamRealtime
    adapter=SarvamRealtime(load_settings()[0].sarvam,'Odia',['Marico','a'*100])
    assert adapter.params['endpointing']=='manual' and adapter.params['language_code']=='auto'
    assert len(json.loads(adapter.params['keyterms'])[1])==64
    class Socket:
        def __init__(self): self.sent=[]
        async def send(self,text): self.sent.append(json.loads(text))
        def __aiter__(self):
            async def events():
                for event in [{'event':'transcript.partial','utterance_idx':0,'text':'हाँ'},
                    {'event':'transcript.final','utterance_idx':0,'text':'हाँ','language':'hi-IN'},
                    {'event':'transcript.final','utterance_idx':0,'text':'हाँ'}]: yield json.dumps(event)
            return events()
    async def scenario():
        adapter.socket=Socket(); await adapter.send('audio_input',b'\x01\x01'*320)
        assert adapter.socket.sent[0]['event']=='audio_input' and adapter.sent_seconds==.02
        assert len([event async for event in adapter.events()])==2
    asyncio.run(scenario())


@pytest.mark.parametrize('action',['end','opt_out'])
def test_end_and_optout_during_generation_settle_worker_without_new_tools(duplex_ready,action,monkeypatch):
    c,m,t=duplex_ready; entered=Event(); release=Event(); original=m.generate
    def blocked(*args): entered.set(); assert release.wait(5); return original(*args)
    monkeypatch.setattr(m,'generate',blocked)
    m.queue=[[call('edit_cart',operation='set',product='P001',quantity=10,evidence='Ten Parachute Coconut Oil 500 ml bottles',quantity_expression='Ten')]]
    class Socket:
        async def send_json(self,event): pass
        async def close(self): pass
    runtime=SimpleNamespace(controller=c,voice=ScriptVoice(),settings=c.settings,clear_streams=lambda:None,owner=None)
    session=DuplexSession(Socket(),runtime); session.token=t; runtime.owner=session; session.opt_out=False
    async def scenario():
        writer=asyncio.create_task(session.writer()); session.agent_task=asyncio.create_task(session.agent_worker())
        await session.turns.put({'id':'end-race','text':'Ten Parachute Coconut Oil 500 ml bottles.','started_at':monotonic(),'ended_at':monotonic()})
        assert await asyncio.to_thread(entered.wait,5)
        await session.control(DuplexEnd(type=action,v=1)); release.set(); await session.close(writer)
    asyncio.run(scenario())
    assert c.engine.cart(t).lines==[] and runtime.owner is None
    assert scalar(c,"SELECT COUNT(*) FROM audit_events WHERE kind='do_not_call_updated'")==int(action=='opt_out')


def test_stale_playback_cannot_present_or_complete_a_new_review(duplex_ready):
    from app.web_protocol import Delivery
    c,m,t=duplex_ready; r,p=review(c,m,t)
    runtime=SimpleNamespace(controller=c,voice=ScriptVoice(),settings=c.settings,streams={})
    session=DuplexSession(None,runtime); session.token=t; session.epoch=1
    session.published[r['response_id']]={**r,'generation':0}
    async def scenario():
        await session.delivery(Delivery(type='delivery',v=1,response_id=r['response_id'],generation=0,status='completed',summary=p))
        session.epoch=0; session.response_id='new-response'
        await session.delivery(Delivery(type='delivery',v=1,response_id=r['response_id'],generation=0,status='completed',summary=p))
        session.response_id=r['response_id']
        await session.delivery(Delivery(type='delivery',v=1,response_id=r['response_id'],generation=0,status='displayed',summary=p))
    asyncio.run(scenario())
    assert not c.delivery.get(r['response_id'])['playback_completed'] and scalar(c,'SELECT COUNT(*) FROM orders')==0


def test_cancel_closes_blocked_synthesis_without_revoking_displayed_review():
    from app.speech_stream import SpeechStream
    async def scenario():
        entered=asyncio.Event(); closed=asyncio.Event()
        class Voice:
            async def stream_synthesize(self,*a,**k):
                try:
                    entered.set(); await asyncio.Event().wait(); yield b'never'
                finally: closed.set()
        context=SimpleNamespace(voice=Voice(),connected=True,ending=False,epoch=0)
        stream=SpeechStream(context,'response',{'spoken_reply':'Review','language':'English'},0)
        async def consume():
            async for _ in stream.iterate(): pass
        task=asyncio.create_task(consume()); await entered.wait(); stream.cancel()
        await asyncio.gather(task,return_exceptions=True)
        assert closed.is_set() and not stream.complete and not stream.data
    asyncio.run(scenario())


def test_stt_failure_degrades_without_model_or_automatic_replay(duplex_ready):
    from contextlib import asynccontextmanager
    from app.sarvam_realtime import RealtimeError
    c,m,t=duplex_ready
    class Failed:
        sent_seconds=0; billed_seconds=None
        def __init__(self,*a): pass
        @asynccontextmanager
        async def open(self):
            raise RealtimeError('REALTIME_STT_QUOTA'); yield
    runtime=SimpleNamespace(controller=c,voice=ScriptVoice(),settings=c.settings,realtime_factory=Failed)
    session=DuplexSession(None,runtime); session.token=t; count=len(m.seen)
    asyncio.run(session.stt_loop())
    event=session.outgoing.get_nowait()[2]
    assert event['type']=='degraded' and event['code']=='REALTIME_STT_QUOTA'
    assert not session.audio_enabled and session.turns.empty() and len(m.seen)==count


def test_push_to_talk_stop_also_cancels_native_tools_before_execution(agent_call,monkeypatch):
    from tests.web_helpers import client_for,start,turn,audio,until,ORIGIN
    c,m,t=agent_call; voice=ScriptVoice(['Yes, speaking from Mahalaxmi Mart; we can discuss products.','Ten Parachute Coconut Oil 500 ml bottles.'])
    entered=Event(); release=Event(); original=m.generate
    with client_for(c,voice) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            start(ws)
            m.queue=[[call('update_call_access',identity='confirmed',permission='granted')],'What do you need?']
            turn(ws,1)
            def blocked(*a):
                result=original(*a); entered.set(); assert release.wait(5); return result
            monkeypatch.setattr(m,'generate',blocked)
            m.queue=[[call('edit_cart',operation='set',product='P001',quantity=10,
                evidence='Ten Parachute Coconut Oil 500 ml bottles',quantity_expression='Ten')]]
            audio(ws,2); assert entered.wait(5); ws.send_json({'type':'stop'})
            until(ws,'stopping'); release.set(); response=until(ws,'stopped')
            assert response['response']['cart']['lines']==[]
    assert scalar(c,"SELECT COUNT(*) FROM audit_events WHERE kind='cart_edited'")==0
