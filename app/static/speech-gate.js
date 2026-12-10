import createVAD, {VADMode, VADEvent} from './vendor/libfvad/lib/index.js';

// Runs locally, before any audio is sent to STT. No language/phrase filtering.
export class SpeechGate {
  static async open() { return new SpeechGate(new (await createVAD())(VADMode.AGGRESSIVE,16000)); }
  constructor(vad) { this.vad=vad; this.microphone=[]; this.reference=[]; }
  classify(pcm,reference=new Int16Array(320)) {
    // Low-pass/downsample both signals to 2 kHz for an inexpensive delayed
    // correlation check. The reference is the actual assistant playback audio.
    for(let offset=0;offset<320;offset+=8) {
      let mic=0,ref=0;
      for(let j=0;j<8;j++) { mic+=pcm[offset+j]; ref+=reference[offset+j]; }
      this.microphone.push(mic/8); this.reference.push(ref/8);
    }
    this.microphone=this.microphone.slice(-120); // 60 ms microphone window
    this.reference=this.reference.slice(-1120); // up to 500 ms acoustic delay
    let echo=false;
    if(this.microphone.length===120) {
      const mic=this.microphone,ref=this.reference,n=mic.length;
      const mean=mic.reduce((a,b)=>a+b,0)/n;
      const power=mic.reduce((a,b)=>a+(b-mean)**2,0);
      if(power>n*16) {
        for(let start=ref.length-n;start>=0;start--) {
          let cross=0,energy=0,sum=0;
          for(let i=0;i<n;i++) { const value=ref[start+i]; cross+=(mic[i]-mean)*value; energy+=value*value; sum+=value; }
          energy-=sum*sum/n;
          if(energy>n*16 && cross*cross>.64*power*energy) { echo=true; break; }
        }
      }
    }
    const result=this.vad.processFrame(pcm);
    if(result===VADEvent.ERROR) throw new Error('Local speech detection failed. Retry the microphone or use push-to-talk.');
    return {speech:result===VADEvent.VOICE,echo};
  }
  close() { this.vad.destroy(); }
}
