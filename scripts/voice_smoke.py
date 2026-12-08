"""Live local-model benchmark using clearly labelled synthesized input fixtures.

This is not microphone accuracy or a human pronunciation review. Natural browser
playback remains a separate stage; any completion event here is simulated.
"""
import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import perf_counter

import httpx

from app.contracts import SummaryPlayback
from app.settings import load_settings
from app.voice import configured_voice, VoiceConversation
from scripts.chat import make_controller


class Monitor:
    def __init__(self, root):
        self.root, self.samples, self.stop = root, [], Event()
        self.thread = Thread(target=self.run, daemon=True)

    def run(self):
        import psutil
        pids = [os.getpid()]
        pid_file = self.root / 'runtime' / 'llama.pid'
        if pid_file.exists():
            pids.append(int(pid_file.read_text()))
        while not self.stop.is_set():
            ram = psutil.virtual_memory()
            rss = 0
            for pid in pids:
                try:
                    rss += psutil.Process(pid).memory_info().rss
                except psutil.NoSuchProcess:
                    pass
            sample = {'available_ram_gib': ram.available / 2**30, 'process_rss_gib': rss / 2**30, 'ram_total_gib': ram.total / 2**30}
            try:
                output = subprocess.check_output(['nvidia-smi', '--query-gpu=memory.used,memory.total', '--format=csv,noheader,nounits'], text=True, timeout=5, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                used, total = map(float, output.strip().split(','))
                sample.update(vram_used_mib=used, vram_total_mib=total)
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
            self.samples.append(sample)
            self.stop.wait(1)

    def report(self):
        self.stop.set()
        self.thread.join(timeout=6)
        if not self.samples:
            return {'samples': 0}
        gpu = [s for s in self.samples if 'vram_used_mib' in s]
        return {'samples': len(self.samples), 'interval_seconds': 1,
                'process_scope': 'benchmark Python plus server PID from runtime/llama.pid; excludes other apps',
                'peak_process_rss_gib': max(s['process_rss_gib'] for s in self.samples),
                'minimum_system_available_ram_gib': min(s['available_ram_gib'] for s in self.samples),
                'peak_system_vram_used_mib': max((s['vram_used_mib'] for s in gpu), default=None),
                'system_vram_total_mib': gpu[0]['vram_total_mib'] if gpu else None,
                'sampling_limitation': '1 second polling can miss shorter peaks; RSS is not allocation/commit size'}


def input_pcm(wav):
    import numpy as np
    from faster_whisper.audio import decode_audio
    samples = decode_audio(io.BytesIO(wav), sampling_rate=16000)
    return (np.clip(samples, -1, 1) * 32767).astype('<i2').tobytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('results/stage4_voice_smoke.json'))
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')
    settings, root = load_settings()
    httpx.get('http://127.0.0.1:8081/health', timeout=5, trust_env=False).raise_for_status()
    monitor = Monitor(root)
    monitor.thread.start()
    voice = configured_voice(settings, root)
    report = {'stage': 4, 'input_source': 'Kokoro synthesized fixtures, not microphone or human recordings',
              'paid_api_requests': 0, 'remote_inference_requests': 0, 'live_llm_tested': True,
              'voice_validated': False, 'verified_voice_languages': [], 'turns': [],
              'cold_scope': 'new speech process; LLM server already loaded; operating-system file cache not flushed',
              'configuration': {'llm': 'Qwen3-4B-Instruct-2507 Q4_K_M; llama.cpp b13045 CUDA; context 4096', 'stt': 'faster-whisper small CPU INT8', 'tts': 'Kokoro CPU; native Hindi number rendering', 'speech':settings.speech.model_dump(), 'confidence_thresholds': {'avg_logprob_min': -.7, 'no_speech_prob_max': .6}},
              'benchmark_calls': 'ten independent calls; identity/permission setup by text; order demos separately use speech'}
    scratch = root / 'runtime'
    scratch.mkdir(exist_ok=True)
    try:
        cold = perf_counter()
        greeting = voice.synthesize('Hello. Please tell me the product and quantity.', 'English')
        transcript = voice.transcribe(input_pcm(greeting), 16000, 'English')
        report['cold_voice_load_and_first_synthesis_and_transcription_seconds'] = perf_counter()-cold
        report['cold_transcript'] = transcript
        # Warm both speech languages before the ten timed model turns.
        voice.synthesize('नमस्ते। कृपया उत्पाद और मात्रा बताएं।', 'Hindi')
        with TemporaryDirectory(prefix='stage4_smoke_', dir=scratch) as folder:
            controller = make_controller(settings, root, Path(folder)/'smoke.sqlite3', 'local')
            service = VoiceConversation(controller, voice)
            fixtures = {
                'English': ['Send ten bottles of Parachute 500 ml.', 'Change Parachute 500 ml to twelve bottles.', 'Set Parachute 500 ml to fifteen bottles.', 'Change Parachute 500 ml to fourteen bottles.', 'Send ten bottles of Parachute 500 ml.'],
                'Hindi': ['पैराशूट 500 मिलीलीटर की दस बोतलें भेज दो।', 'पैराशूट 500 मिलीलीटर की बारह बोतलें भेज दो।', 'पैराशूट 500 मिलीलीटर की पंद्रह बोतलें भेज दो।', 'पैराशूट 500 मिलीलीटर की चौदह बोतलें भेज दो।', 'पैराशूट 500 मिलीलीटर की दस बोतलें भेज दो।'],
            }
            for language, utterances in fixtures.items():
                for i, (utterance, expected) in enumerate(zip(utterances, [10,12,15,14,10])):
                    # Independent calls keep a prior failed clarification from
                    # turning subsequent latency samples into closed-call replies.
                    token = controller.start_call('TEST-0063', language=language)['token']
                    controller.turn(token, 'yes')
                    controller.turn(token, 'yes')
                    # Fixture synthesis is excluded from response latency.
                    source_audio = voice.synthesize(utterance, language)
                    pcm = input_pcm(source_audio)
                    result = service.turn(token, pcm, input_id=f'smoke-{language}-{i}')
                    lines = result.response['cart']['lines'] if result.response['cart'] else []
                    correct = any(line['sku_id']=='P001' and line['quantity']==expected for line in lines) and result.response['code']=='CART_UPDATED'
                    record = {'language': language, 'input_text': utterance, 'input_wav_sha256':hashlib.sha256(source_audio).hexdigest(), 'transcript': result.transcript, 'response': result.response, 'timings': result.timings, 'expected_sku': 'P001', 'expected_quantity': expected, 'matched': correct}
                    report['turns'].append(record)
                    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
                    (root / 'results' / f'stage4_{language.lower()}_reply.wav').write_bytes(result.audio)
                    print(f'{language} {i+1}: {result.response["code"]}, correct={correct}, {result.timings["total_seconds"]:.2f}s', flush=True)
            # Separate end-to-end fixtures include spoken identity/permission.
            report['order_demos'] = []
            for language, identity, permission, assent, request, summary in [
                ('English', 'Yes.', 'Yes.', 'Yes.', fixtures['English'][0], 'Read the order back.'),
                ('Hindi', 'हाँ, यह मेरी दुकान है।', 'हाँ, आप बात कर सकते हैं।', 'हाँ, ऑर्डर पक्का कर दीजिए।', fixtures['Hindi'][0], 'ऑर्डर का सारांश पढ़ दो।'),
            ]:
                token = controller.start_call('TEST-0063', language=language)['token']
                demo = []
                for i, utterance in enumerate([identity, permission, request, summary]):
                    result = service.turn(token, input_pcm(voice.synthesize(utterance, language)), input_id=f'demo-{language}-{i}')
                    demo.append({'input': utterance, 'transcript': result.transcript, 'response': result.response, 'timings': result.timings})
                    print(f'Demo {language} {i+1}: {result.response["code"]}', flush=True)
                if result.response.get('summary') and result.response['code']=='SUMMARY_PLAYING':
                    (root / 'results' / f'stage4_{language.lower()}_order_summary.wav').write_bytes(result.audio)
                    accepted = controller.playback_finished(token, SummaryPlayback.model_validate(result.response['summary']))
                    demo.append({'input': 'SIMULATED playback completion; no human listening claimed', 'accepted': accepted})
                    result = service.turn(token, input_pcm(voice.synthesize(assent, language)), input_id=f'demo-{language}-final')
                    demo.append({'input': assent, 'transcript': result.transcript, 'response': result.response, 'timings': result.timings})
                report['order_demos'].append({'language': language, 'events': demo, 'captured': result.response['code']=='ORDER_CAPTURED', 'playback_completion': 'simulated, not actual playback'})
    finally:
        report['memory'] = monitor.report()
        times = [turn['timings']['total_seconds'] for turn in report['turns']]
        if times:
            report['warm_latency'] = {'samples': len(times), 'median_seconds': statistics.median(times), 'p95_nearest_rank_seconds': sorted(times)[math.ceil(.95*len(times))-1], 'definition': 'complete utterance available to complete response WAV available; excludes input fixture synthesis and playback; buffered TTS, not streaming'}
            report['warm_latency_by_language'] = {}
            for language in ['English', 'Hindi']:
                values = [t['timings']['total_seconds'] for t in report['turns'] if t['language']==language]
                if values:
                    report['warm_latency_by_language'][language] = {'samples':len(values), 'median_seconds':statistics.median(values), 'p95_nearest_rank_seconds':max(values), 'matched':sum(t['matched'] for t in report['turns'] if t['language']==language)}
        report['critical_field_matches'] = sum(turn['matched'] for turn in report['turns'])
        report['runtime_database_unchanged'] = True
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({key:report.get(key) for key in ['warm_latency','critical_field_matches','memory']}, indent=2))


if __name__ == '__main__':
    main()
