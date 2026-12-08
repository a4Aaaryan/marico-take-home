"""Opt-in, three-request cloud connectivity check; never runs in CI."""
import argparse
import base64
import io
import json
import os
from pathlib import Path
from time import perf_counter
import wave

import httpx

from app.environment import load_environment


def save_report(root, report, name):
    destination = root / 'results' / name
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['passed'] else 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Make up to three billable requests; no automatic retries')
    parser.add_argument('--gemini-model', default='gemini-3.8-flash')
    parser.add_argument('--gemini-only', action='store_true', help='One Gemini request; do not repeat speech checks')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    load_environment(root / '.env')
    missing = [key for key in ('SARVAM_API_KEY', 'GEMINI_API_KEY') if not os.environ.get(key)]
    if missing:
        raise SystemExit('Missing environment variables: ' + ', '.join(missing))
    if not args.live:
        print('Both credentials are configured. Use --live for the three-request probe.')
        return
    report = {'scope': 'synthetic provider connectivity; no retailer records or microphone',
              'human_voice_validated': False, 'requests': [], 'automatic_retries': 0}
    phrase = 'Please add two packs of Saffola Gold.'
    with httpx.Client(timeout=30, trust_env=False, follow_redirects=False) as client:
        def request(label, url, **kwargs):
            started = perf_counter()
            result = {'provider': label}
            report['requests'].append(result)
            try:
                response = client.post(url, **kwargs)
                result.update(http_status=response.status_code, seconds=round(perf_counter()-started, 3))
                if not response.is_success:
                    result['passed'] = False
                    return None, result
                return response.json(), result
            except (httpx.HTTPError, ValueError) as exc:
                # Exception strings/response bodies may contain secrets. Never log them.
                result.update(error=type(exc).__name__, passed=False, seconds=round(perf_counter()-started, 3))
                return None, result

        gemini, result = request('gemini',
            f'https://generativelanguage.googleapis.com/v1beta/models/{args.gemini_model}:generateContent',
            headers={'x-goog-api-key': os.environ['GEMINI_API_KEY']}, json={
                'contents': [{'role': 'user', 'parts': [{'text': 'Call get_current_cart to check my order.'}]}],
                'tools': [{'functionDeclarations': [{'name': 'get_current_cart',
                    'description': 'Return the verified session cart.', 'parameters': {'type': 'OBJECT', 'properties': {}}}]}],
                'toolConfig': {'functionCallingConfig': {'mode': 'ANY', 'allowedFunctionNames': ['get_current_cart']}},
                'generationConfig': {'maxOutputTokens': 256, 'thinkingConfig': {'thinkingLevel': 'low'}}})
        result['model'] = args.gemini_model
        if gemini is not None:
            parts = [p for c in gemini.get('candidates', []) for p in c.get('content', {}).get('parts', [])]
            result['passed'] = any(p.get('functionCall', {}).get('name') == 'get_current_cart' for p in parts)
            usage = gemini.get('usageMetadata', {})
            result['tokens'] = {k: v for k, v in usage.items() if isinstance(v, (int, float))}

        if args.gemini_only:
            report['passed'] = bool(result.get('passed'))
            save_report(root, report, 'stage0_gemini_probe.json')

        headers = {'api-subscription-key': os.environ['SARVAM_API_KEY']}
        speech, result = request('sarvam_tts', 'https://api.sarvam.ai/text-to-speech', headers=headers, json={
            'text': phrase, 'language_code': 'en-IN', 'model': 'bulbul:v4-flash',
            'speaker': 'simran_en_customer', 'speech_sample_rate': 16000, 'output_audio_codec': 'wav'})
        result.update(model='bulbul:v4-flash', characters=len(phrase))
        audio = None
        if speech is not None:
            try:
                audio = base64.b64decode(speech['audios'][0], validate=True)
                with wave.open(io.BytesIO(audio), 'rb') as wav:
                    duration = wav.getnframes() / wav.getframerate()
                    result.update(audio_seconds=round(duration, 3), passed=0 < duration <= 30)
            except (KeyError, IndexError, ValueError, wave.Error, EOFError):
                result['passed'] = False
        if audio is not None and result.get('passed'):
            transcript, result = request('sarvam_stt', 'https://api.sarvam.ai/speech-to-text', headers=headers,
                files={'file': ('synthetic.wav', audio, 'audio/wav')},
                data={'model': 'saaras:v4', 'mode': 'codemix', 'language_code': 'en-IN',
                      'keyterms': json.dumps(['Saffola Gold'])})
            result.update(model='saaras:v4', audio_seconds=round(duration, 3))
            if transcript is not None:
                text = transcript.get('transcript', '').casefold()
                result['passed'] = 'saffola' in text and ('two' in text or '2' in text)
                result['nonempty_transcript'] = bool(text.strip())

    report['passed'] = len(report['requests']) == 3 and all(r.get('passed') for r in report['requests'])
    save_report(root, report, 'stage0_cloud_probe.json')


if __name__ == '__main__':
    main()
