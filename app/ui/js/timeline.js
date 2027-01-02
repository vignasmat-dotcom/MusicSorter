/* Frise d'un mix : deux voies (platine A, platine B), les vraies formes d'onde, et les volumes tels
   qu'on les entend : on voit les basses passer d'un morceau à l'autre. Molette = zoom, glisser = avancer. */
import { h, fill, icon, time, bpm, clamp, rem, raf, animated, bus } from "./lib.js";
import { track, styleColor, keyColor } from "./store.js";
import { loadWave, sharp, palette } from "./wave.js";
import { cover } from "./parts.js";

const ease = (v) => Math.sin((clamp(v, 0, 1) * Math.PI) / 2);
/* Volume et basses du morceau i à l'instant t (mêmes courbes que le moteur). */
export function levels(plan, i, t) {
  let v = 1, low = 1;
  const inn = plan.transitions[i - 1], out = plan.transitions[i];
  if (inn && t < inn.end && inn.kind !== "echo") { const x = (t - inn.start) / (inn.end - inn.start || 1); if (inn.kind === "drop") { v = ease(x * 1.15) * 0.9; low = 0; } else { v = ease(x / 0.45); low = plan.bassSwap ? (t < inn.swap ? 0 : 1) : v; } }
  if (out && t >= out.start) { const x = (t - out.start) / (out.end - out.start || 1); if (out.kind === "echo") { v = Math.max(0, 0.6 - x); low = v * 0.4; } else if (out.kind !== "drop") { v = ease((1 - x) / 0.55); low = plan.bassSwap ? (t < out.swap ? 1 : 0) : v; } }
  return [v, low];
}
/* Position dans le fichier pour un instant du mix. */
export function sourceAt(map, t) {
  let lo = 0, hi = map.length - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; map[m][0] <= t ? (lo = m) : (hi = m); }
  const [a, b] = [map[lo], map[hi]], d = b[0] - a[0]; return d > 0 ? a[1] + ((t - a[0]) / d) * (b[1] - a[1]) : a[1];
}
/* Barres d'un morceau entre deux instants du mix. */
export function drawClip(x, plan, i, w, { X, T, W, y, H, bar, gap, dim = false }) {
  const c = plan.clips[i], p = palette(), step = bar + gap, i0 = Math.max(0, Math.floor(X(c.start) / step)), i1 = Math.min(Math.ceil(W / step), Math.ceil(X(c.end) / step)), mid = y + H / 2, half = H / 2, P = [[], [], []];
  for (let k = i0; k < i1; k++) {
    const t0 = Math.max(c.start, T(k * step)), t1 = Math.min(c.end, T((k + 1) * step)); if (t1 <= t0) continue;
    const a = Math.max(0, Math.floor((sourceAt(c.map, t0) - w.t0) / w.hop)), b = Math.min(w.n, Math.max(a + 1, Math.ceil((sourceAt(c.map, t1) - w.t0) / w.hop))), [v, low] = levels(plan, i, (t0 + t1) / 2);
    let l = 0, m = 0, hi = 0, sl = 0, sm = 0, sh = 0; for (let j = a; j < b; j++) { const u = w.lo[j], q = w.mid[j], r = w.hi[j]; if (u > l) l = u; if (q > m) m = q; if (r > hi) hi = r; sl += u; sm += q; sh += r; }
    const n = b - a, mix = clamp((n - 6) / 40, 0, 0.82); if (mix) { l += (Math.min(l, (sl / n) * 1.5) - l) * mix; m += (Math.min(m, (sm / n) * 1.25) - m) * mix; hi += (Math.min(hi, (sh / n) * 1.25) - hi) * mix; }
    P[0].push(k * step, (l / 255) * half * low * Math.max(v, low * 0.999)); P[1].push(k * step, (m / 255) * half * v); P[2].push(k * step, (hi / 255) * half * v);
  }
  P.forEach((q, k) => { x.fillStyle = dim ? p.rest : [p.lo, p.mid, p.hi][k]; x.beginPath(); for (let j = 0; j < q.length; j += 2) if (q[j + 1] > 0.3) x.rect(q[j], mid - q[j + 1], bar, q[j + 1] * 2); x.fill(); });
}

