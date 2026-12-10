"""Stage 6 Edge integration: fake microphone/STT/TTS, real browser controls."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.clock import SimulationClock
from app.settings import load_settings
from app.web import create_app
from scripts.chat import make_controller
from scripts.verify_browser import server,ready,record,scalar
from tests.web_helpers import ScriptVoice


def main():
    from playwright.sync_api import sync_playwright
    settings,root=load_settings()
    report={'stage':6,'scope':'scheduled browser composition, recommendation display and agreed callback dispatch',
            'speech':'synthetic browser microphone and fake STT/TTS; muted output',
            'voice_validated':False,'paid_api_requests':0,'checks':{},'console_errors':[],'external_requests':[]}
    checks=report['checks']; results=root/'results'; results.mkdir(exist_ok=True)
    try:
        with TemporaryDirectory(prefix='stage6_browser_',dir=root/'runtime') as scratch:
            controller=make_controller(settings,root,Path(scratch)/'browser.sqlite3','rules',scheduled=True)
            voice=ScriptVoice()
            with server(create_app(settings=settings,root=root,controller=controller,voice=voice)) as url, sync_playwright() as p:
                browser=p.chromium.launch(channel='msedge',headless=True,args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--mute-audio'])
                context=browser.new_context(viewport={'width':1440,'height':1050},permissions=['microphone'])
                page=context.new_page()
                page.on('pageerror',lambda err: report['console_errors'].append(str(err)))
                page.on('request',lambda req: report['external_requests'].append(req.url) if not req.url.startswith((url,'blob:','data:')) else None)
                page.goto(url); page.wait_for_function("() => !document.querySelector('#start').disabled")
                assert '0 / 100' in page.locator('#schedule-status').inner_text()
                queue=page.request.get(url+'/api/schedule').json()
                assert page.locator('#schedule-rows tbody tr').count()==len(queue['candidates'])
                checks['verified_language_gate_and_manual_queue']=True
                assert page.locator('#suggestions-card').is_hidden()
                page.locator('#start').click(); ready(page)
                page.locator('[data-register="context"]').click()
                record(page,voice,'yes'); ready(page)
                assert page.locator('#suggestions-card').is_hidden()
                record(page,voice,'yes'); ready(page)
                assert page.locator('#suggestions .policy-row').count()==2
                assert page.locator('#draft-lines').inner_text()==''
                page.locator('#suggestions summary').first.click()
                assert 'Rounded mean' in page.locator('#suggestions').inner_text()
                checks['own_history_estimates_only_after_permission_and_no_cart_mutation']=True
                record(page,voice,'what should I buy'); ready(page)
                assert page.locator('#draft-lines').inner_text()==''
                checks['spoken_recommendation_does_not_create_order']=scalar(controller,'SELECT COUNT(*) FROM orders')==0
                page.locator('#suggestions summary').first.click()
                page.screenshot(path=str(results/'stage6_recommendations.png'),full_page=True)
                record(page,voice,'Call me at 8 PM'); ready(page)
                record(page,voice,'yes')
                page.wait_for_function("() => document.querySelector('#outcome-title').textContent === 'Callback agreed'")
                assert scalar(controller,'SELECT COUNT(*) FROM callbacks')==1
                page.locator('#end').click(); page.wait_for_function("() => document.querySelector('#contact option[value=\"TEST-0063\"]').disabled")
                assert page.locator('#contact option[value="TEST-0063"]').is_disabled()
                page.wait_for_function("() => document.querySelector('#schedule-rows').textContent.includes('Recent call attempt')")
                assert 'Recent call attempt' in page.locator('#schedule-rows').inner_text()
                checks['contact_limits_refreshed_after_end']=True
                # Controlled simulator clock advance, with no wall-clock wait.
                controller.engine.clock=SimulationClock(settings.simulation_time.replace(hour=20))
                page.reload(); page.wait_for_function("() => !document.querySelector('#start').disabled")
                assert page.locator('#contact').input_value()=='TEST-0063'
                assert 'agreed callback' in page.locator('#schedule-rows').inner_text()
                page.locator('#start').click(); ready(page)
                assert scalar(controller,"SELECT COUNT(*) FROM outbound_attempts WHERE kind='callback'")==1
                checks['consented_due_callback_starts_outside_window_once']=True
                page.locator('#end').click()
                page.wait_for_function("() => document.querySelector('#contact option[value=\"TEST-0063\"]').disabled && document.querySelector('#schedule-rows').textContent.includes('Outside calling window')")
                assert page.locator('#contact option[value="TEST-0063"]').is_disabled()
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('() => document.documentElement.scrollWidth <= innerWidth')
                checks['callback_claimed_once_and_mobile_has_no_overflow']=True
                page.screenshot(path=str(results/'stage6_contact_queue.png'),full_page=True)
                checks['no_page_errors_or_external_requests']=not report['console_errors'] and not report['external_requests']
                context.close(); browser.close()
        report['passed']=all(checks.values()) and len(checks)>=7
    except Exception as exc:
        report['passed']=False; report['error']=f'{type(exc).__name__}: {exc}'
        raise
    finally:
        (results/'stage6_browser_verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
