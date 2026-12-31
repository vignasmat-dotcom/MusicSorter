/* De A à Z, sur le côté : un clic ou un glissé, et la liste est à la bonne lettre. */
import { h, fill, fold } from "./lib.js";
export const letterOf = (s) => { const c = fold(s).replace(/^[^a-z0-9]+/, "").charAt(0).toUpperCase(); return /[A-Z]/.test(c) ? c : "#"; };
const ALL = ["#", ..."ABCDEFGHIJKLMNOPQRSTUVWXYZ"];
export class Letters {
  /* `jump(lettre)` : y aller. Les lettres sans rien mènent à la suivante. */
  constructor(jump) {
    this.jump = jump; this.have = new Set(); this.sig = ""; this.bub = h("b.az-bub"); this.el = h("div.az", { "aria-label": "Aller à une lettre", role: "group", hidden: true, onpointerdown: (e) => this.drag(e) }); this.off = [];
  }
  /* `letters` : celles qui existent, dans l'ordre de la liste. Trop peu : la barre ne sert à rien. */
  set(letters) { const L = [...new Set(letters)], sig = L.join(""); if (sig === this.sig) return; this.sig = sig; this.have = new Set(L); this.el.hidden = L.length < 6; if (this.el.hidden) return; fill(this.el, ALL.map((c) => h("button", { "data-l": c, tabindex: "-1", class: this.have.has(c) ? "" : "no" }, c)), this.bub); }
  drag(e) {
    e.preventDefault(); const bs = [...this.el.querySelectorAll("button")], r = this.el.getBoundingClientRect(); let was = ""; const go = (ev) => { const i = Math.min(bs.length - 1, Math.max(0, Math.floor(((ev.clientY - r.top) / r.height) * bs.length))), c = bs[i].dataset.l, at = this.near(c); this.bub.style.top = `${((i + 0.5) / bs.length) * 100}%`; if (!at || at === was) return; was = at; this.bub.textContent = at; this.mark(at); this.jump(at); };
    this.el.setPointerCapture(e.pointerId); this.el.classList.add("on"); go(e); this.el.addEventListener("pointermove", go); this.el.addEventListener("pointerup", () => { this.el.removeEventListener("pointermove", go); this.el.classList.remove("on"); }, { once: true });
  }
  near(c) { const i = ALL.indexOf(c); for (let k = i; k < ALL.length; k++) if (this.have.has(ALL[k])) return ALL[k]; for (let k = i; k >= 0; k--) if (this.have.has(ALL[k])) return ALL[k]; return ""; }
  /* La lettre où l'on se trouve. */
  mark(c) { if (c === this.at) return; this.at = c; for (const b of this.el.querySelectorAll("button")) b.classList.toggle("cur", b.dataset.l === c); }
}

