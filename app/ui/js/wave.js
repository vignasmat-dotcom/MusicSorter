/* Formes d'onde en trois couleurs : graves, médiums, aigus. Dessinées à la résolution réelle de
   l'écran (nettes en 4K et en 8K). */
const waves = new Map(), mini = new Map();
const parse = (buf) => {
  const v = new DataView(buf);
  const n = v.getUint32(4, true), hop = v.getFloat32(8, true), t0 = v.getFloat32(12, true);
  const u = new Uint8Array(buf, 16);
  return { n, hop, t0, lo: u.subarray(0, n), mid: u.subarray(n, 2 * n), hi: u.subarray(2 * n, 3 * n) };
};
export function loadWave(uid, cv = "") {
  const k = uid;
  if (!waves.has(k)) {
    waves.set(k, fetch(`/wave/${uid}`).then((r) => (r.ok ? r.arrayBuffer() : null)).then((b) => (b ? parse(b) : null)).catch(() => null));
    if (waves.size > 40) waves.delete(waves.keys().next().value);
  }
  return waves.get(k);
}
/* L'onde d'un extrait (résultats, nouveautés). */
export const fetchWave = (url) => fetch(url).then((r) => (r.ok ? r.arrayBuffer() : null)).then((b) => (b ? parse(b) : null)).catch(() => null);
/* Les petites ondes d'une liste se demandent ensemble : une seule requête pour tout un écran de morceaux, et rien
   pour ceux qui sont déjà passés (défilement rapide). `alive` : la ligne est-elle encore là ? */
const wanted = new Map(); let asking = 0;
export function loadMini(uid, alive = () => true) {
  if (mini.has(uid)) return Promise.resolve(mini.get(uid));
  return new Promise((ok) => { (wanted.get(uid) || wanted.set(uid, []).get(uid)).push([ok, alive]); if (!asking) asking = setTimeout(askMinis, 30); });
}
async function askMinis() {
  asking = 0; const L = []; for (const [u, w] of wanted) if (w.some(([, alive]) => alive())) L.push([u, w]); else for (const [ok] of w) ok(null); wanted.clear();
  while (L.length) {
    const part = L.splice(0, 40); let buf = null, o = 0; try { const r = await fetch(`/minis?n=240&u=${part.map(([u]) => u).join()}`); if (r.ok) buf = await r.arrayBuffer(); } catch { /* moteur occupé : on redemandera */ }
    const v = buf && new DataView(buf); for (const [u, w] of part) { let m = null; if (v && o + 4 <= buf.byteLength) { const n = v.getUint32(o, true); o += 4; if (n) { m = parse(buf.slice(o, o + n)); o += n; } } if (m) { mini.set(u, m); if (mini.size > 4000) mini.delete(mini.keys().next().value); } for (const [ok] of w) ok(m); }
  }
}
export const forgetWave = (uid) => { waves.delete(uid); mini.delete(uid); };

const css = () => getComputedStyle(document.documentElement);
let pal = null;
export function palette() {
  if (!pal) { const c = css(); pal = { lo: c.getPropertyValue("--w-lo").trim(), mid: c.getPropertyValue("--w-mid").trim(), hi: c.getPropertyValue("--w-hi").trim(), rest: c.getPropertyValue("--w-rest").trim(), line: c.getPropertyValue("--w-line").trim(), text: c.getPropertyValue("--text").trim(), ground: c.getPropertyValue("--sol").trim(), accent: c.getPropertyValue("--accent").trim(), bg: c.getPropertyValue("--bg").trim(), voice: c.getPropertyValue("--voice").trim(), head: c.getPropertyValue("--red").trim() }; }
  return pal;
}
export const resetPalette = () => { pal = null; flip = null; };
/* Les couleurs à l'envers, pour la ligne qui joue (encre et sol échangés). */
let flip = null;
export function inverted(fn) { const p = palette(); flip ||= { ...p, lo: p.ground, mid: p.ground, hi: p.accent, text: p.ground, voice: p.ground }; const was = pal; pal = flip; try { return fn(); } finally { pal = was; } }
/* Dessine avec les couleurs d'une zone à part (une platine a celles de son morceau). `T` : les teintes de teinte.js, ou rien. */
export function using(T, fn) { if (!T) return fn(); const was = pal, k = T["--t-encre"], v = T["--t-vif"]; pal = { lo: T["--w-lo"] || k, mid: T["--w-mid"] || k, hi: T["--w-hi"] || v, rest: k + "55", line: k + "66", text: k, accent: v, bg: T["--t-fond"], voice: k, head: v }; try { return fn(); } finally { pal = was; } }

