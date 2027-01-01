/* Les effets des platines et la sortie, dans le fil audio. « effet » : un par voie (la couleur, avant le fader ; l'effet au temps, après). « sortie » : retient les pointes sans saturer. */
const TAU = 2 * Math.PI, clamp = (x, a, b) => (x < a ? a : x > b ? b : x), near = (a, b, k) => a + (b - a) * k;
const deckOf = (id) => globalThis.platines?.DECKS.get(id);

/* ------------------------------------------------------------------ briques */
/* Filtre à deux pôles, stable même quand on tourne le bouton vite. */
class Svf { constructor() { this.a = 0; this.b = 0; } run(x, g, k, mode) { const v0 = (x - (k + g) * this.a - this.b) / (1 + k * g + g * g), t1 = g * v0, bp = t1 + this.a; this.a = bp + t1; const t2 = g * bp, lp = t2 + this.b; this.b = lp + t2; return mode ? v0 : lp; } }
class Line { constructor(n) { this.n = 1; while (this.n < n) this.n *= 2; this.b = new Float32Array(this.n); this.i = 0; } put(x) { this.b[this.i] = x; this.i = (this.i + 1) & (this.n - 1); } at(d) { const p = this.i - d, k = Math.floor(p), f = p - k, m = this.n - 1; return this.b[k & m] * (1 - f) + this.b[(k + 1) & m] * f; } }

