// Stateful area resampling: fractional sample position survives every render block.
class ContinuousProcessor extends AudioWorkletProcessor {
  constructor() {
    super(); this.ratio=sampleRate/16000; this.left=this.ratio; this.area=0;
    this.frame=new Int16Array(320); this.used=0; this.power=0;
  }
  process(inputs,outputs) {
    for (const channel of outputs[0] || []) channel.fill(0);
    for (const sample of inputs[0]?.[0] || []) {
      let remaining=1;
      while (remaining>1e-8) {
        const weight=Math.min(remaining,this.left);
        this.area+=sample*weight; remaining-=weight; this.left-=weight;
        if (this.left<1e-8) {
          const value=Math.max(-1,Math.min(1,this.area/this.ratio));
          this.frame[this.used++]=Math.round(value*(value<0?32768:32767)); this.power+=value*value;
          this.area=0; this.left=this.ratio;
          if (this.used===320) {
            const pcm=this.frame;
            this.port.postMessage({pcm,rms:Math.sqrt(this.power/320)},[pcm.buffer]);
            this.frame=new Int16Array(320); this.used=0; this.power=0;
          }
        }
      }
    }
    return true;
  }
}
registerProcessor('continuous-retailer',ContinuousProcessor);
