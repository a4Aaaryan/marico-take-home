"""Focused real-browser recovery check; mocked providers, zero API requests."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from playwright.sync_api import sync_playwright

from app.airouter import AIRouterAgent
from app.settings import load_settings
from app.web import create_app
from scripts.chat import make_controller
from scripts.verify_browser import server
from scripts.verify_duplex_browser import MIC_SCRIPT, FakeRealtime
from tests.test_groq import response
from tests.web_helpers import ScriptVoice


def main():
    settings,root=load_settings(); settings.tts_enabled=False; settings.duplex.enabled=True
    report={'paid_api_requests':0,'console_errors':[],'checks':{}}
    requests=[]; failure=['timeout']
    def handler(request):
        requests.append(True)
        if failure[0]=='timeout': raise httpx.ReadTimeout('offline timeout')
        if failure[0]=='credits': return httpx.Response(402)
        return httpx.Response(200,json=response('respond',{'text':'I can hear you. Please confirm your shop.','claims':[]}))
    with TemporaryDirectory(dir=root/'runtime') as folder:
        c=make_controller(settings,root,Path(folder)/'demo.sqlite3','rules',scheduled=True)
        model=AIRouterAgent(settings.airouter,client=httpx.Client(transport=httpx.MockTransport(handler)))
        c.interpreter=model
        app=create_app(settings=settings,root=root,controller=c,voice=ScriptVoice(['Yes, speaking.']*3),realtime_factory=FakeRealtime)
        with server(app) as url,sync_playwright() as p:
            browser=p.chromium.launch(channel='msedge',headless=True,args=['--autoplay-policy=no-user-gesture-required'])
            ctx=browser.new_context(permissions=['microphone']); ctx.add_init_script(MIC_SCRIPT)
            page=ctx.new_page(); page.on('pageerror',lambda e:report['console_errors'].append(str(e)))
            events=[]
            page.on('websocket',lambda ws:ws.on('framereceived',lambda x:events.append(str(x)[:180])))
            page.goto(url); page.wait_for_function("() => !document.querySelector('#start').disabled")
            page.select_option('#contact','TEST-0063'); page.select_option('#language','English'); page.click('#start')
            def ptt():
                page.wait_for_function("() => !document.querySelector('#record').disabled")
                before=page.locator('.bubble.retailer').count()
                page.locator('#record').dispatch_event('pointerdown',{'button':0,'pointerId':1})
                page.wait_for_function("() => document.querySelector('#record-label').textContent.includes('release')")
                page.evaluate('window.__testMic.gain.gain.value=.12'); page.wait_for_timeout(500)
                page.locator('#record').dispatch_event('pointerup',{'button':0,'pointerId':1})
                try:
                    page.wait_for_function('(n)=>document.querySelectorAll(".bubble.retailer").length>n',arg=before,timeout=6000)
                except Exception:
                    print(json.dumps({'notice':page.locator('#notice').inner_text(),'errors':report['console_errors'],'events':events,'requests':len(requests)}))
                    raise
                page.wait_for_function("() => !document.querySelector('#record').disabled")
            ptt()
            assert 'timed out' in page.locator('#notice').inner_text()
            ptt()
            assert len(requests)==1 and 'usage limit' not in page.locator('#notice').inner_text()
            failure[0]=None; model.unavailable_until=0
            ptt()
            assert len(requests)==2 and page.locator('#notice').inner_text()=='Reply ready. Hold to speak again.'
            report['checks']['ptt_timeout_cooldown_and_later_success_clear_processing']=True
            page.click('#end'); page.wait_for_function("() => !document.querySelector('#start').disabled")
            page.select_option('#voice-mode','hands-free'); page.click('#start')
            page.wait_for_function("() => document.querySelector('#mic-status').textContent==='Listening'")
            failure[0]='credits'; FakeRealtime.lines.append('Yes, speaking.')
            before=page.locator('.bubble:not(.retailer)').count()
            page.evaluate('window.__testMic.gain.gain.value=.12'); page.wait_for_timeout(350)
            page.evaluate('window.__testMic.gain.gain.value=0')
            page.wait_for_function('(n)=>document.querySelectorAll(".bubble:not(.retailer)").length>n',arg=before)
            notice=page.locator('#notice').inner_text().lower()
            assert 'credit' in notice and 'usage limit' not in notice and len(requests)==3
            report['checks']['hands_free_displays_credit_failure_with_real_cause']=True
            page.click('#end'); page.wait_for_function("() => !document.querySelector('#start').disabled")
            assert not report['console_errors']
            browser.close()
    report['passed']=True
    (root/'results/voice_recovery.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report))


if __name__=='__main__': main()