export class Timeline {
  constructor({ onseek, onedit, onmenu }) {
    Object.assign(this, { onseek, onedit, onmenu, plan: null, waves: new Map(), view: { a: 0, b: 60 }, goal: { a: 0, b: 60 }, pos: -1, moving: false });
    this.cv = h("canvas"); this.over = h("div.tl-over"); this.head = h("i.tl-head"); this.hover = h("i.tl-hover", h("span.mono"));
    this.map = h("canvas"); this.win = h("i"); this.mini = h("div.tl-mini", { "data-tip": "Vue d’ensemble : glisse pour te déplacer" }, this.map, this.win);
    this.body = h("div.tl-body", this.cv, this.over, this.hover, this.head); this.el = h("div.tl", this.body, this.mini);
    this.draw = raf(() => this.render()); this.full = raf(() => { this.overview(); this.render(); });
    new ResizeObserver(() => { this.w = 0; this.full(); }).observe(this.body); bus.on("palette", this.full); this.pointer();
  }
  get dur() { return this.plan?.duration || 60; }
  get zoomed() { return this.view.b - this.view.a < this.dur * 0.995; }
  set(plan, keep) {
    const fresh = !keep || !this.plan, other = this.plan && this.plan.clips.length !== plan.clips.length; this.plan = plan;
    if (fresh) this.view = { a: 0, b: plan.duration }; else { const s = Math.min(this.view.b - this.view.a, plan.duration), a = clamp(this.view.a, 0, plan.duration - s); this.view = { a, b: a + s }; }
    this.goal = { ...this.view };
    for (const c of plan.clips) loadWave(c.uid).then((w) => { if (w && this.plan === plan) { this.waves.set(c.uid, w); this.full(); } });
    this.labels(); this.full(); if (!fresh && other) this.go(0, plan.duration);          // morceau ajouté ou retiré : on revoit tout le mix
  }
  /* ------------------------------------------------------------------ étiquettes et transitions */
  labels() {
    const { clips, transitions } = this.plan;
    this.cEls = clips.map((c, i) => { const t = track(c.uid); return h("button.tl-clip", { style: { "--c": styleColor(c.genre), top: i % 2 ? "50%" : "0" }, "data-tip": `${c.artist} – ${c.title}`, ondblclick: () => this.onseek(c.start, true), oncontextmenu: (e) => { e.preventDefault(); this.onmenu?.(e, i); }, onclick: (e) => this.click(e) }, h("span.tl-tag", h("span.tl-art", cover(t, 1.750)), h("b", c.title), h("small", c.artist), c.camelot && h("i.mono", { style: { "--k": keyColor(c.camelot) } }, c.camelot), h("i.mono.dim", bpm(c.bpm)))); });
    this.tEls = transitions.map((t, i) => h("button.tl-tr" + (t.voices >= 1.500 ? ".sing" : ""), { "data-k": t.kind, "aria-label": "Régler cette transition", "data-tip": t.voices >= 1.500 ? `Deux voix en même temps pendant ${Math.round(t.voices)} s` : undefined, onclick: (e) => { e.stopPropagation(); this.onedit(e.currentTarget.lastChild, i); } }, h("i.tl-zone"), h("span.tl-pill", icon(t.voices >= 1.500 ? "mic" : { fondu: "shuffle", drop: "bolt", echo: "wave" }[t.kind]), h("b.mono", t.kind === "echo" ? "écho" : String(t.bars)))));
    fill(this.over, this.cEls, this.tEls);
  }
  /* ------------------------------------------------------------------ dessin */
  X(t, W) { return ((t - this.view.a) / (this.view.b - this.view.a)) * W; }
  render() {
    if (!this.plan) return;
    const [x, W, H, d] = sharp(this.cv), r = (rem() / 16) * d, p = palette(), { clips, transitions } = this.plan, span = this.view.b - this.view.a, X = (t) => this.X(t, W), T = (q) => this.view.a + (q / W) * span, top = 22 * r, lane = (H - top) / 2, bar = Math.max(1, Math.round(1.500 * d)), gap = Math.max(1, Math.round(0.750 * d));
    /* règle : minutes, puis mesures quand on zoome */
    const st = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800].find((s) => (s / span) * W > 74 * r) || 3600; x.font = `500 ${11.500 * r}px Hanken, sans-serif`; x.fillStyle = p.dimText || p.text; x.textBaseline = "middle";
    for (let s = Math.ceil(this.view.a / st) * st; s < this.view.b; s += st) { const q = Math.round(X(s)); x.globalAlpha = 0.5; x.fillText(time(s), q + 5 * r, top * 0.45); x.globalAlpha = 0.16; x.fillRect(q, 0, Math.max(1, d), H); } x.globalAlpha = 1;
    clips.forEach((c, i) => {
      if (c.end < this.view.a || c.start > this.view.b) return; const y = top + (i % 2) * lane, x0 = X(c.start), x1 = X(c.end), w = this.waves.get(c.uid);
      x.save(); x.beginPath(); x.roundRect(Math.max(-9, x0), y + 2 * r, Math.min(W + 9, x1) - Math.max(-9, x0), lane - 5 * r, 8 * r); x.fillStyle = p.text; x.globalAlpha = 0.045; x.fill(); x.globalAlpha = 1; x.clip();
      if (span < 90 && c.barLen) { const m = c.map, b0 = sourceAt(m, Math.max(c.start, this.view.a)), b1 = sourceAt(m, Math.min(c.end, this.view.b)); let n = Math.ceil((b0 - c.t0) / c.barLen); x.fillStyle = p.line; for (; c.t0 + n * c.barLen < b1; n++) { const s = c.t0 + n * c.barLen, q = this.outOf(m, s); x.globalAlpha = n % 8 === 0 ? 0.9 : 0.32; x.fillRect(Math.round(X(q)), y, Math.max(1, d), lane); } x.globalAlpha = 1; }
      if (w) drawClip(x, this.plan, i, w, { X, T, W, y: y + 26 * r, H: lane - 34 * r, bar, gap });
      x.fillStyle = p.voice; for (const [a, b] of c.voice || []) x.fillRect(Math.round(X(a)), y + 25 * r, Math.max(d, Math.round(X(b) - X(a))), 2.500 * r);
      for (const q of c.cues) { x.fillStyle = CUE[q.kind] || p.accent; x.fillRect(Math.round(X(q.pos)), y + lane - 9 * r, Math.max(2, 3 * r), 6 * r); }
      x.restore();
    });
    /* étiquettes : elles restent visibles tant que le morceau l'est */
    const cw = this.w || (this.w = this.body.clientWidth) || 1, k = cw / W;
    clips.forEach((c, i) => { const a = X(c.start) * k, b = X(c.end) * k, e = this.cEls[i], on = b > 0 && a < cw; e.hidden = !on; if (!on) return; const l = Math.max(0, a), wd = Math.min(cw, b) - l; e.style.left = `${l}px`; e.style.width = `${wd}px`; e.classList.toggle("tiny", wd < 9 * rem()); });
    let last = -1e9, tight = false; for (const t of transitions) { const q = X((t.start + t.end) / 2) * k; if (q - last < 3.300 * rem()) tight = true; last = q; } this.over.classList.toggle("tight", tight);
    transitions.forEach((t, i) => { const a = X(t.start) * k, b = X(t.end) * k, e = this.tEls[i], on = b > -40 && a < cw + 40; e.hidden = !on; if (!on) return; const wd = Math.max(4, b - a); e.style.left = `${a}px`; e.style.width = `${wd}px`; });
    this.place(); const z = this.zoomed; this.el.classList.toggle("zoomed", z);
    if (z) { this.win.style.left = `${(this.view.a / this.dur) * 100}%`; this.win.style.width = `${(span / this.dur) * 100}%`; }
  }
  outOf(map, s) { let lo = 0, hi = map.length - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; map[m][1] <= s ? (lo = m) : (hi = m); } const [a, b] = [map[lo], map[hi]], d = b[1] - a[1]; return d > 0 ? a[0] + ((s - a[1]) / d) * (b[0] - a[0]) : a[0]; }
  overview() { if (!this.plan) return; const [x, W, H, d] = sharp(this.map); drawAll(x, this.plan, this.waves, W, H, d); }
  /* La tête avance toute seule (carte graphique), on ne fait que la recaler sur le son. */
  place() {
    const { a, b } = this.view, on = this.pos >= a && this.pos <= b && this.pos >= 0; if (this.head.hidden === on) this.head.hidden = !on; if (!on) { this.run?.cancel(); this.run = null; return; }
    const W = this.w || (this.w = this.body.clientWidth), sig = `${a}|${b}|${W}`, t = (this.pos - a) * 1000;
    if (!this.run || this.sig !== sig) { this.run?.cancel(); this.sig = sig; this.run = this.head.animate([{ transform: "translateX(0)" }, { transform: `translateX(${W}px)` }], { duration: (b - a) * 1000, fill: "both" }); this.run.pause(); this.run.currentTime = t; } else if (!this.playing || Math.abs(this.run.currentTime - t) > 40) this.run.currentTime = t;
    if (this.playing !== (this.run.playState === "running")) this.playing ? this.run.play() : this.run.pause();
  }
  /* Tête de lecture (appelée pendant l'écoute). La vue suit la musique quand on est zoomé. */
  tick(pos, playing) {
    this.pos = pos; this.playing = !!playing; if (pos < 0) return this.place();
    if (playing && this.zoomed && !this.held && this.view.b === this.goal.b) { const s = this.view.b - this.view.a; if (pos > this.view.a + s * 0.8 || pos < this.view.a) this.go(pos - s * 0.2, s); }
    this.place();
  }
  /* ------------------------------------------------------------------ vue animée */
  go(a, span) { span = clamp(span, 4, this.dur); a = clamp(a, 0, this.dur - span); this.goal = { a, b: a + span }; if (!animated()) { this.view = { ...this.goal }; return this.render(); } if (!this.moving) { this.moving = true; requestAnimationFrame(() => this.glide()); } }
  glide() { const v = this.view, g = this.goal, e = (g.b - g.a) * 0.001; v.a += (g.a - v.a) * 0.24; v.b += (g.b - v.b) * 0.24; if (Math.abs(v.a - g.a) < e && Math.abs(v.b - g.b) < e) { this.view = { ...g }; this.moving = false; } this.render(); if (this.moving) requestAnimationFrame(() => this.glide()); }
  focus(a, b) { const m = (b - a) * 0.35 + 4; this.go(a - m, b - a + 2 * m); }
  at(e) { const r = this.body.getBoundingClientRect(); return this.view.a + clamp((e.clientX - r.left) / r.width, 0, 1) * (this.view.b - this.view.a); }
  click(e) { if (this.dragged) return; this.onseek(this.at(e)); }
  pointer() {
    const b = this.body;
    b.addEventListener("wheel", (e) => { if (!this.plan) return; e.preventDefault(); const g = this.goal, s = g.b - g.a; if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return this.go(g.a + ((e.deltaX || e.deltaY) / 800) * s, s); const r = b.getBoundingClientRect(), f = (e.clientX - r.left) / r.width, t = g.a + f * s, n = clamp(s * (e.deltaY > 0 ? 1.28 : 0.78), 4, this.dur); this.go(t - f * n, n); }, { passive: false });
    b.addEventListener("pointerdown", (e) => { if (e.button || e.target.closest(".tl-tr")) return; const x0 = e.clientX, a0 = this.view.a, s = this.view.b - this.view.a; this.dragged = false; this.held = true; const mv = (ev) => { if (Math.abs(ev.clientX - x0) > 5) this.dragged = true; if (this.dragged && this.zoomed) { const a = clamp(a0 - ((ev.clientX - x0) / b.clientWidth) * s, 0, this.dur - s); this.view = { a, b: a + s }; this.goal = { ...this.view }; this.draw(); } }; addEventListener("pointermove", mv); addEventListener("pointerup", () => { removeEventListener("pointermove", mv); setTimeout(() => { this.held = false; }, 1500); }, { once: true }); });
    b.addEventListener("pointermove", (e) => { const r = b.getBoundingClientRect(), x = e.clientX - r.left; this.hover.style.transform = `translateX(${x}px)`; this.hover.firstChild.textContent = time(this.view.a + clamp(x / r.width, 0, 1) * (this.view.b - this.view.a)); });
    this.cv.addEventListener("click", (e) => this.click(e));
    this.mini.addEventListener("pointerdown", (e) => { const r = this.mini.getBoundingClientRect(), mv = (ev) => { const s = this.goal.b - this.goal.a; this.go(clamp((ev.clientX - r.left) / r.width, 0, 1) * this.dur - s / 2, s); }; mv(e); addEventListener("pointermove", mv); addEventListener("pointerup", () => removeEventListener("pointermove", mv), { once: true }); });
  }
}
export const CUE = { intro: "#28e214", break: "#305aff", build: "#ffd600", drop: "#e62828", outro: "#ff8c00" };
/* Tout le mix sur une seule ligne (vue d'ensemble et barre de lecture). */
export function drawAll(x, plan, waves, W, H, d, dim = false) {
  const X = (t) => (t / plan.duration) * W, T = (q) => (q / W) * plan.duration;
  plan.clips.forEach((c, i) => { const w = waves.get(c.uid); if (w) drawClip(x, plan, i, w, { X, T, W, y: 0, H, bar: Math.max(1, Math.round(d)), gap: Math.max(1, Math.round(d * 0.5)), dim }); });
}
