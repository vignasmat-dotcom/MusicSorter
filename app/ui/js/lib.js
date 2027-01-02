/* Petits outils : DOM, icônes, appels au moteur, formats, fenêtres et bulles. */
import { fold } from "./noms.js";
import { tr, lang, LOC, DEC, AT, hold } from "./langue.js";
export { tr, lang, LOC, DEC, hold };
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];

/* h("div.card", {onclick, "data-x": 1}, enfants…) */
export function h(tag, props, ...kids) {
  if (props instanceof Node || typeof props === "string" || Array.isArray(props)) { kids.unshift(props); props = null; }
  const [name, ...cls] = tag.split(".");
  const el = document.createElement(name || "div");
  if (cls.length) el.className = cls.join(" ");
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className += (el.className ? " " : "") + v;
    else if (k === "style" && typeof v === "object") for (const [a, b] of Object.entries(v)) a.startsWith("--") ? el.style.setProperty(a, b) : (el.style[a] = b);
    else if (k === "html") el.innerHTML = v;
    else if (k in el && k !== "list" && typeof v !== "string") el[k] = v;
    else if (k === "value") el.value = v;
    else el.setAttribute(k, v === true ? "" : SAID.has(k) ? nb(tr(v)) : v);
  }
  add(el, kids);
  return el;
}
/* Les attributs qui se lisent. */
const SAID = new Set(["title", "placeholder", "aria-label", "data-tip", "alt"]);
/* Espaces insécables devant : ; ? ! et dans les guillemets. */
const nb = (s) => (lang !== "en" && /[«»:;?!%]/.test(s) ? s.replace(/« /g, "«\u00a0").replace(/ (?=[»:;?!%])/g, "\u00a0") : s);
export function add(el, kids) {
  for (const k of kids.flat(9)) if (k != null && k !== false && k !== "") el.append(typeof k === "string" ? nb(tr(k)) : k);
  return el;
}
export const fill = (el, ...kids) => { el.replaceChildren(); return add(el, kids); };

