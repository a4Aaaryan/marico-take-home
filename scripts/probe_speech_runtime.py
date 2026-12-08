"""Bounded local CPU/speaker probe; synthetic diagnostics, not language acceptance."""
import gc
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

from app.catalogue import quantity_and_unit, resolve_products
from app.interpreters import is_assent
from app.settings import load_settings
from app.voice import LocalVoice
from scripts.chat import make_controller
from scripts.voice_smoke import input_pcm
from tempfile import TemporaryDirectory


def main():
    import torch
    sys.stdout.reconfigure(encoding='utf-8')
    settings, root = load_settings()
    fixtures = root / 'runtime' / 'stage4_speech_probe'
    fixtures.mkdir(exist_ok=True)
    report = {'scope': 'targeted CPU threading and four speaker packs of the same Kokoro model',
              'input_source': 'synthesized; no microphone or human review',
              'paid_api_requests': 0, 'voice_validated': False, 'cpu_trials': [], 'hindi_trials': []}
    destination = root / 'results' / 'stage4_speech_probe.json'
    voice = LocalVoice(root)
    phrase = 'Draft updated. Anything else, or shall I read back the order?'
    voice.synthesize(phrase, 'English')
    voice.synthesize('नमस्ते। कृपया उत्पाद और मात्रा बताएं।', 'Hindi')
    source = voice.synthesize('Send ten bottles of Parachute 500 ml.', 'English')
    pcm = input_pcm(source)
    report['cpu_stt_input_sha256'] = hashlib.sha256(source).hexdigest()
    for threads in [4, 8]:
        voice.threads = threads
        voice._stt = None
        gc.collect()
        torch.set_num_threads(threads)
        voice.transcribe(pcm, 16000, 'English')  # Warm this thread preset.
        for repeat in range(2):
            start = perf_counter()
            transcript = voice.transcribe(pcm, 16000, 'English')
            stt_end = perf_counter()
            voice.synthesize(phrase, 'English')
            trial = {'threads': threads, 'repeat': repeat+1, 'stt_seconds':stt_end-start, 'tts_seconds':perf_counter()-stt_end, 'transcript':transcript}
            report['cpu_trials'].append(trial)
            print(f'CPU {threads}: STT {trial["stt_seconds"]:.2f}s; TTS {trial["tts_seconds"]:.2f}s', flush=True)
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    with TemporaryDirectory(prefix='stage4_probe_', dir=root/'runtime') as folder:
        controller = make_controller(settings, root, Path(folder)/'probe.sqlite3', 'rules')
        token = controller.start_call('TEST-0063')['token']
        controller.turn(token, 'yes')
        controller.turn(token, 'yes')
        products = controller.engine.catalogue(token)
        utterances = [
            ('assent', 'जी हाँ।', None),
            ('order', 'पैराशूट 500 मिलीलीटर की पंद्रह बोतलें भेज दो।', 15),
            ('holdout_order', 'पैराशूट 500 मिलीलीटर की बारह बोतलें चाहिए।', 12),
        ]
        for candidate in ['hf_alpha','hf_beta','hm_omega','hm_psi']:
            voice.hindi_voice = candidate
            for name, text, expected in utterances:
                torch.manual_seed(20261208)
                start = perf_counter()
                audio = voice.synthesize(text, 'Hindi')
                tts_end = perf_counter()
                transcript = voice.transcribe(input_pcm(audio), 16000, 'Hindi')
                quantity, unit, hint = quantity_and_unit(transcript['text'])
                found = [p['sku_id'] for p in resolve_products(hint, products)]
                fields_matched = is_assent(transcript['text']) if name=='assent' else quantity==expected and found==['P001']
                matched = fields_matched and not transcript['critical_uncertain']
                path = fixtures / f'{candidate}_{name}.wav'
                path.write_bytes(audio)
                trial = {'voice':candidate, 'case':name, 'input':text, 'transcript':transcript,
                         'quantity':quantity, 'resolved_skus':found, 'fields_matched':fields_matched, 'matched':matched,
                         'tts_seconds':tts_end-start, 'stt_seconds':perf_counter()-tts_end,
                         'wav':str(path.relative_to(root)), 'sha256':hashlib.sha256(audio).hexdigest()}
                report['hindi_trials'].append(trial)
                print(f'{candidate} {name}: matched={matched}; heard={transcript["text"]}', flush=True)
                destination.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print('Saved targeted speech probe; no language marked verified.', flush=True)


if __name__ == '__main__':
    main()
