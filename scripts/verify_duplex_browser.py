"""One real Edge hands-free journey; synthetic mic/STT and scripted agent only."""
import asyncio
import base64
import json
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from playwright.sync_api import sync_playwright
from app.settings import load_settings
from app.web import create_app
from scripts.chat import make_controller
from scripts.verify_browser import server,scalar
from tests.test_agent import ScriptAgent,call
from tests.web_helpers import ScriptVoice


class FakeRealtime:
    lines=deque()
    def __init__(self,*args):
        self.queue=asyncio.Queue(); self.sent_seconds=0; self.billed_seconds=None; self.index=-1; self.partial=False
    @asynccontextmanager
    async def open(self): yield self
    async def send(self,event,pcm=None):
        if event=='speech_start': self.index+=1; self.partial=False
        if pcm:
            self.sent_seconds+=len(pcm)/32000
            if not self.partial and self.lines:
                self.partial=True
                await self.queue.put({'event':'transcript.partial','utterance_idx':self.index,'text':self.lines[0][:14]})
        if event=='speech_end':
            text=self.lines.popleft()
            value={'event':'transcript.final','utterance_idx':self.index,'text':text,'language':'en-IN','language_confidence':.9}
            await self.queue.put(value); await self.queue.put(value)  # Deliberate duplicate.
    async def events(self):
        while True: yield await self.queue.get()


class BlockingAgent(ScriptAgent):
    def __init__(self):
        super().__init__(); self.block=False; self.entered=Event(); self.release=Event()
    def generate(self,*args):
        result=super().generate(*args)
        if self.block:
            self.block=False; self.entered.set()
            if not self.release.wait(12): raise RuntimeError('Offline barrier not released')
        return result


MIC_SCRIPT="""navigator.mediaDevices.getUserMedia=async()=>{
 const context=new AudioContext(); await context.resume();
 let source=context.createBufferSource(); const gain=context.createGain(),destination=context.createMediaStreamDestination();
 const bytes=Uint8Array.from(atob('__SPEECH_FIXTURE__'),v=>v.charCodeAt(0));
 source.buffer=await context.decodeAudioData(bytes.buffer); source.loop=true;
 gain.gain.value=0; source.connect(gain).connect(destination); source.start();
 const speechBuffer=source.buffer;
 window.__testMic={gain,stream:destination.stream,context,speak:()=>{
   source.stop();source=context.createBufferSource();source.buffer=speechBuffer;source.loop=true;
   source.connect(gain);source.start();gain.gain.value=1;
 }}; return destination.stream;
};""".replace('__SPEECH_FIXTURE__',base64.b64encode((Path(__file__).resolve().parents[1]/'tests/fixtures/speech-gate-yes.wav').read_bytes()).decode())


