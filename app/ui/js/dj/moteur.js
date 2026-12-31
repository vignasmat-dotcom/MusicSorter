/* Le moteur des platines. Il tourne dans le fil audio : chaque platine lit son morceau à l'échantillon près, à n'importe quelle vitesse, dans les deux sens.
   Changer le tempo sans changer la tonalité : la lecture avance à vitesse normale et, de temps en temps, elle saute de quelques millisecondes là où l'onde se
   ressemble. Juste avant chaque kick elle se recale pile à sa place : les attaques restent nettes et les deux morceaux tapent ensemble. */
const T = 32, H = 16, PH = 256, BLOCK = 65536, K16 = 1 / 32768, MAX = 24576;

/* ------------------------------------------------------------------ lire entre deux échantillons */
const I0 = (x) => { let s = 1, t = 1; for (let k = 1; k < 30; k++) { t *= (x / (2 * k)) ** 2; s += t; } return s; };
function bank(cut, beta = 8.5) {
  const t = new Float32Array((PH + 1) * T), top = I0(beta);
  for (let p = 0; p <= PH; p++) {
    let s = 0; for (let k = 0; k < T; k++) { const x = k - (H - 1) - p / PH, u = 1 - (x / H) ** 2, w = u <= 0 ? 0 : I0(beta * Math.sqrt(u)) / top, v = w * (Math.abs(x) < 1e-9 ? cut : Math.sin(Math.PI * cut * x) / (Math.PI * x)); t[p * T + k] = v; s += v; }
    for (let k = 0; k < T; k++) t[p * T + k] /= s;
  }
  return t;
}
/* Plus on lit vite, plus on coupe les aigus : sinon ils reviennent en faux sons graves. */
const BANKS = [[1.12, bank(0.985)], [1.5, bank(0.7)], [2.2, bank(0.47)], [3.6, bank(0.28)], [1e9, bank(0.14)]];

const DECKS = new Map(), shared = { master: null }; globalThis.platines = { DECKS, shared };
const wrap = (x) => x - Math.round(x), clamp = (x, a, b) => (x < a ? a : x > b ? b : x);

class Voice { constructor() { this.p = 0; this.step = 1; this.s = 0; this.ds = 0; this.on = false; } }

class Deck extends AudioWorkletProcessor {
  constructor(o) {
    super(); this.id = o?.processorOptions?.id || "a"; DECKS.set(this.id, this); this.SL = new Float32Array(MAX); this.SR = new Float32Array(MAX); this.vs = [new Voice(), new Voice(), new Voice(), new Voice()]; this.cur = this.vs[0];
    this.ref = new Float32Array(1024); this.cand = new Float32Array(4096); this.dead = false; this.port.onmessage = (e) => this.order(e.data); this.empty(); this.tempo = this.goal = 1; this.lock = true; this.semis = 0; this.q = true; this.sync = false;
  }
  empty() {
    Object.assign(this, { ch: [], tr: [], n: 0, all: 0, rate: 44100, ratio: 44100 / sampleRate, grid: null, pos: 0, v: 0, playing: false, touch: false, hand: 0, scrub: false, nudge: 0, hold: 0, cue: 0, peek: false, loop: false, in: 0, out: 0, slip: null, rev: false, amp: 0, halt: 0, brake: 0, off: 0, k: 1, back: 0,
      stems: null, sg: new Float32Array(4).fill(1), sgo: new Float32Array(4).fill(1), pl: 0, pr: 0, tick: 0, ended: false, seen: 0, turns: 0, since: 0, hitDone: 0, guard: 0, follow: 0, rolling: 0 });
    for (const v of this.vs) v.on = false; this.cur = this.vs[0]; this.cur.on = true; this.cur.s = 1; this.cur.ds = 0; this.cur.p = 0;
  }

