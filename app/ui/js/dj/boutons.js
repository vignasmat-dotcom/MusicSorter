/* Boutons rotatifs et curseurs, comme sur une table : glisser pour régler, double-clic pour revenir au milieu, molette pour ajuster. */
import { h, clamp } from "../lib.js";

/* Glisser avec Maj : dix fois plus fin. `px` : pixels pour toute la course. */
function drag(el, { get, set, reset, px, axis = "y", jump = false, step = 0.02 }) {
  el.addEventListener("pointerdown", (e) => {
    if (e.button) return; e.preventDefault(); el.focus?.({ preventScroll: true }); el.setPointerCapture(e.pointerId); el.classList.add("grab"); const len = () => (typeof px === "function" ? px() : px); let x = axis === "y" ? -e.clientY : e.clientX, v = get();
    if (jump) { const r = el.getBoundingClientRect(), cap = 0.06, at = axis === "y" ? (r.bottom - e.clientY) / r.height : (e.clientX - r.left) / r.width; if (Math.abs(at - v) > cap) set((v = clamp(at, 0, 1))); }
    const mv = (ev) => { const y = axis === "y" ? -ev.clientY : ev.clientX, d = (y - x) / len() / (ev.shiftKey ? 10 : 1); x = y; v = clamp(v + d, 0, 1); set(v); }, up = () => { el.removeEventListener("pointermove", mv); el.classList.remove("grab"); };
    el.addEventListener("pointermove", mv); el.addEventListener("pointerup", up, { once: true }); el.addEventListener("pointercancel", up, { once: true });
  });
  if (reset != null) el.addEventListener("dblclick", (e) => { e.preventDefault(); set(reset); });
  el.addEventListener("wheel", (e) => { e.preventDefault(); set(clamp(get() - Math.sign(e.deltaY) * step * (e.shiftKey ? 0.2 : 1), 0, 1)); }, { passive: false });
  el.addEventListener("keydown", (e) => { const d = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1 }[e.key]; if (d) { e.preventDefault(); e.stopPropagation(); set(clamp(get() + d * step, 0, 1)); } else if (e.key === "Home" && reset != null) { e.preventDefault(); set(reset); } });
}
/* `mid` : l'arc part du milieu (égaliseur), sinon de la gauche. */
export function knob({ label, get, set, reset = 0.5, mid = true, tip = "", cls = "", say = (v) => `${Math.round(v * 100)} %` }) {
  const el = h("div.kn", { class: cls, tabindex: "0", role: "slider", "aria-label": tip || label, "aria-valuemin": "0", "aria-valuemax": "100", "data-tip": tip }, h("i.kn-r"), h("i.kn-d", h("i")), h("span", label)); let was = -1;
  el.sync = () => { const v = get(); if (Math.abs(v - was) < 0.002) return; was = v; const a = v * 270, z = mid ? 135 : 0; el.style.setProperty("--a", `${a - 135}deg`); el.style.setProperty("--f", `${Math.min(a, z)}deg`); el.style.setProperty("--t", `${Math.max(a, z)}deg`); el.classList.toggle("shut", mid && v < 0.005); el.setAttribute("aria-valuenow", Math.round(v * 100)); el.setAttribute("aria-valuetext", say(v)); };
  drag(el, { get, set: (v) => { if (reset != null && Math.abs(v - reset) < 0.008) v = reset; set(v); el.sync(); }, reset, px: 150 }); el.sync(); return el;
}
export function fader({ label, get, set, reset = null, axis = "y", tip = "", cls = "", say = (v) => `${Math.round(v * 100)} %`, step }) {
  const cap = h("i.fd-c"), el = h("div.fd", { class: `${axis === "y" ? "fv" : "fh"} ${cls}`, tabindex: "0", role: "slider", "aria-label": label, "aria-orientation": axis === "y" ? "vertical" : "horizontal", "data-tip": tip }, h("i.fd-t"), cap); let was = -1;
  el.sync = () => { const v = get(); if (Math.abs(v - was) < 0.0005) return; was = v; el.style.setProperty("--v", v.toFixed(4)); el.setAttribute("aria-valuetext", say(v)); }; drag(el, { get, set: (v) => { if (reset != null && Math.abs(v - reset) < 0.006) v = reset; set(v); el.sync(); }, reset, px: () => (axis === "y" ? el.clientHeight : el.clientWidth) * 0.88, axis, jump: true, step }); el.sync(); return el;
}
/* Bouton qui agit tant qu'on appuie (souris, doigt, clavier). */
export function press(el, down, up) {
  let on = false; const go = (e) => { if (e.button || on) return; on = true; el.classList.add("down"); try { el.setPointerCapture?.(e.pointerId); } catch { /* clavier */ } down(e); }, end = () => { if (!on) return; on = false; el.classList.remove("down"); up?.(); };
  el.addEventListener("pointerdown", go); for (const ev of ["pointerup", "pointercancel", "lostpointercapture"]) el.addEventListener(ev, end); el.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && !e.repeat) { e.preventDefault(); e.stopPropagation(); go(e); } }); el.addEventListener("keyup", (e) => { if (e.key === "Enter" || e.key === " ") end(); }); addEventListener("blur", end); return el;
}