def main():
    settings,root=load_settings(); settings.tts_enabled=False; settings.duplex.enabled=True
    import sys
    if '--optimize' in sys.argv:
        for key in ('compact_context','tool_subsets','cart_batch','cart_ack'): setattr(settings.latency,key,True)
    report={'scope':'Actual Edge continuous AudioWorklet and WebSocket; synthetic microphone, fake realtime STT and scripted actor/verifier. Not human speech or live provider acceptance.',
        'paid_api_requests':0,'human_voice_validated':False,'checks':{},'console_errors':[]}
    try:
        with TemporaryDirectory(prefix='duplex_browser_',dir=root/'runtime') as folder:
            c=make_controller(settings,root,Path(folder)/'browser.sqlite3','rules',scheduled=True)
            m=BlockingAgent(); c.interpreter=m; voice=ScriptVoice(); voice.fail_tts=True
            app=create_app(settings=settings,root=root,controller=c,voice=voice,realtime_factory=FakeRealtime)
            with server(app) as url,sync_playwright() as p:
                browser=p.chromium.launch(channel='msedge',headless=True,args=['--use-fake-ui-for-media-stream','--autoplay-policy=no-user-gesture-required'])
                context=browser.new_context(permissions=['microphone'],viewport={'width':1440,'height':1100},accept_downloads=True)
                context.add_init_script(MIC_SCRIPT)
                page=context.new_page(); page.on('pageerror',lambda e:report['console_errors'].append(str(e)))
                page.goto(url); page.wait_for_function("() => !document.querySelector('#start').disabled")
                page.locator('#language').select_option('English'); page.locator('#contact').select_option('TEST-0063')
                page.locator('#voice-mode').select_option('hands-free'); page.locator('#start').click()
                page.wait_for_function("() => document.querySelector('#mic-status').textContent === 'Listening'")
                page.evaluate("() => {window.savedDuplexStream=window.__testMic.stream;window.savedDuplexAudio=document.querySelector('#reply-audio');}")
                for name in ['queue','ledger','system','desk']:
                    if name=='system':page.locator('.overflow-menu > summary').click()
                    page.locator(f'.nav-item[data-page="{name}"]').click()
                    assert page.evaluate("() => window.__testMic.stream===window.savedDuplexStream && window.savedDuplexStream.getAudioTracks()[0].readyState==='live' && window.savedDuplexAudio===document.querySelector('#reply-audio')")
                    assert page.locator('#conversation').is_visible() and page.locator('#mute').is_visible()
                report['checks']['navigation_keeps_duplex_stream_player_and_controls']=True
                def speak(text,*steps,wait=True):
                    previous=page.locator('.bubble.retailer').count(); replies=page.locator('.bubble:not(.retailer)').count()
                    FakeRealtime.lines.append(text); m.queue=list(steps)
                    page.evaluate('window.__testMic.speak()')
                    page.wait_for_function("() => document.querySelector('#voice-level').style.getPropertyValue('--voice-level') > .2")
                    page.wait_for_timeout(600)  # Actual spoken fixture, not a race synchronization.
                    page.evaluate('window.__testMic.gain.gain.value=0')
                    page.wait_for_function('(n)=>document.querySelectorAll(".bubble.retailer").length > n',arg=previous)
                    if wait: page.wait_for_function('(n)=>document.querySelectorAll(".bubble:not(.retailer)").length > n',arg=replies)
                speak('Yes, this is Mahalaxmi Mart.',[call('update_call_access',identity='confirmed')],'May we discuss products now?')
                speak('Yes, please continue.',[call('update_call_access',permission='granted')],'What do you need?')
                speak('Ten Parachute Coconut Oil 500 ml bottles and five Saffola Gold 1 litre packs.',[
                    call('edit_cart',product='P001',operation='set',quantity=10,evidence='Ten Parachute Coconut Oil 500 ml bottles',quantity_expression='Ten'),
                    call('edit_cart',product='P006',operation='set',quantity=5,evidence='five Saffola Gold 1 litre packs',quantity_expression='five')],'Both items are in your draft.')
                speak('Show the full order review.',[call('prepare_order_summary')])
                page.wait_for_function("() => document.querySelector('#call-badge').textContent === 'Awaiting confirmation'")
                speak('Wait, make Parachute Coconut Oil 500 ml fifteen bottles.',[call('edit_cart',product='P001',operation='set',quantity=15,
                    evidence='Parachute Coconut Oil 500 ml fifteen bottles',quantity_expression='fifteen')])
                page.wait_for_function("() => document.querySelector('#call-badge').textContent === 'Awaiting confirmation'")
                assert '3,480' in page.locator('#total').inner_text()
                report['checks']['hands_free_multi_item_correction_and_fresh_display_review']=True
                speak('Please ask a representative about a discount.',[call('escalate',kind='commercial_request')],'The simulated request is recorded; no discount is approved.')
                assert 'TKT-' in page.locator('#outcome-detail').inner_text()
                speak('Customers here say cheaper brands sell more.',[call('record_insight')],'Your reported feedback is noted.')
                speak('अब हिंदी में बात करें।',[call('set_language',language='Hindi')])
                page.wait_for_function("() => document.querySelector('#language-badge').textContent === 'Hindi'")
                speak('पूरा ऑर्डर फिर से दिखाइए।',[call('prepare_order_summary')])
                page.wait_for_function("() => document.querySelector('#call-badge').textContent === 'Awaiting confirmation'")
                speak('हाँ, इसी दिखाए गए ऑर्डर को मौजूदा कीमत पर दर्ज करें।',[call('confirm_order',assent='affirmative')])
                assert scalar(c,'SELECT COUNT(*) FROM orders')==1
                assert 'TKT-' in page.locator('#outcome-detail').inner_text() and 'INS-' in page.locator('#outcome-detail').inner_text()
                report['checks']['ticket_insight_hindi_switch_capture_and_receipt_once']=True
                page.screenshot(path=str(root/'results/duplex_desk.png'),full_page=True)
                # Capture a second utterance while the first model request is blocked.
                m.block=True
                speak('What is my recorded order reference?',[call('get_order_receipt')],wait=False)
                assert m.entered.wait(5)
                speak('Please tell me the recorded order total.',[call('get_order_receipt')],'Your recorded total is INR 3480.00.',wait=False)
                m.release.set()
                page.wait_for_function("() => document.querySelector('#conversation').textContent.includes('Your recorded total is INR 3480.00.')")
                assert scalar(c,'SELECT COUNT(*) FROM orders')==1
                report['checks']['microphone_stays_live_during_processing_and_cancelled_work_reconciles']=True
                page.locator('#mute').click()
                page.wait_for_function("() => window.__testMic.stream.getTracks().every(t=>t.readyState==='ended')")
                page.locator('#mute').click()
                page.wait_for_function("() => document.querySelector('#mic-status').textContent === 'Listening'")
                report['checks']['mute_releases_tracks_and_unmute_reopens_microphone']=True
                page.locator('#end').click()
                page.wait_for_function("() => !document.querySelector('body').classList.contains('hands-free')")
                page.locator('.overflow-menu > summary').click()
                page.locator('#diagnostics-open').click()
                with page.expect_download() as download: page.locator('#download-review').click()
                data=json.loads(Path(download.value.path()).read_text(encoding='utf-8'))
                page.locator('[data-close="diagnostics-dialog"]').click()
                assert any(e['type']=='partial' for e in data['duplex_events'])
                assert any(e['type']=='turn_cancelled' for e in data['duplex_events'])
                assert data['entries'][-1]['termination_reason']=='ended'
                assert data['submitted_speech_usage']['submitted_realtime_stt_seconds']>0
                assert len([e for e in data['duplex_events'] if e['type']=='final'])==12
                for key in ('"token":','"account_token":','"token_hash":','"api_key":'):
                    assert key not in json.dumps(data).lower()
                report['checks']['partial_final_delivery_cancellation_and_usage_export']=True
                # Fallback mode still starts and records using the original protocol.
                page.wait_for_function("() => !document.querySelector('#start').disabled")
                page.locator('#voice-mode').select_option('push-to-talk'); page.locator('#contact').select_option('TEST-0059')
                page.locator('#start').click(); page.wait_for_function("() => !document.querySelector('#record').disabled")
                page.locator('#end').click(); page.wait_for_function("() => document.querySelector('#activity').textContent==='Call ended'")
                report['checks']['push_to_talk_fallback_still_available']=True
                # Actual media playback using a locally generated WAV, no TTS service.
                page.evaluate("""async()=>{
                  const {HandsFreeCall}=await import('/static/duplex.js');
                  const trace=[],probe=new HandsFreeCall({review:()=>({event:(t,v)=>trace.push({type:t,...v})}),notice:()=>{},finished:()=>{}});
                  Object.assign(probe,{active:true,options:{barge_ms:240,silence_ms:600,grace_ms:180,max_utterance_ms:30000},
                    muted:false,degraded:false,ending:false,agent:'idle',nodes:new Map(),reviews:new Map(),completed:new Set(),
                    cancelledResponses:new Set(),pendingAudioComplete:new Set(),endTimes:new Map(),seq:0});
                  probe.socket={bufferedAmount:0,send:()=>{}}; probe.send=e=>trace.push(e); probe.resetVad();
                  const pcm=new ArrayBuffer(44+24000*2*3),view=new DataView(pcm);
                  const str=(i,s)=>[...s].forEach((c,j)=>view.setUint8(i+j,c.charCodeAt(0)));
                  str(0,'RIFF'); view.setUint32(4,pcm.byteLength-8,true); str(8,'WAVE'); str(12,'fmt '); view.setUint32(16,16,true);
                  view.setUint16(20,1,true); view.setUint16(22,1,true); view.setUint32(24,24000,true); view.setUint32(28,48000,true);
                  view.setUint16(32,2,true); view.setUint16(34,16,true); str(36,'data'); view.setUint32(40,pcm.byteLength-44,true);
                  for(let i=0;i<24000*3;i++) view.setInt16(44+i*2,Math.sin(i*2*Math.PI*220/24000)*2000,true);
                  const url=URL.createObjectURL(new Blob([pcm],{type:'audio/wav'}));
                  probe.lastResponse={response_id:'a'.repeat(32),generation:0,audio_url:url,response:{code:'CONVERSATION'}};
                  window.__duplexProbe=probe; window.__duplexTrace=trace; probe.play();
                }""")
                page.wait_for_function('()=>window.__duplexProbe.playing===true')
                page.evaluate("()=>{for(let i=0;i<13;i++)window.__duplexProbe.frame(new Int16Array(320).fill(3000),.09,{speech:true,echo:false});}")
                assert page.evaluate("()=>document.querySelector('#reply-audio').paused && !window.__duplexProbe.playing")
                timings=page.evaluate("()=>window.__duplexTrace.filter(e=>e.type==='interruption').map(e=>e.local_stop_ms)")
                assert timings and max(timings)<150
                report['checks']['actual_local_playback_barge_in_under_150ms']=True
                report['local_playback_stop_ms']=max(timings)
                paused=page.evaluate("""()=>{
                  const probe=window.__duplexProbe,trace=window.__duplexTrace; probe.playing=false; probe.resetVad(); trace.length=0;
                  // Controller timing is isolated here; the real local VAD and
                  // real spoken fixture are checked by verify_speech_gate.
                  const feed=(n,rms)=>{for(let i=0;i<n;i++)probe.frame(new Int16Array(320).fill(rms?3000:0),rms,{speech:rms>=.006,echo:false})};
                  feed(13,.09); feed(30,0); feed(10,.09); feed(39,0);
                  const starts=trace.filter(e=>e.type==='speech_start').length,ends=trace.filter(e=>e.type==='speech_end').length;
                  probe.resetVad(); trace.length=0; probe.playing=true; feed(100,.003);
                  return {starts,ends,noise_started:trace.some(e=>e.type==='speech_start')};
                }""")
                assert paused=={'starts':1,'ends':1,'noise_started':False}
                report['checks']['pause_resume_merges_once_and_low_energy_noise_does_not_interrupt']=True
                # Run the exact worklet resampler across 128-sample blocks at both rates.
                resampled=page.evaluate("""async()=>{
                  const output=[];
                  window.AudioWorkletProcessor=class{constructor(){this.port={postMessage:d=>output.push(d.pcm)}}};
                  window.registerProcessor=(name,type)=>{window.__Processor=type};
                  await import('/static/duplex-worklet.js'); const results=[];
                  for(const rate of [44100,48000]) {
                    window.sampleRate=rate; output.length=0; const processor=new window.__Processor();
                    for(let offset=0;offset<rate;offset+=128) processor.process([[new Float32Array(Math.min(128,rate-offset)).fill(.25)]],[ [new Float32Array(128)] ]);
                    results.push({rate,frames:output.length,valid:output.every(f=>f.length===320 && f.every(v=>v===8192))});
                  } return results;
                }""")
                assert all(row['frames']==50 and row['valid'] for row in resampled)
                report['checks']['stateful_44100_and_48000_resampling_to_20ms_pcm16']=True
                assert not report['console_errors']
                context.close(); browser.close()
            m.client.close()
        report['passed']=True
    except Exception as exc:
        report.update(passed=False,error=f'{type(exc).__name__}: {exc}'); raise
    finally:
        (root/'results/duplex_browser.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(report,indent=2))


if __name__=='__main__': main()
