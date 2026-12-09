import json

import pytest
from starlette.websockets import WebSocketDisconnect

from tests.conversation_helpers import scalar
from tests.web_helpers import ScriptVoice,client_for,ORIGIN,start,turn,played,audio,until


def test_page_bootstrap_and_languages_are_local_and_explicit(controller):
    with client_for(controller,ScriptVoice()) as client:
        page = client.get('/')
        assert page.status_code==200 and 'Hold to speak' in page.text
        assert 'Content-Security-Policy' in page.headers
        assert client.get('/static/app.js').status_code==200
        assert client.get('/static/recorder-worklet.js').status_code==200
        data = client.get('/api/bootstrap').json()
        assert len(data['contacts'])==100
        assert sum(row['retailers'] for row in data['languages'])==100
        assert next(row for row in data['languages'] if row['language']=='Tamil')['status']=='unavailable'  # bilingual diagnostic controller
        assert data['verified_languages']==[] and not data['voice_validated']
        assert client.get('/health').json()['model_readiness']=='not_probed'
        assert client.get('/',headers={'host':'attacker.example'}).status_code==400


@pytest.mark.parametrize('headers',[{}, {'origin':'https://attacker.example'}, {'origin':'http://127.0.0.1:9999'}])
def test_cross_origin_socket_is_rejected(controller,headers):
    with client_for(controller,ScriptVoice()) as client:
        with pytest.raises(WebSocketDisconnect) as rejected:
            with client.websocket_connect('/ws',headers=headers):
                pass
        assert rejected.value.code==1008


def test_pcm_to_reply_to_versioned_playback_and_order(controller):
    voice = ScriptVoice(['yes','yes','Send 10 pieces P001','summary','yes'])
    with client_for(controller,voice) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            event = start(ws)
            assert event['response']['cart'] is None
            assert played(ws,event)['accepted']
            for i in range(1,4):
                event = turn(ws,i)
                assert played(ws,event)['accepted']
            assert event['response']['cart']['total_paise']==176000
            summary = turn(ws,4)
            assert summary['response']['state']=='SUMMARY_PLAYING'
            assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
            wrong = played(ws,summary,session_id='f'*32)
            assert wrong['code']=='STALE_PLAYBACK'
            assert played(ws,summary)['state']=='AWAITING_CONFIRMATION'
            assert played(ws,summary)['code']=='STALE_PLAYBACK'
            confirmed = turn(ws,5)
            assert confirmed['response']['code']=='ORDER_CAPTURED'
            assert confirmed['response']['outcome']['receipt']['total_paise']==176000
            ws.send_json({'type':'end'})
            ended = until(ws,'ended')
            assert ended['response']['outcome']['kind']=='order'
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==1


def test_stop_invalidates_summary_and_correction_needs_new_full_playback(controller):
    voice = ScriptVoice(['yes','yes','Send 10 pieces P001','summary','yes','Change P001 to 15 pieces','summary','yes'])
    with client_for(controller,voice) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            played(ws,start(ws))
            for i in range(1,4): played(ws,turn(ws,i))
            old = turn(ws,4)
            ws.send_json({'type':'stop'})
            assert until(ws,'stopped')['response']['state']=='DISCOVERY'
            assert played(ws,old)['code']=='STALE_PLAYBACK'
            assert turn(ws,5)['response']['code']!='ORDER_CAPTURED'
            assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
            played(ws,turn(ws,6))
            revised = turn(ws,7)
            assert revised['response']['summary']!=old['response']['summary']
            assert played(ws,revised)['accepted']
            assert turn(ws,8)['response']['outcome']['receipt']['total_paise']==264000