  /* ------------------------------------------------------------------ les ordres */
  order(m) {
    const [c, a, b, d] = m;
    switch (c) {
      case "load": this.empty(); Object.assign(this, { all: a.frames, n: a.frames, rate: a.rate, ratio: a.rate / sampleRate, grid: a.grid?.bpm > 0 ? { pos: a.grid.pos * a.rate, per: (60 / a.grid.bpm) * a.rate, bpm: a.grid.bpm, beat: a.grid.beat || 1 } : null, job: a.job }); this.pos = this.cue = Math.round((a.at || 0) * a.rate); this.cur.p = this.pos; break;
      case "feed": this.feeder = a; a.onmessage = (e) => this.fill(e.data); break;
      case "grid": this.grid = a?.bpm > 0 ? { pos: a.pos * this.rate, per: (60 / a.bpm) * this.rate, bpm: a.bpm, beat: a.beat || 1 } : null; break;
      case "eject": this.empty(); break;
      case "play": this.play(); break;
      case "pause": this.pause(); break;
      case "toggle": this.playing && !this.peek ? this.pause() : this.play(); break;
      case "cue": a ? this.cueDown() : this.cueUp(); break;
      case "setcue": this.cue = this.snap(a * this.rate, b); break;
      case "seek": this.jump(a * this.rate, b); break;
      case "hot": this.scrub = false; if (this.halt) this.rest(); this.jump(a * this.rate, this.q); if (!this.playing) this.play(); this.peek = false; break;
      case "beats": this.leap(a); break;
      case "slide": if (this.playing) { this.pos += a * this.rate; if (this.loop && (this.pos >= this.out || this.pos < this.in)) { const t = this.turns; this.fold(); this.turns = t; } this.splice(this.pos, 0.004); } break;      /* décaler d'un rien (en secondes), sans se soucier du retard de l'écran */
      case "tempo": this.goal = clamp(a, 0.02, 4); if (b) this.tempo = this.goal; break;
      case "lock": this.lock = !!a; break;
      case "semis": this.semis = clamp(a, -12, 12); break;
      case "quant": this.q = !!a; break;
      case "sync": this.setSync(!!a); break;
      case "master": shared.master = this; this.sync = false; break;
      case "touch": this.setTouch(!!a, b); break;
      case "jog": this.jog(a, b); break;
      case "hold": this.hold = a; break;
      case "loop": this.setLoop(a, b); break;                      /* début, fin (en secondes) */
      case "auto": this.autoLoop(a); break;                        /* boucle de N temps, d'ici */
      case "loopon": if (this.out > this.in) { if (this.loop && !a) this.leave(); this.loop = !!a; if (a && (this.pos >= this.out || this.pos < this.in)) this.jump(this.in, false); } break;
      case "loopx": this.scaleLoop(a); break;
      case "loopmove": this.moveLoop(a); break;
      case "roll": this.roll(a); break;
      case "slip": this.setSlip(!!a); break;
      case "reverse": this.reverse(!!a); break;
      case "brake": this.stopSlow(a); break;
      case "stemsinit": this.stems = { ch: [], n: a }; this.sg = new Float32Array(a).fill(1); this.sgo = new Float32Array(a).fill(1); break;
      case "stem": this.sg[a] = b; break;
      case "ask": this.port.postMessage(["reply", a, this.pos / this.rate]); return;
      case "end": this.dead = true; DECKS.delete(this.id); if (shared.master === this) shared.master = null; return;
      default: return;
    }
    this.tick = 0;
  }
  /* Le son arrive par morceaux de 65 536 instants, pendant qu'on joue déjà. */
  fill(m) {
    if (m.load) { this.order(["load", m.load]); this.port.postMessage(["loaded", m.load.job]); return; } if (m.job !== this.job) return; if (m.parts) return this.order(["stemsinit", m.parts]);
    if (m.stems) { if (this.stems) this.stems.ch[m.i] = m.x; return; }
    if (m.done != null) { this.n = this.all = m.done; if (this.pos > this.n) this.pos = this.n; this.tick = 0; return; }
    this.ch[m.i] = m.x; this.tr[m.i] = m.tr; this.seen = Math.max(this.seen, m.i * BLOCK + m.x.length / 2);
  }

