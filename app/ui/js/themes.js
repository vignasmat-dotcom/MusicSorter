/* L'habit de l'application. « Couleur » : il suit la pochette qui joue. Les autres ambiances gardent les leurs. Et ta photo derrière tout ça. */
import { $, h, icon, api, act, bus, toast, spread, clamp, resized, touchy, debounce } from "./lib.js";
import { S, set, memo, track, styleColor } from "./store.js";
import { resetPalette } from "./wave.js";
import { ofImage, rgb } from "./couleurs.js";
import { teinte, dress, hex, unhex, SIGNATURE } from "./teinte.js";
import { P } from "./player.js";
import { partAt } from "./temps.js";

export const SKINS = [
  { id: "couleur", name: "Couleur", accent: "#ff8a66", sol: "#2132ff", encre: "#ffffff", fond: "#1206d9", w: ["#ffffff", "#ffffff", "#ff8a66"] },
  { id: "cabine", name: "Cabine", accent: "#1f93ff", sol: "#000000", encre: "#f1f4f7", fond: "#0c0e11", w: ["#1f5cff", "#ff9a2b", "#ffffff"] },
  { id: "studio", name: "Studio", accent: "#ff8a1f", sol: "#1c1e21", encre: "#f3f5f7", fond: "#121416", w: ["#1f5cff", "#ff9a2b", "#ffffff"] },
  { id: "nuit", name: "Bleu nuit", accent: "#3da2ff", sol: "#040b1e", encre: "#eef4ff", fond: "#0a1634", w: ["#2a6bff", "#35c4ff", "#f2fbff"] },
  { id: "neon", name: "Néon", accent: "#ff3bd4", sol: "#0b0418", encre: "#f8f2ff", fond: "#190a33", w: ["#6f33ff", "#ff35b8", "#b9fbff"] },
  { id: "vinyle", name: "Vinyle", accent: "#f08a32", sol: "#130d09", encre: "#f9eedd", fond: "#21170f", w: ["#c0452c", "#f0a24a", "#fff4df"] },
  { id: "rouge", name: "Rouge club", accent: "#ff3030", sol: "#0d0203", encre: "#fff0ee", fond: "#230709", w: ["#b3121f", "#ff5236", "#ffe9e2"] },
  { id: "clair", name: "Clair", accent: "#1f93ff", sol: "#eef1f4", encre: "#11151a", fond: "#dde3e9", w: ["#1d4fe0", "#f07d14", "#1a2027"] },
];
const light = () => S.settings.theme_mode === "light", follows = () => S.settings.skin === "couleur";
export const current = () => (follows() ? "couleur" : light() ? "clair" : SKINS.some((x) => x.id === S.settings.skin) ? S.settings.skin : "couleur");
/* Jour ou nuit, sans perdre l'ambiance choisie. */
export const flip = (e) => spread(() => set({ theme_mode: light() ? "dark" : "light" }), e?.currentTarget);