def test_stop_during_inference_discards_late_summary_without_blocking_control(controller):
    voice = ScriptVoice(['yes','yes','Send 10 pieces P001','BLOCK'])
    with client_for(controller,voice) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            played(ws,start(ws))
            for i in range(1,4): played(ws,turn(ws,i))
            audio(ws,4)
            assert voice.entered.wait(3)
            ws.send_json({'type':'stop'})
            assert until(ws,'stopping')['ready'] is False
            voice.release.set()
            stopped = until(ws,'stopped')
            assert stopped['response']['summary'] is None
            assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_single_call_lease_and_disconnect_close_without_order(controller):
    with client_for(controller,ScriptVoice()) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as first:
            event = start(first)
            with client.websocket_connect('/ws',headers=ORIGIN) as second:
                second.send_json({'type':'start','contact_id':'TEST-0059','language':'Hindi'})
                assert second.receive_json()['code']=='CALL_BUSY'
            first.send_json({'type':'end'})
            assert until(first,'ended')['response']['outcome']['kind']=='ended'
        with client.websocket_connect('/ws',headers=ORIGIN) as second:
            start(second)
    assert scalar(controller,"SELECT COUNT(*) FROM sessions WHERE state!='CLOSED'")==0
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_scope_cancellation_waits_for_durable_disconnect_close(controller,monkeypatch):
    import anyio
    from threading import Event,Timer
    from app.web import BrowserCall,Runtime

    entered,release,completed=Event(),Event(),Event()
    original=controller.end_call
    def slow_close(*args,**kwargs):
        entered.set()
        assert release.wait(3)
        result=original(*args,**kwargs); completed.set()
        return result
    monkeypatch.setattr(controller,'end_call',slow_close)
    class Disconnected:
        async def receive(self): return {'type':'websocket.disconnect'}

    async def scenario():
        runtime=Runtime(controller,ScriptVoice())
        call=BrowserCall(Disconnected(),runtime)
        call.token=controller.start_call('TEST-0063')['token']; runtime.owner=call
        timer=None
        try:
            async with anyio.create_task_group() as group:
                group.start_soon(call.run)
                assert await anyio.to_thread.run_sync(entered.wait,3)
                timer=Timer(.1,release.set); timer.start()
                group.cancel_scope.cancel()
            assert completed.is_set() and runtime.owner is None
            assert scalar(controller,"SELECT COUNT(*) FROM sessions WHERE state!='CLOSED'")==0
            assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
        finally:
            release.set()
            if timer: timer.join()
    anyio.run(scenario)


@pytest.mark.parametrize('message',[
    {'type':'start','contact_id':'TEST-0063','language':'Assamese'},
    {'type':'start','contact_id':'TEST-0063','language':'English','retailer_id':'R001'},
    {'type':'turn','text':'yes'},
    {'type':'audio','input_id':'one','sample_rate':48000,'nbytes':3200},
    {'type':'audio','input_id':'one','sample_rate':16000,'nbytes':960002},
    {'type':'audio','input_id':'one','sample_rate':16000,'nbytes':3201},
])
def test_untrusted_controls_cannot_change_identity_or_bypass_audio(controller,message):
    with client_for(controller,ScriptVoice()) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            ws.send_json(message)
            assert ws.receive_json()['code']=='INVALID_MESSAGE'
    assert scalar(controller,'SELECT COUNT(*) FROM sessions')==0


def test_unknown_contact_and_malformed_binary_are_rejected(controller):
    with client_for(controller,ScriptVoice()) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            ws.send_json({'type':'start','contact_id':'TEST-9999','language':'English'})
            assert ws.receive_json()['code']=='UNKNOWN_CONTACT'
            ws.send_bytes(b'\0\0'*1600)
            assert ws.receive_json()['code']=='INVALID_AUDIO'
            start(ws)
            ws.send_json({'type':'audio','input_id':'bad','sample_rate':16000,'nbytes':3200})
            ws.send_bytes(b'\0\0')
            assert ws.receive_json()['code']=='INVALID_AUDIO'


