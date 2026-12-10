"""Offline Edge acceptance for the operations desk; no paid providers."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright
from app.settings import load_settings
from app.web import create_app
from scripts.chat import make_controller
from scripts.verify_browser import server,record,ready,scalar
from tests.web_helpers import ScriptVoice


def main():
    settings,root=load_settings();settings.tts_enabled=False
    output=root/'runtime'/'ui_acceptance';output.mkdir(exist_ok=True)
    report={'paid_api_requests':0,'human_microphone_validated':False,'checks':{},'page_errors':[]}
    with TemporaryDirectory(prefix='ui_acceptance_',dir=root/'runtime') as folder:
        c=make_controller(settings,root,Path(folder)/'demo.sqlite3','rules',scheduled=True)
        voice=ScriptVoice()
        with server(create_app(settings=settings,root=root,controller=c,voice=voice,disposable=True)) as url,sync_playwright() as p:
            browser=p.chromium.launch(channel='msedge',headless=True,args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--mute-audio'])
            context=browser.new_context(permissions=['microphone'],viewport={'width':1366,'height':768},accept_downloads=True)
            context.add_init_script("""window.__wire=[];const send=WebSocket.prototype.send;WebSocket.prototype.send=function(data){if(typeof data==='string'){const value=JSON.parse(data);window.__wire.push({type:value.type,nbytes:value.nbytes});}return send.call(this,data);};""")
            page=context.new_page();page.set_default_timeout(15000)
            def capture(state):
                for width,height in [(1366,768),(1920,1080)]:
                    page.set_viewport_size({'width':width,'height':height})
                    assert page.evaluate('() => document.documentElement.scrollWidth<=innerWidth')
                    page.screenshot(path=str(output/f'{state}_{width}.png'),full_page=True)
                page.set_viewport_size({'width':1366,'height':768})
            page.on('pageerror',lambda e:(report['page_errors'].append(str(e)),print('PAGE ERROR:',str(e),flush=True)))
            page.goto(url);page.wait_for_function("() => !document.querySelector('#start').disabled")
            page.wait_for_function("() => document.querySelector('#impact-stats').textContent.includes('SIMULATED CALLS')")
            for width,height in [(1366,768),(1920,1080),(390,844)]:
                page.set_viewport_size({'width':width,'height':height})
                assert page.evaluate('() => document.documentElement.scrollWidth<=innerWidth')
                page.screenshot(path=str(output/f'desk_{width}.png'),full_page=True)
            report['checks']['desktop_and_mobile_no_horizontal_overflow']=True
            capture('idle')
            page.set_viewport_size({'width':1366,'height':768})
            bounds=page.locator('.transaction-strip').bounding_box()
            assert bounds['y']+bounds['height']<=768,bounds
            page.locator('[data-page="queue"].nav-item').click()
            page.wait_for_function("() => document.querySelectorAll('#schedule-rows tbody tr').length>4")
            page.locator('#queue-distributor').select_option('D007')
            assert page.locator('#schedule-rows tbody tr').count()>0
            assert page.locator('#schedule-rows tbody tr').evaluate_all("rows=>rows.every(r=>r.children[1].textContent.includes('D007'))")
            report['checks']['queue_distributor_filter_uses_mapped_stock_owner']=True
            page.locator('#queue-search').fill('Mahalaxmi')
            page.locator('#schedule-rows tbody tr').filter(has_text='R063').get_by_text('Select retailer ↗',exact=True).click()
            assert page.locator('#contact').input_value()=='TEST-0063'
            page.locator('#language').select_option('English');page.locator('#start').click();ready(page)
            page.evaluate("() => {window.savedAudio=document.querySelector('#reply-audio');window.savedTranscript=document.querySelector('#conversation');}")
            for name in ['queue','ledger','system','desk']:
                if name=='system':page.locator('.overflow-menu > summary').click()
                page.locator(f'[data-page="{name}"].nav-item').click()
                assert page.locator('#record').is_visible() and page.locator('#conversation').is_visible()
                if name!='desk':
                    transcript=page.locator('#conversation').bounding_box();support=page.locator('#supporting-view').bounding_box()
                    assert support['x']>=transcript['x']+transcript['width'],(transcript,support)
                assert page.evaluate("() => savedAudio===document.querySelector('#reply-audio') && savedTranscript===document.querySelector('#conversation')")
            report['checks']['active_navigation_preserves_audio_transcript_and_controls']=True
            try:
                record(page,voice,'yes');ready(page);record(page,voice,'yes');ready(page)
            except Exception:
                print(page.evaluate("() => ({notice:document.querySelector('#notice').textContent,activity:document.querySelector('#activity').textContent,wire:window.__wire})"),flush=True)
                page.screenshot(path=str(output/'failure.png'),full_page=True)
                raise
            assert page.locator('#transport-note').inner_text()=='PUSH-TO-TALK · HOLD MIC TO SPEAK'
            report['checks']['transport_label_visible_during_call']=True
            record(page,voice,'Send 10 pieces P001');ready(page)
            capture('active')
            page.wait_for_function("() => document.querySelector('#draft-lines').textContent.includes('Actual available: 26')")
            assert scalar(c,"SELECT available_units FROM inventory WHERE distributor_id='D007' AND sku_id='P001'")==26
            record(page,voice,'Change P001 to 15 pieces');ready(page)
            assert '15 piece' in page.locator('#draft-lines').inner_text()
            page.evaluate("() => document.querySelector('#conversation').hidden=true")
            record(page,voice,'summary');ready(page)
            assert page.locator('#call-badge').inner_text()=='Readback in progress'
            assert scalar(c,"SELECT COUNT(*) FROM audit_events WHERE kind='complete_order_review_displayed'")==0
            page.evaluate("() => document.querySelector('#conversation').hidden=false")
            record(page,voice,'summary');ready(page)
            page.wait_for_function("() => document.querySelector('#call-badge').textContent==='Awaiting confirmation'")
            capture('review')
            page.locator('.overflow-menu > summary').click();page.locator('#diagnostics-open').click()
            visible=page.locator('#conversation').bounding_box();inspector=page.locator('#diagnostics-dialog').bounding_box()
            assert inspector['x']>=visible['x']+visible['width'],(visible,inspector)
            # Probe the existing guard against clipping and obstruction without generating a provider turn.
            presentation=page.evaluate("""async()=>{
                const {presented}=await import('/static/presentation.js'),node=document.querySelector('#conversation').lastElementChild,dialog=document.querySelector('#diagnostics-dialog');
                const normally=presented(node),oldVisibility=node.style.visibility;node.style.visibility='hidden';const hidden=presented(node);node.style.visibility=oldVisibility;
                const previous=dialog.getAttribute('style');dialog.style.cssText='position:fixed;inset:0;width:100vw;height:100vh;max-height:none;z-index:9999;';const obscured=presented(node);
                if(previous===null)dialog.removeAttribute('style');else dialog.setAttribute('style',previous);
                return {normally,hidden,obscured};
            }""")
            assert presentation=={'normally':True,'hidden':False,'obscured':False},presentation
            page.locator('[data-close="diagnostics-dialog"]').click()
            report['checks']['supporting_inspectors_do_not_cover_review_and_guard_rejects_obstruction']=True
            page.locator('[data-page="ledger"].nav-item').click()
            assert page.locator('#conversation').is_visible()
            record(page,voice,'yes');page.wait_for_function("() => document.querySelector('#outcome-title').textContent==='Order captured'")
            assert scalar(c,'SELECT COUNT(*) FROM orders')==1
            page.wait_for_function("() => document.querySelector('#live-receipts .inline-proof tbody tr')?.children[1].textContent==='26'")
            cells=page.locator('#live-receipts .inline-proof tbody tr').first.locator('td').all_text_contents()
            assert cells[1:]==['26','−15','11'],cells
            assert 'SQLite transaction verified' in page.locator('#live-receipts').inner_text()
            assert scalar(c,"SELECT available_units FROM inventory WHERE distributor_id='D007' AND sku_id='P001'")==11
            report['checks']['hidden_review_blocked_and_exact_displayed_version_commits_once']=True
            report['checks']['draft_stock_unchanged_and_receipt_inventory_matches_sqlite']=True
            page.locator('[data-page="desk"].nav-item').click()
            page.locator('[data-register="activity"]').click()
            assert 'DATABASE JOURNAL / SIMULATION CLOCK' in page.locator('#call-journal').inner_text()
            page.wait_for_function("() => document.querySelectorAll('#call-journal > .journal-entry.committed').length===1")
            page.locator('[data-register="order"]').click()
            page.screenshot(path=str(output/'confirmed_1366.png'),full_page=True)
            capture('committed')
            page.locator('#live-receipts').get_by_text('View receipt ↗',exact=True).click()
            page.wait_for_function("() => document.querySelector('#receipt-content').textContent.includes('The database changed.')")
            assert '₹2,640.00' in page.locator('#receipt-content').inner_text()
            with page.expect_download() as download:page.locator('#download-receipt').click()
            receipt=json.loads(Path(download.value.path()).read_text(encoding='utf-8'))
            assert receipt['receipt']['total_paise']==264000
            assert receipt['inventory_changes'][0]['remaining_after_order']==11
            page.screenshot(path=str(output/'receipt.png'),full_page=True)
            page.emulate_media(media='print');page.pdf(path=str(output/'receipt.pdf'));page.emulate_media(media='screen')
            report['checks']['receipt_json_and_print_available']=True
            page.locator('[data-close="receipt-dialog"]').click();page.locator('#end').click()
            page.wait_for_function("() => document.querySelector('#activity').textContent==='Call ended'")
            page.reload();page.wait_for_function("() => document.querySelector('#connection-label').textContent==='ONLINE'")
            page.wait_for_function("() => !document.querySelector('#latest-receipt').disabled && document.querySelector('#transaction-headline').textContent.includes('₹2,640.00')")
            page.locator('#latest-receipt').click()
            page.wait_for_function("() => document.querySelector('#receipt-content').textContent.includes('The database changed.')")
            page.locator('[data-close="receipt-dialog"]').click()
            report['checks']['latest_commit_receipt_recovers_after_refresh']=True
            page.locator('[data-page="ledger"].nav-item').click()
            page.wait_for_function("() => document.querySelector('#ledger-content').textContent.includes('₹2,640.00')")
            report['checks']['records_survive_end_and_page_refresh']=True
            page.locator('.nav-item[data-page="desk"]').click()
            page.wait_for_function("() => !document.querySelector('#start').disabled")
            page.locator('#contact').select_option('TEST-0059')
            page.locator('#language').select_option('English')
            page.locator('#start').click();ready(page)
            record(page,voice,'yes');ready(page);record(page,voice,'yes');ready(page)
            record(page,voice,'The last order arrived with the wrong quantity')
            page.wait_for_function("() => document.querySelector('#outcome-title').textContent==='Representative ticket recorded'")
            capture('exception')
            assert scalar(c,'SELECT COUNT(*) FROM escalations')==1
            assert scalar(c,'SELECT COUNT(*) FROM orders')==1
            page.locator('#end').click()
            report['checks']['exception_ticket_evidence_and_both_desktop_state_screenshots']=True
            assert not report['page_errors'],report['page_errors']
            report['passed']=True;context.close();browser.close()
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