  /* ------------------------------------------------------------------ se repérer dans les temps */
  beatAt(p) { const g = this.grid; return g ? (p - g.pos) / g.per + g.beat - 1 : NaN; }
  posAt(b) { const g = this.grid; return g.pos + (b - g.beat + 1) * g.per; }
  snap(p, q = this.q) { return Math.round(q && this.grid ? this.posAt(Math.round(this.beatAt(p))) : p); }
  live() { return this.playing && !this.touch && this.v > 0.05; }
  /* Sa place dans les temps. Pendant un roulement, ou une boucle plus courte qu'un temps, elle compte comme si la musique avançait : l'autre platine ne s'affole pas. */
  place() { return this.slip != null ? this.beatAt(this.slip) + (this.rolling ? this.was.turns : 0) : this.beatAt(this.pos) + this.turns; }
  /* Où elle en était au début de ce bloc, quel que soit l'ordre dans lequel le navigateur les calcule. */
  phase() { return this.f0 === currentFrame ? this.b0 : this.place(); }

  /* ------------------------------------------------------------------ lecture */
  play() {
    if (!this.n) return; if (this.peek) { this.peek = false; return; } if (this.playing) return; if (this.halt) this.rest(); if (this.pos >= this.n - 1) this.pos = 0; if (this.scrub) { this.pos = this.hand; this.scrub = false; } this.ended = false;
    this.playing = true; this.brake = 0; this.choose(); this.align(); this.v = this.wanted(); this.splice(this.pos, 0.002);
  }
  /* L'arrêt : quatre millièmes de fondu, puis pile à `at`. */
  pause(at) { this.peek = false; if (!this.playing) return; this.playing = false; this.halt = Math.ceil(0.004 * sampleRate); this.stay = at ?? Math.round(this.pos); this.brake = 0; this.choose(); }
  rest() { this.halt = 0; this.amp = 0; this.v = 0; this.pos = this.hand = this.stay; for (const x of this.vs) if (x !== this.cur) x.on = false; Object.assign(this.cur, { p: this.pos, s: 1, ds: 0, on: true }); }
  stopSlow(sec) { if (!this.playing || !(sec > 0)) return this.pause(); this.brake = sec; this.brv = Math.abs(this.v) || 1; }
  cueDown() {
    if (!this.n) return;
    if (this.playing && !this.peek) return this.pause(this.cue); if (this.halt) this.rest();
    if (this.scrub) { this.pos = this.hand; this.scrub = false; } if (Math.abs(this.pos - this.cue) <= 0.004 * this.rate) { this.pos = this.cue; this.play(); this.peek = true; } else { this.cue = clamp(this.snap(this.pos), 0, this.n); this.go(this.cue); }
  }
  cueUp() { if (this.peek) this.pause(this.cue); }
  go(p) { this.pos = Math.round(p); this.hand = this.pos; this.scrub = false; this.ended = false; this.splice(this.pos, 0.003); }
  /* Sauter ailleurs. Calé (q) : on garde la place dans le temps, l'autre morceau reste dessus. */
  jump(p, q) {
    p = clamp(p, -this.rate * 2, Math.max(0, this.n - 1)); if (q && this.playing && this.grid) p += wrap(this.place() - this.beatAt(p)) * this.grid.per; this.turns = 0; if (this.loop && (p < this.in - 1 || p >= this.out)) this.loop = false;
    if (!this.playing) p = Math.round(p); this.pos = p; this.hand = p; this.scrub = false; this.ended = false; if (this.slip != null && !this.rolling) this.slip = p; this.splice(p, 0.004);
  }
  leap(n) { const per = this.grid?.per || this.rate / 2, d = n * per; if (this.loop) { this.in += d; this.out += d; if (this.in < 0 || this.out > this.n) { this.in -= d; this.out -= d; return; } } const at = this.pos + d; if (at < 0 && !this.playing) return this.jump(0, false); if (at >= this.n) return; this.pos = at; this.hand = at; this.splice(at, 0.004); }

