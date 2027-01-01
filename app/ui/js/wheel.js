/* Roue des tonalités (Camelot) : les couleurs voisines se mixent. Clique une clé, elle passe en haut. */
import { clamp, tr, lang } from "./lib.js";
import { letter } from "./langue.js";
import { keyColor } from "./store.js";

const NS = "http://www.w3.org/2000/svg", s = (tag, a = {}, ...kids) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(a)) e.setAttribute(k, v); e.append(...kids); return e; };
const A = ["La♭", "Mi♭", "Si♭", "Fa", "Do", "Sol", "Ré", "La", "Mi", "Si", "Fa♯", "Ré♭"], B = ["Si", "Fa♯", "Ré♭", "La♭", "Mi♭", "Si♭", "Fa", "Do", "Sol", "Ré", "La", "Mi"];
const note = (n) => (lang === "fr" ? n : letter(n));       // « La♭ » ici, « A♭ » ailleurs
export const keyName = (cam, long) => { const m = /^(\d+)([AB])$/.exec(cam || ""), minor = m?.[2] === "A"; return m ? note((minor ? A : B)[m[1] - 1]) + (long ? tr(minor ? " mineur" : " majeur") : !minor ? "" : lang === "fr" ? " m" : "m") : ""; };
/* Ce qui se mixe avec une clé : 1 = parfait … 4 = pour monter l'énergie. */
export function relation(from, to) {
  const a = /^(\d+)([AB])$/.exec(from || ""), b = /^(\d+)([AB])$/.exec(to || ""); if (!a || !b) return null;
  const d = (b[1] - a[1] + 12) % 12, same = a[2] === b[2];
  if (same && d === 0) return { r: 1, label: "Même tonalité" }; if (!same && d === 0) return { r: 2, label: b[2] === "B" ? "Relative majeure (plus lumineux)" : "Relative mineure (plus sombre)" };
  if (same && d === 1) return { r: 2, label: "Voisine : monte un peu" }; if (same && d === 11) return { r: 2, label: "Voisine : descend un peu" };
  if (same && d === 2) return { r: 4, label: "Coup de boost" }; if (!same && ((a[2] === "A" && d === 1) || (a[2] === "B" && d === 11))) return { r: 3, label: "Diagonale" };
  return null;
}
const pt = (r, deg) => { const t = ((deg - 90) * Math.PI) / 180; return `${(r * Math.cos(t)).toFixed(3)} ${(r * Math.sin(t)).toFixed(3)}`; };
const arc = (r0, r1, a, b) => `M${pt(r1, a)}A${r1} ${r1} 0 0 1 ${pt(r1, b)}L${pt(r0, b)}A${r0} ${r0} 0 0 0 ${pt(r0, a)}Z`;

export class Wheel {
  constructor(onpick) {
    this.onpick = onpick; this.turn = 0; this.sel = ""; this.seg = new Map();
    this.rot = s("g", { class: "wh-rot" }); this.big = s("text", { class: "wh-big", y: -2 }); this.name = s("text", { class: "wh-name", y: 9.500 }); this.num = s("text", { class: "wh-num", y: 18 });
    for (const [L, r0, r1] of [["B", 66, 98], ["A", 33, 65]]) for (let n = 1; n <= 12; n++) {
      const k = `${n}${L}`, mid = n * 30, r = (r0 + r1) / 2, [x, y] = pt(r, mid).split(" "), cnt = s("text", { class: "wh-n", y: L === "B" ? 8.500 : 6.800 }), lab = s("text", { class: "wh-k", y: L === "B" ? 0 : -0.500 }), nm = s("text", { class: "wh-m", y: L === "B" ? -7.500 : -6.500 }); lab.textContent = k; nm.textContent = keyName(k);
      const g = s("g", { class: "wh-seg", "data-l": L, tabindex: "0", role: "button", "aria-label": `${k}, ${keyName(k, true)}` }, s("path", { d: arc(r0, r1, mid - 14.500, mid + 14.500) }), s("g", { transform: `translate(${x} ${y})` }, s("g", { class: "wh-up" }, nm, lab, cnt)));
      g.style.setProperty("--k", keyColor(k)); g.addEventListener("click", () => this.onpick(k)); g.addEventListener("keydown", (e) => { if (e.key === "Enter") this.onpick(k); }); this.seg.set(k, { g, cnt }); this.rot.append(g);
    }
    this.el = s("svg", { class: "wheel", viewBox: "-104 -104 208 208", role: "group", "aria-label": tr("Roue des tonalités") }, this.rot, s("circle", { class: "wh-hole", r: 31 }), this.big, this.name, this.num, s("path", { class: "wh-mark", d: "M-3.200 -103.500h6.400l-3.200 5z" }));
    this.el.addEventListener("wheel", (e) => { e.preventDefault(); if (this.lock) return; this.lock = true; setTimeout(() => { this.lock = false; }, 130); const m = /^(\d+)([AB])$/.exec(this.sel || "8A"), n = ((+m[1] - 1 + (e.deltaY > 0 ? 1 : 11)) % 12) + 1; this.onpick(n + m[2]); }, { passive: false });
  }
  set(counts, sel, live = "") {
    const max = Math.max(1, ...Object.values(counts)), n = parseInt(sel) || 12, want = -(n % 12) * 30; let d = (want - this.turn) % 360; if (d > 180) d -= 360; if (d < -180) d += 360; this.turn += d; this.sel = sel;
    this.el.style.setProperty("--turn", `${this.turn}deg`); let sum = 0;
    for (const [k, { g, cnt }] of this.seg) { const c = counts[k] || 0, r = sel ? relation(sel, k) : null; if (r && r.r <= 3) sum += c; cnt.textContent = c || ""; g.style.setProperty("--full", (0.34 + 0.66 * Math.sqrt(clamp(c / max, 0, 1))).toFixed(3)); g.dataset.r = sel ? (r ? r.r : 0) : 9; g.classList.toggle("none", !c); g.classList.toggle("live", live === k); g.setAttribute("aria-pressed", String(k === sel)); }
    this.big.textContent = sel || "–"; this.name.textContent = sel ? keyName(sel, true) : ""; this.num.textContent = tr(sel ? `${sum} à mixer` : ""); this.el.style.setProperty("--sel", sel ? keyColor(sel) : "var(--text)");
  }
}
