from collections import deque
import io
from threading import Event
import wave

from fastapi.testclient import TestClient

from app.settings import load_settings
from app.web import create_app


PCM = b'\x02\x02'*1600
ORIGIN = {'origin':'http://127.0.0.1:8000'}


class ScriptVoice:
    """Explicit fake: queued transcripts, tone output; never an accuracy claim."""
    def __init__(self,lines=()):
        self.lines = deque(lines)
        self.entered, self.release = Event(), Event()
        self.fail_tts = False
        self.long_summaries = False

    def transcribe(self,pcm,sample_rate,language):
        text = self.lines.popleft()
        if text == 'BLOCK':
            self.entered.set()
            if not self.release.wait(10):
                raise RuntimeError('Test did not release inference')
            text = 'summary'
        return {'text':text,'critical_uncertain':False,'language':language}

    def synthesize(self,text,language):
        if self.fail_tts:
            raise RuntimeError('Private setup path/token must not escape')
        out = io.BytesIO()
        with wave.open(out,'wb') as stream:
            stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(24000)
            stream.writeframes(b'\x00\x00'*(48000 if self.long_summaries and 'INR' in text else 2400))
        return out.getvalue()


def client_for(controller,voice):
    settings, root = load_settings()
    settings.tts_enabled = True  # Existing transport checks explicitly exercise audio.
    return TestClient(create_app(settings=settings,root=root,controller=controller,voice=voice),base_url='http://127.0.0.1:8000',headers={'host':'127.0.0.1:8000'})


def until(ws,kind):
    while True:
        event = ws.receive_json()
        if event['type']==kind:
            return event
        if event['type']=='error':
            raise AssertionError(event)


def reply(ws):
    event = until(ws,'audio_reply')
    assert len(ws.receive_bytes()) == event['nbytes']
    until(ws,'ready')
    return event


def played(ws,event,**changes):
    message = {'type':'playback_finished','audio_id':event['audio_id'],
               'session_id':event['response']['session_id'],
               'summary':event['response']['summary'] if event['response']['code'] in {'SUMMARY_PLAYING','CORRECTED_SUMMARY'} else None}
    ws.send_json({**message,**changes})
    return ws.receive_json()


def audio(ws,number=1,data=PCM):
    ws.send_json({'type':'audio','input_id':f'test-{number}','sample_rate':16000,'nbytes':len(data)})
    ws.send_bytes(data)


def start(ws,language='English'):
    ws.send_json({'type':'start','contact_id':'TEST-0063','language':language})
    event = reply(ws)
    assert 'token' not in event['response']
    return event


def turn(ws,number):
    audio(ws,number)
    return reply(ws)
