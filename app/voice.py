"""Utterance-based speech, local model setup and playback-safe conversation service.

Producing a WAV never acknowledges that a summary was played. The consumer must
report natural playback completion using the existing versioned playback gate.
"""
from dataclasses import dataclass
import io
import os
from pathlib import Path
import re
from threading import RLock
from time import perf_counter
import wave


class VoiceError(ValueError):
    pass


LANGUAGES = {'English': ('en', 'a', 'af_heart'), 'Hindi': ('hi', 'h', 'hf_alpha')}
HINDI_VOICES = {'hf_alpha', 'hf_beta', 'hm_omega', 'hm_psi'}
MAX_SECONDS = 30


def validate_pcm(pcm: bytes, sample_rate: int):
    if type(sample_rate) is not int or sample_rate != 16000:
        raise VoiceError('Audio must be mono signed PCM16 at 16,000 Hz')
    if not isinstance(pcm, bytes) or len(pcm) % 2 or not 1600 <= len(pcm) <= MAX_SECONDS * 32000:
        raise VoiceError('Audio must contain 0.05–30 seconds of complete PCM16 samples')


def read_wav(data: bytes) -> bytes:
    if len(data) > MAX_SECONDS * 32000 + 4096:
        raise VoiceError('WAV exceeds the 30 second upload limit')
    try:
        with wave.open(io.BytesIO(data), 'rb') as source:
            if (source.getnchannels(), source.getsampwidth(), source.getframerate(), source.getcomptype()) != (1, 2, 16000, 'NONE'):
                raise VoiceError('WAV must be uncompressed mono PCM16 at 16,000 Hz')
            pcm = source.readframes(MAX_SECONDS * 16000 + 1)
            if len(pcm) != source.getnframes() * 2:
                raise VoiceError('Truncated or oversized WAV')
    except (wave.Error, EOFError) as exc:
        raise VoiceError('Invalid WAV') from exc
    validate_pcm(pcm, 16000)
    return pcm


def speech_text(text: str, language: str) -> str:
    """Presentation aliases only; SKU identity and monetary facts never change."""
    text = re.sub(r'(?<=\d)(ml|kg|g|L)\b', r' \1', text)
    if language == 'Hindi':
        aliases = {'Marico': 'मैरिको', 'Parachute': 'पैराशूट', 'Saffola': 'सफोला', 'Set Wet': 'सेट वेट', 'Coconut Oil': 'नारियल तेल', 'Gold': 'गोल्ड', 'Masala Oats': 'मसाला ओट्स', 'ml': 'मिलीलीटर', 'kg': 'किलोग्राम', 'g': 'ग्राम', 'L': 'लीटर', 'INR': 'रुपये'}
    else:
        aliases = {'INR': 'rupees', 'ml': 'millilitres'}
    for before, after in aliases.items():
        text = re.sub(r'(?<!\w)' + re.escape(before) + r'(?!\w)', after, text, flags=re.IGNORECASE)
    return text.replace('₹', 'रुपये ' if language == 'Hindi' else 'rupees ')


def tts_text(text: str, language: str) -> str:
    rendered = speech_text(text, language)
    if language == 'Hindi':
        from app.speech_numbers import hindi_numbers
        rendered = hindi_numbers(rendered)
    return rendered


