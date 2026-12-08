"""Real local speech/model probe through the browser WebSocket transport.

Synthetic speech input and simulated client playback events, not a human review.
Actual browser capture/media events are verified separately with fake providers.
"""
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic,sleep

import httpx

from app.settings import load_settings
from app.voice import configured_voice
from scripts.chat import make_controller
from scripts.voice_smoke import input_pcm
from tests.web_helpers import client_for,ORIGIN,start,played,audio,reply,until


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    settings,root = load_settings()
    deadline = monotonic()+30
    while True:
        try:
            health = httpx.get('http://127.0.0.1:8081/health',timeout=2,trust_env=False)
            if health.status_code==200:
                break
        except httpx.TransportError:
            pass
        if monotonic()>deadline:
            raise RuntimeError('Start scripts.start_llm and wait for model readiness')
        sleep(.5)
    report = {'stage':5,'live_models_tested':True,'interpreter':'local_llm',
              'input_source':'Kokoro synthesized English fixtures, not microphone',
              'transport':'real app WebSocket through ASGI test client; no browser in this command',
              'playback_events':'simulated client acknowledgements; browser ended events tested separately',
              'human_voice_review':'deferred','voice_validated':False,
              'paid_api_requests':0,'remote_inference_requests':0,'turns':[],'passed':False}
    path = root/'results'/'stage5_local_model_smoke.json'
    try:
        with TemporaryDirectory(prefix='stage5_models_',dir=root/'runtime') as folder:
            controller = make_controller(settings,root,Path(folder)/'probe.sqlite3','local')
            voice = configured_voice(settings,root)
            with client_for(controller,voice) as client:
                assert client.get('/').status_code==200
                with client.websocket_connect('/ws',headers=ORIGIN) as ws:
                    event = start(ws)
                    assert played(ws,event)['accepted']
                    for i,(text,expected) in enumerate([
                        ('Yes.','ASK_PERMISSION'),('Yes.','DISCOVERY'),
                        ('Send ten bottles of Parachute 500 ml.','CART_UPDATED'),
                    ],1):
                        source = voice.synthesize(text,'English')
                        audio(ws,i,input_pcm(source))
                        event = reply(ws)
                        report['turns'].append({'input':text,'input_sha256':hashlib.sha256(source).hexdigest(),
                                                'response':event['response'],'transcript':event['transcript'],'timings':event['timings']})
                        print(f'{expected}: {event["response"]["code"]}',flush=True)
                        assert event['response']['code']==expected
                        assert played(ws,event)['accepted']
                    lines = event['response']['cart']['lines']
                    assert len(lines)==1 and lines[0]['sku_id']=='P001' and lines[0]['quantity']==10
                    assert event['response']['cart']['total_paise']==176000
                    ws.send_json({'type':'end'})
                    assert until(ws,'ended')['response']['state']=='CLOSED'
            report['passed']=True
            report['configured_runtime_database_used']=False
    finally:
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps({'passed':report['passed'],'turns':len(report['turns']),'paid_api_requests':0}))


if __name__=='__main__':
    main()
