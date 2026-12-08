"""Speech provider and stream-completion boundaries; no live API calls."""
import asyncio
import base64
import io
import json
from threading import Event
import wave

import httpx
import pytest

from app.sarvam import SarvamVoice, SpeechRouter, text_chunks
from app.settings import SarvamSpeech, load_settings
from app.voice import VoiceConversation, VoiceError
from app.database import connection
from tests.conversation_helpers import verified_call, scalar
from tests.web_helpers import ScriptVoice, client_for, until, audio, played


PCM = b'\x00\x10' * 1600


def wave_bytes():
    output = io.BytesIO()
    with wave.open(output, 'wb') as wav:
        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(24000); wav.writeframes(PCM)
    return output.getvalue()


def test_stt_keyterms_are_scoped_and_silence_costs_no_request(controller, monkeypatch):
    monkeypatch.setenv('SARVAM_API_KEY', 'test-key')
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={'transcript': 'Send fifteen Parachute 500 ml bottles.', 'language_code': 'en-IN'})
    settings, _ = load_settings()
    cloud = SarvamVoice(SarvamSpeech(), client=httpx.Client(transport=httpx.MockTransport(handler)))
    router = SpeechRouter(settings, ScriptVoice(), cloud)
    opened = controller.start_call('TEST-0063')
    transcript = VoiceConversation(controller, router).transcribe(opened['token'], PCM, 16000, 'English')
    body = requests[0].content.decode('utf-8', errors='replace')
    assert 'keyterms' in body and 'saaras:v4' in body and 'Parachute' in body
    with connection(controller.engine.database) as conn:
        own_name = conn.execute("SELECT name FROM retailers WHERE contact_id='TEST-0063'").fetchone()[0]
        other_name = conn.execute("SELECT name FROM retailers WHERE contact_id='TEST-0059'").fetchone()[0]
    assert own_name in body and other_name not in body
    assert 'R001' not in body and 'INR' not in body
    assert transcript['provider'] == 'sarvam' and transcript['confidence_available'] is False
    cloud.transcribe(b'\0\0' * 1600, 16000, 'English')
    assert len(requests) == 1


def test_buffered_tts_keeps_all_chunks_and_failure_invalidates_readback(controller, monkeypatch):
    monkeypatch.setenv('SARVAM_API_KEY', 'test-key')
    encoded = base64.b64encode(wave_bytes()).decode()
    seen = []
    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={'audios': [encoded, encoded]})
    model = SarvamVoice(SarvamSpeech(), client=httpx.Client(transport=httpx.MockTransport(handler)))
    result = model.synthesize('A short reply.', 'English')
    with wave.open(io.BytesIO(result)) as wav:
        assert wav.getnframes() == len(PCM)
    text = ('Parachute 500 ml at INR 176.00; ' * 130).strip()
    parts = list(text_chunks(text, 2500))
    assert len(parts) > 1 and max(map(len, parts)) <= 2500
    assert ' '.join(parts) == text
    token = verified_call(controller)
    controller.turn(token, 'Send ten P001 bottles.')
    summary = controller.turn(token, 'summary')
    model.client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(403)))
    with pytest.raises(VoiceError):
        VoiceConversation(controller, model).render(token, summary)
    assert controller.engine.session_state(token)['state'] == 'DISCOVERY'
    assert scalar(controller, 'SELECT COUNT(*) FROM orders') == 0


def test_sarvam_http_stream_yields_before_eof_and_closes_on_cancel(monkeypatch):
    monkeypatch.setenv('SARVAM_API_KEY', 'test-key')
    closed = []
    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'ID3-first-chunk'
            yield b'last-chunk'
        async def aclose(self):
            closed.append(True)
    async def check():
        transport = httpx.MockTransport(lambda req: httpx.Response(200, headers={'content-type': 'audio/mpeg'}, stream=Body()))
        async with httpx.AsyncClient(transport=transport) as client:
            model = SarvamVoice(SarvamSpeech(), async_client=client)
            cancelled = Event()
            stream = model.stream_synthesize('Hello.', 'English', cancelled=cancelled)
            assert await anext(stream) == b'ID3-first-chunk'
            assert not closed
            cancelled.set()
            assert [piece async for piece in stream] == []
            assert closed and model.usage()['tts_requests'] == 1
    asyncio.run(check())