class LocalVoice:
    """One shared CPU STT model and one shared CPU Kokoro model per process."""
    def __init__(self, root: Path, *, threads: int = 4, hindi_voice: str = 'hf_alpha', beam_size: int = 3):
        if type(threads) is not int or not 1 <= threads <= 16:
            raise VoiceError('CPU thread count must be an integer from 1 to 16')
        if hindi_voice not in HINDI_VOICES:
            raise VoiceError('Choose an installed, pinned Hindi voice candidate')
        if type(beam_size) is not int or not 1 <= beam_size <= 5:
            raise VoiceError('STT beam size must be an integer from 1 to 5')
        self.root = Path(root).resolve()
        self.threads = threads
        self.hindi_voice = hindi_voice
        self.beam_size = beam_size
        self._stt = None
        self._model = None
        self._pipelines = {}
        self._lock = RLock()
        # No implicit network/model downloads during calls, even on a cache miss.
        os.environ['HF_HOME'] = str(self.root / '.cache' / 'huggingface')
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['TRANSFORMERS_OFFLINE'] = '1'
        os.environ['TOKENIZERS_PARALLELISM'] = 'false'

    def _language(self, language):
        if language not in LANGUAGES:
            raise VoiceError('Only English/Hindi speech candidates are installed')
        code, lang_code, voice = LANGUAGES[language]
        return code, lang_code, self.hindi_voice if language == 'Hindi' else voice

    def _load_stt(self):
        if self._stt is None:
            from faster_whisper import WhisperModel
            path = self.root / 'models' / 'stt'
            if not (path / 'model.bin').is_file():
                raise VoiceError('Run scripts.download_models before speech inference')
            self._stt = WhisperModel(str(path), device='cpu', compute_type='int8', cpu_threads=self.threads, num_workers=1, local_files_only=True)

    def _load_tts(self, language):
        code, lang_code, voice = self._language(language)
        if language in self._pipelines:
            return self._pipelines[language], voice
        if language == 'English':
            from spacy.util import is_package
            if not is_package('en_core_web_sm'):
                raise VoiceError('Install the pinned en_core_web_sm resource before English inference')
        import torch
        import espeakng_loader
        from phonemizer.backend.espeak.wrapper import EspeakWrapper
        EspeakWrapper.set_library(espeakng_loader.get_library_path())
        EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
        from kokoro import KModel, KPipeline
        torch.set_num_threads(self.threads)
        path = self.root / 'models' / 'tts'
        if self._model is None:
            self._model = KModel(repo_id='hexgrad/Kokoro-82M', config=str(path / 'config.json'), model=str(path / 'kokoro-v1_0.pth')).to('cpu').eval()
        pipeline = KPipeline(lang_code=lang_code, model=self._model, repo_id='hexgrad/Kokoro-82M', device='cpu')
        pipeline.load_single_voice(str(path / 'voices' / f'{voice}.pt'))
        self._pipelines[language] = pipeline
        return pipeline, voice

    def transcribe(self, pcm: bytes, sample_rate: int, language: str) -> dict:
        validate_pcm(pcm, sample_rate)
        code, _, _ = self._language(language)
        import numpy as np
        audio = np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768
        rms = float(np.sqrt(np.mean(audio * audio)))
        if rms < 0.003:
            return {'text': '', 'critical_uncertain': True, 'reason': 'silence', 'segments': [], 'language': code}
        with self._lock:
            self._load_stt()
            # Vocabulary context supplies no SKU IDs, prices or quantities.
            prompt = 'मैरिको, पैराशूट, सफोला, लिवोन, निहार, सेट वेट, मिलीलीटर, बोतलें।' if language == 'Hindi' else 'Marico, Parachute, Saffola, Livon, Nihar, Set Wet, millilitres, bottles.'
            segments, info = self._stt.transcribe(audio, language=code, beam_size=self.beam_size, temperature=0, condition_on_previous_text=False, vad_filter=False, initial_prompt=prompt)
            segments = list(segments)  # Inference is lazy; include this in latency.
        details = [{'text': s.text, 'avg_logprob': s.avg_logprob, 'no_speech_prob': s.no_speech_prob} for s in segments]
        text = ' '.join(s.text.strip() for s in segments).strip()
        uncertain = not text or len(text) > 1000 or any(s.avg_logprob < -0.7 or s.no_speech_prob > 0.6 for s in segments)
        return {'text': text[:1000], 'critical_uncertain': uncertain, 'reason': 'low_confidence' if uncertain else None, 'segments': details, 'language': info.language}

    def synthesize(self, text: str, language: str) -> bytes:
        self._language(language)
        if not isinstance(text, str) or not text.strip() or len(text) > 12000:
            raise VoiceError('Speech text must contain 1–12,000 characters')
        import numpy as np
        with self._lock:
            pipeline, voice = self._load_tts(language)
            # Hindi's pipeline does not chunk long input. Explicit short chunks
            # prevent silent truncation of full order readbacks.
            rendered = tts_text(text, language)
            chunks = []
            for sentence in re.split(r'(?<=[.!?।;])\s+|\n+', rendered):
                current = ''
                for word in sentence.split():
                    if len(word) > 160:
                        raise VoiceError('Speech contains an oversized token')
                    if len(current) + len(word) > 160:
                        chunks.append(current)
                        current = ''
                    current = (current + ' ' + word).strip()
                if current:
                    chunks.append(current)
            arrays = []
            voice_path = str(self.root / 'models' / 'tts' / 'voices' / f'{voice}.pt')
            for chunk in chunks:
                results = list(pipeline(chunk, voice=voice_path, speed=1.0))
                if not results or any(result.audio is None for result in results):
                    raise VoiceError('Speech generation failed; summary is incomplete')
                arrays.extend(result.audio.numpy() for result in results)
                arrays.append(np.zeros(2400, dtype=np.float32))
        audio = np.concatenate(arrays)
        if not np.isfinite(audio).all() or not len(audio):
            raise VoiceError('Speech generation returned invalid samples')
        stream = io.BytesIO()
        with wave.open(stream, 'wb') as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(24000)
            output.writeframes((np.clip(audio, -1, 1) * 32767).astype('<i2').tobytes())
        return stream.getvalue()


