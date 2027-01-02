/* « Ta musique au fil du temps » : une frise, de 1990 à aujourd'hui. Chaque année est une colonne de pochettes, d'autant plus haute que tu en as.
   Celle que tu choisis s'ouvre, son chiffre roule dans le titre, et ses morceaux sont dessous. Les décennies se choisissent aussi. */
import { h, fill, animated, lively, clamp, plural, tr, num } from "./lib.js";
import { S } from "./store.js";
import { cover } from "./parts.js";

const FROM = 1990, OLDEST = 1950, WIDE = 4.5;             // (WIDE : ce que l'année ouverte prend, en colonnes)
export const yearOf = (t) => { const y = parseInt(String(t.year || "").slice(0, 4), 10); return y >= OLDEST && y <= new Date().getFullYear() + 1 ? y : 0; };
export const decade = (y) => Math.floor(y / 10) * 10;
/* « 1997 », « Années 90 », « Années 2000 ». */
export const label = (a, b) => (a === b ? String(a) : tr(`Années ${a < 2000 ? a - 1900 : a}`));
const top = (ts, f) => { const n = new Map(); for (const t of ts) { const k = f(t); if (k) n.set(k, (n.get(k) || 0) + 1); } return [...n].sort((x, y) => y[1] - x[1]); };
export const styles = (ts) => top(ts, (t) => (t.genre && t.genre !== S.settings.unknown_genre ? t.genre : "")).filter(([, n], i, L) => !i || n > L[0][1] * 0.45).slice(0, 2).map(([k]) => k);
/* Ses plus belles pochettes : les mieux notées, pas deux fois la même. */
function best(ts, n) { const seen = new Set(), out = []; for (const t of [...ts].sort((x, y) => !!y.cv - !!x.cv || (y.rating || 0) - (x.rating || 0))) { const k = t.cv ? t.album || t.cv : t.uid; if (seen.has(k)) continue; seen.add(k); out.push(t); if (out.length === n) break; } return out; }

