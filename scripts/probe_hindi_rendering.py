"""Test Hindi number spacing and complete assent phrases, without an API."""
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

from app.catalogue import quantity_and_unit
from app.voice import LocalVoice
from scripts.voice_smoke import input_pcm


def main():
    import torch
    sys.stdout.reconfigure(encoding='utf-8')
    root = Path(__file__).resolve().parents[1]
    output = root/'results'/'stage4_hindi_rendering_probe.json'
    folder = root/'runtime'/'stage4_speech_probe'
    folder.mkdir(exist_ok=True)
    voice = LocalVoice(root, threads=8)
    cases = [
        ('pack15', 'पैराशूट पाँच सौ मिलीलीटर की पंद्रह बोतलें भेज दो।'),
        ('identity', 'जी हाँ, मैं ही बोल रहा हूँ।'),
        ('permission', 'हाँ, आप बात कर सकते हैं।'),
        ('confirm', 'हाँ, ऑर्डर पक्का कर दीजिए।'),
        ('pack12', 'पैराशूट पाँच सौ मिलीलीटर की बारह बोतलें चाहिए।'),
    ]
    records = []
    for name, text in cases:
        torch.manual_seed(20261208)
        start = perf_counter()
        audio = voice.synthesize(text, 'Hindi')
        tts_end = perf_counter()
        transcript = voice.transcribe(input_pcm(audio), 16000, 'Hindi')
        path = folder/f'hindi_{name}.wav'
        path.write_bytes(audio)
        records.append({'case':name, 'input':text, 'heard':transcript,
                        'quantity_and_unit':quantity_and_unit(transcript['text'])[:2],
                        'tts_seconds':tts_end-start, 'stt_seconds':perf_counter()-tts_end,
                        'wav':str(path.relative_to(root)), 'sha256':hashlib.sha256(audio).hexdigest()})
        output.write_text(json.dumps({'input_source':'synthetic diagnostic; not human language acceptance','voice':'hf_alpha','threads':8,'cases':records},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(f'{name}: {transcript["text"]}; uncertain={transcript["critical_uncertain"]}', flush=True)


if __name__ == '__main__':
    main()