/* ------------------------------------------------------------------ icônes (traits, 24 × 24) */
const I = {
  home: "M4 11.500 12 4.500l8 7M6 10v9.500h12V10M10 19.500V14h4v5.500", sort: "M4 6h16M4 12h10M4 18h6M17 14v7m0 0-3-3m3 3 3-3",
  crates: "M3 9h18v11H3zM6 9V5m4 4V3m4 6V4m4 5V6M3 14h18",
  mix: "M5 3v8m0 6v4M12 3v3m0 6v9M19 3v11m0 6v1M2.5 14h5M9.500 9h5M16.500 17h5",
  radio: "M12 12.500a.5.5 0 1 0 0-1 .5.5 0 0 0 0 1zM8.500 15.500a5 5 0 0 1 0-7M15.500 8.500a5 5 0 0 1 0 7M5.750 18.250a8.840 8.840 0 0 1 0-12.500M18.250 5.750a8.840 8.840 0 0 1 0 12.500", note: "M5 4h14v10.500L13.500 20H5zM13.500 20v-5.500H19M8.500 8.500h7M8.500 12h4", artist: "M12 12.500a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.500 20.500c.5-3.700 3.500-5.500 7.500-5.500s7 1.800 7.500 5.500",
  spark: "M12 3v4m0 10v4M3 12h4m10 0h4M6 6l2.500 2.500m7 7L18 18M18 6l-2.500 2.500m-7 7L6 18",
  tools: "M14.500 6.500a4 4 0 0 0-5.300 5L3 17.700 6.300 21l6.200-6.200a4 4 0 0 0 5-5.300l-2.700 2.700-2.500-.7-.7-2.500z",
  gear: "M12 15.200a3.200 3.200 0 1 0 0-6.400 3.200 3.200 0 0 0 0 6.400zM19.400 13.500l1.600 1.300-1.900 3.300-2-.7a7.500 7.500 0 0 1-2.500 1.500L14.200 21h-4.400l-.4-2.100a7.500 7.500 0 0 1-2.500-1.500l-2 .7L3 14.800l1.600-1.300a7.600 7.600 0 0 1 0-3L3 9.200l1.900-3.300 2 .7a7.500 7.500 0 0 1 2.500-1.500L9.800 3h4.400l.4 2.100a7.500 7.500 0 0 1 2.500 1.500l2-.7L21 9.200l-1.600 1.300a7.600 7.600 0 0 1 0 3z",
  play: "M7 4.500v15l12.500-7.500z", pause: "M7 4.500h3.500v15H7zM13.500 4.500H17v15h-3.500z",
  prev: "M18 5v14L8.500 12zM6 5v14", next: "M6 5v14l9.500-7zM18 5v14",
  search: "M10.500 17a6.500 6.500 0 1 0 0-13 6.500 6.500 0 0 0 0 13zM15.500 15.500 20.500 20.500",
  swap: "M7 4.500 3.500 8 7 11.500M3.500 8h14M17 12.500l3.500 3.500-3.500 3.500M20.500 16h-14",
  x: "M6 6l12 12M18 6 6 18", check: "M4.500 12.500 10 18 20 6.500", plus: "M12 5v14M5 12h14", minus: "M5 12h14",
  chev: "M8 10l4 4 4-4", right: "M10 8l4 4-4 4", left: "M14 8l-4 4 4 4", up: "M8 14l4-4 4 4",
  star: "M12 3.500l2.600 5.500 6 .8-4.400 4.200 1.100 6L12 17.100 6.700 20l1.100-6L3.400 9.800l6-.8z",
  folder: "M3 6.500h6l2 2.500h10v10.500H3z", tag: "M3.500 12.500V4.500h8l9 9-8 8zM8 8.500h.01", disc: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
  list: "M4 6h16M4 12h16M4 18h16", grid: "M4 4h6.500v6.500H4zM13.500 4H20v6.500h-6.500zM4 13.500h6.500V20H4zM13.500 13.500H20V20h-6.500z",
  wheel: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 3v5M12 16v5M3 12h5M16 12h5",
  shuffle: "M4 6h3.500c4.500 0 4.500 12 9 12H20m0 0-2.500-2.500M20 18l-2.500 2.500M4 18h3.500c1.400 0 2.400-1.200 3.200-2.800M13.500 8.500C14.300 7 15.300 6 16.500 6H20m0 0-2.500-2.500M20 6l-2.500 2.500",
  undo: "M8 5 4 9l4 4M4 9h10a6 6 0 0 1 0 12h-3", clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3.500 2",
  warn: "M12 4 2.500 20h19zM12 10v4.500M12 17.200v.1", info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5.500M12 7.800v.1",
  edit: "M4 20l1-4.500L16.500 4 20 7.500 8.500 19zM14 6.500l3.500 3.500", trash: "M4 7h16M9 7V4h6v3M6.500 7l1 13h9l1-13M10 11v5.500M14 11v5.500",
  image: "M3.500 5h17v14h-17zM3.500 16l5-5 4 4 2.500-2.500 5.500 5.500M15.500 9.500h.01", link: "M10 14l4-4M9 7.500l2-2a4.200 4.200 0 0 1 6 6l-2 2M15 16.500l-2 2a4.200 4.200 0 0 1-6-6l2-2",
  vol: "M4 9.500h3.500L12 5v14l-4.500-4.500H4zM15.500 9a4 4 0 0 1 0 6M18 6.500a7.500 7.500 0 0 1 0 11", mute: "M4 9.500h3.500L12 5v14l-4.500-4.500H4zM16 10l5 5M21 10l-5 5",
  mini: "M3.500 5h17v14h-17zM12 12h6v5h-6z", sun: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2.500v2M12 19.500v2M2.500 12h2M19.500 12h2M5.300 5.300l1.400 1.400M17.300 17.300l1.400 1.400M5.300 18.700l1.400-1.400M17.300 6.700l1.400-1.400",
  moon: "M20 14.500A8.500 8.500 0 0 1 9.500 4a8.500 8.500 0 1 0 10.500 10.500z", sync: "M4 12a8 8 0 0 1 13.700-5.700L20 8.500M20 4v4.500h-4.500M20 12a8 8 0 0 1-13.700 5.700L4 15.500M4 20v-4.500h4.500",
  wave: "M3 12h2l2-6 3 13 3-16 3 12 2-3h3", drag: "M9 6h.01M9 12h.01M9 18h.01M15 6h.01M15 12h.01M15 18h.01", dots: "M5 12h.01M12 12h.01M19 12h.01",
  save: "M4 4h12l4 4v12H4zM8 4v5h7V4M7 20v-6.500h10V20", dl: "M12 4v11m0 0-4-4m4 4 4-4M4 20h16", eye: "M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  ban: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM5.700 5.700l12.600 12.600", video: "M3 6h12v12H3zM15 10.500 21 7v10l-6-3.500z", expand: "M4 14v6h6M20 10V4h-6M4 20l6.500-6.500M20 4l-6.500 6.500",
  send: "M22 2 11 13M22 2l-7 20-4-9-9-4z", cut: "M6 9a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5zM6 20a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5zM8 8l12 10M8 16 20 6", bolt: "M13 3 5 13.500h6L10.500 21 19 10.500h-6z",
  ear: "M8.500 17.500c0 2 1.100 3.300 2.800 3.300 3.400 0 2-4.300 4.700-6.600A6.700 6.700 0 1 0 5 9.200M8.600 9.400a3 3 0 1 1 4.300 2.700c-1.200.6-1.500 1.300-1.500 2.400",
  cues: "M3 6h4M3 12h4M3 18h4M10.500 6H21M10.500 12H21M10.500 18h6.500", mic: "M12 14.500a3 3 0 0 0 3-3v-5a3 3 0 0 0-6 0v5a3 3 0 0 0 3 3zM5.500 11.500a6.500 6.500 0 0 0 13 0M12 18v3", cloud: "M7 18.500a4 4 0 0 1-.6-7.950 5.700 5.700 0 0 1 11-.5A4.250 4.250 0 0 1 17 18.500z",
  kick: "M4 8.500c0-2 3.600-3.500 8-3.500s8 1.500 8 3.500-3.600 3.500-8 3.500-8-1.500-8-3.500zM4 8.500v7c0 2 3.600 3.500 8 3.500s8-1.500 8-3.500v-7M12 12v7", stems: "M3 12h18M7 12c4 0 3.500-6.500 7.500-6.500H21M7 12c4 0 3.500 6.500 7.500 6.500H21",
  target: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16.500a4.500 4.500 0 1 0 0-9 4.500 4.500 0 0 0 0 9zM12 12h.01",
  heart: "M12 20S4 15 4 9.200A4.200 4.200 0 0 1 12 7a4.200 4.200 0 0 1 8 2.200C20 15 12 20 12 20z", layers: "M12 3.500 3.500 8 12 12.500 20.500 8zM4 12l8 4.300L20 12M4 16l8 4.300L20 16",
  rule: "M4 5v3.500a4 4 0 0 0 4 4h11.500m0 0L16 9m3.500 3.500L16 16M4 13v7", long: "M3 12h18M3 12l3.200-3.200M3 12l3.200 3.200M21 12l-3.200-3.200M21 12l-3.200 3.200M9.500 6.500v11M14.500 6.500v11",
  decks: "M7 16.500a4.500 4.500 0 1 0 0-9 4.500 4.500 0 0 0 0 9zM17 16.500a4.500 4.500 0 1 0 0-9 4.500 4.500 0 0 0 0 9zM7 12h.01M17 12h.01M3 20.500h18", phones: "M4 14.500V12a8 8 0 0 1 16 0v2.500M4 14h3v6.500H5.500A1.500 1.500 0 0 1 4 19zM20 14h-3v6.500h1.500A1.500 1.500 0 0 0 20 19z", loop: "M16.500 3.500 20 7l-3.500 3.500M4 11.500V10a3 3 0 0 1 3-3h13M7.500 20.500 4 17l3.500-3.500M20 12.500V14a3 3 0 0 1-3 3H4",
  magnet: "M5.500 4v8a6.500 6.500 0 0 0 13 0V4h-4v8a2.500 2.500 0 0 1-5 0V4zM5.500 8h4M14.500 8h4", keylock: "M9 18.500a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0zM9 18.500V5l7-1.750M13.500 14h7v6h-7zM15 14v-1.750a2 2 0 0 1 4 0V14", gearbox: "M3 6h18v12.500H3zM7.500 14.500a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5zM16.500 14.500a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5zM12 9.500v6",
  dock: "M9 5H4v15h15v-5M20 10.500V4M20 10.500h-6.500M13.500 10.500 21 3", undock: "M9 5H4v15h15v-5M13.500 4H20v6.500M20 4l-9 9", hand: "M9 12V5a1.500 1.500 0 0 1 3 0v5.500l5.300 1.100a2 2 0 0 1 1.550 2.250l-.65 4.250A3 3 0 0 1 15.250 20.500H12a4 4 0 0 1-3.350-1.800L5.500 14.900c-.9-1.400.9-3 2.100-1.900z", target2: "M12 3v4M12 17v4M3 12h4M17 12h4M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  bulb: "M9 18h6M10.250 21h3.500M8.400 14.700a6 6 0 1 1 7.200 0c-.7.500-1.100 1.200-1.100 2V18h-5v-1.300c0-.8-.4-1.500-1.100-2z", party: "M12 2.500V6M12 21a7.500 7.500 0 1 0 0-15 7.500 7.500 0 0 0 0 15zM4.700 12h14.600M5.700 16.500h12.600M8.700 6.800c-.9 1.900-1.300 4.100-1.300 6.700s.4 4.800 1.300 6.700M15.300 6.800c.9 1.900 1.300 4.100 1.300 6.700s-.4 4.800-1.300 6.700",
  archive: "M3.500 5h17v4h-17zM5 9v10.500h14V9M10 13h4", sleep: "M4 6h6l-6 7h6M13 11h7l-7 8.500h7", vault: "M12 3l7.500 2.750v5.500c0 4.700-3 7.900-7.500 9.750-4.500-1.850-7.500-5.050-7.500-9.750v-5.500zM8.750 12l2.350 2.350L15.500 10", year: "M4 6h16v14H4zM4 10.500h16M8.500 3.500V7M15.500 3.500V7M12 12.750l.85 1.700 1.900.27-1.370 1.340.32 1.890L12 17.050l-1.700.9.32-1.890-1.370-1.340 1.900-.27z", listin: "M4 6h12M4 11.500h7M4 17h6M17 10v9.500m0 0 3.500-3.500M17 19.500 13.500 16",
  chart: "M4 20V10M10 20V4M16 20v-8M22 20H2", user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 20.500c.8-4 4-6 8-6s7.200 2 8 6", music: "M9 18.500a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0zM20 16.500a2.500 2.500 0 1 1-5 0 2.500 2.500 0 0 1 5 0zM9 18.500V6l11-2.500v13",
};
const SOLID = new Set(["play", "pause", "star", "heart", "prev", "next", "bolt"]);
/* Chaque icône n'est fabriquée qu'une fois, puis recopiée (une liste en montre des centaines). */
const made = new Map();
export function icon(name, cls = "") {
  const k = `${name} ${cls}`; let s = made.get(k);
  if (!s) {
    s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", `i ${SOLID.has(name) ? "solid " : ""}${cls}`); s.setAttribute("aria-hidden", "true");
    const p = document.createElementNS("http://www.w3.org/2000/svg", "path"); p.setAttribute("d", I[name] || I.info); s.append(p); made.set(k, s);
  }
  return s.cloneNode(true);
}

