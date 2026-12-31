/* Des bacs par centaines : seules les rangées qu'on voit existent. Ouvrir mille artistes coûte autant qu'en ouvrir trente. */
import { h, raf, rem } from "./lib.js";

export class Shelf {
  /* `items` : [{ letter } | { … }] ; `make(item, i)` : le bac ; `min`, `gap` : largeur minimale et espaces, en rem. */
  constructor(box, { items, make, min, gap, cls = "", fresh = false }) {
    Object.assign(this, { box, items, make, min, gap, cls, fresh, W: 0, live: new Map(), rows: [] }); this.el = h("div.racks"); box.append(this.el);
    this.move = raf(() => this.draw()); box.addEventListener("scroll", this.move, { passive: true }); this.ro = new ResizeObserver(() => this.size()); this.ro.observe(this.el);
  }
  /* Combien par rangée, et où est chaque rangée. */
  size() {
    const W = this.el.clientWidth, r = rem(); if (!W || !this.el.isConnected || (W === this.W && r === this.r)) return; const top = this.W ? this.at() : null; this.W = W; this.r = r;
    const [gy, gx] = this.gap.map((x) => x * r), n = (this.cols = Math.max(1, Math.floor((W + gx) / (this.min * r + gx)))); for (const e of this.live.values()) e.remove(); this.live.clear(); this.rows = [];
    let from = 0; const cut = (to) => { for (; from < to; from += n) this.rows.push({ from, to: Math.min(to, from + n) }); };
    this.items.forEach((x, i) => { if (x.letter) { cut(i); this.rows.push({ letter: x.letter }); from = i + 1; } }); cut(this.items.length);
    const one = this.rows.find((x) => !x.letter); if (one) { const e = this.row(one, 0); this.el.append(e); this.h = e.offsetHeight; e.remove(); } const lh = Math.round(1.500 * r); let y = 0;
    for (const x of this.rows) { x.y = y; x.h = x.letter ? lh : this.h; y += x.h + gy; } this.el.style.height = `${Math.max(0, y - gy)}px`; if (top != null) this.go(top); this.draw();
  }
  row(x, i) {
    if (x.letter) return h("div.letter", x.letter);
    const e = h("div.crates" + this.cls, { style: { gridTemplateColumns: `repeat(${this.cols}, minmax(0, 1fr))` } }); for (let k = x.from; k < x.to; k++) e.append(this.make(this.items[k], k)); if (this.fresh && i < 8) e.classList.add("fresh"); return e;
  }
  off() { return this.el.getBoundingClientRect().top - this.box.getBoundingClientRect().top + this.box.scrollTop; }
  /* L'élément en haut de l'écran : il y reste quand la fenêtre change de taille. */
  at() { const y = this.box.scrollTop - this.off(), x = this.rows.find((q) => q.y + q.h > y && !q.letter); return x && y > 0 ? x.from : null; }
  toLetter(c) { const x = this.rows.find((q) => q.letter === c); if (x) { this.box.scrollTop = x.y + this.off(); this.draw(); } }
  go(k) { const x = this.rows.find((q) => !q.letter && q.from <= k && k < q.to); if (x) this.box.scrollTop = x.y + this.off(); }
  draw() {
    if (!this.rows.length || !this.el.isConnected) return; const H = this.box.clientHeight || 900, y = this.box.scrollTop - this.off(), a = y - H * 0.5, b = y + H * 1.500, want = new Set();
    let lo = 0, hi = this.rows.length; while (lo < hi) { const m = (lo + hi) >> 1; this.rows[m].y + this.rows[m].h < a ? (lo = m + 1) : (hi = m); }
    for (let i = lo; i < this.rows.length && this.rows[i].y < b; i++) { want.add(i); if (this.live.has(i)) continue; const e = this.row(this.rows[i], i); e.style.top = `${this.rows[i].y}px`; this.live.set(i, e); this.el.append(e); }
    for (const [i, e] of this.live) if (!want.has(i)) { e.remove(); this.live.delete(i); } this.fresh = false;
  }
  destroy() { this.ro.disconnect(); this.box.removeEventListener("scroll", this.move); }
}