  /* ------------------------------------------------------------------ boucles */
  setLoop(a, b) { const i = this.snap(a * this.rate), o = this.snap(b * this.rate); if (o - i < this.rate * 0.004) return; this.in = i; this.out = o; this.loop = true; if (this.pos >= o) this.fold(); }
  autoLoop(n) {
    const per = this.grid?.per || this.rate / 2, len = n * per; if (!this.n) return; let i = this.pos; if (this.q && this.grid) { const u = n >= 1 ? 1 : n; i = this.posAt(Math.round(this.beatAt(this.pos) / u - (n < 1 ? 0.5 : 0)) * u); }
    this.in = i; this.out = i + len; this.loop = true; if (this.pos >= this.out) this.fold();
  }
  scaleLoop(x) { const len = (this.out - this.in) * x, per = this.grid?.per || this.rate / 2; if (!(len > 0) || len < per / 33 || len > per * 520) return; this.out = this.in + len; if (this.loop && this.pos >= this.out) this.fold(); }
  moveLoop(n) { const d = n * (this.grid?.per || this.rate / 2); if (this.in + d < 0 || this.out + d > this.n) return; this.in += d; this.out += d; if (this.loop) { this.pos += d; this.splice(this.pos, 0.004); } }
  /* On était au-delà de la fin : retour dedans, à la même place dans la mesure. */
  fold() { const len = this.out - this.in, was = this.pos; this.pos = this.in + ((((this.pos - this.in) % len) + len) % len); if (this.grid) this.turns += (was - this.pos) / this.grid.per; this.splice(this.pos, 0.003); }
  /* Sortir d'une boucle d'un demi-temps ou d'un quart : on retombe sur les temps, pas à côté. */
  leave() { const e = this.q && this.grid && this.playing ? wrap(this.turns) : 0; this.turns = 0; if (Math.abs(e) < 1e-6) return; this.pos += e * this.grid.per; this.hand = this.pos; this.splice(this.pos, 0.004); }
  roll(n) {
    if (!n) { if (!this.rolling) return; this.rolling = 0; const was = this.was; this.loop = was.loop; this.in = was.in; this.out = was.out; const p = this.slip; this.slip = null; if (p != null) this.jump(p, false); this.turns = was.turns; return; }
    if (!this.rolling) { this.was = { loop: this.loop, in: this.in, out: this.out, turns: this.loop ? this.turns : 0 }; this.slip = this.pos; } this.rolling = n; this.autoLoop(n);
  }
  setSlip(on) { if (on) this.slip = this.pos; else if (this.slip != null) { const p = this.slip; this.slip = null; this.jump(p, false); } }
  reverse(on) { if (on === this.rev) return; if (on) this.slip = this.pos; this.rev = on; if (!on && this.slip != null) { const p = this.slip; this.slip = null; this.jump(p, false); } }

  /* ------------------------------------------------------------------ les deux platines ensemble */
  /* Celle qui mène : la seule qui joue, sinon la même qu'avant. */
  choose() { const on = [...DECKS.values()].filter((d) => d.playing && !d.peek), m = shared.master; if (!on.length) return; if (!m || !on.includes(m)) { const was = shared.master, now = on.find((d) => !d.sync) || on[0]; shared.master = now; if (now.sync && was !== now) now.tempo = now.goal = now.follow || now.tempo; } }
  lead() { const m = shared.master; return m && m !== this && this.sync && m.grid && this.grid && m.playing ? m : null; }
  /* Un morceau à 75 et un à 150 vont ensemble : un temps sur deux. */
  pair(m) { const r = Math.log2((m.grid.bpm * m.tempo) / this.grid.bpm); this.k = r > 0.5 ? 0.5 : r < -0.5 ? 2 : 1; }
  setSync(on) { this.sync = on; this.off = 0; if (!on) { if (this.follow) this.tempo = this.goal = this.follow; this.follow = 0; return; } this.follow = 0; this.choose(); const m = this.lead(); if (m) { this.pair(m); this.tempo = this.goal = (m.tempo * m.grid.bpm * this.k) / this.grid.bpm; if (this.playing) this.align(); } }
  gap(m) { const k = this.k, e = m.phase() * k - this.phase() - this.off; return k < 1 ? e - Math.round(e * 2) / 2 : wrap(e); }
  align() { const m = this.lead(); if (!m) return; this.pair(m); this.off = 0; const e = this.gap(m); this.pos += e * this.grid.per; this.hand = this.pos; if (this.playing) this.splice(this.pos, 0.004); }

