/* Les ambiances : boîtier, voyants, ondes, lumière. Et ta photo derrière tout ça. */
import { $, h, icon, api, act, bus, toast, fadeTheme, clamp, resized, touchy, debounce } from "./lib.js";
import { S, set, memo } from "./store.js";
import { resetPalette } from "./wave.js";

export const SKINS = [
  { id: "cabine", name: "Cabine", accent: "#1f93ff", b: "#000000", f: "#17191c", k: "#33383f", t: "#f1f4f7", w: ["#1f5cff", "#ff9a2b", "#ffffff"] },
  { id: "studio", name: "Studio", accent: "#ff8a1f", b: "#191b1e", f: "#2d3136", k: "#565e67", t: "#f3f5f7", w: ["#1f5cff", "#ff9a2b", "#ffffff"] },
  { id: "nuit", name: "Bleu nuit", accent: "#3da2ff", b: "#030817", f: "#11203b", k: "#33507d", t: "#eef4ff", w: ["#2a6bff", "#35c4ff", "#f2fbff"] },
  { id: "neon", name: "Néon", accent: "#ff3bd4", b: "#06020f", f: "#1c1036", k: "#4b2f82", t: "#f8f2ff", w: ["#6f33ff", "#ff35b8", "#b9fbff"] },
  { id: "vinyle", name: "Vinyle", accent: "#f08a32", b: "#0e0a07", f: "#291f16", k: "#5f4b35", t: "#f9eedd", w: ["#c0452c", "#f0a24a", "#fff4df"] },
  { id: "rouge", name: "Rouge club", accent: "#ff3030", b: "#080102", f: "#240d0e", k: "#5c2b2c", t: "#fff0ee", w: ["#b3121f", "#ff5236", "#ffe9e2"] },
  { id: "clair", name: "Clair", accent: "#1f93ff", b: "#e8ebee", f: "#ffffff", k: "#aab4be", t: "#11151a", w: ["#1d4fe0", "#f07d14", "#1a2027"] },
];
const light = () => S.settings.theme_mode === "light"; export const current = () => (light() ? "clair" : SKINS.some((x) => x.id === S.settings.skin) ? S.settings.skin : "cabine");
/* Du clair au sombre et retour, sans perdre l'ambiance choisie. */
export const flip = () => fadeTheme(() => set({ theme_mode: light() ? "dark" : "light" }));

let bar = "", shown = "";
export function applyTheme() {
  const s = S.settings, r = document.documentElement; r.dataset.theme = light() ? "light" : "dark"; r.dataset.skin = current(); r.dataset.anim = s.anim_mode === "off" ? "off" : s.anim_mode === "lite" || (s.anim_mode !== "full" && memo.get("lite")) ? "lite" : "on";
  const ac = /^#[0-9a-f]{6}$/i.test(s.accent || "") ? s.accent : "#1f93ff", [R, G, B] = [1, 3, 5].map((i) => { const c = parseInt(ac.slice(i, i + 2), 16) / 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.400; });
  r.toggleAttribute("data-touch", s.touch_mode === "on" || (s.touch_mode !== "off" && matchMedia("(pointer: coarse)").matches)); r.style.setProperty("--accent", ac); r.style.setProperty("--on-accent", 0.2126 * R + 0.7152 * G + 0.0722 * B > 0.2 ? "#00101f" : "#fff"); r.style.setProperty("--ui", clamp((s.ui_scale || 100) / 100, 0.7, 2.500)); resized();
  const bg = SKINS.find((x) => x.id === current()).b; if (bg !== bar) { bar = bg; api("window", { action: "theme", bg }, { quiet: true }).catch(() => {}); }
  photo(); resetPalette(); requestAnimationFrame(() => bus.emit("palette"));
}

/* Un doigt sur l'écran d'un PC portable : on propose, une seule fois. */
addEventListener("pointerdown", function first(e) { if (e.pointerType !== "touch") return; removeEventListener("pointerdown", first, true); if (S.settings.touch_mode !== "auto" || touchy() || memo.get("doigt")) return; memo.set("doigt", true); setTimeout(() => toast("Tu utilises l’écran tactile ?", "info", { label: "Agrandir les boutons", action: () => set({ touch_mode: "on" }) }), 600); }, true);