@dataclass
class VoiceReply:
    response: dict
    audio: bytes
    transcript: dict | None
    timings: dict


def spoken_reply(response: dict) -> str:
    """Short routine speech; authoritative full summaries always pass through."""
    if response.get('dialogue',{}).get('wording') in {'local_model','gemini','groq','airouter'}:
        return response['reply']
    hindi = response['language'] == 'Hindi'
    if response['code'] == 'CLARIFY_PRODUCT':
        return 'कृपया उत्पाद का पूरा नाम और पैक बताएं।' if hindi else 'Please give the full product name and pack size.'
    if response['code'] == 'CLARIFY_QUANTITY':
        return 'कितने अलग बिक्री पैक चाहिए?' if hindi else 'How many individual packs would you like?'
    if response['code'] == 'CLARIFY_UNIT':
        return 'कितने अलग पैक चाहिए? बॉक्स से पैक का हिसाब उपलब्ध नहीं है।' if hindi else 'How many individual packs? I do not have a box conversion.'
    if response['code'] == 'CART_UPDATED':
        recommendation = response.get('recommendation')
        if recommendation and recommendation.get('kind')=='trade_up':
            return response['reply']
        if recommendation:
            product = f"{recommendation['name']} {recommendation['pack_size']}"
            return f'ड्राफ्ट बदल दिया। क्या {product} भी चाहिए? आप मना कर सकते हैं।' if hindi else f'Draft updated. Would {product} also be useful? You can decline.'
        return 'ड्राफ्ट बदल दिया। और कुछ चाहिए?' if hindi else 'Draft updated. Anything else?'
    return response['reply']


class VoiceConversation:
    def __init__(self, controller, voice):
        self.controller = controller
        self.voice = voice
        self._lock = RLock()

    def transcribe(self, token, pcm, sample_rate, language):
        scoped = getattr(self.voice, 'transcribe_scoped', None)
        if not callable(scoped):
            return self.voice.transcribe(pcm, sample_rate, language)
        from app.database import connection
        with connection(self.controller.engine.database) as conn:
            session = self.controller.engine._session(conn, token, private=False)
            name = conn.execute('SELECT name FROM retailers WHERE retailer_id=?', (session['retailer_id'],)).fetchone()[0]
            products = conn.execute('SELECT name,pack_size,brand FROM products ORDER BY sku_id').fetchall()
        terms = ['Marico', name]
        terms.extend(product['brand'] for product in products)
        terms.extend(f"{product['name']} {product['pack_size']}" for product in products)
        return scoped(pcm, sample_rate, language, keyterms=list(dict.fromkeys(terms))[:50])

    def failed(self, token, response):
        if response['code'] == 'PREFERENCE_PROPOSED':
            self.controller.cancel_preference(token)
        if response['code'] in {'SUMMARY_PLAYING','CORRECTED_SUMMARY'}:
            self.controller.stop_playback(token)

    def render(self, token: str, response: dict, *, transcript=None, timings=None) -> VoiceReply:
        started = perf_counter()
        text = spoken_reply(response)
        try:
            audio = self.voice.synthesize(text, response['language'])
        except Exception:
            self.failed(token, response)
            raise
        times = {**(timings or {}), 'tts_seconds': perf_counter() - started}
        return VoiceReply({**response, 'spoken_reply': text, 'modality': 'voice', 'voice_validated': False}, audio, transcript, times)

    def turn(self, token: str, pcm: bytes, *, input_id: str) -> VoiceReply:
        validate_pcm(pcm, 16000)
        with self._lock:
            language = self.controller._settings(token)['language']
            started = perf_counter()
            transcript = self.transcribe(token, pcm, 16000, language)
            stt_end = perf_counter()
            response = self.controller.turn(token, transcript['text'], input_id=input_id, critical_uncertain=transcript['critical_uncertain'])
            action_end = perf_counter()
            reply = self.render(token, response, transcript=transcript, timings={'stt_seconds': stt_end-started, 'controller_seconds': action_end-stt_end})
            reply.timings['total_seconds'] = perf_counter()-started
            return reply


def configured_voice(settings, root: Path):
    local = LocalVoice(root, threads=settings.speech.cpu_threads, hindi_voice=settings.speech.hindi_voice, beam_size=settings.speech.beam_size)
    if settings.stt_provider == 'local' and settings.tts_provider == 'local':
        return local
    from app.sarvam import SpeechRouter
    return SpeechRouter(settings, local)