/* ------------------------------------------------------------------ moteur */
export class ApiError extends Error {}
/* `only` : une seule demande de cette sorte à la fois, la nouvelle remplace la précédente. Le navigateur n'en
   garde que six en route : sans ça, passer vite sur dix morceaux bloquait tout le reste. */
const going = new Map();
export async function api(name, args = {}, { quiet = false, only = "" } = {}) {
  if (name === "pick") args = { ...args, title: tr(args.title || ""), name: tr(args.name || "") };               // la boîte de Windows, dans la bonne langue
  let r, stop = null; if (only) { going.get(only)?.abort(); going.set(only, (stop = new AbortController())); }
  try {
    r = await fetch("/api/" + name, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(args), signal: stop?.signal }).then((x) => x.json());
  } catch {
    if (stop?.signal.aborted) throw new ApiError("remplacée");
    r = { ok: false, error: "MusicSorter ne répond plus. Ferme puis relance l'application." };
  }
  if (!r.ok) {
    if (!quiet) toast(r.error, "error");
    throw new ApiError(r.error);
  }
  if (name !== "state") hold(r.data); return r.data;
}
/* Pour un bouton : l'erreur est déjà montrée, rien d'autre à faire. */
export const act = (fn) => async (...a) => { try { return await fn(...a); } catch (e) { if (!(e instanceof ApiError)) { console.error(e); toast(String(e.message || e), "error"); } } };

