"""Compare two decode beams on the exact same local synthetic WAV fixtures."""
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from app.assent import confirmation_assent, identity_assent, permission_assent
from app.catalogue import quantity_and_unit, resolve_products
from app.interpreters import RuleInterpreter
from app.settings import load_settings
from app.voice import configured_voice
from scripts.chat import make_controller
from scripts.voice_smoke import input_pcm


CASES = [
    ('English','confirmation','Yes.',None,None,'sellable_unit'),
    ('English','order','Send ten bottles of Parachute 500 ml.','P001',10,'sellable_unit'),
    ('English','order','Change Parachute 500 ml to fifteen bottles.','P001',15,'sellable_unit'),
    ('English','order','Send twelve bottles of Saffola Gold one litre.','P006',12,'sellable_unit'),
    ('English','order','Send two boxes of Parachute 500 ml.','P001',2,'boxes'),
    ('Hindi','identity','हाँ, यह मेरी दुकान है।',None,None,'sellable_unit'),
    ('Hindi','permission','हाँ, आप बात कर सकते हैं।',None,None,'sellable_unit'),
    ('Hindi','confirmation','हाँ, ऑर्डर पक्का कर दीजिए।',None,None,'sellable_unit'),
    ('Hindi','order','पैराशूट 500 मिलीलीटर की दस बोतलें भेज दो।','P001',10,'sellable_unit'),
    ('Hindi','order','पैराशूट 500 मिलीलीटर की पंद्रह बोतलें भेज दो।','P001',15,'sellable_unit'),
    ('Hindi','order','पैराशूट 500 मिलीलीटर की बारह बोतलें चाहिए।','P001',12,'sellable_unit'),
    ('Hindi','order','सफोला गोल्ड एक लीटर की बारह बोतलें चाहिए।','P006',12,'sellable_unit'),
    ('Hindi','do_not_call','दोबारा फोन मत करना।',None,None,'sellable_unit'),
    ('English','do_not_call','No, do not call me again.',None,None,'sellable_unit'),
    ('English','unclear_quantity','Send a few bottles of Parachute 500 ml.','P001',None,'sellable_unit'),
]


def main():
    import torch
    sys.stdout.reconfigure(encoding='utf-8')
    settings, root=load_settings()
    output=root/'results'/'stage4_decoding_probe.json'
    folder=root/'runtime'/'stage4_decoding_fixtures'
    folder.mkdir(exist_ok=True)
    voice=configured_voice(settings, root)
    fixtures=[]
    for i, (language,kind,text,sku,qty,unit) in enumerate(CASES):
        torch.manual_seed(20261208+i)
        audio=voice.synthesize(text,language)
        path=folder/f'{i:02d}.wav'
        path.write_bytes(audio)
        fixtures.append({'language':language,'kind':kind,'text':text,'sku':sku,'quantity':qty,'unit':unit,'wav':str(path.relative_to(root)),'sha256':hashlib.sha256(audio).hexdigest()})
    report={'scope':'speech decoding and deterministic field/assent agreement only; no LLM, microphone or human pronunciation review',
            'voice_validated':False,'paid_api_requests':0,'speech':settings.speech.model_dump(),'fixtures':fixtures,'trials':[]}
    with TemporaryDirectory(prefix='stage4_decode_',dir=root/'runtime') as scratch:
        controller=make_controller(settings,root,Path(scratch)/'probe.sqlite3','rules')
        token=controller.start_call('TEST-0063')['token']
        controller.turn(token,'yes')
        controller.turn(token,'yes')
        products=controller.engine.catalogue(token)
        for beam in [3,1]:
            voice.beam_size=beam
            for i, fixture in enumerate(fixtures):
                started=perf_counter()
                transcript=voice.transcribe(input_pcm((root/fixture['wav']).read_bytes()),16000,fixture['language'])
                elapsed=perf_counter()-started
                text=transcript['text']
                qty,unit,hint=quantity_and_unit(text)
                skus=[p['sku_id'] for p in resolve_products(hint,products)]
                kind=fixture['kind']
                if kind in {'order','unclear_quantity'}:
                    matched=skus==[fixture['sku']] and qty==fixture['quantity'] and unit==fixture['unit']
                elif kind=='do_not_call':
                    matched=RuleInterpreter().interpret(text,{}).action=='do_not_call'
                else:
                    matched={'identity':identity_assent,'permission':permission_assent,'confirmation':confirmation_assent}[kind](text)
                usable=matched and (not transcript['critical_uncertain'] or kind in {'do_not_call','unclear_quantity'})
                report['trials'].append({'beam_size':beam,'fixture':i,'transcript':transcript,'matched':matched,'usable':usable,'seconds':elapsed})
                output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                print(f'beam {beam}, {i} {fixture["language"]}: usable={usable}; heard={text}',flush=True)


if __name__=='__main__':
    main()
