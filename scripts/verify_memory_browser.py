"""Real Edge controls, fake speech, two calls across an application restart."""
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.settings import load_settings
from app.web import create_app
from scripts.chat import make_controller
from scripts.verify_browser import server,ready,record,scalar
from tests.web_helpers import ScriptVoice


def main():
    from playwright.sync_api import sync_playwright
    settings,root=load_settings(); results=root/'results'; results.mkdir(exist_ok=True)
    report={'stage':7,'scope':'confirmed preference capture, scoped recall across two independent browser calls/application restart, changed preference and full order confirmation',
            'speech':'synthetic browser microphone and fake STT/TTS; muted output; no human voice validation',
            'voice_validated':False,'paid_api_requests':0,'checks':{},'console_errors':[],'external_requests':[]}
    checks=report['checks']
    def page_for(browser,url):
        context=browser.new_context(viewport={'width':1440,'height':1050},permissions=['microphone'])
        page=context.new_page()
        page.on('pageerror',lambda error:report['console_errors'].append(str(error)))
        page.on('request',lambda request:report['external_requests'].append(request.url) if not request.url.startswith((url,'blob:','data:')) else None)
        page.goto(url); page.wait_for_function("() => !document.querySelector('#start').disabled")
        page.locator('[data-register="context"]').click()
        return context,page
    try:
        with TemporaryDirectory(prefix='stage7_browser_',dir=root/'runtime') as scratch, sync_playwright() as p:
            database=Path(scratch)/'memory.sqlite3'
            browser=p.chromium.launch(channel='msedge',headless=True,args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--mute-audio'])
            controller=make_controller(settings,root,database,'rules',scheduled=True)
            voice=ScriptVoice(); voice.long_summaries=True
            with server(create_app(settings=settings,root=root,controller=controller,voice=voice)) as url:
                context,page=page_for(browser,url)
                page.locator('#start').click(); ready(page)
                record(page,voice,'yes'); ready(page)
                record(page,voice,'yes'); ready(page)
                record(page,voice,'Keep replies short'); ready(page)
                assert 'Awaiting your confirmation' in page.locator('#memory-facts').inner_text()
                assert scalar(controller,'SELECT COUNT(*) FROM retailer_memory')==0
                checks['proposal_does_not_save_unconfirmed_memory']=True
                record(page,voice,'yes'); ready(page)
                assert page.locator('#memory-badge').inner_text()=='Confirmed this call'
                assert 'Brief replies' in page.locator('#memory-facts').inner_text()
                assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
                checks['explicit_preference_confirmation_is_separate_from_order']=True
                page.screenshot(path=str(results/'stage7_confirmed_preference.png'),full_page=True)
                record(page,voice,'Call me in 20 minutes'); ready(page)
                record(page,voice,'yes')
                page.wait_for_function("() => document.querySelector('#outcome-title').textContent === 'Callback agreed'")
                page.locator('#end').click()
                page.wait_for_function("() => document.querySelector('#contact option[value=\"TEST-0063\"]').disabled")
                context.close()
            advanced=settings.model_copy(update={'simulation_time':settings.simulation_time+timedelta(minutes=20)})
            controller=make_controller(advanced,root,database,'rules',scheduled=True)
            with server(create_app(settings=advanced,root=root,controller=controller,voice=voice)) as url:
                context,page=page_for(browser,url)
                page.locator('#start').click(); ready(page)
                assert page.locator('#memory-card').is_hidden()
                record(page,voice,'yes'); ready(page)
                assert page.locator('#memory-card').is_hidden()
                checks['recall_hidden_until_identity_and_permission']=True
                record(page,voice,'yes'); ready(page)
                assert page.locator('#memory-badge').inner_text()=='From previous call'
                assert 'remember you prefer brief' in page.locator('.bubble').last.inner_text()
                assert scalar(controller,"SELECT COUNT(*) FROM outbound_attempts WHERE kind='callback'")==1
                checks['recall_survives_application_restart_without_bypassing_contact_limits']=True
                page.screenshot(path=str(results/'stage7_recall.png'),full_page=True)
                record(page,voice,'Send 10 pieces P001'); ready(page)
                record(page,voice,'summary'); ready(page)
                page.wait_for_function("() => document.querySelector('#call-badge').textContent === 'Awaiting confirmation'")
                summary=page.locator('.bubble').last.inner_text()
                assert all(fact in summary for fact in ('500 ml','10','176.00','1760.00'))
                assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
                checks['brief_preference_preserves_complete_order_readback']=True
                record(page,voice,'Use normal replies'); ready(page)
                record(page,voice,'yes'); ready(page)
                assert 'Normal-length replies' in page.locator('#memory-facts').inner_text()
                assert page.locator('#memory-badge').inner_text()=='Confirmed this call'
                assert scalar(controller,'SELECT COUNT(*) FROM retailer_memory')==2
                assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
                checks['changed_preference_supersedes_old_and_cannot_confirm_the_order']=True
                page.screenshot(path=str(results/'stage7_changed_preference.png'),full_page=True)
                record(page,voice,'summary'); ready(page)
                page.wait_for_function("() => document.querySelector('#call-badge').textContent === 'Awaiting confirmation'")
                record(page,voice,'yes')
                page.wait_for_function("() => document.querySelector('#outcome-title').textContent === 'Order captured'")
                assert scalar(controller,'SELECT total_paise FROM orders')==176000
                checks['fresh_complete_readback_and_explicit_assent_still_capture_order']=True
                page.locator('#end').click(); page.wait_for_function("() => !document.querySelector('#start').disabled")
                page.locator('#contact').select_option('TEST-0059')
                page.locator('#start').click(); ready(page)
                record(page,voice,'yes'); ready(page)
                record(page,voice,'yes'); ready(page)
                assert 'No confirmed preference yet.' in page.locator('#memory-facts').inner_text()
                checks['different_retailer_never_receives_prior_memory']=True
                page.locator('#end').click(); page.wait_for_function("() => !document.querySelector('#start').disabled")
                context.close()
            browser.close()
        checks['no_page_errors_or_external_requests']=not report['console_errors'] and not report['external_requests']
        report['passed']=all(checks.values()) and len(checks)>=9
    except Exception as exc:
        report['passed']=False; report['error']=f'{type(exc).__name__}: {exc}'
        raise
    finally:
        (results/'stage7_browser_verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
