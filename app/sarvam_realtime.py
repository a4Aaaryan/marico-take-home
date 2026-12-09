"""Saaras v4 realtime manual endpointing, async transport; no SDK retries.

Contract checked 9 Dec 2026: docs.sarvam.ai/api/api-guides-tutorials/
speech-to-text/realtime-streaming. Each manual utterance has an utterance_idx.
"""
import base64
import json
import os
from contextlib import asynccontextmanager
from urllib.parse import urlencode

from websockets.asyncio.client import connect


class RealtimeError(Exception):
    pass


class SarvamRealtime:
    def __init__(self,settings,language,keyterms):
        from app.sarvam import CODES
        self.params={'model':settings.stt_model,'language_code':'auto' if settings.auto_detect else CODES[language].replace('od-IN','or-IN'),
            'mode':settings.mode,'stream_type':'fast','encoding':'linear16','sample_rate':16000,
            'endpointing':'manual','return_timestamps':'true',
            'keyterms':json.dumps([term[:64] for term in keyterms[:50]],ensure_ascii=False)}
        self.sent_seconds=0; self.billed_seconds=None; self.finalized=set()

    @asynccontextmanager
    async def open(self):
        key=os.environ.get('SARVAM_API_KEY','')
        if not key: raise RealtimeError('STT_NOT_CONFIGURED')
        try:
            async with connect('wss://api.sarvam.ai/speech-to-text-realtime/ws?'+urlencode(self.params),
                additional_headers={'Api-Subscription-Key':key},open_timeout=10,close_timeout=3,
                max_size=65536,max_queue=32,ping_interval=20,ping_timeout=20) as self.socket:
                yield self
        except RealtimeError: raise
        except Exception: raise RealtimeError('REALTIME_STT_UNAVAILABLE') from None

    async def send(self,event,pcm=None):
        payload={'event':event}
        if pcm is not None:
            if not 640<=len(pcm)<=1280 or len(pcm)%2: raise RealtimeError('INVALID_AUDIO_FRAME')
            payload['audio']=base64.b64encode(pcm).decode('ascii')
            self.sent_seconds+=len(pcm)/32000
        await self.socket.send(json.dumps(payload,separators=(',',':')))

    async def events(self):
        async for raw in self.socket:
            data=json.loads(raw)
            event=data.get('event')
            if event=='session.end':
                value=data.get('audio_duration_s')
                if isinstance(value,(int,float,str)):
                    try: self.billed_seconds=max(0,float(value))
                    except ValueError: pass
            if event=='error':
                status=data.get('status_code')
                code='QUOTA' if status==429 else 'CONFIGURATION' if status in {401,403} else 'TIMEOUT' if status==408 else 'PROVIDER_ERROR'
                raise RealtimeError('REALTIME_STT_'+code)
            if event not in {'transcript.partial','transcript.final','vad.speech_start','vad.speech_end'}: continue
            idx=data.get('utterance_idx')
            if type(idx) is not int or idx<0 or not isinstance(data.get('text',''),str):
                raise RealtimeError('INVALID_STT_EVENT')
            if len(data.get('text',''))>1000: raise RealtimeError('UTTERANCE_TOO_LONG')
            if event=='transcript.final':
                signature=(idx,data['text'],data.get('start_s'),data.get('end_s'))
                if signature in self.finalized: continue
                self.finalized.add(signature)
                if len(self.finalized)>1000: raise RealtimeError('STT_SESSION_LIMIT')
            yield data