/* Prépare un canvas à la densité exacte de l'écran ; renvoie [ctx, largeur, hauteur, densité]. */
export function sharp(cv, cw = cv.clientWidth, ch = cv.clientHeight) {
  const d = devicePixelRatio || 1, w = Math.max(1, Math.round(cw * d)), hh = Math.max(1, Math.round(ch * d));
  const x = cv.getContext("2d");
  if (cv.width !== w || cv.height !== hh) { cv.width = w; cv.height = hh; } else x.clearRect(0, 0, w, hh);
  return [x, w, hh, d];
}
/* Les petites ondes d'une liste se dessinent ensemble : leurs tailles sont lues d'un coup, puis on dessine
   quelques millisecondes par image. Le défilement ne les attend jamais. */
const todo = new Map(); let pumping = 0;
export function paintSoon(cv, draw) { todo.set(cv, draw); if (!pumping) pumping = requestAnimationFrame(pump); }
function pump() {
  pumping = 0; const t0 = performance.now(), jobs = [];
  for (const [cv, draw] of todo) { if (jobs.length > 40) break; todo.delete(cv); if (cv.isConnected) jobs.push([cv, draw, cv.clientWidth, cv.clientHeight]); }
  while (jobs.length && performance.now() - t0 < 5) { const [cv, draw, w, hh] = jobs.shift(); if (w) draw(...sharp(cv, w, hh)); }
  for (const [cv, draw] of jobs) todo.set(cv, draw);
  if (todo.size) pumping = requestAnimationFrame(pump);
}
/* Valeurs maximales par colonne, entre deux positions de la forme d'onde. */
function columns(w, a, b, cols) {
  const out = [new Float32Array(cols), new Float32Array(cols), new Float32Array(cols)], step = (b - a) / cols;
  [w.lo, w.mid, w.hi].forEach((src, k) => {
    const o = out[k];
    for (let i = 0; i < cols; i++) {
      const p = a + i * step, q = p + step;
      let m = 0;
      if (step < 1) { const j = Math.floor(p), f = p - j; m = (src[j] || 0) * (1 - f) + (src[j + 1] || 0) * f; } else for (let j = Math.max(0, Math.floor(p)), e = Math.min(w.n, Math.ceil(q)); j < e; j++) if (src[j] > m) m = src[j];
      o[i] = m / 255;
    }
  });
  return out;
}
/* Barres fines, comme sur une platine. `split` : colonne jusqu'à laquelle le morceau est déjà joué. */
export function drawWave(x, w, W, H0, { a = 0, b = w.n, bar = 0, gap = 0, mirror = true, y0 = 0, split = -1, dim = false, alpha = 1 } = {}) {
  const p = palette(), step = bar ? bar + gap : 1, cols = Math.ceil(W / step), c = columns(w, a, b, cols);
  const mid = y0 + H0 / 2, half = H0 / 2;
  const paint = (vals, color, k) => {
    x.fillStyle = color; x.beginPath();
    for (let i = 0; i < cols; i++) {
      const v = vals[i] * half * k; if (v < 0.35) continue;
      const X = i * step, bw = bar || 1;
      if (mirror) x.rect(X, mid - v, bw, v * 2); else x.rect(X, y0 + H0 - v * 2, bw, v * 2);
    }
    x.fill();
  };
  x.save(); x.globalAlpha = alpha;
  if (dim) { paint(c[0], p.rest, 1); paint(c[1], p.rest, 1); } else { paint(c[0], p.lo, 1); paint(c[1], p.mid, 1); paint(c[2], p.hi, 1); }
  if (split >= 0) { x.globalCompositeOperation = "source-atop"; x.globalAlpha = 0.62; x.fillStyle = p.bg; x.fillRect(0, y0, split, H0); }
  x.restore();
}

/* L'onde en plancher : des barres rondes posées sur le bord, les aigus au bout. Chaque barre vaut une seconde environ : c'est la moyenne
   qui compte, pas la crête, sinon tout le morceau aurait la même hauteur. */