  /* ------------------------------------------------------------------ la main sur le plateau */
  /* Relâché avec la synchro : il retombe sur le temps de l'autre. */
  setTouch(on, keep) { if (on === this.touch) return; if (on) { if (this.halt) this.rest(); this.touch = true; this.hand = this.pos; this.hv = this.v; this.scrub = false; } else { this.touch = false; this.back = this.playing ? 0.05 : 0; if (!this.playing) { this.scrub = true; } else if (!keep) this.regain(); } }
  /* Calée sur l'autre, elle y retourne. Si c'est elle qui mène, elle se remet sur les temps de celle qui la suit : rien ne bouge dans les enceintes. */
  regain() { if (this.lead()) return this.align(); if (!this.q || !this.grid) return; for (const d of DECKS.values()) if (d !== this && d.playing && d.lead() === this) { const e = d.gap(this) / d.k; this.pos -= e * this.grid.per; this.hand = this.pos; this.splice(this.pos, 0.004); return; } }
  /* s : secondes de disque ; coarse : recherche rapide */
  jog(s, coarse) {
    if (!this.n) return; if (coarse) { const p = clamp(this.pos + s * this.rate, 0, this.n - 1); if (this.playing && this.grid) this.jump(p, this.q); else { this.hand = p; this.pos = p; this.splice(p, 0.006); } return; }
    if (this.touch) { this.hand = clamp(this.hand + s * this.rate, -this.rate, this.n); return; } if (this.playing) { this.nudge += s; return; }
    if (!this.scrub) { this.scrub = true; this.hand = this.pos; this.hv = 0; } this.hand = clamp(this.hand + s * this.rate, -this.rate, this.n);
  }

  /* ------------------------------------------------------------------ la vitesse de ce bloc */
  wanted() { const m = this.lead(); return m ? (m.v * m.grid.bpm * this.k) / this.grid.bpm : this.tempo; }
  speed(dt) {
    this.tempo += (this.goal - this.tempo) * (1 - Math.exp(-dt / 0.012)); if (Math.abs(this.goal - this.tempo) < 1e-6) this.tempo = this.goal; let v = 0;
    if (this.touch || (this.scrub && !this.playing)) {                                            /* le disque suit la main, avec un tout petit retard qui lisse les crans */
      const w = (this.hand - this.pos) / (0.014 * this.rate); this.hv += (w - this.hv) * (1 - Math.exp(-dt / 0.004)); v = this.hv; if (!this.touch && Math.abs(this.hand - this.pos) < 1 && Math.abs(v) < 0.02) { this.scrub = false; this.pos = Math.round(this.hand); v = 0; }
      return clamp(v, -40, 40);
    }
    if (this.playing) {
      const m = this.lead(); v = this.tempo;
      if (m) { v = this.follow || v; if (m.live() && !m.rev) v += clamp((this.gap(m) * this.grid.per) / this.rate / 0.18, -0.12, 0.12); }
      if (this.nudge) { let d = this.nudge * (1 - Math.exp(-dt / 0.045)); d = clamp(d, -0.6 * dt, 0.6 * dt); this.nudge = Math.abs(this.nudge) < 2e-5 ? 0 : this.nudge - d; v += d / dt; if (m) this.off -= (d * this.rate) / this.grid.per; }
      if (this.hold) { v += this.hold; if (m) this.off -= (this.hold * dt * this.rate) / this.grid.per; }
      if (this.back > 0) { const k = Math.exp(-dt / 0.012); v += (this.v - v) * k; this.back -= dt; }
      if (this.brake > 0) { this.brv -= (dt / this.brake) * (this.tempo || 1); if (this.brv <= 0.01) { this.playing = false; this.brake = 0; this.pos = Math.round(this.pos); this.choose(); return 0; } v = this.brv; }
      return this.rev ? -v : v;
    }
    return this.halt > 0 ? this.v : 0;
  }

