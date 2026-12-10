"""Actual Edge automation, fake mic and tone TTS; no human/model accuracy claim."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic,sleep

import uvicorn

from app.database import connection
from app.settings import load_settings
from app.web import create_app
from scripts.chat import make_controller
from tests.web_helpers import ScriptVoice


@contextmanager
def server(app):
    sock = socket.socket()
    sock.bind(('127.0.0.1',0))
    runtime = uvicorn.Server(uvicorn.Config(app,log_level='warning',ws_max_size=1000000))
    thread = Thread(target=runtime.run,kwargs={'sockets':[sock]},daemon=True)
    thread.start()
    deadline = monotonic()+10
    while not runtime.started:
        if not thread.is_alive() or monotonic()>deadline:
            raise RuntimeError('Browser verification server did not start')
        sleep(.05)
    try:
        yield f'http://127.0.0.1:{sock.getsockname()[1]}'
    finally:
        runtime.should_exit = True
        thread.join(timeout=15)
        sock.close()


def ready(page):
    page.wait_for_function("() => !document.querySelector('#record').disabled && document.querySelector('#activity').textContent === 'Your turn'")


def record(page,voice,text,*,keyboard=False,interrupt=False):
    if not interrupt:
        ready(page)
    voice.lines.append(text)
    # Synthetic devices can warm up after the "recording" label appears.
    # Observe actual worklet samples instead of releasing an empty recording.
    page.evaluate("""() => {
      window.__testCaptureSamples=0;
      if(window.__testCaptureHook)return;
      window.__testCaptureHook=true;const Original=window.AudioWorkletNode;
      window.AudioWorkletNode=new Proxy(Original,{construct(target,args,newTarget){
        const node=Reflect.construct(target,args,newTarget);
        if(args[1]==='retailer-recorder')node.port.addEventListener('message',({data})=>{if(data.type==='samples')window.__testCaptureSamples+=data.samples.length;});
        return node;
      }});
    }""")
    previous = page.locator('.bubble.retailer').count()
    button = page.locator('#record')
    if keyboard:
        button.focus(); page.keyboard.down('Space')
    else:
        button.hover(); page.mouse.down()
    page.wait_for_function("() => document.querySelector('#record').classList.contains('recording')")
    page.wait_for_function('() => window.__testCaptureSamples>=4096')
    page.wait_for_timeout(150)
    if keyboard:
        page.keyboard.up('Space')
    else:
        page.mouse.up()
    page.wait_for_function("count => document.querySelectorAll('.bubble.retailer').length > count",arg=previous)


def scalar(controller,sql):
    with connection(controller.engine.database) as conn:
        return conn.execute(sql).fetchone()[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel',choices=['msedge','chrome','chromium'],default='msedge')
    parser.add_argument('--stage',type=int,choices=[5,6,7,8,9],default=5)
    parser.add_argument('--results-dir',type=Path,help='Separate evidence directory for a later regression checkpoint')
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')
    from playwright.sync_api import sync_playwright
    settings, root = load_settings()
    # Preserve the historical strict-audio policy in this regression harness.
    # The displayed-review policy is verified separately.
    settings.order_review_mode = 'audio'
    settings.tts_enabled = True  # Injected ScriptVoice only; exercise mock playback without paid synthesis.
    results = root/(args.results_dir or Path('results')); results.mkdir(parents=True,exist_ok=True)
    report = {'stage':args.stage,'scope':'real browser DOM, AudioWorklet capture and media end events; fake STT/TTS and diagnostic rule controller, contact scheduling disabled for isolated transport regressions',
              'browser_channel':args.channel,'microphone':'browser synthetic device only; ambient microphone never opened',
              'output':'synthetic silent WAV, browser muted; no human listening',
              'voice_validated':False,'paid_api_requests':0,'checks':{},'console_errors':[],'external_requests':[]}
    path = results/('stage5_browser_verification.json' if args.stage==5 else f'stage{args.stage}_transport_browser_verification.json')
    try:
        with TemporaryDirectory(prefix='stage5_browser_',dir=root/'runtime') as scratch:
            controller = make_controller(settings,root,Path(scratch)/'browser.sqlite3','rules')
            voice = ScriptVoice()
            voice.long_summaries = True
            with server(create_app(settings=settings,root=root,controller=controller,voice=voice)) as url, sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel=None if args.channel=='chromium' else args.channel,headless=True,
                    args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--mute-audio'])
                context = browser.new_context(viewport={'width':1440,'height':1050},permissions=['microphone'])
                page = context.new_page()
                page.on('pageerror',lambda error: report['console_errors'].append(str(error)))
                page.on('request',lambda request: report['external_requests'].append(request.url) if not request.url.startswith((url,'blob:', 'data:')) else None)
                page.goto(url)
                page.locator('#start').wait_for(state='visible')
                page.wait_for_function("() => !document.querySelector('#start').disabled")
                page.screenshot(path=str(results/f'stage{args.stage}_desktop.png'),full_page=True)
                coverage=page.request.get(url+'/api/bootstrap').json()['coverage']
                assert page.locator('#coverage').inner_text()==f"{coverage['human_verified']} / {coverage['total']} human verified · {coverage['microphone_candidates']} microphone candidates"
                page.locator('.overflow-menu > summary').click()
                page.locator('[data-page="system"].nav-item').click()
                page.locator('#environment-details > summary').click()
                assert page.locator('#languages').get_by_text('Tamil · 15 retailers',exact=True).is_visible()
                assert page.locator('#languages .language-row').count()==11
                page.locator('[data-page="desk"].nav-item').click()
                report['checks']['language_gaps_visible']=True
                assert page.evaluate("""async () => {
                    const {pcm16} = await import('/static/audio.js');
                    for (const rate of [16000,44100,48000]) {
                        const source = new Float32Array(rate).fill(.25);
                        const data = pcm16([source.slice(0,137),source.slice(137)],rate);
                        if (data.byteLength !== 32000) return false;
                        const view = new DataView(data);
                        for (let i=0;i<16000;i++) if (view.getInt16(i*2,true)!==8192) return false;
                    }
                    for (const samples of [new Float32Array(10),new Float32Array(960).fill(NaN)]) {
                        try { pcm16([samples],16000); return false; } catch (_) {}
                    }
                    return true;
                }""")
                report['checks']['resampling_16_44_and_48khz_and_invalid_samples']=True
                review_cost = page.evaluate("""async () => {
                    const {CallReview} = await import('/static/review.js');
                    const review = new CallReview();
                    review.reply({response:{reply:'Test',language:'English',state:'DISCOVERY',code:'CONVERSATION',
                        dialogue:{provider:'airouter',requests:[{tokens:{prompt_tokens:10,completion_tokens:5},reported_cost_usd:.00042}]}},timings:{}});
                    return review.export();
                }""")
                assert review_cost['reported_llm_cost_usd']==.00042 and review_cost['requests_without_reported_cost']==0
                assert review_cost['reported_llm_tokens']=={'input':10,'output':5}
                report['checks']['reported_airouter_cost_is_retained_in_review']=True
                if args.stage>=9:
                    page.add_init_script("""(() => {
                        window.playbackAcknowledgements = 0;
                        const original = WebSocket.prototype.send;
                        WebSocket.prototype.send = function(data) {
                            if (typeof data === 'string' && JSON.parse(data).type === 'playback_finished') window.playbackAcknowledgements++;
                            return original.call(this,data);
                        };
                    })();""")
                    page.reload()
                    page.wait_for_function("() => !document.querySelector('#start').disabled")
                page.locator('#start').click(); ready(page)
                assert page.locator('#draft-lines').inner_text()==''
                if args.stage>=9:
                    assert page.locator('#voice-output').is_visible()
                    assert page.evaluate("() => document.querySelector('#reply-audio').volume === 1 && !document.querySelector('#reply-audio').muted")
                    acknowledgements=page.evaluate('() => window.playbackAcknowledgements')
                    bubbles=page.locator('.bubble').count()
                    page.locator('#play').click(); ready(page)
                    assert page.evaluate('() => window.playbackAcknowledgements')==acknowledgements
                    assert page.locator('.bubble').count()==bubbles
                    report['checks']['visible_unmuted_voice_player_replay_without_duplicate_ack']=True
                record(page,voice,'Yes, I am speaking from Malikshmi Market.' if args.stage>=9 else 'yes')
                if args.stage>=9:
                    page.evaluate("() => { document.querySelector('#reply-audio').muted = true; }")
                ready(page)
                if args.stage>=9:
                    assert page.locator('#call-badge').inner_text()=='Ask permission'
                    page.locator('#play').click(); ready(page)
                    assert page.evaluate("() => !document.querySelector('#reply-audio').muted")
                    report['checks']['muted_non_order_reply_can_be_replayed_unmuted']=True
                    report['checks']['natural_named_identity_confirmation']=True
                record(page,voice,'yes',keyboard=True); ready(page)
                record(page,voice,'Send 10 pieces P001'); ready(page)
                assert '₹1,760.00' in page.locator('#total').inner_text()
                report['checks']['real_worklet_pcm_upload_and_grounded_draft']=True
                page.locator('#stop').click(); ready(page)
                if args.stage>=9:
                    for alteration in ['currentTime = 1','muted = true']:
                        record(page,voice,'summary')
                        page.evaluate('alteration => { const el = document.querySelector("#reply-audio"); if (alteration.startsWith("currentTime")) el.currentTime = 1; else el.muted = true; }',alteration)
                        ready(page)
                        assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
                        assert page.locator('#call-badge').inner_text()=='Conversation in progress'
                    report['checks']['skipped_or_muted_readback_does_not_unlock_confirmation']=True
                record(page,voice,'summary')
                assert page.locator('#call-badge').inner_text()=='Readback in progress'
                assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
                # Interrupt an actual media element before its natural end.
                record(page,voice,'yes',interrupt=True); ready(page)
                page.wait_for_timeout(2100)
                assert scalar(controller,'SELECT COUNT(*) FROM orders')==0
                report['checks']['hold_to_interrupt_stops_before_new_capture']=True
                record(page,voice,'Change P001 to 15 pieces'); ready(page)
                record(page,voice,'summary'); ready(page)
                page.wait_for_function("() => document.querySelector('#call-badge').textContent === 'Awaiting confirmation'")
                record(page,voice,'yes')
                page.wait_for_function("() => document.querySelector('#outcome-title').textContent === 'Order captured'")
                assert scalar(controller,'SELECT total_paise FROM orders')==264000
                assert scalar(controller,'SELECT COUNT(*) FROM orders')==1
                report['checks']['natural_end_gates_fresh_confirmation_and_corrected_order']=True
                page.screenshot(path=str(results/f'stage{args.stage}_confirmed.png'),full_page=True)
                page.locator('#end').click()
                page.wait_for_function("() => !document.querySelector('#start').disabled")
                if args.stage>=9:
                    page.locator('.overflow-menu > summary').click()
                    page.locator('#diagnostics-open').click()
                    with page.expect_download() as downloaded:
                        page.locator('#download-review').click()
                    review = json.loads(Path(downloaded.value.path()).read_text(encoding='utf-8'))
                    page.locator('[data-close="diagnostics-dialog"]').click()
                    assert any(item.get('code')=='ORDER_CAPTURED' for item in review['entries'])
                    assert review['first_audio']['samples'] >= 4
                    assert review['first_audio']['p50_seconds'] >= 0
                    assert review['human_voice_validated'] is False
                    def keys(value):
                        if isinstance(value,dict):
                            return set(value).union(*(keys(item) for item in value.values()))
                        if isinstance(value,list):
                            return set().union(*(keys(item) for item in value))
                        return set()
                    assert not keys(review).intersection({'token','session_id','audio_id','summary','account_token'})
                    report['checks']['call_review_download_has_transcript_timings_without_capabilities']=True
                if args.stage>=9:
                    page.locator('#contact').select_option('TEST-0042')
                    page.locator('#start').click(); ready(page)
                    record(page,voice,'Hello, yes, I am from biology provision.'); ready(page)
                    assert page.locator('#call-badge').inner_text()=='Verify identity'
                    assert 'Balaji Provisions' in page.locator('.bubble').last.inner_text()
                    assert 'That sounded like' in page.locator('.bubble').last.inner_text()
                    assert 'say yes' in page.locator('.bubble').last.inner_text()
                    page.screenshot(path=str(results/'stage9_identity_clarification.png'),full_page=True)
                    report['checks']['misheard_shop_gets_explicit_scoped_identity_clarification']=True
                    record(page,voice,'Yes, I am from Balaji Provision.'); ready(page)
                    assert page.locator('#call-badge').inner_text()=='Ask permission'
                    record(page,voice,'Yes, you can continue.'); ready(page)
                    assert page.locator('#call-badge').inner_text()=='Conversation in progress'
                    assert scalar(controller,'SELECT COUNT(*) FROM orders')==1
                    report['checks']['balaji_screenshot_identity_then_separate_permission']=True
                    page.locator('#end').click()
                    page.wait_for_function("() => !document.querySelector('#start').disabled")
                    page.locator('#start').click(); ready(page)
                    record(page,voice,'Hello, yes, I am from Balaajee Provision.'); ready(page)
                    assert page.locator('#call-badge').inner_text()=='Ask permission'
                    report['checks']['phonetic_shop_name_leeway_without_account_switch']=True
                    page.locator('#end').click()
                    page.wait_for_function("() => !document.querySelector('#start').disabled")
                    page.locator('#contact').select_option('TEST-0063')
                blocked = context.new_page()
                blocked.add_init_script("""(() => {
                    const original = HTMLMediaElement.prototype.play;
                    let first = true;
                    HTMLMediaElement.prototype.play = function() {
                        if (first) { first=false; return Promise.reject(new DOMException('Test autoplay block','NotAllowedError')); }
                        return original.call(this);
                    };
                })();""")
                blocked.goto(url)
                blocked.locator('#start').click()
                blocked.locator('#play').wait_for(state='visible')
                blocked.locator('#play').click(); ready(blocked)
                blocked.locator('#end').click()
                blocked.wait_for_function("() => !document.querySelector('#start').disabled")
                blocked.close()
                report['checks']['autoplay_block_requires_play_button']=True
                # A denied request is surfaced without sending a fabricated turn.
                page.evaluate("() => { navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('Test denial', 'NotAllowedError'); }; }")
                page.locator('#start').click(); ready(page)
                before = scalar(controller,'SELECT COUNT(*) FROM conversation_turns')
                page.locator('#record').hover(); page.mouse.down()
                page.wait_for_function("() => document.querySelector('#notice').textContent.includes('permission was denied')")
                page.mouse.up()
                assert scalar(controller,'SELECT COUNT(*) FROM conversation_turns')==before
                report['checks']['microphone_denial_fails_without_turn']=True
                page.locator('#end').click(); page.wait_for_function("() => !document.querySelector('#start').disabled")
                page.set_viewport_size({'width':390,'height':844})
                page.screenshot(path=str(results/f'stage{args.stage}_mobile.png'),full_page=True)
                assert page.evaluate('() => document.documentElement.scrollWidth <= innerWidth')
                report['checks']['mobile_layout_without_horizontal_overflow']=True
                assert not report['console_errors'],report['console_errors']
                assert not report['external_requests'],report['external_requests']
                report['checks']['no_page_errors_or_external_requests']=True
                context.close(); browser.close()
        report['passed']=all(report['checks'].values()) and len(report['checks'])>=6
    except Exception as exc:
        report['passed']=False; report['error']=f'{type(exc).__name__}: {exc}'
        raise
    finally:
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