/* Écho calé sur le temps : il s'efface tout seul quand on le coupe. */
class Echo {
  constructor() { this.L = new Line(sampleRate * 4.2); this.R = new Line(sampleRate * 4.2); this.d = 0; this.old = 0; this.x = 1; this.h = [0, 0]; this.l = [0, 0]; this.quiet = 0; }
  run(L, R, n, s) {
    const d = clamp(s.time * sampleRate, 64, sampleRate * 4.1); if (!this.d) this.d = this.old = d; if (Math.abs(d - this.d) > this.d * 0.004 && this.x >= 1) { this.old = this.d; this.d = d; this.x = 0; } else if (this.x >= 1) this.d = d;
    const fb = 0.32 + 0.5 * s.level, dx = 1 / (0.04 * sampleRate); let top = 0;
    for (let i = 0; i < n; i++) { let a = this.L.at(this.d), b = this.R.at(this.d); if (this.x < 1) { a = near(this.L.at(this.old), a, this.x); b = near(this.R.at(this.old), b, this.x); this.x += dx; } this.h[0] += 0.02 * (a - this.h[0]); this.h[1] += 0.02 * (b - this.h[1]); this.l[0] += 0.55 * (a - this.h[0] - this.l[0]); this.l[1] += 0.55 * (b - this.h[1] - this.l[1]); const q = s.in(i), wl = this.l[0], wr = this.l[1]; this.L.put(L[i] * q + wl * fb); this.R.put(R[i] * q + wr * fb); L[i] += wl * s.wet; R[i] += wr * s.wet; const t = Math.abs(wl) + Math.abs(wr); if (t > top) top = t; } return top;
  }
}
/* Réverbération : huit échos qui se croisent, de plus en plus sourds. */
class Reverb {
  constructor() { const k = sampleRate / 44100; this.T = [1423, 1637, 1811, 2111, 2341, 2617, 2903, 3251].map((t) => Math.round(t * k)); this.D = this.T.map((t) => new Line(t + 64)); this.f = new Float32Array(8); this.v = new Float32Array(8); this.pre = new Line(sampleRate * 0.1); this.pr2 = new Line(sampleRate * 0.1); this.hp = [0, 0]; }
  run(L, R, n, s) {
    const rt = 0.9 + 4.2 * s.level * (s.size || 1), pre = 0.018 * sampleRate, damp = 0.42 - 0.2 * s.level, { D, T, f, v } = this; const g = this.g || (this.g = new Float32Array(8)); for (let k = 0; k < 8; k++) g[k] = 10 ** ((-3 * T[k]) / (rt * sampleRate)); let top = 0;
    for (let i = 0; i < n; i++) {
      const q = s.in(i); this.pre.put(L[i] * q); this.pr2.put(R[i] * q); const x = this.pre.at(pre), y = this.pr2.at(pre); let m = 0; for (let k = 0; k < 8; k++) { const o = D[k].at(T[k]); f[k] += (o - f[k]) * (1 - damp); v[k] = f[k] * g[k]; m += v[k]; } m *= 0.25; for (let k = 0; k < 8; k++) D[k].put(v[k] - m + (k & 1 ? y : x) * 0.5);
      let a = v[0] + v[2] - v[4] + v[6], b = v[1] - v[3] + v[5] + v[7]; this.hp[0] += 0.024 * (a - this.hp[0]); this.hp[1] += 0.024 * (b - this.hp[1]); a -= this.hp[0]; b -= this.hp[1]; L[i] += a * s.wet * 0.85; R[i] += b * s.wet * 0.85; const t = Math.abs(a) + Math.abs(b); if (t > top) top = t;
    } return top;
  }
}
class Flanger {
  constructor() { this.L = new Line(2048); this.R = new Line(2048); this.fl = this.fr = 0; }
  run(L, R, n, s) { for (let i = 0; i < n; i++) { const w = 0.5 - 0.5 * Math.cos(TAU * s.phase(i)), d = (0.0004 + 0.0062 * w * w) * sampleRate + 1, a = this.L.at(d), b = this.R.at(d * 1.04 + 1); this.L.put(L[i] + this.fl * 0.62); this.R.put(R[i] + this.fr * 0.62); this.fl = a; this.fr = b; const q = s.in(i) * s.level; L[i] = (L[i] + a * q) * (1 - 0.28 * q); R[i] = (R[i] + b * q) * (1 - 0.28 * q); } return 0; }
}
class Phaser {
  constructor() { this.z = new Float32Array(16); this.fl = this.fr = 0; }
  run(L, R, n, s) { const z = this.z; let a = 0; for (let i = 0; i < n; i++) { if (!(i & 15)) { const w = 0.5 - 0.5 * Math.cos(TAU * s.phase(i)), g = Math.tan(Math.PI * Math.min(0.45, (180 * 22 ** w) / sampleRate)); a = (g - 1) / (g + 1); } let x = L[i] + this.fl * 0.55, y = R[i] + this.fr * 0.55; for (let k = 0; k < 8; k++) { const u = a * x + z[k]; z[k] = x - a * u; x = u; const v = a * y + z[k + 8]; z[k + 8] = y - a * v; y = v; } this.fl = x; this.fr = y; const q = s.in(i) * s.level; L[i] = L[i] * (1 - 0.5 * q) + x * 0.5 * q; R[i] = R[i] * (1 - 0.5 * q) + y * 0.5 * q; } return 0; }
}
/* Le filtre qui s'ouvre et se ferme tout seul, au temps. */
class Sweep {
  constructor() { this.f = [new Svf(), new Svf(), new Svf(), new Svf()]; }
  run(L, R, n, s) { let g = 0; for (let i = 0; i < n; i++) { if (!(i & 15)) { const w = 0.5 + 0.5 * Math.cos(TAU * s.phase(i)); g = Math.tan(Math.PI * Math.min(0.46, (160 * 100 ** w) / sampleRate)); } const a = this.f[1].run(this.f[0].run(L[i], g, 0.75), g, 1.1), b = this.f[3].run(this.f[2].run(R[i], g, 0.75), g, 1.1), q = s.in(i) * s.level; L[i] = near(L[i], a, q); R[i] = near(R[i], b, q); } return 0; }
}
/* Hachoir : ouvert, fermé, ouvert… */
class Chop { constructor() { this.g = 1; } run(L, R, n, s) { const k = 1 - Math.exp(-1 / (0.0012 * sampleRate)); for (let i = 0; i < n; i++) { const p = s.phase(i), open = p - Math.floor(p) < 0.5 ? 1 : 0; this.g += ((s.in(i) > 0 ? 1 - s.level * (1 - open) : 1) - this.g) * k; L[i] *= this.g; R[i] *= this.g; } return 0; } }
/* Écrasé : moins de détails, moins d'échantillons. */
class Crush { constructor() { this.h = 1; this.a = this.b = 0; } run(L, R, n, s) { const step = Math.max(0.045, 1 - 0.955 * s.level ** 0.6), lv = 2 ** (14 - 10 * s.level); for (let i = 0; i < n; i++) { this.h += step; if (this.h >= 1) { this.h -= 1; this.a = Math.round(L[i] * lv) / lv; this.b = Math.round(R[i] * lv) / lv; } const q = Math.min(1, s.in(i) * s.level * 6); L[i] = near(L[i], this.a, q); R[i] = near(R[i], this.b, q); } return 0; } }
/* Bruit qui monte. */
class Noise { constructor() { this.f = [new Svf(), new Svf()]; this.r = 1; } run(L, R, n, s) { const g = Math.tan(Math.PI * Math.min(0.45, (300 * 40 ** s.level) / sampleRate)); for (let i = 0; i < n; i++) { this.r = (Math.imul(this.r, 1103515245) + 12345) | 0; const w = (this.r / 2147483648) * s.level * s.level * 0.32 * s.in(i); L[i] += this.f[0].run(w, g, 0.5, 1); R[i] += this.f[1].run(-w, g, 0.5, 1); } return 0; } }
const KINDS = { echo: Echo, reverb: Reverb, flanger: Flanger, phaser: Phaser, filtre: Sweep, hachoir: Chop, crush: Crush, bruit: Noise }, TAILS = new Set(["echo", "reverb"]);

