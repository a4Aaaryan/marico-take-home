"""Stage 8 real Edge UI, synthetic mic and fake STT/TTS; no live-model claim."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.orders import OrderError
from app.settings import load_settings
from app.web import create_app
from scripts.chat import make_controller
from scripts.verify_browser import server,ready,record,scalar
from tests.web_helpers import ScriptVoice


def main():
    from playwright.sync_api import sync_playwright
    settings,root=load_settings()
    settings=settings.model_copy(update={'simulation_time':settings.simulation_time.replace(hour=20)})
    results=root/'results'; results.mkdir(exist_ok=True)
    report={'stage':8,'scope':'account-bound retailer-initiated UI and read-only queries outside outbound windows',
            'speech':'synthetic browser microphone and fake STT/TTS; muted output',
            'authentication':'server-issued simulated account selection; not production authentication',
            'voice_validated':False,'paid_api_requests':0,'checks':{},'console_errors':[],'external_requests':[]}
    checks=report['checks']
    try:
        with TemporaryDirectory(prefix='stage8_browser_',dir=root/'runtime') as scratch:
            c=make_controller(settings,root,Path(scratch)/'browser.sqlite3','rules',scheduled=True)
            voice=ScriptVoice()
            with server(create_app(settings=settings,root=root,controller=c,voice=voice)) as url,sync_playwright() as p:
                browser=p.chromium.launch(channel='msedge',headless=True,args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--mute-audio'])
                context=browser.new_context(viewport={'width':1440,'height':1050},permissions=['microphone'])
                page=context.new_page()
                page.on('pageerror',lambda err:report['console_errors'].append(str(err)))
                page.on('request',lambda req:report['external_requests'].append(req.url) if not req.url.startswith((url,'blob:','data:')) else None)
                page.goto(url)
                page.wait_for_function("() => !document.querySelector('#call-mode option[value=\"inbound_assistance\"]').disabled")
                assert page.locator('#start').is_disabled()
                page.locator('#call-mode').select_option('inbound_assistance')
                page.locator('#contact').select_option('DEMO-0001')
                assert 'Outbound opt-out remains active' in page.locator('#retailer-detail').inner_text()
                checks['inbound_available_for_dnc_account_outside_outbound_window']=not page.locator('#start').is_disabled()
                page.locator('#start').click(); ready(page)
                page.locator('[data-register="context"]').click()
                assert page.locator('#call-mode').is_disabled()
                assert page.locator('#inquiry-card').is_hidden()
                record(page,voice,'yes'); ready(page)
                assert page.locator('#inquiry-card').is_hidden()
                record(page,voice,'yes'); ready(page)
                assert page.locator('#inquiry-card').is_visible()
                assert page.locator('.draft-card').is_hidden() and page.locator('#suggestions-card').is_hidden()
                checks['fresh_identity_permission_and_no_sales_pitch']=True
                record(page,voice,'What is the price of P001?'); ready(page)
                assert '₹176.00' in page.locator('#inquiry-facts').inner_text()
                assert 'Distributor availability' in page.locator('#inquiry-facts').inner_text()
                assert '2026-11-20' in page.locator('#inquiry-facts').inner_text()
                checks['grounded_billing_price_mapped_stock_and_source_date']=True
                page.screenshot(path=str(results/'stage8_inbound_price.png'),full_page=True)
                record(page,voice,'Price of Parachute'); ready(page)
                assert 'Which exact product and pack?' in page.locator('.bubble').last.inner_text()
                record(page,voice,'500 ml'); ready(page)
                assert 'Parachute Coconut Oil · 500 ml' in page.locator('#inquiry-facts').inner_text()
                checks['ambiguous_pack_requires_a_scoped_clarification']=True
                record(page,voice,'What is my stock of P001?'); ready(page)
                assert 'Shop stock: unknown' in page.locator('#inquiry-facts').inner_text()
                page.screenshot(path=str(results/'stage8_shop_stock_unknown.png'),full_page=True)
                checks['shop_stock_unknown_is_distinct_from_distributor_quantity']=True
                record(page,voice,'My purchase history'); ready(page)
                assert 'Supplied purchase summary' in page.locator('#inquiry-facts').inner_text()
                record(page,voice,'Show R063 purchase history'); ready(page)
                assert 'cannot share another retailer' in page.locator('.bubble').last.inner_text()
                checks['own_purchase_records_only_and_cross_account_denial']=True
                for text in ['Send 10 pieces P001','yes','Set my stock P001 to 5','Keep replies short']:
                    record(page,voice,text); ready(page)
                    assert 'read-only' in page.locator('.bubble').last.inner_text()
                assert scalar(c,'SELECT COUNT(*) FROM orders')==0
                assert scalar(c,'SELECT COUNT(*) FROM draft_lines')==0
                assert scalar(c,'SELECT COUNT(*) FROM inventory WHERE available_units!=source_units')==0
                assert scalar(c,'SELECT COUNT(*) FROM outbound_attempts')==0
                checks['orders_stock_preferences_and_outbound_ledger_unchanged']=True
                record(page,voice,'Continue in Hindi'); ready(page)
                record(page,voice,'P001 की कीमत क्या है'); ready(page)
                assert '₹176.00' in page.locator('#inquiry-facts').inner_text()
                checks['shared_hindi_candidate_template_route']=True
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('() => document.documentElement.scrollWidth <= innerWidth')
                page.screenshot(path=str(results/'stage8_inbound_mobile.png'),full_page=True)
                checks['mobile_inbound_layout_without_horizontal_overflow']=True
                page.locator('#end').click(); page.wait_for_function("() => !document.querySelector('#start').disabled")
                # Stop/Escape during account selection must not open a late call.
                pending=[]
                page.route('**/api/inbound/account',lambda route:pending.append(route))
                count=scalar(c,'SELECT COUNT(*) FROM sessions')
                page.locator('#start').click()
                page.wait_for_function("() => document.querySelector('#activity').textContent === 'Selecting simulated account'")
                page.keyboard.press('Escape')
                pending[0].fulfill(status=200,content_type='application/json',body=json.dumps(c.inbound.issue('DEMO-0001')))
                page.wait_for_function("() => document.querySelector('#activity').textContent === 'Call cancelled' && !document.querySelector('#start').disabled")
                assert scalar(c,'SELECT COUNT(*) FROM sessions')==count
                checks['escape_during_account_selection_cannot_open_a_late_call']=True
                page.unroute('**/api/inbound/account')
                try: c.start_call('TEST-0001')
                except OrderError as exc: checks['outbound_dnc_remains_enforced']=exc.code=='DO_NOT_CALL'
                else: checks['outbound_dnc_remains_enforced']=False
                checks['no_page_errors_or_external_requests']=not report['console_errors'] and not report['external_requests']
                context.close(); browser.close()
        report['passed']=all(checks.values()) and len(checks)>=12
    except Exception as exc:
        report['passed']=False; report['error']=f'{type(exc).__name__}: {exc}'; raise
    finally:
        (results/'stage8_browser_verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(report,indent=2))


if __name__=='__main__': main()
