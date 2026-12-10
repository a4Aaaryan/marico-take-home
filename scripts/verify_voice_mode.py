"""Full app: refresh, voice mode, streaming reply and microphone interruption.

Uses a local tone, synthesized speech fixture, fake STT and scripted agent only.
"""
import io
import json
import math
import struct
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from app.settings import load_settings
from app.web import create_app
from scripts.chat import make_controller
from scripts.verify_browser import server
from scripts.verify_duplex_browser import FakeRealtime, MIC_SCRIPT
from tests.test_agent import ScriptAgent, call
from tests.web_helpers import ScriptVoice


class LocalVoice(ScriptVoice):
    streaming=True

    async def stream_synthesize(self,*args,**kwargs):
        out=io.BytesIO()
        with wave.open(out,'wb') as audio:
            audio.setparams((1,2,24000,0,'NONE','not compressed'))
            audio.writeframes(b''.join(struct.pack('<h',int(2500*math.sin(i*2*math.pi*220/24000))) for i in range(24000*8)))
        yield out.getvalue()


def main():
    settings,root=load_settings();settings.duplex.enabled=True;settings.tts_enabled=True
    report={'paid_api_requests':0,'scope':'Full app with synthetic microphone and local streaming audio; not a human acoustic test.','checks':{}}
    with TemporaryDirectory(prefix='voice_mode_',dir=root/'runtime') as folder:
        controller=make_controller(settings,root,Path(folder)/'browser.sqlite3','rules',scheduled=True)
        agent=ScriptAgent();controller.interpreter=agent
        app=create_app(settings=settings,root=root,controller=controller,voice=LocalVoice(),realtime_factory=FakeRealtime)
        with server(app) as url,sync_playwright() as p:
            browser=p.chromium.launch(channel='msedge',headless=True,args=['--use-fake-ui-for-media-stream','--autoplay-policy=no-user-gesture-required'])
            context=browser.new_context(permissions=['microphone']);context.add_init_script(MIC_SCRIPT)
            page=context.new_page();sockets=[];errors=[]
            page.on('websocket',lambda ws:sockets.append(ws.url));page.on('pageerror',lambda error:errors.append(str(error)))

            def ready():
                page.wait_for_function("() => !document.querySelector('#start').disabled")

            page.goto(url);ready()
            assert page.locator('#voice-mode').input_value()=='hands-free'
            report['checks']['hands_free_is_default_when_enabled']=True
            page.locator('#voice-mode').select_option('push-to-talk');page.reload();ready()
            assert page.locator('#voice-mode').input_value()=='push-to-talk'
            report['checks']['explicit_push_to_talk_survives_refresh']=True
            page.locator('#voice-mode').select_option('hands-free');page.reload();ready()
            assert page.locator('#voice-mode').input_value()=='hands-free'
            report['checks']['hands_free_survives_refresh']=True

            page.locator('#language').select_option('English');page.locator('#contact').select_option('TEST-0063')
            page.locator('#start').click()
            page.wait_for_function("() => document.querySelector('#mic-status').textContent==='Listening' && !document.querySelector('#reply-audio').paused")
            assert sockets[-1].endswith('/ws/duplex')
            FakeRealtime.lines.clear();FakeRealtime.lines.append('Yes, this is Mahalaxmi Mart.')
            agent.queue=[[call('update_call_access',identity='confirmed')],'May we discuss products now?']
            page.evaluate('window.__testMic.speak()')
            page.wait_for_function("() => document.querySelector('#reply-audio').paused",timeout=1500)
            assert page.locator('#mic-status').inner_text()=='Listening'
            report['checks']['speech_stops_streamed_reply_while_microphone_stays_live']=True
            page.evaluate('window.__testMic.gain.gain.value=0')
            page.wait_for_function("() => [...document.querySelectorAll('.bubble.retailer')].some(n=>n.textContent.includes('Yes, this is Mahalaxmi Mart.'))")
            page.wait_for_function("() => document.querySelector('#conversation').textContent.includes('May we discuss products now?')")
            report['checks']['interruption_is_transcribed_and_answered']=True
            page.locator('#end').click();page.wait_for_function("() => !document.body.classList.contains('hands-free')")

            def duplex_disabled(route):
                response=route.fetch();body=response.json();body['duplex']['enabled']=False
                route.fulfill(response=response,json=body)

            page.route('**/api/bootstrap',duplex_disabled);page.reload();ready()
            assert page.locator('#voice-mode').input_value()=='push-to-talk'
            assert page.locator('#voice-mode option[value="hands-free"]').is_disabled()
            report['checks']['disabled_duplex_falls_back_safely']=True
            assert not errors,errors
            browser.close()
        agent.client.close()
    report['passed']=True
    (root/'results/voice_mode.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
