class RecorderProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.recording = false;
    this.buffer = new Float32Array(2048);
    this.used = 0;
    this.port.onmessage = ({data}) => {
      if (data === 'start') { this.used = 0; this.recording = true; }
      if (data === 'stop') {
        this.flush();
        this.recording = false;
        this.port.postMessage({type: 'stopped'});
      }
    };
  }
  flush() {
    if (this.used) {
      const samples = this.buffer.slice(0, this.used);
      this.port.postMessage({type: 'samples', samples}, [samples.buffer]);
      this.used = 0;
    }
  }
  process(inputs, outputs) {
    // Keep the graph live without routing microphone audio to the speakers.
    for (const channel of outputs[0] || []) channel.fill(0);
    if (this.recording && inputs[0]?.[0]) {
      for (const sample of inputs[0][0]) {
        this.buffer[this.used++] = sample;
        if (this.used === this.buffer.length) this.flush();
      }
    }
    return true;
  }
}
registerProcessor('retailer-recorder', RecorderProcessor);