  /* ------------------------------------------------------------------ passer d'une lecture à l'autre, en fondu */
  splice(p, sec) {
    this.hitDone = 0; const old = this.cur; let v = this.vs.find((x) => !x.on); if (!v) { v = this.vs.reduce((a, x) => (x !== old && (a === old || x.s < a.s) ? x : a), this.vs[0] === old ? this.vs[1] : this.vs[0]); }
    const d = 1 / Math.max(16, sec * sampleRate); old.ds = -d; v.on = true; v.p = p; v.step = old.step; v.s = 0; v.ds = d; this.cur = v; this.since = 0; if (!this.amp) { old.on = false; v.s = 1; v.ds = 0; }
  }
  /* Le prochain coup franc (kick, caisse claire) après p. */
  hit(p) { const i = p >> 16; for (let c = Math.max(0, i); c <= i + 1; c++) { const L = this.tr[c]; if (L) for (let k = 0; k < L.length; k++) if (L[k] > p) return L[k]; } return 1e12; }
  /* À tonalité tenue : décider quand sauter, et où. */
  steer(stN, n) {
    const c = this.cur, shift = this.semis ? 2 ** (this.semis / 12) : 1, held = this.lock && this.playing && !this.touch && !this.back && !this.brake && !this.rev, stH = (held ? 1 : Math.abs(this.v)) * Math.sign(stN || 1) * shift * this.ratio, direct = Math.abs(stN - stH) < 1e-6 * this.ratio || (!held && !this.semis);
    if (direct) { if (Math.abs(c.p - this.pos) > 0.02) this.splice(this.pos, 0.006); this.cur.p = this.pos; this.cur.step = stN; this.drift = 0; return; }
    c.step = stH; const R = this.rate, drift = (c.p - this.pos) / R, h = this.hit(this.pos + 0.0006 * R), left = (h - this.pos) / Math.max(1e-9, stN), over = this.since < 0.008 * sampleRate;
    if (h !== this.hitDone && left < 0.0075 * sampleRate + n && stN > 0) { if (Math.abs(drift + ((stH - stN) * left) / R) > 0.0004) { this.splice(this.pos, clamp((left - 0.0005 * sampleRate) / sampleRate, 0.0015, 0.006)); this.cur.step = stH; } this.hitDone = h; this.guard = h + 0.03 * R; return; }
    if (over || (this.pos < this.guard && Math.abs(drift) < 0.02) || Math.abs(drift) < 0.009) return;
    const s = Math.sign(stN - stH), toHit = clamp((((h - this.pos) / R) * Math.abs(stN - stH)) / Math.abs(stN), 0, 0.012), mid = this.pos + s * Math.min(0.0045, toHit / 2) * R; this.splice(this.alike(c.p, mid), 0.009); this.cur.step = stH;
  }
  /* Autour de `mid`, l'endroit où l'onde ressemble le plus à celle qu'on lit en `p`. */
  alike(p, mid) {
    const D = 4, R = this.rate, len = Math.round((0.017 * R) / D), W = Math.round((0.008 * R) / D), a0 = Math.round(p), b0 = Math.round(mid) - W * D, { SL, SR, ref, cand } = this;
    this.grab(a0, len * D); for (let i = 0; i < len; i++) { let s = 0; for (let k = i * D; k < i * D + D; k++) s += SL[k] + SR[k]; ref[i] = s; }
    this.grab(b0, (len + 2 * W) * D); for (let i = 0; i < len + 2 * W; i++) { let s = 0; for (let k = i * D; k < i * D + D; k++) s += SL[k] + SR[k]; cand[i] = s; }
    let e = 1e-9, best = -1e9, at = W; for (let i = 0; i < len; i++) e += cand[i] * cand[i];
    for (let j = 0; j <= 2 * W; j++) { let c = 0; for (let i = 0; i < len; i++) c += ref[i] * cand[i + j]; const x = (j - W) / W, q = c / Math.sqrt(e) - 0; const sc = q * (1 - 0.2 * x * x * Math.sign(q)); if (sc > best) { best = sc; at = j; } e += cand[j + len] * cand[j + len] - cand[j] * cand[j]; if (e < 1e-9) e = 1e-9; }
    /* au plus fin, à l'échantillon près */
    const L = Math.min(len * D, 640), c0 = b0 + at * D - D; this.grab(a0, L); const r = this.fine || (this.fine = new Float32Array(640)); for (let i = 0; i < L; i++) r[i] = SL[i] + SR[i]; this.grab(c0, L + 2 * D); let bb = -1e9, bk = D;
    for (let j = 0; j <= 2 * D; j++) { let c = 0, z = 1e-9; for (let i = 0; i < L; i += 2) { const y = SL[i + j] + SR[i + j]; c += r[i] * y; z += y * y; } c /= Math.sqrt(z); if (c > bb) { bb = c; bk = j; } }
    return c0 + bk + (p - a0);
  }

