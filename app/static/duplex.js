import {ContinuousRecorder} from './audio.js';
import {presented,fitReply} from './presentation.js';

// Independent microphone, agent, playback and connection state; no busy mic gate.
export class HandsFreeCall {
  constructor(hooks) { this.h=hooks; this.active=false; this.generation=0; this.recorder=null; }
  $(id) { return document.getElementById(id); }
  send(event) {
    if(this.socket?.readyState!==WebSocket.OPEN) throw new Error('Call disconnected. Start a fresh call; requests are not replayed.');
    this.socket.send(JSON.stringify({v:1,...event}));
  }
  log(type,values={}) { this.h.review().event(type,values); }
  controls() {
    if(!this.active) return;
    for(const id of ['start','contact','language','call-mode','voice-mode']) this.$(id).disabled=true;
    this.$('start').hidden=true;
    this.$('record').hidden=true; this.$('mute').hidden=false; this.$('retry-mic').hidden=!this.degraded;
    this.$('stop-label').textContent='Interrupt';
    this.$('mute').disabled=this.ending; this.$('mute').textContent=this.muted?'Unmute microphone':'Mute microphone';
    for(const id of ['stop','end','opt-out']) this.$(id).disabled=this.ending;
    this.$('play').hidden=!this.lastResponse?.audio_url || this.cancelledResponses?.has(this.lastResponse.response_id) || this.ending;
    this.$('play').textContent='Replay reply';
    this.$('mic-status').textContent=this.degraded?'Microphone unavailable':this.muted?'Microphone muted':this.recorder?.ready?'Listening': 'Opening microphone';
    this.$('assistant-status').textContent=this.playing?'Assistant speaking':this.agent==='thinking'?'Thinking':this.agent==='verifying'?'Verifying': 'Assistant ready';
    this.$('phone-status').hidden=false;
    this.$('activity').textContent=this.ending?'Ending call':this.degraded?'Microphone needs attention':this.muted?'Microphone muted':this.playing?'Assistant speaking':this.agent==='verifying'?'Verifying':this.agent==='thinking'?'Thinking - microphone listening':'Listening - hands-free';
  }
  async start(message,options) {
    this.active=true; this.ending=false; this.muted=false; this.degraded=false; this.agent='idle'; this.playing=false;
    this.options=options; this.generation=0; this.interruptPending=0; this.eventIds=new Set(); this.finals=new Map(); this.responses=new Map();
    this.started=performance.now(); this.nodes=new Map(); this.reviews=new Map(); this.cancelledReviews=new Map(); this.cancellationTimes=new Map(); this.pendingAudioComplete=new Set(); this.completed=new Set(); this.cancelledResponses=new Set(); this.endTimes=new Map(); this.endpointDelays=new Map();
    this.timer=setInterval(()=>{this.$('call-duration').textContent=new Date(performance.now()-this.started).toISOString().slice(14,19);},1000);
    document.body.classList.add('hands-free'); this.$('environment-details').open=false;
    this.h.notice('Connecting hands-free. Your microphone will stay available during assistant replies.'); this.controls();
    const socket=this.socket=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/ws/duplex`);
    socket.onopen=()=>{ this.send(message); message=null; this.log('connection',{status:'connected'}); };
    socket.onmessage=({data})=>{
      try { this.receive(JSON.parse(data)); } catch(error) { this.h.notice(error.message,'error'); }
    };
    socket.onerror=()=>this.h.notice('Hands-free connection failed. End and use push-to-talk.','error');
    socket.onclose=()=>{
      if(this.active) { this.log('connection',{status:'disconnected'}); this.h.notice('Call disconnected. Recorded operations are preserved; reconnecting never replays a request.','error'); this.cleanup(); }
    };
  }
  async microphone() {
    this.recorder?.close(); this.recorder=null; this.resetVad();
    if(this.muted || this.ending || !this.active) return;
    this.degraded=false; this.seq=0;
    const recorder=this.recorder=new ContinuousRecorder((pcm,rms,detection)=>this.frame(pcm,rms,detection),error=>this.failMic(error?.message || 'Microphone disconnected. Retry it or end the call.'));
    try {
      await recorder.open();
      if(this.recorder!==recorder || this.ending || this.muted) recorder.close();
      else this.h.notice('Microphone is live. Speak naturally; use Interrupt to stop a reply or Mute to pause listening.');
      this.controls();
    }
    catch(error) { this.failMic(error.name==='NotAllowedError'?'Microphone permission was denied. Allow it in the browser, then retry.':error.message); }
  }
  restoreDuck() {
    if(this.duck) this.$('reply-audio').volume=1;
    this.duck=null;
  }
  resetVad() { this.restoreDuck(); this.pre=[]; this.utterance=null; this.onset=0; this.gap=0; this.noise=.0006; }
  frame(pcm,rms,detection) {
    if(!this.active || this.muted || this.degraded || this.ending) return;
    if(this.socket.bufferedAmount>128*1024) { this.failMic('Connection is too slow for live audio. Unfinished speech was not submitted; retry the microphone.'); return; }
    this.$('voice-level').style.setProperty('--voice-level',String(Math.min(1,rms*12)));
    // Echo is neither a new user turn nor part of an existing transcript. Send
    // silence in its place to preserve streaming timestamps and endpointing.
    const clean=detection?.echo?new Int16Array(pcm.length):pcm;
    this.pre.push(clean); if(this.pre.length>15) this.pre.shift();
    // VAD and echo rejection already distinguish speech. A separate, higher
    // playback amplitude floor was rejecting normal quiet interruptions.
    const threshold=Math.max(.002,this.noise*2);
    const voiced=Boolean(detection?.speech && !detection.echo && rms>=threshold);
    // Assistant playback must not be learned as the room's noise floor.
    if(!this.playing && !this.utterance && !detection?.speech && !detection?.echo)
      this.noise=.98*this.noise+.02*Math.min(rms,.02);
    if(voiced) { this.onset+=20; this.gap=0; } else this.gap+=20;
    if(this.gap>=120) { this.onset=0; this.restoreDuck(); }
    if(this.duck) {
      this.duck.elapsed+=20;
      if(this.duck.elapsed>60 && voiced) this.duck.confirmed+=20;
    }
    if(!this.utterance && this.playing && this.onset>=60 && !this.duck) {
      this.duck={elapsed:0,confirmed:0}; this.$('reply-audio').volume=.05;
    }
    // Require sustained speech before opening a paid STT utterance. During TTS,
    // independently confirm speech after ducking and allowing an echo tail.
    const admitted=this.playing?this.duck?.confirmed>=60:this.onset>=140;
    if(!this.utterance && admitted) {
      this.utterance={id:crypto.randomUUID(),voiced:this.onset,silence:0,frames:0,interrupted:false};
      this.send({type:'speech_start',utterance_id:this.utterance.id,pre_roll_ms:this.pre.length*20});
      this.log('speech_started',{utterance_id:this.utterance.id});
      for(const frame of this.pre) this.audioFrame(frame);
      // Playback speech has already passed a separate post-duck check. Stop
      // locally now rather than waiting for another full barge-in threshold.
      if(this.playing || (this.utterance.voiced>=this.options.barge_ms && this.agent!=='idle')) {
        this.utterance.interrupted=true; this.interrupt('speech');
      }
      return;
    }
    if(!this.utterance) return;
    this.audioFrame(clean);
    if(voiced) { this.utterance.voiced+=20; this.utterance.silence=0; } else this.utterance.silence+=20;
    if(this.utterance.voiced>=this.options.barge_ms && !this.utterance.interrupted && (this.playing || this.agent!=='idle')) {
      this.utterance.interrupted=true; this.interrupt('speech');
    }
    if(this.utterance.silence>=this.options.silence_ms+this.options.grace_ms) this.endUtterance();
    else if(this.utterance.frames*20>=this.options.max_utterance_ms)
      this.failMic('Speech exceeded the maximum request length. The unfinished utterance was not processed. Retry the microphone and use a shorter request.');
  }
  audioFrame(pcm) {
    this.send({type:'frame',utterance_id:this.utterance.id,seq:this.seq++,nbytes:pcm.byteLength});
    this.socket.send(pcm.buffer); this.utterance.frames++;
  }
  endUtterance() {
    if(!this.utterance) return;
    const endpointing=Math.min(5000,this.utterance.silence || 0);
    this.endpointDelays?.set(this.utterance.id,endpointing/1000);
    this.send({type:'speech_end',utterance_id:this.utterance.id,endpointing_ms:endpointing});
    this.log('speech_ended',{utterance_id:this.utterance.id,voiced_ms:this.utterance.voiced});
    this.endTimes.set(this.utterance.id,performance.now());
    this.utterance=null; this.onset=0; this.gap=0; this.pre=[]; this.restoreDuck();
    if(this.playing) this.$('reply-audio').volume=1;
  }
  delivery(status,response=this.lastResponse) {
    if(!response) return;
    const audio=this.$('reply-audio');
    const summary=['SUMMARY_PLAYING','CORRECTED_SUMMARY'].includes(response.response.code)?response.response.summary:null;
    this.send({type:'delivery',response_id:response.response_id,generation:response.generation,status,
      consumed_ms:Math.min(600000,Math.round((Number.isFinite(audio.currentTime)?audio.currentTime:0)*1000)),summary});
    this.log('delivery',{response_id:response.response_id,generation:response.generation,status,consumed_ms:Math.round((audio.currentTime || 0)*1000)});
    const review=this.reviews.get(response.response_id);
    if(review) review.delivery={...(review.delivery || {generated:true}),[status]:true,consumed_ms:Math.round((audio.currentTime || 0)*1000)};
  }
  stopAudio(interrupted=false) {
    const audio=this.$('reply-audio');
    if(interrupted && this.lastResponse) {
      this.cancelledResponses.add(this.lastResponse.response_id);
      try { this.delivery('interrupted'); } catch {}
      const node=this.nodes.get(this.lastResponse.response_id); if(node) node.classList.add('interrupted');
      if(this.lastReview) this.lastReview.interrupted=true;
    }
    audio.pause(); audio.removeAttribute('src'); audio.load(); audio.volume=1; this.duck=null;
    this.playing=false; this.controls();
  }
  interrupt(reason='manual') {
    const began=performance.now(); this.stopAudio(true);
    this.interruptPending=(this.interruptPending || 0)+1;
    this.log('interruption',{reason,response_id:this.lastResponse?.response_id,local_stop_ms:performance.now()-began});
    this.send({type:'interrupt',reason,response_id:this.lastResponse?.response_id || null});
  }
  play() {
    const response=this.lastResponse; if(!response?.audio_url || this.cancelledResponses.has(response.response_id)) return;
    const audio=this.$('reply-audio'); this.$('voice-output').hidden=false;
    audio.src=response.audio_url; audio.muted=false; audio.volume=1; audio.playbackRate=1;
    audio.onplaying=()=>{
      if(this.lastResponse!==response) return;
      this.playing=true; this.delivery('started',response);
      this.playedResponseId=response.response_id;
      const ended=this.endTimes.get(response.transcript?.utterance_id);
      if(ended && this.lastReview) this.lastReview.timings.first_audio_seconds=(performance.now()-ended)/1000+(this.endpointDelays.get(response.transcript?.utterance_id) || 0);
      this.controls();
    };
    audio.onended=()=>{
      if(this.lastResponse!==response) return;
      this.playing=false;
      this.completeAudio(response);
      this.controls();
    };
    audio.onseeking=()=>{ if(audio.currentTime>.05) this.interrupt(); };
    audio.onratechange=()=>{ if(audio.playbackRate!==1) this.interrupt(); };
    audio.onvolumechange=()=>{ if(audio.muted || audio.volume===0) this.interrupt(); };
    audio.play().catch(()=>{ this.h.notice('Tap Replay reply to allow assistant audio. Your microphone is still listening.','pending'); this.controls(); });
  }
  completeAudio(response) {
    const audio=this.$('reply-audio');
    if(this.completed.has(response.response_id) || this.playedResponseId!==response.response_id ||
       !audio.ended || !this.pendingAudioComplete.has(response.response_id) || audio.playbackRate!==1 || audio.muted || audio.volume!==1) return;
    this.completed.add(response.response_id); this.delivery('completed',response);
    if(this.lastReview) this.lastReview.playback_completed=true;
  }
  receive(event) {
    if(event.event_seq && this.eventIds.has(event.event_seq)) return;
    if(event.event_seq) { this.eventIds.add(event.event_seq); if(this.eventIds.size>1000) this.eventIds.delete(this.eventIds.values().next().value); }
    if(['response','snapshot','turn_cancelled','response_cancelled','ended','error','review_accepted'].includes(event.type))this.h.signal?.(event);
    if(event.speech_usage) this.h.review().usage(event.speech_usage);
    if(event.type==='microphone') {
      if(event.status==='ready') this.microphone();
      if(event.unprocessed_utterance_ids?.length) {
        this.h.notice('Microphone muted. Speech that had not finished transcription was not submitted; repeat it after unmuting.','pending');
        this.log('unprocessed_speech',{utterance_ids:event.unprocessed_utterance_ids});
      }
      this.controls(); return;
    }
    if(event.type==='agent_status') {
      if(event.timings && event.utterance_id) {
        this.cancellationTimes?.set(event.utterance_id,event.timings);
        const review=this.cancelledReviews?.get(event.utterance_id); if(review) Object.assign(review.timings,event.timings);
      }
      if(event.generation!==undefined && event.generation<this.generation) return; this.agent=event.status; this.controls(); return;
    }
    if(event.type==='transcript_partial') {
      this.$('live-caption').textContent=event.text; this.$('live-caption').hidden=!event.text;
      this.log('partial',{utterance_id:event.utterance_id,text:event.text}); return;
    }
    if(event.type==='transcript_final') {
      if(this.finals.has(event.utterance_id)) return;
      this.finals.set(event.utterance_id,event.text); this.$('live-caption').textContent=''; this.$('live-caption').hidden=true;
      this.h.bubble('Retailer',event.text,event.queued?'Accepted · hands-free':'Not processed · queue full');
      this.log('final',{utterance_id:event.utterance_id,text:event.text,queued:event.queued}); return;
    }
    if(event.type==='transcript_discarded') { this.$('live-caption').hidden=true; this.log('speech_discarded',event); return; }
    if(event.type==='response_cancelled') {
      this.interruptPending=Math.max(0,(this.interruptPending || 0)-1);
      this.generation=Math.max(this.generation,event.generation); this.stopAudio(true); this.log('cancelled',event); return;
    }
    if(event.type==='stale_event' && event.event==='interrupt') {
      this.interruptPending=Math.max(0,(this.interruptPending || 0)-1); return;
    }
    if(event.type==='response') {
      if(this.interruptPending || event.generation<this.generation) return;
      this.stopAudio(this.playing); this.generation=event.generation; this.lastResponse=event; this.agent='idle';
      this.h.response(event.response); this.h.bubble('Marico assistant',event.response.reply,event.audio_url?'Verified reply · streaming voice':'Assistant speech disabled · text reply');
      this.nodes.set(event.response_id,this.$('conversation').lastElementChild);
      this.lastReview=this.h.review().reply({...event,timings:event.timings || {}});
      const ended=this.endTimes.get(event.transcript?.utterance_id);
      this.h.replyNotice?.(event.response);
      this.reviews.set(event.response_id,this.lastReview);
      if(event.response.state==='CLOSED' && !event.response.conversation_open) {
        this.muted=true; this.recorder?.close(); this.recorder=null; this.send({type:'mute',muted:true});
      }
      this.log('response',{response_id:event.response_id,generation:event.generation,mutations:event.response.mutation_receipts || []});
      requestAnimationFrame(()=>{
        if(this.lastResponse!==event)return;
        const node=this.nodes.get(event.response_id);fitReply(node);if(!presented(node))return;
        if(ended) this.lastReview.timings.end_of_speech_to_text_display_seconds=(performance.now()-ended)/1000+(this.endpointDelays.get(event.transcript?.utterance_id) || 0);
        this.delivery('displayed',event);
      });
      if(event.audio_url) this.play(); this.controls(); return;
    }
    if(event.type==='audio_stream_complete') {
      this.pendingAudioComplete.add(event.audio_id);
      if(this.lastResponse?.response_id===event.audio_id) this.completeAudio(this.lastResponse);
      return;
    }
    if(event.type==='snapshot') { if(this.interruptPending || (event.generation!==undefined && event.generation<this.generation)) return; this.h.response(event.response); return; }
    if(event.type==='turn_cancelled') {
      this.log('turn_cancelled',{utterance_id:event.utterance_id,mutations:event.response.mutation_receipts || [],outcome:event.response.outcome?.kind});
      const review=this.h.review().reply({response:event.response,transcript:{text:this.finals.get(event.utterance_id)},
        timings:{...(event.timings || {}),...(this.cancellationTimes?.get(event.utterance_id) || {})}});
      this.cancelledReviews?.set(event.utterance_id,review); return;
    }
    if(event.type==='review_accepted') {
      this.log('review_accepted',event);
      if(event.accepted && this.lastResponse?.response_id===event.response_id)
        this.h.response({...this.lastResponse.response,state:event.state});
      return;
    }
    if(event.type==='degraded') { this.failMic(event.message,false); return; }
    if(event.type==='error') {
      this.h.review().error(event); this.h.notice(event.message,'error');
      if(['AUDIO_SEQUENCE','INVALID_FRAME','UTTERANCE_TOO_LONG'].includes(event.code)) this.failMic(event.message);
      return;
    }
    if(event.type==='ended') {
      this.log('call_ended',{unprocessed_utterance_ids:event.unprocessed_utterance_ids || []});
      this.h.response(event.response); this.h.review().end(event.response); this.cleanup(); this.socket.close(); return;
    }
  }
  failMic(message,notify=true) {
    this.recorder?.close(); this.recorder=null; this.degraded=true; this.resetVad();
    if(notify) { try { this.send({type:'mute',muted:true}); } catch {} }
    this.h.notice(message,'error'); this.controls(); this.log('degraded',{message});
  }
  mute() {
    this.muted=!this.muted;
    if(this.muted) { this.recorder?.close(); this.recorder=null; this.resetVad(); this.$('live-caption').hidden=true; }
    this.send({type:'mute',muted:this.muted}); this.controls();
  }
  retry() { this.muted=false; this.degraded=false; this.send({type:'retry_stt'}); this.controls(); }
  end(action='end') { this.ending=true; this.recorder?.close(); this.recorder=null; this.stopAudio(); this.send({type:action}); this.controls(); }
  cleanup() {
    this.recorder?.close(); this.recorder=null; this.stopAudio(); clearInterval(this.timer);
    this.active=false; this.ending=false; this.$('record').hidden=false; this.$('mute').hidden=true;
    this.$('start').hidden=false; this.$('activity').textContent='Call ended';
    this.$('stop-label').textContent='Stop';
    this.$('retry-mic').hidden=true; this.$('phone-status').hidden=true; document.body.classList.remove('hands-free');
    this.$('environment-details').open=true;
    this.h.finished();
  }
}
