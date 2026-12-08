"""Local STT/LLM/TTS integration with synthesized speech; never human acceptance."""
import hashlib
import argparse
import json
from pathlib import Path
import statistics
import sys
from tempfile import TemporaryDirectory

import httpx

from app.database import connection
from app.settings import load_settings
from app.voice import configured_voice
from scripts.chat import make_controller
from scripts.voice_smoke import input_pcm,Monitor
from tests.web_helpers import client_for,ORIGIN,start,played,audio,reply,until


def main():
    if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',default='results/stage9_local_model_smoke.json')
    args=parser.parse_args()
    settings,root=load_settings()
    httpx.get('http://127.0.0.1:8081/health',timeout=3,trust_env=False).raise_for_status()
    report={'stage':9,'passed':False,'input_source':'Kokoro-synthesized English, not a microphone',
            'transport':'actual application WebSocket through ASGI test client; no browser',
            'playback':'simulated client completion acknowledgements; no human listening',
            'interpreter':'local_llm','live_models_tested':True,'voice_validated':False,
            'human_voice_review':'initial review begun; full microphone acceptance pending','paid_api_requests':0,'remote_inference_requests':0,'turns':[]}
    monitor=Monitor(root); monitor.thread.start()
    try:
        with TemporaryDirectory(prefix='stage9_models_',dir=root/'runtime') as scratch:
            database=Path(scratch)/'probe.sqlite3'
            c=make_controller(settings,root,database,'local',scheduled=True)
            voice=configured_voice(settings,root)
            counter=0
            def speak(ws,text,expected):
                nonlocal counter
                counter+=1
                source=voice.synthesize(text,'English')
                audio(ws,counter,input_pcm(source))
                event=reply(ws)
                report['turns'].append({'input':text,'input_sha256':hashlib.sha256(source).hexdigest(),
                                        'expected_code':expected,'response':event['response'],
                                        'transcript':event['transcript'],'timings':event['timings']})
                print(f'{counter}: {expected} -> {event["response"]["code"]}',flush=True)
                assert event['response']['code']==expected
                assert played(ws,event)['accepted']
                return event['response']
            with client_for(c,voice) as client:
                with client.websocket_connect('/ws',headers=ORIGIN) as ws:
                    assert played(ws,start(ws))['accepted']
                    for text,expected in [('Yes.','ASK_PERMISSION'),('Yes.','DISCOVERY'),
                        ('Keep replies short.','PREFERENCE_PROPOSED'),('Yes.','PREFERENCE_CONFIRMED'),
                        ('Send ten bottles of Parachute 500 ml.','CART_UPDATED'),
                        ('Change it to fifteen pieces.','CART_UPDATED'),('Read the order back.','SUMMARY_PLAYING')]:
                        speak(ws,text,expected)
                    captured=speak(ws,'Yes.','ORDER_CAPTURED')
                    assert captured['outcome']['receipt']['total_paise']==264000
                    ws.send_json({'type':'end'}); until(ws,'ended')
            # Independent controller, same database, shared model instances.
            c=make_controller(settings,root,database,'local',scheduled=True)
            with client_for(c,voice) as client:
                credential=client.post('/api/inbound/account',json={'account_id':'DEMO-0063'},headers=ORIGIN).json()
                with client.websocket_connect('/ws',headers=ORIGIN) as ws:
                    ws.send_json({'type':'start_inbound','account_token':credential['account_token'],'language':'English'})
                    assert played(ws,reply(ws))['accepted']
                    speak(ws,'Yes.','ASK_PERMISSION')
                    recalled=speak(ws,'Yes.','DISCOVERY')
                    assert recalled['memories'][0]['value']=='short'
                    price=speak(ws,'What is the price of Parachute 500 ml?','INBOUND_CATALOGUE')
                    assert price['inquiry']['product']['available_units']==11
                    speak(ws,'Send ten bottles of Parachute 500 ml.','INBOUND_READ_ONLY')
                    ws.send_json({'type':'end'}); until(ws,'ended')
            with connection(database) as conn:
                assert conn.execute('SELECT COUNT(*) FROM orders').fetchone()[0]==1
                assert conn.execute('SELECT COUNT(*) FROM outbound_attempts').fetchone()[0]==1
            report.update({'passed':True,'captured_orders':1,'corrected_quantity':15,'total_paise':264000,
                           'outbound_attempts':1,'configured_runtime_database_used':False})
    finally:
        report['memory']=monitor.report()
        times=[t['timings']['total_seconds'] for t in report['turns']]
        report['latency']={'samples':len(times),'median_seconds':statistics.median(times) if times else None,
                           'scope':'cold/warm mixed, complete input PCM to complete response WAV; excludes fixture synthesis and playback; not first streaming audio'}
        destination=root/args.output
        if not destination.resolve().is_relative_to(root/'results'): raise ValueError('Write evidence inside results/')
        destination.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps({'passed':report['passed'],'turns':len(report['turns']),'voice_validated':False}))


if __name__=='__main__': main()
