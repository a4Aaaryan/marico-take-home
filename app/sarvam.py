"""Server-only Sarvam speech; bounded clips/text, pooled clients, no retries."""
from array import array
from contextlib import aclosing
import base64
import io
import json
import math
import os
import sys
from threading import Lock
import wave

import httpx

from app.voice import VoiceError, validate_pcm


from app.languages import LANGUAGES, LANGUAGE_CODES as CODES
MAX_AUDIO_BYTES = 10 * 1024 * 1024


def text_chunks(text, limit):
    remaining = text.strip()
    while remaining:
        if len(remaining) <= limit:
            yield remaining
            return
        cut = max(remaining.rfind('; ', 0, limit), remaining.rfind('. ', 0, limit))
        if cut < limit // 2:
            cut = remaining.rfind(' ', 0, limit)
        if cut <= 0:
            raise VoiceError('Speech contains an oversized token')
        yield remaining[:cut + 1].strip()
        remaining = remaining[cut + 1:].strip()


class SarvamVoice:
    def __init__(self, settings, *, client=None, async_client=None):
        self.settings = settings
        timeout = httpx.Timeout(connect=5, read=settings.timeout_seconds, write=10, pool=5)
        self.client = client or httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False)
        self.async_client = async_client or httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False)
        self._usage = {'submitted_stt_seconds': 0.0, 'submitted_tts_characters': 0, 'stt_requests': 0, 'tts_requests': 0}
        self._lock = Lock()

    def usage(self):
        with self._lock:
            return dict(self._usage)

    def _meter(self, **values):
        with self._lock:
            for key, value in values.items():
                self._usage[key] += value

    @staticmethod
    def _headers():
        key = os.environ.get('SARVAM_API_KEY')
        if not key:
            raise VoiceError('SARVAM_API_KEY is not configured on the server')
        return {'api-subscription-key': key}

    @staticmethod
    def _language(language):
        if language not in CODES:
            raise VoiceError('This language has no configured Sarvam speech code')
        return CODES[language]

    def transcribe(self, pcm, sample_rate, language, *, keyterms=()):
        validate_pcm(pcm, sample_rate)
        code = self._language(language)
        samples = array('h', pcm)
        if sys.byteorder != 'little':
            samples.byteswap()
        if math.sqrt(sum(value * value for value in samples) / len(samples)) / 32768 < 0.003:
            return {'text': '', 'critical_uncertain': True, 'reason': 'silence', 'provider': 'sarvam', 'language': code}
        terms = list(dict.fromkeys(term.strip()[:64] for term in keyterms if isinstance(term, str) and term.strip()))[:50]
        output = io.BytesIO()
        with wave.open(output, 'wb') as wav:
            wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000); wav.writeframes(pcm)
        try:
            headers = self._headers()
            self._meter(submitted_stt_seconds=len(pcm) / 32000, stt_requests=1)
            response = self.client.post('https://api.sarvam.ai/speech-to-text', headers=headers,
                files={'file': ('utterance.wav', output.getvalue(), 'audio/wav')},
                data={'model': self.settings.stt_model, 'mode': self.settings.mode,
                      'language_code': 'unknown' if self.settings.auto_detect else code,
                      'keyterms': json.dumps(terms, ensure_ascii=False)})
            if response.status_code != 200:
                raise VoiceError(f'SARVAM_STT_HTTP_{response.status_code}')
            body = response.json()
            text = body['transcript']
            if not isinstance(text, str):
                raise VoiceError('Sarvam returned an invalid transcript')
            text = text.strip()
            uncertain = not text or len(text) > 1000
            return {'text': text[:1000], 'critical_uncertain': uncertain,
                    'reason': 'empty_or_oversized_transcript' if uncertain else None,
                    'language': body.get('language_code'), 'provider': 'sarvam', 'model': self.settings.stt_model,
                    'confidence_available':False,
                    'language_probability':body.get('language_probability'),
                    'audio_seconds':len(pcm)/32000}
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            if isinstance(exc, VoiceError):
                raise
            raise VoiceError('Sarvam transcription could not complete') from None

    def _text(self, text, language):
        self._language(language)
        if not isinstance(text, str) or not text.strip() or len(text) > self.settings.max_tts_characters:
            raise VoiceError('Speech text exceeds the configured limit')
        # Sarvam normalises numbers itself; do not pass local phoneme spelling.
        rendered = text
        if len(rendered) > self.settings.max_tts_characters:
            raise VoiceError('Normalised speech exceeds the configured limit')
        return rendered

    def _payload(self, text, language, codec):
        if not LANGUAGES.get(language,{}).get('tts'):
            raise VoiceError('No supported Sarvam TTS pipeline for this language')
        return {'text': text, 'language_code': self._language(language), 'model': self.settings.tts_model,
                'speaker':self.settings.speakers.get(language) or (
                    getattr(self.settings,LANGUAGES[language]['speaker_setting']) if LANGUAGES[language].get('speaker_setting') else LANGUAGES[language]['speaker']),
                'speech_sample_rate': 24000, 'output_audio_codec': codec, 'enable_preprocessing': True,
                'pace': 1.0, 'temperature': 0.4}

    def synthesize(self, text, language):
        pieces = []
        try:
            headers = self._headers()
            for chunk in text_chunks(self._text(text, language), 2500):
                self._meter(submitted_tts_characters=len(chunk), tts_requests=1)
                response = self.client.post('https://api.sarvam.ai/text-to-speech', headers=headers,
                                            json=self._payload(chunk, language, 'wav'))
                if response.status_code != 200:
                    raise VoiceError(f'SARVAM_TTS_HTTP_{response.status_code}')
                audios = response.json()['audios']
                if not isinstance(audios, list) or not audios:
                    raise VoiceError('Sarvam returned no audio')
                for encoded in audios:
                    with wave.open(io.BytesIO(base64.b64decode(encoded, validate=True)), 'rb') as wav:
                        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype()) != (1, 2, 24000, 'NONE'):
                            raise VoiceError('Sarvam returned an unexpected WAV format')
                        data = wav.readframes(wav.getnframes())
                        if not data or len(data) != wav.getnframes() * 2:
                            raise VoiceError('Sarvam returned incomplete audio')
                        pieces.append(data)
                        if sum(map(len, pieces)) > MAX_AUDIO_BYTES:
                            raise VoiceError('Reply audio exceeds the memory limit')
            output = io.BytesIO()
            with wave.open(output, 'wb') as wav:
                wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(24000); wav.writeframes(b''.join(pieces))
            return output.getvalue()
        except (httpx.HTTPError, ValueError, KeyError, TypeError, wave.Error, EOFError):
            raise VoiceError('Sarvam speech could not complete; request a fresh reply') from None

    async def stream_synthesize(self, text, language, *, cancelled):
        headers = self._headers()
        size = 0
        try:
            for chunk in text_chunks(self._text(text, language), 3500):
                if cancelled.is_set():
                    return
                self._meter(submitted_tts_characters=len(chunk), tts_requests=1)
                async with self.async_client.stream('POST', 'https://api.sarvam.ai/text-to-speech/stream',
                        headers=headers, json=self._payload(chunk, language, 'mp3')) as response:
                    if response.status_code != 200 or not response.headers.get('content-type', '').startswith(('audio/', 'application/octet-stream')):
                        raise VoiceError('Sarvam streaming audio is unavailable')
                    prefix = b''
                    checked = False
                    async for data in response.aiter_bytes():
                        if cancelled.is_set():
                            return
                        size += len(data)
                        if size > MAX_AUDIO_BYTES:
                            raise VoiceError('Reply audio exceeds the memory limit')
                        if not checked:
                            prefix += data
                            if len(prefix) < 3:
                                continue
                            if not (prefix.startswith(b'ID3') or (prefix[0] == 255 and prefix[1] & 224 == 224)):
                                raise VoiceError('Sarvam did not return MP3 audio')
                            checked = True
                            data = prefix
                        if data:
                            yield data
                    if not checked:
                        raise VoiceError('Sarvam returned an empty audio stream')
        except httpx.HTTPError:
            raise VoiceError('Sarvam streaming audio could not complete') from None