/* ------------------------------------------------------------------ la photo */
const url = (w = innerWidth * (devicePixelRatio || 1)) => `/fond?v=${S.settings.backdrop}&b=${S.settings.backdrop_blur}&w=${Math.ceil(w)}`;
/* En clair, il en faut davantage pour que le texte gris reste lisible. */
const veil = (x) => (light() ? Math.min(0.96, 0.4 + 0.0058 * x) : clamp(x, 0, 95) / 100).toFixed(2);
function photo() {
  const s = S.settings, r = document.documentElement, on = !!s.backdrop; let e = $("#fond"); r.toggleAttribute("data-photo", on); r.style.setProperty("--voile", veil(s.backdrop_dim)); if (!on) { e?.remove(); shown = ""; return; }
  if (!e) { e = h("div", { id: "fond", "aria-hidden": "true" }); document.body.prepend(e); } const u = url(); if (u === shown) return; shown = u; const im = new Image(); im.onload = () => { if (u !== shown) return; e.style.backgroundImage = `url("${u}")`; e.classList.add("on"); }; im.onerror = () => { if (u === shown) { e.classList.remove("on"); r.removeAttribute("data-photo"); } }; im.src = u;
}
addEventListener("resize", debounce(() => { if (S.settings.backdrop) photo(); }, 600));

/* ------------------------------------------------------------------ les vignettes et la photo, dans Réglages › Apparence */
const bars = [3, 6, 4, 8, 5, 9, 6, 10, 7, 9, 4, 7, 5, 8, 3, 6];
export function gallery() {
  const box = h("div.skins", { role: "group", "aria-label": "Ambiance" }), draw = () => { for (const b of box.children) b.setAttribute("aria-pressed", String(b.dataset.id === current())); };
  box.append(...SKINS.map((x) => h("button.skin", { "data-id": x.id, onclick: () => fadeTheme(() => { set(x.id === "clair" ? { theme_mode: "light" } : { theme_mode: "dark", skin: x.id, accent: x.accent }); draw(); }) },
    h("span.skin-p", { style: { "--sb": x.b, "--sf": x.f, "--sk": x.k, "--st": x.t, "--sa": x.accent, "--c1": x.w[0], "--c2": x.w[1], "--c3": x.w[2] } }, h("i"), h("span", h("u"), h("s", bars.map((n) => h("i", { style: { height: `${n * 10}%` } }))), h("em"))), h("b", x.name)))); draw(); return box;
}
export function photoRow(redraw) {
  const has = !!S.settings.backdrop, range = (k, label, hi) => { const i = h("input", { type: "range", min: 0, max: hi, step: 1, value: S.settings[k], "aria-label": label, oninput: () => { i.style.setProperty("--v", i.value / hi); if (k === "backdrop_dim") document.documentElement.style.setProperty("--voile", veil(i.value)); }, onchange: () => set({ [k]: +i.value }) }); i.style.setProperty("--v", S.settings[k] / hi); return h("div.row.set-size", i); };
  const choose = act(async () => { const { paths } = await api("pick", { kind: "image", title: "Choisis une photo" }); if (!paths[0]) return; await api("backdrop", { path: paths[0] }); redraw(); }), row = (label, hint, ctl) => h("div.set-r", h("div.grow", h("b", label), hint && h("small", hint)), ctl);
  return [h("div.set-r", h("span.ph-v", { style: has ? { backgroundImage: `url("/fond?v=${S.settings.backdrop}&b=0&w=1280")` } : {} }, !has && icon("image")), h("div.grow", h("b", "Ta photo en fond"), h("small", has ? "Elle passe derrière toutes les pages." : "Une image à toi derrière l’interface, floutée juste ce qu’il faut.")), h("div.row", has && h("button.btn.small.ghost", { onclick: act(async () => { await api("backdrop"); redraw(); }) }, "Enlever"), h("button.btn.small", { onclick: choose }, has ? "Changer" : "Choisir"))),
    has && row("Flou", "", range("backdrop_blur", "Flou", 100)), has && row(light() ? "Éclaircir" : "Assombrir", "Pour que tout reste lisible.", range("backdrop_dim", "Assombrir", 95))];
}