/* ------------------------------------------------------------------ la couleur du moment */
let worn = "", bar = "";
/* Les couleurs de la dernière pochette (retenues d'une fois sur l'autre), ou celle que tu as choisie une fois pour toutes. */
const seeds = () => (/^#[0-9a-f]{6}$/i.test(S.settings.tint || "") ? [S.settings.tint] : memo.get("teinte", SIGNATURE.map(hex))).map(unhex);
function robe() {
  if (follows()) return teinte(seeds(), !light()); const k = SKINS.find((x) => x.id === current()), ac = /^#[0-9a-f]{6}$/i.test(S.settings.accent || "") ? S.settings.accent : k.accent;
  return { ...dress(unhex(k.sol), unhex(k.encre), unhex(ac), unhex(k.fond)), "--w-lo": k.w[0], "--w-mid": k.w[1], "--w-hi": k.w[2] };
}
function wear(from) {
  const T = robe(), sig = JSON.stringify(T); if (sig === worn) return; const first = !worn; worn = sig; memo.set("robe", T);
  const put = () => {
    const r = document.documentElement; for (const k of ["--w-lo", "--w-mid", "--w-hi"]) if (!T[k]) r.style.removeProperty(k); for (const [k, v] of Object.entries(T)) r.style.setProperty(k, v);
    const e = unhex(T["--t-encre"]), s = unhex(T["--t-sol"]); r.dataset.encre = e[0] + e[1] + e[2] > 380 ? "blanche" : "noire"; r.toggleAttribute("data-nuit", s[0] + s[1] + s[2] < 130); resetPalette(); bus.emit("palette");
    if (T["--t-sol"] !== bar) { bar = T["--t-sol"]; api("window", { action: "theme", bg: bar }, { quiet: true }).catch(() => {}); }
  };
  first || from === null ? put() : spread(put, from);
}
/* Ce que porte l'application, pour habiller pareil le mini-lecteur. */
export const outfit = () => { const r = document.documentElement; return { data: { ...Object.fromEntries(["theme", "skin", "anim", "encre"].map((k) => [k, r.dataset[k] || ""])) }, nuit: r.hasAttribute("data-nuit"), css: worn ? JSON.parse(worn) : {} }; };
/* Les couleurs d'un morceau, pour une zone à elle seule (une platine, une carte) ; rien quand l'ambiance ne suit pas la musique. */
export async function colours(t, url = t?.cv ? `/cover/${t.uid}?s=128&v=${t.cv}` : "") { if (!follows() || S.settings.tint) return null; let cols = await ofImage(url); if (!cols.length) { const s = t ? styleColor(t.genre) : ""; cols = /^(#|oklch)/.test(s) ? [rgb(s)] : []; } return cols.length ? teinte(cols, !light()) : null; }
export function tint(el, T) { el.classList.toggle("teinte", !!T); for (const k of [...el.style]) if (/^--[ti]-/.test(k)) el.style.removeProperty(k); if (T) for (const [k, v] of Object.entries(T)) el.style.setProperty(k, v); }
/* Un morceau commence : sa pochette donne la couleur, sinon son style. Pendant un mix, elle suit chaque morceau. */
let turn = 0, seen = "";
const spot = (uid) => (deck && air?.isConnected ? air : null) || document.querySelector(`.af-art`) || (uid && document.querySelector(`.t-row[data-uid="${uid}"] .c-cover`)) || document.querySelector("#player .p-jog");
let deck = 0, air = null, poster = null;
/* Rien ne joue : l'affiche de l'accueil donne sa couleur. */
export const showing = (t) => { poster = t; follow(); };
/* Une platine prend l'antenne : la couleur part de son onde (`from`), qui se remet donc à défiler en premier. */
export const onDeck = (uid, from) => { if (uid !== deck) { deck = uid; air = from; follow(); } };
async function follow() {
  if (!(P.kind || deck || poster) || !follows()) return; const c = P.parts && !deck ? partAt(P) : null, t = track(deck || (c ? c.uid : P.uid || P.twin)) || (P.kind ? null : poster), url = t?.cv ? `/cover/${t.uid}?s=128&v=${t.cv}` : (!deck && P.coverSrc) || "", key = `${deck || P.kind}|${c?.uid || P.id || t?.uid}|${url}|${t?.genre}`; if (key === seen) return; seen = key;
  const my = ++turn, own = await ofImage(url); let cols = own; if (!cols.length) { const s = t ? styleColor(t.genre) : ""; cols = /^(#|oklch)/.test(s) ? [rgb(s)] : []; } if (my !== turn || !cols.length) return;
  memo.set("teinte", cols.slice(0, 4).map(hex)); if (!S.settings.tint) wear(spot(t?.uid));
}
bus.on("playing", () => { if (P.kind) deck = 0; follow(); }); let part = -1; bus.on("time", () => { if (!P.parts) return; const i = P.parts.indexOf(partAt(P)); if (i !== part) { part = i; follow(); } });

export function applyTheme() {
  const s = S.settings, r = document.documentElement; r.dataset.theme = light() ? "light" : "dark"; r.dataset.skin = current(); r.dataset.anim = s.anim_mode === "off" ? "off" : s.anim_mode === "lite" || (s.anim_mode !== "full" && memo.get("lite")) ? "lite" : "on";
  r.toggleAttribute("data-touch", s.touch_mode === "on" || (s.touch_mode !== "off" && matchMedia("(pointer: coarse)").matches)); r.style.setProperty("--ui", clamp((s.ui_scale || 100) / 100, 0.7, 2.5)); resized();
  photo(); wear(null); requestAnimationFrame(() => bus.emit("palette"));
}

/* Un doigt sur l'écran d'un PC portable : on propose, une seule fois. */
addEventListener("pointerdown", function first(e) { if (e.pointerType !== "touch") return; removeEventListener("pointerdown", first, true); if (S.settings.touch_mode !== "auto" || touchy() || memo.get("doigt")) return; memo.set("doigt", true); setTimeout(() => toast("Tu utilises l’écran tactile ?", "info", { label: "Agrandir les boutons", action: () => set({ touch_mode: "on" }) }), 600); }, true);

/* ------------------------------------------------------------------ la photo */
let shown = ""; const url = (w = innerWidth * (devicePixelRatio || 1)) => `/fond?v=${S.settings.backdrop}&b=${S.settings.backdrop_blur}&w=${Math.ceil(w)}`;
/* En plein jour, il en faut davantage pour que le texte reste lisible. */
const veil = (x) => (light() ? Math.min(0.96, 0.4 + 0.0058 * x) : clamp(x, 0, 95) / 100).toFixed(2);
function photo() {
  const s = S.settings, r = document.documentElement, on = !!s.backdrop; let e = $("#fond"); r.toggleAttribute("data-photo", on); r.style.setProperty("--voile", veil(s.backdrop_dim)); if (!on) { e?.remove(); shown = ""; return; }
  if (!e) { e = h("div", { id: "fond", "aria-hidden": "true" }); document.body.prepend(e); } const u = url(); if (u === shown) return; shown = u; const im = new Image(); im.onload = () => { if (u !== shown) return; e.style.backgroundImage = `url("${u}")`; e.classList.add("on"); }; im.onerror = () => { if (u === shown) { e.classList.remove("on"); r.removeAttribute("data-photo"); } }; im.src = u;
}
addEventListener("resize", debounce(() => { if (S.settings.backdrop) photo(); }, 600));

/* ------------------------------------------------------------------ les vignettes et la photo, dans Réglages › Apparence */
const bars = [3, 6, 4, 8, 5, 9, 6, 10, 7, 9, 4, 7, 5, 8, 3, 6];
export function gallery(after) {
  const box = h("div.skins", { role: "group", "aria-label": "Ambiance" }), draw = () => { for (const b of box.children) b.setAttribute("aria-pressed", String(b.dataset.id === current())); };
  box.append(...SKINS.map((x) => h("button.skin", { "data-id": x.id, onclick: (e) => spread(() => { set(x.id === "couleur" ? { skin: "couleur", tint: "", theme_mode: "light" } : x.id === "clair" ? { skin: S.settings.skin === "couleur" ? "cabine" : S.settings.skin, theme_mode: "light" } : { theme_mode: "dark", skin: x.id, accent: x.accent }); draw(); after?.(); }, e.currentTarget) },
    h("span.skin-p", { style: { "--sb": x.sol, "--st": x.encre, "--sa": x.accent, "--c1": x.w[0], "--c2": x.w[1], "--c3": x.w[2] } }, h("u", "Aa"), h("s", bars.map((n) => h("i", { style: { height: `${n * 10}%` } }))), h("em")), h("b", x.name)))); draw(); return box;
}
export function photoRow(redraw) {
  const has = !!S.settings.backdrop, range = (k, label, hi) => { const i = h("input", { type: "range", min: 0, max: hi, step: 1, value: S.settings[k], "aria-label": label, oninput: () => { i.style.setProperty("--v", i.value / hi); if (k === "backdrop_dim") document.documentElement.style.setProperty("--voile", veil(i.value)); }, onchange: () => set({ [k]: +i.value }) }); i.style.setProperty("--v", S.settings[k] / hi); return h("div.row.set-size", i); };
  const choose = act(async () => { const { paths } = await api("pick", { kind: "image", title: "Choisis une photo" }); if (!paths[0]) return; await api("backdrop", { path: paths[0] }); redraw(); }), row = (label, hint, ctl) => h("div.set-r", h("div.grow", h("b", label), hint && h("small", hint)), ctl);
  return [h("div.set-r", h("span.ph-v", { style: has ? { backgroundImage: `url("/fond?v=${S.settings.backdrop}&b=0&w=1280")` } : {} }, !has && icon("image")), h("div.grow", h("b", "Ta photo en fond"), h("small", has ? "Elle passe derrière toutes les pages." : "Une image à toi derrière l’interface, floutée juste ce qu’il faut.")), h("div.row", has && h("button.btn.small.ghost", { onclick: act(async () => { await api("backdrop"); redraw(); }) }, "Enlever"), h("button.btn.small", { onclick: choose }, has ? "Changer" : "Choisir"))),
    has && row("Flou", "", range("backdrop_blur", "Flou", 100)), has && row(light() ? "Éclaircir" : "Assombrir", "Pour que tout reste lisible.", range("backdrop_dim", "Assombrir", 95))];
}
