/* Le titre en affiche : un, deux ou trois mots par ligne, chaque ligne remplit la largeur, et ses lettres s'étirent à tour de rôle au tempo.
   La largeur totale ne bouge jamais : quand une lettre s'étire, les autres se serrent. */
import { h, fill, animated, lively, clamp } from "./lib.js";

const STEP = 2;                                          // on ne demande que des largeurs paires : les lettres déjà dessinées resservent
/* Toutes les façons de couper les mots en `n` lignes, la plus équilibrée d'abord. */
function lines(words, n) { if (n <= 1 || words.length <= 1) return [words.join(" ")]; let best = null, top = 1e9; const W = words.map((w) => w.length), cuts = (from, left, acc) => { if (left === 1) { const L = [...acc, words.slice(from).join(" ")], big = Math.max(...L.map((x) => x.length)); if (big < top) { top = big; best = L; } return; } for (let i = from + 1; i <= words.length - left + 1; i++) cuts(i, left - 1, [...acc, words.slice(from, i).join(" ")]); }; if (W.length > 12) { const k = Math.ceil(words.length / n); return Array.from({ length: n }, (_, i) => words.slice(i * k, (i + 1) * k).join(" ")).filter(Boolean); } cuts(0, n, []); return best || [words.join(" ")]; }

export class Titre {
  /* `tall` : hauteur permise, `big` : la plus grosse lettre, en rem (ou une fonction qui les donne). */
  constructor({ tall = 15, big = 13.5, most = 3 } = {}) { Object.assign(this, { tall, big, most, text: "", rows: [], amp: 0, el: h("h1.ti") }); new ResizeObserver(() => { if (this.el.clientWidth && this.el.clientWidth !== this.w) this.fit(); }).observe(this.el); const again = () => this.text && this.fit(); document.fonts?.load("900 100px Anybody").then(again, () => {}); }
  set(text, fresh = true) { text = String(text || "").trim() || "…"; if (text === this.text) return; this.text = text; this.el.setAttribute("aria-label", text); this.fit(); if (fresh && animated()) this.enter(); }
  /* Une coupe se choisit à l'œil : celle qui donne les plus grosses lettres sans dépasser la hauteur. */
  fit() {
    const e = this.el, w = (this.w = e.clientWidth); if (!w || !this.text) return; const rem = parseFloat(getComputedStyle(document.documentElement).fontSize), words = this.text.split(/\s+/), val = (x) => (typeof x === "function" ? x(rem) : x) * rem, H = val(this.tall), cap = val(this.big); let best = null;
    for (let n = 1; n <= Math.min(this.most, words.length); n++) { const L = lines(words, n), R = this.draw(L); let s = R.map((r) => Math.min(cap, (w * 0.985 * 100) / r.goal)), t = s.reduce((a, x) => a + x * 0.84, 0); if (t > H) s = s.map((x) => (x * H) / t); const area = s.reduce((a, x, i) => a + x * x * L[i].length, 0); if (!best || area > best.area * 1.04) best = { area, L, s }; }
    this.rows = this.draw(best.L); this.rows.forEach((r, i) => { r.el.style.fontSize = `${best.s[i].toFixed(1)}px`; /* une ligne courte s'élargit jusqu'au bord, tant que les lettres le permettent */ r.goal = clamp((w * 0.985 * 100) / best.s[i], r.goal, r.size[2].reduce((a, x) => a + x, 0) * 0.93); }); this.stretch(0, 0, true);
  }
  draw(L) {
    fill(this.el, L.map((t) => h("span.ti-l", { "aria-hidden": "true" }, [...t].map((c) => h("i", c === " " ? "\u00a0" : c)))));
    return [...this.el.children].map((el) => { const kids = [...el.children], at = (v) => { for (const k of kids) k.style.fontStretch = v + "%"; return kids.map((k) => k.offsetWidth); }; el.style.fontSize = "100px"; const size = [at(50), at(100), at(150)]; return { el, kids, size, goal: size[1].reduce((a, x) => a + x, 0) * 1.04, now: [] }; });
  }
  /* `n` : temps écoulés (en temps de mesure) ; `on` : ça joue. */
  stretch(n, on, still) {
    this.amp = still && !on ? this.amp : this.amp + ((on ? 1 : 0) - this.amp) * 0.14; if (!still && !on && this.amp < 0.004) return false;
    this.rows.forEach(({ kids, size: Z, goal, now }, l) => {
      const N = kids.length, v = kids.map((_, j) => 100 + 50 * this.amp * Math.sin((n / 8 - j / Math.max(5, N) + l * 0.21) * 6.2832)), wide = (j, x) => (x < 100 ? Z[0][j] + ((Z[1][j] - Z[0][j]) * (x - 50)) / 50 : Z[1][j] + ((Z[2][j] - Z[1][j]) * (x - 100)) / 50);
      let k = 0; for (let r = 0; r < 5; r++) { let w = 0, g = 0; for (let j = 0; j < N; j++) { const x = clamp(v[j] + k, 50, 150); w += wide(j, x); if (x > 50 && x < 150) g += (Z[2][j] - Z[0][j]) / 100; } if (!g || Math.abs(goal - w) < 0.5) break; k += (goal - w) / g; }
      for (let j = 0; j < N; j++) { const x = Math.round(clamp(v[j] + k, 50, 150) / STEP) * STEP; if (now[j] !== x) { now[j] = x; kids[j].style.fontStretch = x + "%"; } }
    }); return true;
  }
  /* Les lettres montent une par une. */
  enter() { if (!lively()) return; let n = 0; for (const r of this.rows) for (const k of r.kids) k.animate([{ transform: "translateY(112%)" }, { transform: "none" }], { duration: 640, delay: Math.min(700, 26 * n++), easing: "cubic-bezier(.2,.9,.25,1)", fill: "backwards" }); }
}