function heights(w, a, b, n) {
  const out = [w.lo, w.mid, w.hi].map((src) => { const o = new Float32Array(n), step = (b - a) / n; for (let i = 0; i < n; i++) { const p = Math.max(0, Math.floor(a + i * step)), e = Math.min(w.n, Math.max(p + 1, Math.ceil(a + (i + 1) * step))); let s = 0, c = 0; for (let j = p; j < e; j++) { s += src[j]; c++; } o[i] = c ? s / c : 0; } return o; });
  const all = Float32Array.from(out[0], (v, i) => v * 0.72 + out[1][i] * 0.34), top = [...all].sort((x, y) => x - y)[Math.floor(n * 0.96)] || 1, sharpest = [...out[2]].sort((x, y) => x - y)[Math.floor(n * 0.96)] || 1;
  return [all.map((v) => Math.min(1, v / top)), out[1].map((v, i) => Math.min(1, (v * 0.34) / Math.max(1, all[i]))), out[2].map((v) => Math.min(1, v / sharpest))];
}
export function drawBars(x, w, W, H, d, { a = 0, b = w.n, step = 7, y0 = 0, low = 0.07 } = {}) {
  const p = palette(), s = Math.max(3, Math.round(step * d)), bw = Math.max(2, Math.round(s * 0.62)), n = Math.ceil(W / s), [q, m, hi] = heights(w, a, b, n), r = bw / 2, B = y0 + H;
  const put = (color, top, size) => { x.fillStyle = color; x.beginPath(); for (let i = 0; i < n; i++) { const hh = Math.max(bw, (low + (0.93 - low) * q[i]) * H), t = top(hh, i), z = size(hh, i); if (z < bw * 0.6) continue; x.roundRect(i * s + (s - bw) / 2, B - hh + t, bw, z, r); } x.fill(); };
  put(p.lo, () => 0, (hh) => hh + r); if (p.mid !== p.lo) put(p.mid, () => 0, (hh, i) => hh * 0.6 * m[i] + hh * 0.32 * hi[i]); put(p.hi, () => 0, (hh, i) => hh * 0.32 * hi[i]);
}

/* Onde agrandie de la platine : dessinée une seule fois, par bandes d'un millier de pixels posées dans un ruban, avec
   les temps de la mesure. Ensuite le ruban glisse tout seul : rien n'est redessiné pendant la lecture. */
export class Strip {
  constructor() { this.el = document.createElement("div"); this.el.className = "dk-strip"; this.tiles = new Map(); this.sig = ""; this.T = null; }
  /* w : onde ; pps : pixels d'écran par seconde ; H : hauteur (en vrais pixels) ; grid : { pos, bpm, beat } */
  use(w, pps, H, d, grid) { return using(this.T, () => this.use_(w, pps, H, d, grid)); }
  use_(w, pps, H, d, grid) {
    const sig = [pps.toFixed(3), H, d, grid?.pos, grid?.bpm, grid?.beat, palette().lo, palette().hi].join(); if (sig === this.sig && w === this.w) return;
    for (const c of this.tiles.values()) c.remove(); this.tiles.clear(); const bar = Math.max(1, Math.round(d * 1.5)), gap = Math.max(0, Math.round(d * 0.5)); Object.assign(this, { sig, w, pps, H, d, grid, bar, gap, TW: (bar + gap) * Math.floor(1024 / (bar + gap)) });
  }
  tile(k) {
    const { w, pps, H, d, grid: g, TW } = this, c = document.createElement("canvas"); c.width = TW; c.height = H; c.style.cssText = `left:${(k * TW) / d}px;width:${TW / d}px;height:${H / d}px`;
    const x = c.getContext("2d"), t0 = (k * TW) / pps, t1 = t0 + TW / pps, p = palette();
    if (g?.bpm) { const beat = 60 / g.bpm, wide = beat * pps > 14 * d; x.fillStyle = p.line; for (let n = Math.ceil((t0 - g.pos) / beat); g.pos + n * beat < t1; n++) { const one = (((n + g.beat - 1) % 4) + 4) % 4 === 0; if (!one && !wide) continue; x.globalAlpha = one ? 1 : 0.4; x.fillRect(Math.round((g.pos + n * beat - t0) * pps), 0, Math.max(1, Math.round(d * (one ? 1.5 : 1))), H); } x.globalAlpha = 1; }
    drawWave(x, w, TW, Math.round(H * 0.9), { a: (t0 - w.t0) / w.hop, b: (t1 - w.t0) / w.hop, bar: this.bar, gap: this.gap, y0: Math.round(H * 0.05) }); return c;
  }
  /* Pose les bandes visibles entre deux instants, et une d'avance ; retire celles qui sont loin. */
  show(t0, t1) {
    const k0 = Math.floor((t0 * this.pps) / this.TW), k1 = Math.floor((t1 * this.pps) / this.TW) + 1;
    for (let k = k0; k <= k1; k++) if (!this.tiles.has(k)) { const c = using(this.T, () => this.tile(k)); this.tiles.set(k, c); this.el.append(c); }
    for (const [k, c] of this.tiles) if (k < k0 - 2 || k > k1 + 2) { c.remove(); this.tiles.delete(k); }
  }
}
