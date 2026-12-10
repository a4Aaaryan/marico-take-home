"""Actual Edge: displayed review, audio interruption and post-order questions.

Scripted LLM and fake STT/TTS only. No paid requests or language-quality claim.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from app.web import create_app
from app.settings import load_settings
from scripts.chat import make_controller
from scripts.verify_browser import server, record, ready, scalar
from tests.test_agent import ScriptAgent, call
from tests.web_helpers import ScriptVoice


def main():
    settings, root = load_settings()
    settings.order_review_mode = 'display_or_audio'
    report = {'scope':'real Edge, scripted LLM, fake microphone/STT/TTS; displayed-review policy',
              'paid_api_requests':0,'human_voice_validated':False,'checks':{},'console_errors':[]}
    try:
        with TemporaryDirectory(prefix='display_review_',dir=root/'runtime') as folder:
            c=make_controller(settings,root,Path(folder)/'browser.sqlite3','rules')
            model=ScriptAgent(); c.interpreter=model
            voice=ScriptVoice(); voice.long_summaries=True
            with server(create_app(settings=settings,root=root,controller=c,voice=voice)) as url, sync_playwright() as p:
                browser=p.chromium.launch(channel='msedge',headless=True,args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--mute-audio'])
                context=browser.new_context(permissions=['microphone'],viewport={'width':1440,'height':1050})
                page=context.new_page(); page.on('pageerror',lambda e:report['console_errors'].append(str(e)))
                page.goto(url); page.wait_for_function("() => !document.querySelector('#start').disabled")
                page.locator('#start').click(); ready(page)
                model.queue=[[call('update_call_access',identity='confirmed',permission='granted')],'Thanks. What would you like to restock?']
                record(page,voice,'I run this shop and can discuss restocking now.'); ready(page)
                model.queue=[[call('edit_cart',operation='set',product='P006',quantity=10,quantity_expression='ten',evidence='ten Saffola Gold 1 litre packs'),
                              call('edit_cart',operation='set',product='P014',quantity=7,quantity_expression='seven',evidence='seven Set Wet Hair Gel 250 g pieces')],
                             'Both products are in your draft. Shall I show the order review?']
                record(page,voice,'Send ten Saffola Gold 1 litre packs and seven Set Wet Hair Gel 250 g pieces.'); ready(page)
                model.queue=[[call('prepare_order_summary')]]
                record(page,voice,'Show the complete financial review.')
                page.wait_for_function("() => document.querySelector('#call-badge').textContent === 'Awaiting confirmation'")
                page.wait_for_function("() => !document.querySelector('#record').disabled")
                assert 'INR 2380.00' in page.locator('.bubble').last.inner_text()
                report['checks']['complete_financial_review_displayed_before_approval']=True
                model.queue=[[call('confirm_order',assent='affirmative')],
                             [call('respond',text='Your order is captured. Is there anything else you need?',claims=['order_captured'])]]
                record(page,voice,'I reviewed it. Go ahead and capture the order.',interrupt=True); ready(page)
                assert scalar(c,'SELECT COUNT(*) FROM orders')==1
                assert scalar(c,'SELECT total_paise FROM orders')==238000
                report['checks']['barge_in_approval_captures_exact_displayed_version']=True
                assert page.locator('#call-badge').inner_text()=='Order captured · call open'
                assert not page.locator('#record').is_disabled()
                report['checks']['microphone_remains_enabled_after_capture']=True
                model.queue=[[call('get_order_receipt')],
                             [call('respond',text='It is captured. {{order.total}}. Delivery is not confirmed.',claims=['order_captured'])]]
                record(page,voice,'What is the total, and is delivery confirmed?'); ready(page)
                last=page.locator('.bubble').last.inner_text()
                assert '2380.00' in last and 'Delivery is not confirmed.' in last
                report['checks']['post_order_receipt_question_gets_llm_reply']=True
                with page.expect_download() as download:
                    page.locator('.overflow-menu > summary').click()
                    page.locator('#diagnostics-open').click()
                    page.locator('#download-review').click()
                data=json.loads(Path(download.value.path()).read_text(encoding='utf-8'))
                page.locator('[data-close="diagnostics-dialog"]').click()
                review=next(entry for entry in data['entries'] if entry.get('code')=='SUMMARY_PLAYING')
                assert review['displayed_review_acknowledged'] and not review['playback_completed']
                report['checks']['display_and_audio_completion_are_recorded_separately']=True
                assert all(not entry.get('displayed_spoken_discrepancy') for entry in data['entries'])
                acknowledgement=next(entry for entry in data['entries'] if entry.get('code')=='ORDER_CAPTURED')
                assert acknowledgement['final_response_generated_by_llm'] or acknowledgement['authoritative_acknowledgement']
                if acknowledgement['authoritative_acknowledgement']:
                    assert scalar(c,'SELECT order_id FROM orders') in acknowledgement['assistant']
                report['checks']['spoken_displayed_match_and_authorized_ack_are_reviewable']=True
                model.queue=[[call('end_call',reason='ended')], 'Thank you. Goodbye.']
                record(page,voice,'That answers everything. Goodbye.')
                page.wait_for_function("() => document.querySelector('#record').disabled && document.querySelector('#call-badge').textContent === 'Call complete'")
                assert scalar(c,'SELECT COUNT(*) FROM orders')==1
                report['checks']['retailer_can_end_call_without_another_order']=True
                page.locator('#end').click(); context.close(); browser.close()
            model.client.close()
        assert not report['console_errors']
        report['passed']=all(report['checks'].values())
    except Exception as exc:
        report.update(passed=False,error=f'{type(exc).__name__}: {exc}')
        raise
    finally:
        (root/'results'/'displayed_review_browser.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