/* Un effet en marche : ce qu'on lui demande, en douceur. */
class Slot {
  constructor(kind) { this.kind = kind; this.fx = new KINDS[kind](); this.on = false; this.gate = 0; this.level = 0.5; this.goal = 0.5; this.wet = 0; this.time = 0.35; this.beats = 1; this.calm = 0; this.free = 0; this.in = (i) => near(this.g0, this.g1, i / 128); this.phase = (i) => this.p0 + i * this.dp; }
  run(L, R, n, deck) {
    this.level = near(this.level, this.goal, 0.12); this.g0 = this.gate; this.g1 = this.gate = this.on ? Math.min(1, this.gate + n / (0.006 * sampleRate)) : Math.max(0, this.gate - n / (0.008 * sampleRate)); this.wet = this.level ** 0.8 * 0.95; const g = deck?.grid, live = g && deck.playing, per = g ? 60 / (g.bpm * Math.max(0.2, Math.abs(deck.follow || deck.tempo))) : 0.5; this.time = per * this.beats;
    if (live) { this.p0 = deck.b0 / this.beats; this.dp = Math.sign(deck.v || 1) / (this.time * sampleRate); } else { this.dp = 1 / (this.time * sampleRate); this.free += this.dp * n; this.p0 = this.free; }
    if (!this.on && !this.gate) { if (!TAILS.has(this.kind)) return false; if (this.calm > 60) return false; } const top = this.fx.run(L, R, n, this); this.calm = this.on || top > 2e-4 ? 0 : this.calm + 1; return true;
  }
}
/* La voie : le bouton de couleur (filtre, et ce qui l'accompagne) ou l'effet au temps. */
class Fx extends AudioWorkletProcessor {
  constructor(o) {
    super(); this.id = o?.processorOptions?.id; this.slots = new Map(); this.dead = false; this.x = this.goal = 0; this.f = Array.from({ length: 4 }, () => new Svf()); this.mix = 0; this.mode = ""; this.with = null;
    this.port.onmessage = ({ data: [c, a, b] }) => {
      if (c === "set") { const s = this.slot(a); if (b.on != null) s.on = b.on; if (b.level != null) s.goal = b.level; if (b.beats) s.beats = b.beats; if (b.on) for (const [k, z] of this.slots) if (k !== a && b.alone) z.on = false; }
      else if (c === "knob") this.goal = clamp(a, -1, 1); else if (c === "with") { this.with = a; for (const [, s] of this.slots) s.on = false; } else if (c === "off") for (const [, s] of this.slots) s.on = false; else if (c === "end") this.dead = true;
    };
  }
  slot(k) { let s = this.slots.get(k); if (!s) this.slots.set(k, (s = new Slot(k))); return s; }
  process([src], [out]) {
    if (this.dead) return false; const L = out[0], R = out[1], n = L.length; if (src.length) { L.set(src[0]); R.set(src[1] || src[0]); } const deck = deckOf(this.id);
    this.x = near(this.x, this.goal, 0.2); if (Math.abs(this.x - this.goal) < 1e-4) this.x = this.goal; const a = Math.abs(this.x), want = clamp((a - 0.03) / 0.05, 0, 1);
    if (this.with) { const w = this.with[this.x < 0 ? 0 : 1], o = this.with[this.x < 0 ? 1 : 0]; if (w) { const s = this.slot(w.k); s.on = a > 0.06; s.goal = clamp((a - 0.05) * (w.gain || 0.8), 0, 1); s.beats = w.beats || 0.5; } if (o && (!w || o.k !== w.k)) this.slot(o.k).on = false; }
    if (want > 0 || this.mix > 0) {
      const hi = this.x > 0, u = clamp((a - 0.03) / 0.97, 0, 1), fc = hi ? 20 * 420 ** u : 19000 * 0.0045 ** u, g = Math.tan(Math.PI * Math.min(0.46, fc / sampleRate)), k1 = 1.9 - 0.2 * u, k2 = 0.78 - 0.34 * u; const m0 = this.mix, m1 = (this.mix = near(this.mix, want, 0.25) < 1e-3 && !want ? 0 : near(this.mix, want, 0.25)); if (hi !== this.was) { this.was = hi; for (const f of this.f) f.a = f.b = 0; }
      for (let i = 0; i < n; i++) { const q = near(m0, m1, i / n), x = this.f[1].run(this.f[0].run(L[i], g, k1, hi), g, k2, hi), y = this.f[3].run(this.f[2].run(R[i], g, k1, hi), g, k2, hi); L[i] = near(L[i], x, q); R[i] = near(R[i], y, q); }
    }
    for (const [, s] of this.slots) s.run(L, R, n, deck); return true;
  }
}
registerProcessor("effet", Fx);

