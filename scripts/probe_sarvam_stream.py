"""Opt-in two-request synthetic streaming TTS/STT check; no human or LLM call."""
import argparse
import asyncio
import io
import json
from threading import Event
from time import perf_counter

from app.sarvam import SarvamVoice
from app.settings import load_settings
from app.voice import VoiceError


async def probe(settings, root):
    import av  # Existing local voice dependency; no download or hosted decoding.
    model = SarvamVoice(settings.sarvam)
    report = {'scope': 'two synthetic speech requests; no LLM', 'human_voice_validated': False,
              'automatic_retries': 0, 'first_audio_metric': 'provider first bytes, not browser audibility'}
    started = perf_counter()
    pieces = []
    try:
        async for chunk in model.stream_synthesize('Please add two packs of Saffola Gold.', 'English', cancelled=Event()):
            if not pieces:
                report['tts_first_bytes_seconds'] = round(perf_counter() - started, 3)
            pieces.append(chunk)
        report['tts_complete_seconds'] = round(perf_counter() - started, 3)
        audio = b''.join(pieces)
        (root / 'runtime' / 'sarvam_stream_probe.mp3').write_bytes(audio)
        pcm = []
        with av.open(io.BytesIO(audio)) as source:
            resampler = av.AudioResampler(format='s16', layout='mono', rate=16000)
            for frame in source.decode(audio=0):
                pcm.extend(output.to_ndarray().tobytes() for output in resampler.resample(frame))
            pcm.extend(output.to_ndarray().tobytes() for output in resampler.resample(None))
        raw = b''.join(pcm)
        started = perf_counter()
        transcript = model.transcribe(raw, 16000, 'English', keyterms=['Saffola Gold', 'Marico'])
        report.update(stt_seconds=round(perf_counter() - started, 3), audio_seconds=len(raw) / 32000,
                      transcript=transcript['text'], passed=bool(audio and not transcript['critical_uncertain']))
    except Exception as exc:
        report.update(passed=False, error=type(exc).__name__)
    finally:
        report['submitted_usage'] = model.usage()
        model.client.close()
        await model.async_client.aclose()
    (root / 'results' / 'stage2_sarvam_stream_probe.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))
    return report['passed']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Allow one short streamed TTS request and one STT request, with no retries.')
    args = parser.parse_args()
    if not args.live:
        parser.error('Use --live to authorize the two speech requests.')
    settings, root = load_settings()
    (root / 'runtime').mkdir(exist_ok=True)
    raise SystemExit(0 if asyncio.run(probe(settings, root)) else 1)


if __name__ == '__main__':
    main()
