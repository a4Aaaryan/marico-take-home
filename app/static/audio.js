import {SpeechGate} from './speech-gate.js';

// One playback graph per element, retained across mute/retry/calls. Recreating a
// MediaElementAudioSourceNode or closing its context would silence later replies.
const playbackGraphs=new WeakMap();
function playbackGraph(element) {
  let graph=playbackGraphs.get(element);
  if(!graph) {
    const context=new AudioContext({latencyHint:'interactive'});
    const source=context.createMediaElementSource(element);
    source.connect(context.destination); graph={context,source}; playbackGraphs.set(element,graph);
  }
  return graph;
}

// Area averaging preserves time and amplitude across 44.1/48 kHz input rates.
export function pcm16(chunks, inputRate) {
  if (!Number.isFinite(inputRate) || inputRate < 16000) throw new Error('Unsupported input sample rate.');
  const size = chunks.reduce((n, chunk) => n + chunk.length, 0);
  if (size / inputRate > 30) throw new Error('Recording exceeded 30 seconds; please repeat a shorter request.');
  const source = new Float32Array(size);
  let offset = 0;
  for (const chunk of chunks) { source.set(chunk, offset); offset += chunk.length; }
  const count = Math.floor(size * 16000 / inputRate);
  if (count < 800) throw new Error('Recording was too short. Hold the microphone button while speaking.');
  const result = new ArrayBuffer(count * 2), view = new DataView(result);
  const ratio = inputRate / 16000;
  for (let i = 0; i < count; i++) {
    const start = i * ratio, end = (i + 1) * ratio;
    let sum = 0;
    for (let j = Math.floor(start); j < Math.ceil(end); j++) {
      const sample = source[j];
      if (!Number.isFinite(sample)) throw new Error('Invalid microphone samples; please record again.');
      sum += sample * (Math.min(end, j + 1) - Math.max(start, j));
    }
    const value = Math.max(-1, Math.min(1, sum / ratio));
    view.setInt16(i * 2, Math.round(value * (value < 0 ? 32768 : 32767)), true);
  }
  return result;
}

export class Recorder {
  constructor(onUnexpectedEnd) { this.onUnexpectedEnd = onUnexpectedEnd; this.chunks = []; }
  async open() {
    this.stream = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true}, video: false});
    try {
      this.context = new AudioContext();
      await this.context.resume();
      await this.context.audioWorklet.addModule('/static/recorder-worklet.js');
      this.node = new AudioWorkletNode(this.context, 'retailer-recorder');
      this.node.port.onmessage = ({data}) => {
        if (data.type === 'samples') this.chunks.push(data.samples);
        if (data.type === 'stopped') this.resolveStop?.();
      };
      this.source = this.context.createMediaStreamSource(this.stream);
      this.source.connect(this.node).connect(this.context.destination);
      this.stream.getAudioTracks()[0].onended = () => this.onUnexpectedEnd?.();
      this.node.port.postMessage('start');
    } catch (error) { this.close(); throw error; }
  }
  async finish(discard = false) {
    try {
      if (!this.node) return null;
      await new Promise((resolve, reject) => {
        const timeout = setTimeout(() => reject(new Error('Microphone capture stopped unexpectedly. Please record again.')), 1500);
        this.resolveStop = () => { clearTimeout(timeout); resolve(); };
        this.node.port.postMessage('stop');
      });
      return discard ? null : pcm16(this.chunks, this.context.sampleRate);
    } finally { this.close(); }
  }
  close() {
    for (const track of this.stream?.getTracks() || []) { track.onended = null; track.stop(); }
    this.source?.disconnect(); this.node?.disconnect();
    this.context?.close().catch(() => {});
  }
}

export class ContinuousRecorder {
  constructor(onFrame,onEnd) { this.onFrame=onFrame; this.onEnd=onEnd; }
  async open() {
    try {
      this.gate=await SpeechGate.open();
      // AGC was raising quiet room noise into the speech threshold. Browser AEC
      // and suppression remain enabled; the local VAD provides a second gate.
      this.stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:false},video:false});
      this.graph=playbackGraph(document.getElementById('reply-audio'));
      this.context=this.graph.context; await this.context.resume();
      await this.context.audioWorklet.addModule('/static/duplex-worklet.js');
      this.node=new AudioWorkletNode(this.context,'continuous-retailer',{numberOfInputs:2,channelCount:1});
      this.node.port.onmessage=({data})=>{
        try { this.onFrame(data.pcm,data.rms,this.gate.classify(data.pcm,data.reference)); }
        catch(error) { this.onEnd?.(error); }
      };
      this.source=this.context.createMediaStreamSource(this.stream);
      this.source.connect(this.node).connect(this.context.destination);
      this.graph.source.connect(this.node,0,1);
      this.stream.getAudioTracks()[0].onended=()=>this.onEnd?.();
      this.ready=true;
    } catch(error) { this.close(); throw error; }
  }
  close() {
    this.ready=false;
    for(const track of this.stream?.getTracks() || []) { track.onended=null; track.stop(); }
    this.source?.disconnect(); this.node?.disconnect();
    if(this.graph && this.node) this.graph.source.disconnect(this.node);
    if(this.node) this.node.port.onmessage=null;
    this.gate?.close(); this.gate=null; this.node=null;
  }
}