/* La sortie : on regarde un peu plus d'un millième en avance, et on baisse juste ce qu'il faut. */
class Out extends AudioWorkletProcessor {
  constructor(o) {
    super(); this.n = 64; this.L = new Float32Array(this.n); this.R = new Float32Array(this.n); this.i = 0; this.g = 1; this.top = o?.processorOptions?.top || 0.985; this.rel = 1 - Math.exp(-1 / (0.09 * sampleRate)); this.att = 1 - Math.exp(-4 / this.n); this.hold = 0; this.need = 1; this.pl = this.pr = this.sl = this.sr = 0; this.tick = 0; this.rec = null; this.dead = false;
    this.port.onmessage = ({ data: [c, a] }) => { if (c === "rec") this.rec = a ? { x: new Int16Array(16384), i: 0 } : (this.flush(true), null); else if (c === "end") this.dead = true; };
  }
  flush(end) { if (this.rec) { const x = this.rec.x.slice(0, this.rec.i); this.port.postMessage(["pcm", x, !!end], [x.buffer]); this.rec.i = 0; } }
  process([src], [out]) {
    if (this.dead) return false; const L = out[0], R = out[1], n = L.length, a = src[0], b = src[1] || src[0], m = this.n; let pl = 0, pr = 0;
    for (let i = 0; i < n; i++) {
      const x = a ? a[i] : 0, y = b ? b[i] : 0, p = Math.max(Math.abs(x), Math.abs(y)), k = p > this.top ? this.top / p : 1; if (k <= this.need) { this.need = k; this.hold = m; } else if (this.hold > 0) this.hold--; else this.need += (1 - this.need) * this.rel * 3;
      this.g += (this.need - this.g) * (this.need < this.g ? this.att : this.rel); const j = this.i, u = this.L[j] * this.g, v = this.R[j] * this.g; this.L[j] = x; this.R[j] = y; this.i = j + 1 === m ? 0 : j + 1; const ul = u > 1 ? 1 : u < -1 ? -1 : u, vr = v > 1 ? 1 : v < -1 ? -1 : v; L[i] = ul; R[i] = vr; this.sl += ul * ul; this.sr += vr * vr; if (Math.abs(ul) > pl) pl = Math.abs(ul); if (Math.abs(vr) > pr) pr = Math.abs(vr);
    }
    if (this.rec) { const r = this.rec; for (let i = 0; i < n; i++) { r.x[r.i++] = L[i] * 32767; r.x[r.i++] = R[i] * 32767; } if (r.i >= r.x.length) this.flush(); }
    if (pl > this.pl) this.pl = pl; if (pr > this.pr) this.pr = pr; if (this.tick-- <= 0) { this.tick = 11; const w = 12 * n; this.port.postMessage(["vu", Math.sqrt(this.sl / w), Math.sqrt(this.sr / w), this.g, this.pl, this.pr]); this.pl = this.pr = this.sl = this.sr = 0; } return true;
  }
}
registerProcessor("sortie", Out);