/* ------------------------------------------------------------------ événements internes */
const subs = new Map();
export const bus = {
  on(ev, fn) { (subs.get(ev) || subs.set(ev, new Set()).get(ev)).add(fn); return () => subs.get(ev).delete(fn); },
  emit(ev, d) { for (const f of [...(subs.get(ev) || [])]) { try { f(d); } catch (e) { console.error(ev, e); } } },
};

/* ------------------------------------------------------------------ formats */
export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const time = (s) => { s = Math.max(0, Math.round(s || 0)); const m = Math.floor(s / 60); return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}` : `${m}:${String(s % 60).padStart(2, "0")}`; };
export const hours = (s) => { const m = Math.round((s || 0) / 60); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`; };
const NF = new Intl.NumberFormat(LOC);
export const num = (n) => NF.format(n || 0);
export const bpm = (b) => (b ? (Math.abs(b - Math.round(b)) < 0.05 ? String(Math.round(b)) : b.toFixed(1).replace(".", DEC)) : "");
export const plural = (n, one, many = one + "s") => `${num(n)}\u00a0${tr(n > 1 || (lang !== "fr" && n !== 1) ? many : one)}`;
export const cmpText = new Intl.Collator(lang, { sensitivity: "base", numeric: true }).compare;
export { fold };
export const day = (iso) => { const d = new Date(iso + (iso.length === 10 ? "T12:00:00" : "")); return isNaN(d) ? "" : d.toLocaleDateString(LOC, { day: "numeric", month: "long", year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" }); };
export const when = (ts) => { const d = new Date(ts * 1000), n = new Date(); const hm = d.toLocaleTimeString(LOC, { hour: "2-digit", minute: "2-digit" }); return d.toDateString() === n.toDateString() ? tr(`aujourd’hui à ${hm}`) : `${d.toLocaleDateString(LOC, { day: "numeric", month: "short" })} ${AT} ${hm}`; };
export const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
export const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
export const raf = (fn) => { let id = 0; return (...a) => { if (!id) id = requestAnimationFrame(() => { id = 0; fn(...a); }); }; };
export const base = (p) => String(p || "").replace(/[\\/]+$/, "").split(/[\\/]/).pop() || p || "";
/* Au plus une fois toutes les `ms`, et jamais plus d'un dixième du temps : pendant une analyse, les nouvelles
   arrivent dix fois par seconde, inutile de tout refaire à chaque fois. */
export const calmly = (fn, ms) => { let t = 0, last = -1e9, cost = 0; const run = () => { t = 0; const a = performance.now(); try { fn(); } finally { last = performance.now(); cost = last - a; } }; return () => { if (!t) t = setTimeout(run, Math.max(16, last + Math.max(ms, cost * 9) - performance.now())); }; };
/* Taille d'un rem : retenue. La relire à chaque pochette obligeait le navigateur à tout remettre en page. */
let rem_ = 0;
export const rem = () => rem_ || (rem_ = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16);
export const resized = () => { rem_ = 0; };
/* Mode tactile : de gros boutons, le menu au doigt posé. */
export const touchy = () => document.documentElement.hasAttribute("data-touch");
addEventListener("resize", resized);
const still = matchMedia("(prefers-reduced-motion: reduce)"), root = document.documentElement;
export const animated = () => root.dataset.anim !== "off" && !still.matches;
/* Animations complètes : ni coupées, ni allégées (PC lent). */
export const lively = () => root.dataset.anim === "on" && !still.matches;

/* ------------------------------------------------------------------ changement de page ou de vue */
/* Le nouveau contenu arrive en fondu, en glissant un peu. Seules l'opacité et la position bougent : c'est la
   carte graphique qui s'en charge, même sur un petit PC. */
const FROM = { down: "translateY(.875rem)", up: "translateY(-.875rem)", swap: "translateX(.875rem)", back: "translateX(-.875rem)", zoom: "scale(.955)", out: "scale(1.03)" };
/* `at` : le bouton cliqué ; « zoom » grandit depuis cet endroit, « out » y retourne. */
let origin = null;
export function transition(fn, dir = "", el, at) {
  const r = at?.getBoundingClientRect?.(); fn(); if (!animated() || document.hidden) return Promise.resolve();
  const e = el ? el() : $("#main").firstElementChild; if (!e) return Promise.resolve();
  if (r) { const b = e.getBoundingClientRect(); origin = `${r.left + r.width / 2 - b.left}px ${r.top + r.height / 2 - b.top}px`; } if (["zoom", "out"].includes(dir) && origin) e.style.transformOrigin = origin;
  return e.animate([{ opacity: 0, transform: FROM[dir] || "none" }, { opacity: 1, transform: "none" }], { duration: dir === "zoom" ? 230 : 200, easing: EASE }).finished.catch(() => {}).finally(() => { e.style.transformOrigin = ""; });
}
export const EASE = "cubic-bezier(.2,.8,.2,1)";
/* La couleur se répand en rond depuis `from` (la pochette cliquée, un bouton). La nouvelle page est tout de suite là, vivante : c'est
   une photo de l'ancienne, posée dessus, qui s'ouvre. Les ondes continuent et les clics passent au travers. Sur un PC lent, ou sous
   une fenêtre ouverte, elle change d'un coup. */
let wave = null;
export function spread(fn, from) {
  wave?.skipTransition(); if (!lively() || document.hidden || !document.startViewTransition || root.classList.contains("dragging") || root.classList.contains("in-party") || $("dialog[open]")) return fn();
  const b = document.body.style, W = innerWidth, H = innerHeight, r = from?.getBoundingClientRect?.(), on = r?.width > 0 && r.bottom > 0 && r.top < H, x = on ? r.left + r.width / 2 : rem() * 4, y = on ? r.top + r.height / 2 : H - rem() * 5, R = Math.hypot(Math.max(x, W - x), Math.max(y, H - y)) + 4;
  const hole = (q) => `path(evenodd, "M0 0H${W}V${H}H0ZM${x - q} ${y}a${q} ${q} 0 1 0 ${2 * q} 0a${q} ${q} 0 1 0 ${-2 * q} 0Z")`; b.background = getComputedStyle(root).backgroundColor; b.viewTransitionName = "avant"; let went = false;
  const go = () => { if (went) return; went = true; b.viewTransitionName = b.background = ""; fn(); }, v = (wave = document.startViewTransition(go)); v.updateCallbackDone.catch((e) => { console.error(e); go(); }); v.finished.catch(() => {}).finally(() => { if (wave === v) wave = null; });
  v.ready.then(() => root.animate({ clipPath: [hole(0.1), hole(R)] }, { duration: 760, easing: "cubic-bezier(.5,.1,.15,1)", fill: "forwards", pseudoElement: "::view-transition-old(avant)" })).catch(() => {});
}

/* ------------------------------------------------------------------ messages en bas de l'écran */
export function toast(msg, kind = "info", { action, label, ms } = {}) {
  const box = $("#toasts");
  if (!box || !msg) return;
  bus.emit("toasted", [msg, kind]);
  const twin = [...box.children].find((c) => c.dataset.msg === msg); if (twin) { if (!action) return; twin.remove(); }      // (le bouton a pu changer)
  const el = h(`div.toast.inv.${kind}`, { role: "status", "data-msg": msg }, icon(kind === "error" ? "warn" : kind === "ok" ? "check" : "info"), h("span", msg),
    action && h("button.link", { onclick: () => { action(); close(); } }, label || "Voir"), h("button.ico.small", { "aria-label": "Fermer", onclick: () => close() }, icon("x")));
  const close = () => { el.classList.add("out"); setTimeout(() => el.remove(), 260); };
  box.append(el);
  while (box.children.length > 4) box.firstChild.remove();
  setTimeout(close, ms || (kind === "error" ? 9000 : action ? 8000 : 4200));
}

/* ------------------------------------------------------------------ fenêtre surgissante attachée à un bouton */
let openPop = null;
export function popover(anchor, content, { cls = "", align = "start", width, onclose } = {}) {
  closePopover();
  const el = h("div.pop.inv", { role: "dialog", class: cls });
  if (width) el.style.width = width;
  add(el, [typeof content === "function" ? content(() => closePopover()) : content]);
  const host = anchor.closest?.("dialog[open]") || document.body;
  host.append(el);
  const place = () => {
    if (anchor.isConnected === false) return;            // bouton redessiné entre-temps : la bulle reste où elle est
    const a = anchor.getBoundingClientRect ? anchor.getBoundingClientRect() : anchor, p = { width: el.offsetWidth, height: el.offsetHeight }, m = rem() * 0.5;          // (sa vraie taille : elle grandit en arrivant)
    let x = align === "end" ? a.right - p.width : align === "center" ? a.left + a.width / 2 - p.width / 2 : a.left;
    let y = a.bottom + m * 0.75, up = false;
    if (y + p.height > innerHeight - m && a.top - p.height - m > 0) { y = a.top - p.height - m * 0.75; up = true; }
    x = clamp(x, m, Math.max(m, innerWidth - p.width - m));
    y = clamp(y, m, Math.max(m, innerHeight - p.height - m));
    el.style.left = `${x}px`; el.style.top = `${y}px`;
    el.style.setProperty("--ox", `${clamp(a.left + a.width / 2 - x, 0, p.width)}px`);
    el.classList.toggle("up", up);
  };
  place();
  requestAnimationFrame(place);
  const ro = new ResizeObserver(place); ro.observe(el);
  openPop = { el, anchor, onclose, ro };
  anchor.setAttribute?.("aria-expanded", "true");
  setTimeout(() => el.querySelector("[autofocus]")?.focus(), 30);
  return el;
}
export function closePopover() {
  if (!openPop) return;
  const { el, anchor, onclose, ro } = openPop;
  openPop = null;
  ro.disconnect();
  anchor.removeAttribute?.("aria-expanded");
  el.classList.add("out");
  setTimeout(() => el.remove(), 140);
  onclose?.();
}
addEventListener("pointerdown", (e) => { if (openPop && !openPop.el.contains(e.target) && !(openPop.anchor.contains?.(e.target))) closePopover(); }, true);
addEventListener("keydown", (e) => { if (e.key === "Escape" && openPop) { e.preventDefault(); e.stopPropagation(); closePopover(); } }, true);
addEventListener("resize", () => closePopover());

/* Menu : [{label, icon, onclick, key, danger, checked, sub, sep}] */
export function menu(anchor, items, opt = {}) {
  const build = (its) => its.filter(Boolean).map((it) => it.sep ? h("hr") : it.title ? h("div.menu-title", it.title) :
    h("button.menu-item" + (it.danger ? ".danger" : ""), { disabled: !!it.disabled, role: "menuitem", onclick: (e) => {
      if (it.sub) { e.stopPropagation(); fill(box, h("button.menu-item.back", { onclick: (ev) => { ev.stopPropagation(); fill(box, build(items)); } }, icon("left"), it.label), h("hr"), build(typeof it.sub === "function" ? it.sub() : it.sub)); return; }
      closePopover(); it.onclick?.();
    } }, it.swatch ? h("i.swatch", { style: { background: it.swatch } }) : it.icon ? icon(it.icon) : h("span.i"), h("span.grow", it.label), it.checked && icon("check"), it.key && h("kbd", it.key), it.sub && icon("right")));
  const box = h("div.menu", { role: "menu" }, build(items));
  return popover(anchor, box, { cls: "menu-pop", ...opt });
}

/* ------------------------------------------------------------------ grande fenêtre */
export function dialog({ title, body, actions = [], cls = "", onclose, sub }) {
  closePopover();
  const d = h("dialog.dlg.inv", { class: cls });
  const close = () => { d.classList.add("out"); setTimeout(() => { d.close(); d.remove(); }, animated() ? 170 : 0); onclose?.(); };
  const foot = h("footer");
  const setActions = (list) => { fill(foot, list.map((a) => h("button.btn" + (a.primary ? ".primary" : "") + (a.danger ? ".danger" : ""), { disabled: !!a.disabled, onclick: async () => { if ((await a.onclick?.()) !== false && !a.stay) close(); } }, a.icon && icon(a.icon), a.label))); foot.hidden = !list.length; };
  const main = h("div.dlg-body");
  add(d, [h("header", h("div.grow", h("h2", title), sub && h("p.dim", sub)), h("button.ico", { "aria-label": "Fermer", onclick: () => close() }, icon("x"))), main, foot]);
  setActions(actions);
  document.body.append(d);
  d.addEventListener("cancel", (e) => { e.preventDefault(); close(); });
  d.addEventListener("pointerdown", (e) => { if (e.target === d) close(); });
  d.showModal();
  const api_ = { el: d, body: main, close, setActions };
  add(main, [typeof body === "function" ? body(api_) : body]);
  const first = main.querySelector("input:not([type=checkbox], [type=range]), textarea") || foot.querySelector(".primary:not(:disabled)") || foot.querySelector("button"); first?.focus({ preventScroll: true });
  return api_;
}
/* Plusieurs réponses possibles : rend la `value` du bouton, ou "" si on ferme. */
export const choose = (title, text, answers) => new Promise((ok) => { let done = ""; dialog({ title, body: h("div.stack", text.map((t) => h("p", t))), cls: "small", onclose: () => ok(done), actions: answers.map((a) => ({ label: a.label, primary: a.primary, danger: a.danger, onclick: () => { done = a.value; } })) }); });
export const confirm = (title, text, label = "Continuer", { danger = false } = {}) => new Promise((ok) => {
  let done = false;
  dialog({ title, cls: "small", body: h("p.confirm", ...[text].flat().map((x) => (x instanceof Node ? x : h("span.block", x)))), onclose: () => !done && ok(false),
    actions: [{ label: "Annuler", onclick: () => { done = true; ok(false); } }, { label, primary: !danger, danger, onclick: () => { done = true; ok(true); } }] });
});

/* ------------------------------------------------------------------ bulles d'aide */
let tip = null, tipTimer = 0, tipMute = null;                 // bouton qu'on vient de cliquer : sa bulle ne revient pas par-dessus ce qu'il a ouvert
document.addEventListener("pointerover", (e) => {
  if (e.pointerType === "touch") return;
  const t = e.target.closest?.("[data-tip]");
  clearTimeout(tipTimer);
  if (t && t === tipMute) return;
  tipMute = null;
  if (!t) { tip?.remove(); tip = null; return; }
  if (tip && tip.for === t) return;
  tipTimer = setTimeout(() => {
    tip?.remove();
    if (!t.isConnected || !t.dataset.tip) return;
    tip = h("div.tip.inv", t.dataset.tip); tip.for = t;
    (t.closest("dialog[open]") || document.body).append(tip);
    const a = t.getBoundingClientRect(), p = tip.getBoundingClientRect(), side = t.dataset.side;
    let x = side === "right" ? a.right + 10 : a.left + a.width / 2 - p.width / 2, y = side === "right" ? a.top + a.height / 2 - p.height / 2 : a.top - p.height - 8;
    if (y < 6) y = a.bottom + 8;
    tip.style.left = `${clamp(x, 6, innerWidth - p.width - 6)}px`; tip.style.top = `${clamp(y, 6, innerHeight - p.height - 6)}px`;
  }, tip ? 60 : 420);
});
document.addEventListener("pointerdown", (e) => { clearTimeout(tipTimer); tipMute = e.target.closest?.("[data-tip]") || null; tip?.remove(); tip = null; }, true);

/* ------------------------------------------------------------------ champs simples */
export const toggle = (on, onchange, label = "") => { const b = h("button.switch", { role: "switch", "aria-checked": String(!!on), "aria-label": label, onclick: () => { const v = b.getAttribute("aria-checked") !== "true"; b.setAttribute("aria-checked", String(v)); onchange(v); } }, h("i")); return b; };
export function segmented(items, value, onchange, cls = "") {
  const el = h("div.seg", { role: "tablist", class: cls });
  let now = value; const set = (v, fire) => { now = v; $$("button", el).forEach((b) => b.setAttribute("aria-selected", String(b.dataset.v === String(v)))); const cur = $('[aria-selected="true"]', el); if (cur) { el.style.setProperty("--x", `${cur.offsetLeft}px`); el.style.setProperty("--w", `${cur.offsetWidth}px`); } if (fire) onchange(v); };
  add(el, [h("i.thumb"), items.map((it) => h("button", { role: "tab", "data-v": it.v, "data-tip": it.tip, onclick: () => set(it.v, true) }, it.icon && icon(it.icon), it.label && h("span", it.label)))]);
  requestAnimationFrame(() => set(now)); new ResizeObserver(() => set(now)).observe(el);
  el.set = (v) => set(v);
  return el;
}
/* Liste à choix avec recherche. items : [{v, label, hint, swatch}] */
export function choices(anchor, items, onpick, { placeholder = "Chercher…", value, free = false, width = "19rem", multi = false, align } = {}) {
  const chosen = new Set(multi ? value || [] : []);
  return popover(anchor, (close) => {
    const list = h("div.choices", { role: "listbox" });
    const inp = h("input", { placeholder, autofocus: true, spellcheck: "false", oninput: () => draw(), onkeydown: (e) => {
      const all = $$("button", list); let i = all.findIndex((b) => b.classList.contains("on"));
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); all[i]?.classList.remove("on"); i = clamp(i + (e.key === "ArrowDown" ? 1 : -1), 0, all.length - 1); all[i]?.classList.add("on"); all[i]?.scrollIntoView({ block: "nearest" }); }
      if (e.key === "Enter") { e.preventDefault(); (all[i] || all[0])?.click(); }
    } });
    const pick = (v) => { if (multi) { chosen.has(v) ? chosen.delete(v) : chosen.add(v); onpick([...chosen]); draw(); } else { close(); onpick(v); } };
    const draw = () => {
      const q = fold(inp.value.trim());
      const other = (it) => (q.length > 1 && it.also?.find((x) => fold(x) === q)) || (q.length > 2 && it.also?.find((x) => fold(x).startsWith(q))) || "", rank = (it) => { const l = fold(it.label); return l === q ? 0 : l.startsWith(q) ? 1 : l.includes(q) ? 2 : other(it) ? (fold(other(it)) === q ? 1.5 : 3) : 9; };
      const hits = q ? items.map((it) => [rank(it), it]).filter((x) => x[0] < 9).sort((a, b) => a[0] - b[0]).map((x) => x[1]) : items, by = (it) => (q && !fold(it.label).includes(q) ? other(it) : "");
      fill(list, hits.slice(0, 300).map((it, i) => h("button" + (i === 0 && q ? ".on" : ""), { role: "option", "aria-selected": String(multi ? chosen.has(it.v) : it.v === value), onclick: () => pick(it.v) },
        it.swatch && h("i.swatch", { style: { background: it.swatch } }), h("span.grow", it.label, by(it) && h("em", ` ${by(it)}`)), it.hint != null && h("small", String(it.hint)), (multi ? chosen.has(it.v) : it.v === value) && icon("check"))),
        free && q && !items.some((it) => fold(it.label) === q) && h("button.on", { onclick: () => pick(inp.value.trim()) }, icon("plus"), h("span.grow", `Utiliser « ${inp.value.trim()} »`)),
        !hits.length && !free && h("p.empty-small", "Rien trouvé"));
      if (!q && !multi) $('[aria-selected="true"]', list)?.scrollIntoView({ block: "center" });
    };
    setTimeout(draw, 0);
    return h("div.choose", { style: { width } }, h("label.field", icon("search"), inp), list);
  }, { cls: "choose-pop", align });
}