def test_tts_failure_never_authorizes_summary_and_does_not_leak_trace(controller):
    voice = ScriptVoice(['yes','yes','Send 10 pieces P001','summary'])
    with client_for(controller,voice) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            played(ws,start(ws))
            for i in range(1,4): played(ws,turn(ws,i))
            voice.fail_tts = True
            audio(ws,4)
            until(ws,'processing')
            error = ws.receive_json()
            assert error['code']=='VOICE_UNAVAILABLE'
            assert 'Private' not in json.dumps(error)
            snapshot = until(ws,'snapshot')['response']
            assert snapshot['summary'] is None and snapshot['state']=='DISCOVERY'
            assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_audio_header_itself_invalidates_unfinished_playback(controller):
    voice = ScriptVoice(['yes','yes','Send 10 pieces P001','summary','yes'])
    with client_for(controller,voice) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            played(ws,start(ws))
            for i in range(1,4): played(ws,turn(ws,i))
            old = turn(ws,4)
            ws.send_json({'type':'audio','input_id':'early','sample_rate':16000,'nbytes':3200})
            assert played(ws,old)['code']=='STALE_PLAYBACK'
            ws.send_bytes(b'\x02\x02'*1600)
            from tests.web_helpers import reply
            assert reply(ws)['response']['code']!='ORDER_CAPTURED'
            assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_disconnect_invalidates_summary_and_preserves_private_boundaries(controller):
    voice = ScriptVoice(['yes','yes','Send 10 pieces P001','summary'])
    with client_for(controller,voice) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            played(ws,start(ws))
            for i in range(1,4): played(ws,turn(ws,i))
            turn(ws,4)
    assert scalar(controller,"SELECT COUNT(*) FROM sessions WHERE state='CLOSED' AND summary_json IS NULL")==1
    assert scalar(controller,"SELECT COUNT(*) FROM call_outcomes WHERE kind='disconnected'")==1
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_end_during_inference_closes_after_drain_and_never_publishes_stale_audio(controller):
    voice = ScriptVoice(['yes','yes','Send 10 pieces P001','BLOCK'])
    with client_for(controller,voice) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            played(ws,start(ws))
            for i in range(1,4): played(ws,turn(ws,i))
            audio(ws,4)
            assert voice.entered.wait(3)
            ws.send_json({'type':'end'})
            until(ws,'ending')
            voice.release.set()
            result = until(ws,'ended')['response']
            assert result['state']=='CLOSED' and result['summary'] is None
            assert result['outcome']['kind']=='ended'
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==0


def test_stop_after_commit_during_tts_keeps_the_authoritative_receipt(controller):
    class DelayedConfirmationVoice(ScriptVoice):
        def synthesize(self,text,language):
            if 'stock reserved' in text:
                self.entered.set()
                assert self.release.wait(10)
            return super().synthesize(text,language)
    voice = DelayedConfirmationVoice(['yes','yes','Send 10 pieces P001','summary','yes'])
    with client_for(controller,voice) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as ws:
            played(ws,start(ws))
            for i in range(1,5): played(ws,turn(ws,i))
            audio(ws,5)
            assert voice.entered.wait(3)
            ws.send_json({'type':'stop'})
            until(ws,'stopping')
            voice.release.set()
            response = until(ws,'stopped')['response']
            assert response['outcome']['receipt']['total_paise']==176000
            assert response['state']=='CLOSED'
    assert scalar(controller,'SELECT COUNT(*) FROM orders')==1


def test_disposable_browser_database_does_not_open_configured_database(tmp_path):
    from fastapi.testclient import TestClient
    from app.settings import load_settings
    from app.web import create_app
    settings,root = load_settings()
    preserved = tmp_path/'preserved.sqlite3'
    preserved.write_bytes(b'untouched sentinel, deliberately not a database')
    settings = settings.model_copy(update={'database':str(preserved)})
    fresh = tmp_path/'disposable.sqlite3'
    app = create_app(settings=settings,root=root,database=fresh,disposable=True,voice=ScriptVoice())
    with TestClient(app,base_url='http://127.0.0.1:8000') as client:
        assert client.get('/api/bootstrap').json()['database_mode']=='disposable'
    assert fresh.exists()
    assert preserved.read_bytes()==b'untouched sentinel, deliberately not a database'


def test_disconnect_keeps_lease_until_blocked_work_drains(controller):
    from time import monotonic,sleep
    voice = ScriptVoice(['yes','yes','Send 10 pieces P001','BLOCK'])
    with client_for(controller,voice) as client:
        with client.websocket_connect('/ws',headers=ORIGIN) as first:
            played(first,start(first))
            for i in range(1,4): played(first,turn(first,i))
            audio(first,4)
            assert voice.entered.wait(3)
            first.close()
            with client.websocket_connect('/ws',headers=ORIGIN) as second:
                second.send_json({'type':'start','contact_id':'TEST-0059','language':'English'})
                assert second.receive_json()['code']=='CALL_BUSY'
                voice.release.set()
                deadline = monotonic()+3
                while client.app.state.runtime.owner is not None and monotonic()<deadline:
                    sleep(.02)
                assert client.app.state.runtime.owner is None
                start(second)
    assert scalar(controller,"SELECT COUNT(*) FROM sessions WHERE state!='CLOSED'")==0
