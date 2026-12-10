"""Local Edge noise/echo/short-speech checks; no models or speech APIs."""
import base64
import json
from pathlib import Path

from playwright.sync_api import sync_playwright
from starlette.applications import Starlette
from starlette.responses import HTMLResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from scripts.verify_browser import server


def main():
    root=Path(__file__).resolve().parents[1]
    audio=base64.b64encode((root/'tests/fixtures/speech-gate-yes.wav').read_bytes()).decode()
    app=Starlette(routes=[Route('/',lambda request:HTMLResponse('<audio id="reply-audio"></audio>',
        headers={'Content-Security-Policy':"default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; media-src 'self' blob:"})),
        Mount('/static',StaticFiles(directory=root/'app/static'))])
    with server(app) as url,sync_playwright() as p:
        browser=p.chromium.launch(channel='msedge',headless=True,args=['--autoplay-policy=no-user-gesture-required'])
        page=browser.new_page(); page.goto(url)
        result=page.evaluate("""async(encoded)=>{
          const {SpeechGate}=await import('/static/speech-gate.js');
          const {HandsFreeCall}=await import('/static/duplex.js');
          const data=Uint8Array.from(atob(encoded),v=>v.charCodeAt(0));
          const context=new AudioContext(),buffer=await context.decodeAudioData(data.buffer.slice(0));
          const offline=new OfflineAudioContext(1,Math.ceil(buffer.duration*16000),16000);
          const source=offline.createBufferSource();source.buffer=buffer;source.connect(offline.destination);source.start();
          const floats=(await offline.startRendering()).getChannelData(0);
          const speech=Int16Array.from(floats,v=>Math.round(v*32767));
          const zeros=new Int16Array(320),checks={},trace=[];
          let random=12345;
          const noise=(level)=>Int16Array.from({length:320},()=>{random=(1664525*random+1013904223)>>>0;return ((random/4294967296)*2-1)*level;});
          const measure=pcm=>Math.sqrt(pcm.reduce((n,v)=>n+(v/32768)**2,0)/320);
          const probe=new HandsFreeCall({review:()=>({event:()=>{}})});
          const audio=document.querySelector('audio');
          probe.$=id=>id==='reply-audio'?audio:{style:{setProperty:()=>{}}};
          Object.assign(probe,{active:true,options:{barge_ms:240,silence_ms:600,grace_ms:180,max_utterance_ms:30000},
            socket:{bufferedAmount:0,send:()=>{}},endTimes:new Map(),agent:'thinking',seq:0});
          probe.send=e=>trace.push(e);probe.controls=()=>{};
          probe.interrupt=()=>{trace.push({type:'interruption'});probe.playing=false;probe.restoreDuck();};
          async function run(frames,playing=false) {
            const gate=await SpeechGate.open();probe.resetVad();probe.playing=playing;trace.length=0;
            for(let i=0;i<30;i++)probe.frame(zeros,0,gate.classify(zeros));
            let detected=0,echo=0;
            for(const [pcm,reference] of frames) {const d=gate.classify(pcm,reference);detected+=d.speech;echo+=d.echo;probe.frame(pcm,measure(pcm),d);}
            for(let i=0;i<45;i++)probe.frame(zeros,0,gate.classify(zeros));
            const stats={starts:trace.filter(e=>e.type==='speech_start').length,ends:trace.filter(e=>e.type==='speech_end').length,
              interruptions:trace.filter(e=>e.type==='interruption').length,detected,echo};gate.close();return stats;
          }
          const frames=[];for(let i=0;i<speech.length;i+=320){const f=new Int16Array(320);f.set(speech.subarray(i,i+320));frames.push([f,zeros]);}
          const quiet=await run(Array.from({length:150},()=>[noise(80),zeros]));
          checks.room_noise_does_not_open_stt=quiet.starts===0 && quiet.interruptions===0;
          const click=await run([[noise(12000),zeros],...Array.from({length:80},()=>[zeros,zeros])]);
          checks.single_loud_click_does_not_cancel_reply=click.starts===0 && click.interruptions===0;
          const spoken=await run(frames);
          checks.short_spoken_yes_is_accepted=spoken.starts===1 && spoken.ends===1;
          const echoed=await run(frames.map((f,i)=>[i>=4?Int16Array.from(frames[i-4][0],v=>v*.65):zeros,f[0]]),true);
          checks.delayed_assistant_echo_does_not_open_stt=echoed.starts===0 && echoed.interruptions===0 && echoed.echo>0;
          const interrupted=await run(frames,true);
          checks.real_short_reply_can_interrupt_tts=interrupted.starts===1 && interrupted.interruptions===1;
          const originalSilence=probe.options.silence_ms,originalGrace=probe.options.grace_ms;
          probe.options.silence_ms=1200;probe.options.grace_ms=200;
          const pausedList=await run([...frames.slice(0,28),...Array.from({length:50},()=>[zeros,zeros]),
            ...frames,...Array.from({length:70},()=>[zeros,zeros])]);
          checks.one_second_pause_keeps_list_and_continuation_in_one_turn=pausedList.starts===1 && pausedList.ends===1;
          probe.options.silence_ms=originalSilence;probe.options.grace_ms=originalGrace;
          const quietFrames=frames.map(([pcm,ref])=>[Int16Array.from(pcm,v=>v*.12),ref]);
          const quietReply=await run(quietFrames,true);
          checks.quiet_short_reply_can_interrupt_tts=quietReply.starts===1 && quietReply.interruptions===1;
          // Verify genuine independent speech is not classified as echo during double-talk.
          const overlap=await run(frames.map((f,i)=>{
            const ref=frames[(i+17)%frames.length][0];
            return [Int16Array.from(f[0],(v,j)=>v+(i>=4?frames[(i-4+17)%frames.length][0][j]*.12:0)),ref];
          }),true);
          checks.independent_reply_during_playback_is_accepted=overlap.starts===1 && overlap.interruptions===1;
          await context.close();
          // Exercise the actual speaker-reference graph and its mute/retry
          // lifecycle; classification above deliberately isolates acoustic cases.
          const {ContinuousRecorder}=await import('/static/audio.js');
          const micContext=new AudioContext(),gain=micContext.createGain();
          let micSource=micContext.createBufferSource();micSource.buffer=buffer;micSource.loop=true;
          const destination=micContext.createMediaStreamDestination();gain.gain.value=0;
          micSource.connect(gain).connect(destination);micSource.start();await micContext.resume();
          navigator.mediaDevices.getUserMedia=async()=>destination.stream.clone();
          let heardReference=false,consume=()=>{};
          async function capture() {
            const recorder=new ContinuousRecorder((...args)=>consume(...args),error=>{throw error || new Error('Mic failed');});
            await recorder.open();const classify=recorder.gate.classify.bind(recorder.gate);
            recorder.gate.classify=(pcm,reference)=>{if(reference.some(v=>Math.abs(v)>100))heardReference=true;return classify(pcm,reference);};
            return recorder;
          }
          const recorder=await capture();
          const tone=data.slice(),view=new DataView(tone.buffer);
          for(let i=44;i<tone.length-1;i+=2)view.setInt16(i,Math.sin((i-44)/2*2*Math.PI*220/16000)*3000,true);
          audio.src=URL.createObjectURL(new Blob([tone],{type:'audio/wav'}));audio.loop=true;await audio.play();
          for(let i=0;i<100 && !heardReference;i++)await new Promise(resolve=>setTimeout(resolve,20));
          checks.actual_playback_is_available_to_echo_detector=heardReference;
          recorder.close();heardReference=false;
          const retry=await capture();
          for(let i=0;i<100 && !heardReference;i++)await new Promise(resolve=>setTimeout(resolve,20));
          checks.microphone_retry_keeps_playback_and_reference_alive=heardReference && !audio.paused && retry.ready;
          // Actual worklet microphone -> local VAD -> production interrupt ->
          // real media pause, using a quiet spoken reply rather than loud DC.
          Object.assign(probe,{cancelledResponses:new Set(),nodes:new Map(),reviews:new Map(),playing:true,agent:'idle',
            lastResponse:{response_id:'offline-reply',generation:0,response:{code:'CONVERSATION'}}});
          probe.resetVad();probe.interrupt=HandsFreeCall.prototype.interrupt.bind(probe);
          let firstVoice=null;
          consume=(pcm,rms,d)=>{if(firstVoice===null && d.speech && !d.echo && rms>=.002)firstVoice=performance.now();probe.frame(pcm,rms,d);};
          micSource.stop();micSource=micContext.createBufferSource();micSource.buffer=buffer;micSource.loop=true;
          micSource.connect(gain);gain.gain.value=.12;micSource.start();
          for(let i=0;i<100 && !audio.paused;i++)await new Promise(resolve=>setTimeout(resolve,20));
          const stopDelay=firstVoice===null?null:performance.now()-firstVoice;
          checks.quiet_microphone_stops_actual_playback=audio.paused && !probe.playing && trace.some(e=>e.type==='interrupt');
          checks.quiet_interruption_stops_within_350ms=stopDelay!==null && stopDelay<350;
          consume=()=>{};
          retry.close();audio.pause();audio.removeAttribute('src');audio.load();
          micSource.stop();destination.stream.getTracks().forEach(t=>t.stop());await micContext.close();
          return {checks,actual_quiet_interruption_ms:stopDelay,stats:{quiet,click,spoken,echoed,interrupted,quietReply,overlap}};
        }""",audio)
        browser.close()
    result['paid_api_requests']=0
    (root/'results/speech_gate.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
    assert all(result['checks'].values()),'Speech gate acceptance failed'


if __name__=='__main__': main()