/* Le titre de la page : les chiffres roulent d'une année à l'autre, dans le sens du temps. */
export class Rouleau {
  constructor() { this.el = h("h1.yr"); this.now = ""; }
  set(text, dir = 1) {
    if (text === this.now) return; const was = this.now, roll = /^\d{4}$/.test(text) && /^\d{4}$/.test(was); this.now = text; this.el.setAttribute("aria-label", text);
    if (!/^\d{4}$/.test(text)) { fill(this.el, text); if (animated() && was) this.el.animate([{ transform: `translateX(${dir * 0.35}em)`, opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 340, easing: "cubic-bezier(.2,.9,.25,1)" }); return; }
    if (!roll) { fill(this.el, [...text].map((c) => h("span.yr-d", h("i", c)))); if (animated() && was) this.el.animate([{ transform: `translateX(${dir * 0.35}em)`, opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 340, easing: "cubic-bezier(.2,.9,.25,1)" }); return; }
    [...text].forEach((c, i) => { const d = this.el.children[i], e = d.firstChild, old = e.textContent; if (old === c) return; e.textContent = c; if (!lively()) return; d.dataset.was = old; for (const a of d.getAnimations({ subtree: true })) a.cancel(); const o = { duration: 420, delay: (3 - i) * 28, easing: "cubic-bezier(.3,1.25,.45,1)", fill: "backwards" }, y = dir * 104;
      e.animate([{ transform: `translateY(${y}%)` }, { transform: "none" }], o); d.animate([{ transform: "none", visibility: "visible" }, { transform: `translateY(${-y}%)`, visibility: "visible" }], { ...o, pseudoElement: "::after", fill: "both" }); });
  }
}

export class Frise {
  /* `onpick(a, b)` : une année (a = b) ou une décennie. `onnone()` : ceux qui n'ont pas d'année. */
  constructor(onpick, onnone) {
    Object.assign(this, { onpick, onnone, a: 0, b: 0, by: new Map(), cols: new Map(), decs: new Map(), sig: "", live: 0 });
    this.row = h("div.fz-r"); this.el = h("div.fz", { role: "slider", tabindex: "0", "aria-label": "Année" }, this.row); this.box = h("div.fz-box", this.el, (this.none = h("button.btn.small.ghost.fz-none", { hidden: true, onclick: () => this.onnone() })));
    this.el.addEventListener("keydown", (e) => { const k = { ArrowLeft: -1, ArrowRight: 1, Home: -1e4, End: 1e4, PageUp: 10, PageDown: -10 }[e.key]; if (!k || e.ctrlKey || e.metaKey || e.altKey) return; e.preventDefault(); e.stopPropagation(); this.el.classList.remove("souris"); this.step(k); });
    new ResizeObserver(() => this.size()).observe(this.el);
    let turn = 0; this.el.addEventListener("wheel", (e) => { if (e.ctrlKey) return; e.preventDefault(); turn += Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY; if (Math.abs(turn) < 40) return; this.step(Math.sign(turn)); turn = 0; }, { passive: false });
    /* On clique, ou on glisse d'une année à l'autre. Les colonnes bougent pendant le geste : on vise leur place au repos. */
    this.row.addEventListener("pointerdown", (e) => { if (e.button) return; const d = e.target.closest(".fz-db"); if (d) return; const y = e.target.closest(".fz-y"); if (!y) return; this.pick(this.near(+y.dataset.y)); this.el.classList.add("souris"); this.el.focus({ preventScroll: true }); const x0 = e.clientX; let from = null;
      const mv = (ev) => { if (from == null) { if (Math.abs(ev.clientX - x0) < 6) return; from = this.at(ev.clientX); this.row.classList.add("glisse"); } this.pick(this.near(this.at(ev.clientX))); }, up = () => { this.row.classList.remove("glisse"); removeEventListener("pointermove", mv); removeEventListener("pointerup", up); removeEventListener("pointercancel", up); }; addEventListener("pointermove", mv); addEventListener("pointerup", up); addEventListener("pointercancel", up); });
  }
  /* Autant de pochettes que la colonne peut en montrer, et les années une fois sur cinq si c'est serré. */
  size() { const w = this.el.clientWidth, H = this.el.clientHeight - 62, n = this.cols.size; if (!w || !n) return; const W = (w / (n + 3.5)) * 4.5; this.row.style.setProperty("--n", n); this.row.classList.toggle("serre", w / n < 21); for (const c of this.cols.values()) { const box = c.firstChild.firstChild, L = [...box.children], tall = c.k * H, k = Math.max(1, Math.min(L.length, Math.ceil(tall / W - 0.08))); L.forEach((e, i) => { e.hidden = i >= k; }); box.style.width = tall > W * k ? `${Math.ceil(tall / k)}px` : ""; } }
  at(x) { const r = this.row.getBoundingClientRect(), L = [...this.cols.keys()]; return L[clamp(Math.floor(((x - r.left) / r.width) * L.length), 0, L.length - 1)]; }
  /* L'année la plus proche où tu as quelque chose. */
  near(y) { let k = 0; for (const x of this.by.keys()) if (!k || Math.abs(x - y) < Math.abs(k - y)) k = x; return k; }
  step(n) {
    const L = [...this.by.keys()]; if (!L.length) return; const y = n > 0 ? this.b : this.a;
    if (Math.abs(n) === 10) return this.pick(this.near(clamp(y + n, L[0], L.at(-1)))); const i = n > 0 ? L.findIndex((x) => x > y) : L.findLastIndex((x) => x < y); this.pick(Math.abs(n) > 99 ? (n > 0 ? L.at(-1) : L[0]) : i < 0 ? (this.a === this.b ? y : n > 0 ? L.at(-1) : L[0]) : L[i]);
  }
  /* `ts` : ta musique. Rien n'est refait si rien n'a changé. */
  set(ts) {
    const lost = ts.reduce((n, t) => n + !yearOf(t), 0); this.none.hidden = !lost; this.none.textContent = tr(`${num(lost)} sans année`);
    const by = new Map(); for (const t of ts) { const y = yearOf(t); if (y) (by.get(y) || by.set(y, []).get(y)).push(t); }
    this.by = new Map([...by].sort((x, y) => x[0] - y[0])); const L = [...this.by.keys()]; if (!L.length) { this.sig = ""; return fill(this.row); }
    const lo = Math.min(FROM, decade(L[0])), hi = Math.max(new Date().getFullYear(), L.at(-1)), most = Math.max(...[...this.by.values()].map((x) => x.length)), art = new Map(L.map((y) => [y, best(this.by.get(y), 4)])), sig = JSON.stringify([lo, hi, L.map((y) => [y, this.by.get(y).length, art.get(y).map((t) => t.uid + (t.cv || ""))])]);
    if (sig === this.sig) return; const first = !this.sig; this.sig = sig; this.cols.clear(); this.decs.clear(); const D = [];
    for (let d = decade(lo); d <= hi; d += 10) {
      const ys = []; for (let y = Math.max(lo, d); y <= Math.min(hi, d + 9); y++) {
        const X = this.by.get(y) || [], k = X.length ? 0.14 + 0.86 * Math.sqrt(X.length / most) : 0, c = h("div.fz-y" + (X.length ? "" : ".vide") + (y % 5 ? "" : ".cinq"), { "data-y": y, style: { "--k": k.toFixed(3), "--i": y - lo }, "data-tip": X.length ? [y, plural(X.length, "morceau", "morceaux"), ...styles(X)].join(" · ") : null }, h("div.fz-b", h("div.fz-c", art.get(y)?.map((t) => cover(t, 9)))), h("span.fz-n", h("i", String(y).slice(0, 2)), String(y).slice(2)));
        c.k = k; this.cols.set(y, c); ys.push(c);
      }
      const n = ys.reduce((a, c) => a + (this.by.get(+c.dataset.y)?.length || 0), 0), e = h("div.fz-d", { style: { flexGrow: ys.length } }, h("div.fz-ys", ys), h("button.fz-db", { tabindex: "-1", disabled: !n, "data-tip": n ? plural(n, "morceau", "morceaux") : null, onclick: () => this.pick(Math.max(lo, d), Math.min(hi, d + 9)) }, h("span", label(d, d + 9)), n > 0 && h("small.mono", num(n)))); e.n = ys.length; this.decs.set(d, e); D.push(e);
    }
    fill(this.row, D); this.row.classList.toggle("enter", first && animated()); this.el.setAttribute("aria-valuemin", L[0]); this.el.setAttribute("aria-valuemax", L.at(-1)); this.size(); this.show(); this.mark(this.live);
  }
  pick(a, b = a) { if (!a || (a === this.a && b === this.b)) return; const dir = a + b >= this.a + this.b ? 1 : -1; this.a = a; this.b = b; this.show(); this.onpick(a, b, dir); }
  show() {
    const one = this.a === this.b; for (const [y, c] of this.cols) { const on = one && y === this.a; c.classList.toggle("on", on); c.classList.toggle("in", !one && y >= this.a && y <= this.b); c.style.flexGrow = on ? WIDE : 1; }
    for (const [d, e] of this.decs) { const on = !one && decade(this.a) === d, has = one && decade(this.a) === d; e.classList.toggle("on", on); e.style.flexGrow = e.n + (has ? WIDE - 1 : 0); }
    this.el.setAttribute("aria-valuenow", this.a); this.el.setAttribute("aria-valuetext", label(this.a, this.b));
  }
  /* L'année du morceau qui joue. */
  mark(y) { this.cols.get(this.live)?.classList.remove("live"); this.live = y; this.cols.get(y)?.classList.add("live"); }
  list() { const out = []; for (const [y, ts] of this.by) if (y >= this.a && y <= this.b) out.push(...ts); return out; }
}
/* « Voyager dans le temps » : d'une année à l'autre, du plus ancien au plus récent. Tes mieux notés d'abord, et jamais deux fois le même voyage. */
export function trip(by, from) {
  const L = [...by].filter(([y]) => y >= from), n = L.length < 6 ? 4 : L.length < 12 ? 3 : L.length < 22 ? 2 : 1;
  return L.flatMap(([, ts]) => ts.map((t) => [(t.rating || 2.4) + Math.random() * 2, t]).sort((a, b) => b[0] - a[0]).slice(0, n).map((x) => x[1]));
}
