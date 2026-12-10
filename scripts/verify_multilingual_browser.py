"""One Edge journey: Tamil, ticket/insight detours, order and budget-safe opt-out.

Entirely offline: fake microphone/STT, scripted LLM/verifier, TTS forbidden.
This checks integration, not model understanding or pronunciation.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from app.settings import load_settings
from app.web import create_app
from scripts.chat import make_controller
from scripts.verify_browser import server,record,ready,scalar
from tests.test_agent import ScriptAgent,call
from tests.web_helpers import ScriptVoice


class TamilVoice(ScriptVoice):
    def transcribe(self,pcm,sample_rate,language):
        return {**super().transcribe(pcm,sample_rate,language),'language':'ta-IN','language_probability':0.91}


def main():
    settings,root=load_settings(); settings.tts_enabled=False
    report={'scope':'Actual Edge; scripted actor/verifier, fake Tamil STT/microphone; TTS forbidden',
        'paid_api_requests':0,'human_voice_validated':False,'checks':{},'console_errors':[]}
    try:
        with TemporaryDirectory(prefix='multi_browser_',dir=root/'runtime') as folder:
            c=make_controller(settings,root,Path(folder)/'browser.sqlite3','rules',scheduled=True)
            m=ScriptAgent(); c.interpreter=m
            voice=TamilVoice(); voice.fail_tts=True
            with server(create_app(settings=settings,root=root,controller=c,voice=voice)) as url,sync_playwright() as p:
                browser=p.chromium.launch(channel='msedge',headless=True,args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--mute-audio'])
                context=browser.new_context(permissions=['microphone'],viewport={'width':1440,'height':1050},accept_downloads=True)
                page=context.new_page(); page.on('pageerror',lambda error:report['console_errors'].append(str(error)))
                def frame(event):
                    try:
                        data=json.loads(event['payload'])
                        if data.get('type')=='error': report.setdefault('transport_errors',[]).append(data)
                    except (ValueError,TypeError,KeyError): pass
                page.on('websocket',lambda socket:socket.on('framereceived',frame))
                page.goto(url); page.wait_for_function("() => !document.querySelector('#start').disabled")
                bootstrap=page.request.get(url+'/api/bootstrap').json()
                assert len(bootstrap['contacts'])==100 and bootstrap['coverage']['microphone_candidates']==95
                assert bootstrap['coverage']['human_verified']==bootstrap['coverage']['spoken_enabled']==0
                assert page.locator('#language').input_value()==''
                chosen=next(row['contact_id'] for row in bootstrap['contacts'] if row['language']=='Tamil' and row['eligible'])
                page.locator('#contact').select_option(chosen); page.locator('#start').click(); ready(page)
                assert page.locator('#language-badge').inner_text()=='Tamil'
                assert 'வணக்கம்' in page.locator('#conversation').inner_text()
                report['checks']['automatic_preference_dynamic_contacts_and_coverage']=True
                m.queue=[[call('update_call_access',identity='confirmed',permission='granted')],'என்ன பொருட்கள் தேவை?']
                record(page,voice,'ஆம், நான் இந்தக் கடையிலிருந்து பேசுகிறேன். இப்போது பேசலாம்.'); ready(page)
                m.queue=[[call('edit_cart',product='Saffola Gold 1 litre',operation='set',quantity=10,
                    evidence='சஃபோலா கோல்ட் ௧ லிட்டர் பத்து பேக்குகள்',quantity_expression='பத்து')],'பத்து பேக்குகள் சேர்த்துள்ளேன்.']
                record(page,voice,'சஃபோலா கோல்ட் ௧ லிட்டர் பத்து பேக்குகள் வேண்டும்.'); ready(page)
                m.queue=[[call('prepare_order_summary')]]
                record(page,voice,'முழு ஆர்டரையும் சொல்லுங்கள்.')
                page.wait_for_function("() => document.querySelector('#call-badge').textContent === 'Awaiting confirmation'"); ready(page)
                m.queue=[[call('set_language',language='English')]]
                record(page,voice,'Please explain the review in English.')
                page.wait_for_function("() => document.querySelector('#language-badge').textContent === 'English'"); ready(page)
                assert 'Shall I record this order?' in page.locator('#conversation').inner_text()
                report['checks']['new_displayed_financial_review_after_switch']=True
                m.queue=[[call('escalate',kind='commercial_request')],'A simulated discount request is recorded. We can continue at the current prices.']
                record(page,voice,'Please ask a representative about a discount.'); ready(page)
                assert 'TKT-' in page.locator('#outcome-detail').inner_text()
                assert page.locator('#call-badge').inner_text()=='Awaiting confirmation'
                m.queue=[[call('record_insight')],'Your reported feedback is recorded. The order remains available for review.']
                record(page,voice,'Customers here say competing oil is cheaper.'); ready(page)
                assert 'INS-' in page.locator('#outcome-detail').inner_text()
                # A fresh review removes any ambiguity about the detour question.
                m.queue=[[call('prepare_order_summary')]]
                record(page,voice,'Please show the final order review again.'); ready(page)
                m.queue=[[call('confirm_order',assent='affirmative')],'Your order is recorded.']
                record(page,voice,'Yes, record this exact reviewed order.'); ready(page)
                assert scalar(c,'SELECT COUNT(*) FROM orders')==1
                assert 'TKT-' in page.locator('#outcome-detail').inner_text() and 'INS-' in page.locator('#outcome-detail').inner_text()
                report['checks']['non_terminal_ticket_and_insight_survive_capture']=True
                before=len(m.seen)
                for token in c._agent_requests: c._agent_requests[token]=m.settings.max_requests_per_call
                page.locator('#opt-out').click()
                page.wait_for_function("() => document.querySelector('#activity').textContent === 'Call ended'")
                assert scalar(c,'SELECT COUNT(*) FROM orders')==1
                assert scalar(c,"SELECT COUNT(*) FROM audit_events WHERE kind='do_not_call_updated'")==1
                assert len(m.seen)==before
                report['checks']['budget_exhausted_optout_without_llm_or_duplicate_write']=True
                page.locator('.overflow-menu > summary').click()
                page.locator('#diagnostics-open').click()
                with page.expect_download() as download:
                    page.locator('#download-review').click()
                data=json.loads(Path(download.value.path()).read_text(encoding='utf-8'))
                assert data['language']=='Tamil'
                assert any(entry.get('detected_language')=='Tamil' and entry.get('language_probability')==0.91 for entry in data['entries'])
                assert any(entry.get('language')=='English' and entry.get('preferred_language')=='Tamil' for entry in data['entries'])
                assert data['entries'][-1]['termination_reason']=='do_not_call'
                report['checks']['unicode_transcript_detection_and_switch_export']=True
                report['checks']['order_once_with_no_tts']=True
                context.close(); browser.close()
            m.client.close()
        assert not report['console_errors']
        report['passed']=True
    except Exception as exc:
        report.update(passed=False,error=f'{type(exc).__name__}: {exc}'); raise
    finally:
        (root/'results'/'live_call_recovery_browser.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(report,indent=2))


if __name__=='__main__': main()