class SpeechRouter:
    def __init__(self, settings, local, cloud=None):
        self.settings, self.local = settings, local
        self.cloud = cloud or SarvamVoice(settings.sarvam)
        self.streaming = settings.tts_enabled and settings.tts_provider == 'sarvam' and settings.sarvam.streaming

    def transcribe(self, pcm, sample_rate, language):
        return self.transcribe_scoped(pcm, sample_rate, language, keyterms=[])

    def transcribe_scoped(self, pcm, sample_rate, language, *, keyterms):
        if self.settings.stt_provider == 'sarvam':
            return self.cloud.transcribe(pcm, sample_rate, language, keyterms=keyterms)
        return self.local.transcribe(pcm, sample_rate, language)

    def synthesize(self, text, language):
        if not self.settings.tts_enabled:
            raise VoiceError('Assistant speech is temporarily disabled')
        provider = self.cloud if self.settings.tts_provider == 'sarvam' else self.local
        return provider.synthesize(text, language)

    async def stream_synthesize(self, text, language, *, cancelled):
        if not self.settings.tts_enabled:
            raise VoiceError('Assistant speech is temporarily disabled')
        async with aclosing(self.cloud.stream_synthesize(text, language, cancelled=cancelled)) as chunks:
            async for chunk in chunks:
                yield chunk

    def usage(self):
        return self.cloud.usage()
