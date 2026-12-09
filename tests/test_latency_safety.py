"""Narrow safety hypotheses preceding latency optimizations; offline only."""
import asyncio
from types import SimpleNamespace

from app.duplex import DuplexSession
from app.turn_execution import TurnExecution
from tests.test_duplex import duplex_ready
from tests.test_agent import agent_call
from tests.web_helpers import ScriptVoice


def session_for(c,t):
    runtime=SimpleNamespace(controller=c,voice=ScriptVoice(),settings=c.settings,clear_streams=lambda:None,streams={})
    s=DuplexSession(None,runtime); s.token=t
    return s


def test_cancel_between_controller_completion_and_delivery_never_relabels(duplex_ready):
    c,m,t=duplex_ready; s=session_for(c,t); ctx=TurnExecution('publication',0)
    response=c.snapshot(t)
    async def scenario():
        assert await s.publish(response,execution=ctx)
        event=s.outgoing.get_nowait()[2]
        await s.interrupt()
        assert not s.publishable(event)
        assert not await s.publish(response,execution=ctx)
        assert event['generation']==0 and s.epoch==1
    asyncio.run(scenario())


def test_early_stt_final_cannot_execute_before_correction_or_browser_end(duplex_ready):
    c,m,t=duplex_ready; s=session_for(c,t)
    async def scenario():
        u={'id':'early','started_at':1,'voiced_ms':200}
        s.utterances[0]=u
        await s.transcript({'event':'transcript.final','utterance_idx':0,'text':'Add ten bottles'})
        assert s.turns.empty()
        u.update(voiced_ms=400,ended_at=2)
        await s.drain_finals()
        assert s.turns.empty()  # New voice makes the earlier final incomplete.
        await s.transcript({'event':'transcript.final','utterance_idx':0,'text':'Add ten bottles actually make that five'})
        assert s.turns.get_nowait()['text'].endswith('five')
        await s.transcript({'event':'transcript.final','utterance_idx':0,'text':'duplicate'})
        assert s.turns.empty()
    asyncio.run(scenario())