class StreamingVoice(ScriptVoice):
    streaming = True
    def __init__(self, lines=(), *, fail=False):
        super().__init__(lines)
        self.stream_calls = 0
        self.fail = fail
    def usage(self):
        return {'tts_requests':self.stream_calls,'submitted_tts_characters':self.stream_calls*20}
    async def stream_synthesize(self, text, language, *, cancelled):
        self.stream_calls += 1
        yield b'ID3-first-chunk'
        if self.fail:
            raise VoiceError('Private provider error must not escape')
        if not cancelled.is_set():
            yield b'last-chunk'


def stream_reply(ws):
    event = until(ws, 'audio_stream')
    until(ws, 'ready')
    return event


def fetch_and_play(client, ws, event):
    response = client.get(event['url'])
    assert response.status_code == 200 and response.content.startswith(b'ID3')
    until(ws, 'audio_stream_complete')
    return played(ws, event)


def start_streaming(client, ws):
    ws.send_json({'type': 'start', 'contact_id': 'TEST-0063', 'language': 'English'})
    opened = stream_reply(ws)
    fetch_and_play(client, ws, opened)
    for index in range(1, 4):
        audio(ws, index)
        event = stream_reply(ws)
        fetch_and_play(client, ws, event)
    audio(ws, 4)
    return stream_reply(ws)


def test_browser_stream_eof_replay_and_readback_gate(controller):
    voice = StreamingVoice(['yes', 'yes', 'Send ten P001 bottles.', 'summary', 'yes'])
    voice.stream_calls = 7  # Earlier calls must not be included in this call's meter.
    with client_for(controller, voice) as client:
        with client.websocket_connect('/ws', headers={'origin': 'http://127.0.0.1:8000'}) as ws:
            summary = start_streaming(client, ws)
            assert summary['response']['state'] == 'SUMMARY_PLAYING'
            assert played(ws, summary)['code'] == 'INCOMPLETE_PLAYBACK'
            assert client.get(summary['url'], headers={'sec-fetch-site': 'cross-site'}).status_code == 403
            assert client.get(summary['url'], headers={'range': 'bytes=20-'}).status_code == 416
            assert fetch_and_play(client, ws, summary)['state'] == 'AWAITING_CONFIRMATION'
            assert client.app.state.runtime.owner.speech_usage()['tts_requests'] == 5
            calls = voice.stream_calls
            assert client.get(summary['url']).status_code == 200 and voice.stream_calls == calls
            audio(ws, 5)
            result = stream_reply(ws)
            assert result['response']['code'] == 'ORDER_CAPTURED'
            assert scalar(controller, 'SELECT COUNT(*) FROM orders') == 1
        assert client.get(summary['url']).status_code == 404


@pytest.mark.parametrize('stop', [True, False], ids=['stop', 'provider_failure'])
def test_partial_or_stopped_stream_cannot_authorise_order(controller, stop):
    voice = StreamingVoice(['yes', 'yes', 'Send ten P001 bottles.', 'summary'])
    with client_for(controller, voice) as client:
        with client.websocket_connect('/ws', headers={'origin': 'http://127.0.0.1:8000'}) as ws:
            summary = start_streaming(client, ws)
            if stop:
                ws.send_json({'type': 'stop'})
                assert until(ws, 'stopped')['response']['state'] == 'DISCOVERY'
            else:
                voice.fail = True
                assert client.get(summary['url']).status_code == 200
                error = ws.receive_json()
                assert error['code'] == 'SPEECH_STREAM_FAILED'
                snapshot = ws.receive_json()
                assert snapshot['response']['state'] == 'DISCOVERY'
            assert client.get(summary['url']).status_code == 404
            assert played(ws, summary)['type'] == 'error'
            assert scalar(controller, 'SELECT COUNT(*) FROM orders') == 0