  /* ------------------------------------------------------------------ le son */
  grab(lo, m) {
    const { SL, SR, ch, n } = this, st = this.stems; let i = 0; if (st) { const g = this.sg, o = this.sgo; for (let k = 0; k < g.length; k++) o[k] += (g[k] - o[k]) * 0.18; }
    while (i < m) {
      const f = lo + i; if (f < 0) { const e = Math.min(m, i - f); SL.fill(0, i, e); SR.fill(0, i, e); i = e; continue; } if (f >= n) { SL.fill(0, i, m); SR.fill(0, i, m); return; }
      const b = f >> 16, a = f & 65535, run = Math.min(m - i, BLOCK - a, n - f), s = st?.ch[b], c = ch[b];
      if (s) { const w = st.n * 2, o = this.sgo; for (let k = 0, q = a * w; k < run; k++, q += w) { let l = 0, r = 0; for (let j = 0; j < st.n; j++) { l += s[q + 2 * j] * o[j]; r += s[q + 2 * j + 1] * o[j]; } SL[i + k] = l * K16; SR[i + k] = r * K16; } }
      else if (c) { const top = c.length; for (let k = 0, q = a * 2; k < run; k++, q += 2) { if (q >= top) { SL[i + k] = SR[i + k] = 0; continue; } SL[i + k] = c[q] * K16; SR[i + k] = c[q + 1] * K16; } } else { SL.fill(0, i, i + run); SR.fill(0, i, i + run); }
      i += run;
    }
  }
  render(v, n, o, L, R) {
    const st = v.step, e = v.p + st * (n - 1), lo = Math.floor(Math.min(v.p, e)) - H + 1, m = Math.floor(Math.max(v.p, e)) + H - lo + 1; if (m > MAX) { v.p += st * n; return; } this.grab(lo, m); const { SL, SR } = this; let p = v.p, s = v.s; const ds = v.ds;
    if (st === 1 && p === Math.floor(p)) { for (let i = 0, j = p - lo; i < n; i++, j++) { const g = s * s * (3 - 2 * s); L[o + i] += SL[j] * g; R[o + i] += SR[j] * g; if (ds) { s += ds; if (s >= 1) s = 1; else if (s <= 0) s = 0; } } p += n; }
    else {
      const A = Math.abs(st); let t = BANKS[0][1]; for (const [top, b] of BANKS) if (A <= top) { t = b; break; }
      for (let i = 0; i < n; i++) {
        const ip = Math.floor(p), f = (p - ip) * PH, a = f | 0, w = f - a; let c = a * T, l = 0, r = 0; for (let j = ip - lo - H + 1, k = 0; k < T; k++, j++, c++) { const q = t[c] + w * (t[c + T] - t[c]); l += q * SL[j]; r += q * SR[j]; }
        const g = s * s * (3 - 2 * s); L[o + i] += l * g; R[o + i] += r * g; if (ds) { s += ds; if (s >= 1) s = 1; else if (s <= 0) s = 0; } p += st;
      }
    }
    v.p = p; v.s = s; if (s >= 1 && ds > 0) v.ds = 0; if (s <= 0 && ds < 0) v.on = false;
  }
  process(_, outs) {
    const [L, R] = outs[0], N = L.length, dt = N / sampleRate; if (this.dead) return false; this.f0 = currentFrame; if (!this.loop) this.turns = 0; this.b0 = this.place(); if (!this.n) { this.tell(); return true; } const m = this.lead(); if (m) this.follow = (m.tempo * m.grid.bpm * this.k) / this.grid.bpm;
    const v = (this.v = this.speed(dt)), stN = v * this.ratio, sound = this.touch || this.scrub ? Math.abs(v) > 0.012 : this.playing || this.halt > 0, goal = sound && this.halt === 0 ? 1 : 0; let o = 0;
    if (this.slip != null) this.slip += (m ? this.follow : this.tempo) * this.ratio * N;
    if (this.amp || goal) {
      while (o < N) {
        let n = N - o; if (this.loop && stN > 0 && this.pos < this.out) { const k = Math.ceil((this.out - this.pos) / stN); if (k < n) n = Math.max(1, k); }
        this.steer(stN, n); for (const x of this.vs) if (x.on && x !== this.cur) { x.step = this.cur.step; this.render(x, n, o, L, R); } this.render(this.cur, n, o, L, R); this.pos += stN * n; o += n; this.since += n;
        if (this.loop && stN > 0 && this.pos >= this.out - 1e-7 && this.pos < this.out + stN * 2 + 1) { this.pos -= this.out - this.in; if (this.grid) this.turns += (this.out - this.in) / this.grid.per; this.splice(this.pos, 0.003); this.cur.p = this.pos; }
      }
      const up = 1 / (0.0025 * sampleRate); let a = this.amp, pl = 0, pr = 0; for (let i = 0; i < N; i++) { if (a !== goal) a = goal > a ? Math.min(1, a + up) : Math.max(0, a - up); L[i] *= a; R[i] *= a; const x = Math.abs(L[i]), y = Math.abs(R[i]); if (x > pl) pl = x; if (y > pr) pr = y; } this.amp = a; if (pl > this.pl) this.pl = pl; if (pr > this.pr) this.pr = pr;
    } else { this.pos += stN * N; if (this.touch || this.scrub) this.cur.p = this.pos; }
    if (this.halt > 0 && !(this.halt = Math.max(0, this.halt - N))) this.rest();
    if (this.playing && this.pos >= this.n && !this.loop) { this.playing = false; this.peek = false; this.pos = this.n; this.ended = true; this.amp = 0; this.v = 0; this.choose(); this.tick = 0; this.port.postMessage(["end"]); }
    this.tell(); return true;
  }
  /* Soixante fois par seconde : où on en est. */
  tell() {
    if (this.tick-- > 0) return; this.tick = 5; const R = this.rate || 1;
    this.port.postMessage(["at", currentFrame, this.pos / R, this.touch || this.scrub || this.halt ? this.v : this.playing ? this.v : 0, (this.playing ? 1 : 0) | (this.peek ? 2 : 0) | (this.loop ? 4 : 0) | (this.sync ? 8 : 0) | (shared.master === this ? 16 : 0) | (this.touch ? 32 : 0) | (this.lead() ? 64 : 0) | (this.rolling ? 128 : 0), this.pl, this.pr, this.in / R, this.out / R, this.cue / R, this.lead() ? this.follow || this.tempo : this.tempo, this.lead() && this.playing ? this.gap(shared.master) : NaN, this.seen / R]); this.pl = this.pr = 0;
  }
}
registerProcessor("platine", Deck);
