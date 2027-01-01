/* Le micro, dans le fil du son : un paquet en 16 bits toutes les demi-secondes, et le niveau une vingtaine de fois par seconde. */
class Capte extends AudioWorkletProcessor {
  constructor() { super(); this.size = Math.round(sampleRate / 2); this.buf = new Int16Array(this.size); this.n = this.k = this.e = 0; this.on = true; this.port.onmessage = () => { this.on = false; }; }
  process([C]) {
    if (!this.on) return false;
    for (let i = 0, L = C[0]?.length || 0; i < L; i++) {
      let v = 0; for (const c of C) v += c[i]; v /= C.length; this.e += v * v; this.buf[this.n++] = Math.max(-32768, Math.min(32767, Math.round(v * 32767)));
      if (this.n === this.size) { this.port.postMessage(this.buf, [this.buf.buffer]); this.buf = new Int16Array(this.size); this.n = 0; }
      if (++this.k > sampleRate / 22) { this.port.postMessage(Math.sqrt(this.e / this.k)); this.k = this.e = 0; }
    }
    return true;
  }
}
registerProcessor("capte", Capte);
