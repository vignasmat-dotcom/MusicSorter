/* L'égaliseur de ton casque : tu choisis ton modèle, et le son est corrigé pour lui. Les corrections viennent d'AutoEq. Sans ton modèle : cinq
   réglages à l'oreille, ou un fichier de correction. Tes fichiers ne changent pas, et ce que tu enregistres non plus. */
import { h, fill, icon, api, act, bus, dialog, popover, closePopover, toggle, segmented, debounce, animated, tr, DEC } from "./lib.js";
import { memo } from "./store.js";
import { response, headroom } from "./sortie.js";

const kept = () => memo.get("casque", {}), keep = (x) => { memo.set("casque", { ...kept(), ...x }); bus.emit("casque"); };
const NAME = () => tr("Réglé à l’oreille"), named = (c) => (c.mine ? NAME() : c.name);
/* Pour comparer « sans » la correction, il faut le même volume : sinon le plus fort semble toujours le meilleur. Poids : un morceau d'électro, tel
   que l'oreille l'entend. */
const HZ = [60, 100, 200, 400, 800, 1600, 2500, 4000, 6300, 10000], W = [0.1, 0.07, 0.06, 0.08, 0.11, 0.16, 0.15, 0.13, 0.09, 0.05];
const level = (bands, k) => 10 * Math.log10(response(bands.map((b) => ({ ...b, g: b.g * k })), HZ).reduce((s, v, i) => s + W[i] * 10 ** (v / 10), 0)) + headroom(bands, k);
let bare = false;                                        // la fenêtre fait écouter « sans »
/* Ce qu'on applique en ce moment : { bands, k, flat }. En soirée, tout le monde écoute les enceintes : rien. */
export const heard = () => { const c = kept(); if (!c.on || !c.bands?.length || document.documentElement.classList.contains("in-party")) return { bands: null, k: 1, flat: 0 }; const k = c.k ?? 1; return bare ? { bands: [], k: 1, flat: level(c.bands, k) } : { bands: c.bands, k, flat: 0 }; };
export const active = () => !!kept().on && !!kept().bands?.length;
export const who = () => named(kept()) || "";

/* ------------------------------------------------------------------ la courbe */
const NS = "http://www.w3.org/2000/svg", F = Array.from({ length: 120 }, (_, i) => 20 * 1000 ** (i / 119));
export function curve(bands, k = 1) {
  const R = bands?.length ? response(bands.map((b) => ({ ...b, g: b.g * k })), F) : F.map(() => 0), top = Math.max(9, ...R.map(Math.abs)) * 1.08, pt = (i, v) => `${((i / 119) * 300).toFixed(1)} ${(50 - (v / top) * 50).toFixed(1)}`, line = R.map((v, i) => `${i ? "L" : "M"}${pt(i, v)}`).join("");
  const svg = document.createElementNS(NS, "svg"); svg.setAttribute("viewBox", "0 0 300 100"); svg.setAttribute("preserveAspectRatio", "none"); svg.setAttribute("aria-hidden", "true"); const p = (d, c) => { const e = document.createElementNS(NS, "path"); e.setAttribute("d", d); e.setAttribute("class", c); e.setAttribute("vector-effect", "non-scaling-stroke"); svg.append(e); }; p(`${line}L300 50L0 50Z`, "cq-a"); p("M0 50H300", "cq-0"); p(line, "cq-l");
  const x = (f) => `${(Math.log(f / 20) / Math.log(1000)) * 100}%`; return h("div.cq-c", svg, h("div.cq-x", [[60, "Basses"], [900, "Voix"], [9000, "Aigus"]].map(([f, n]) => h("span", { style: { left: x(f) } }, n))));
}
const power = (k) => `${Math.round(k * 100)} %`;
function force(draw) { const c = kept(), out = h("b.mono", power(c.k ?? 1)), i = h("input", { type: "range", min: 0, max: 1, step: 0.05, value: c.k ?? 1, "aria-label": "Force de la correction", oninput: () => { out.textContent = power(+i.value); i.style.setProperty("--v", i.value); keep({ k: +i.value }); draw?.(); } }); i.style.setProperty("--v", c.k ?? 1); return h("div.cq-f", h("span", "Force"), i, out); }

/* ------------------------------------------------------------------ le bouton, à côté du volume */
export function tap(anchor) {
  const c = kept(); if (!c.bands?.length) return choose(); const plot = h("div"), draw = () => fill(plot, curve(kept().bands, kept().k ?? 1)); draw();
  popover(anchor, h("div.cq-pop", h("div.row", h("div.grow.cq-n", h("b", named(c)), h("small.dim", c.mine ? "" : c.by ? `mesuré par ${c.by}` : "")), toggle(c.on, (v) => keep({ on: v }), "Corriger le son pour mon casque")), plot, force(draw), h("button.btn.small", { onclick: () => { closePopover(); choose(); } }, icon("phones"), "Changer de casque…")), { align: "end" });
}
bus.on("casque-tap", tap); bus.on("casque-ask", () => choose());

/* ------------------------------------------------------------------ choisir son modèle */
const EAR = [["Basses", "LSC", 90, 0.7], ["Bas-médiums", "PK", 260, 0.8], ["Voix", "PK", 1100, 0.8], ["Présence", "PK", 3600, 0.9], ["Aigus", "HSC", 9000, 0.7]];
const bandsOf = (g) => EAR.map(([, t, f, q], i) => ({ t, f, q, g: g[i] })).filter((b) => b.g);
export const choose = act(async () => {
  let items = [], why = "", busy = "", turn = 0, ear = false; const list = h("div.cq-list"), card = h("div.cq-card"), i = h("input", { type: "search", placeholder: "Sennheiser HD 25, ATH-M50x…", "aria-label": "Chercher ton casque", spellcheck: "false", autocomplete: "off", oninput: () => find() }), file = h("input", { type: "file", accept: ".txt,.csv,text/plain", hidden: true, onchange: () => open() });
  const d = dialog({ title: "Ton casque", sub: "Choisis ton modèle : le son est corrigé pour lui.", cls: "cq-dlg", body: h("div.cq", h("div.cq-l1", h("label.field", icon("search"), i), list, h("div.cq-else", h("span.dim", "Il n’est pas dans la liste ?"), h("button.btn.small", { onclick: () => { ear = true; const c = kept(); if (!c.mine) keep({ mine: [0, 0, 0, 0, 0], name: "", by: "", bands: [], on: true, k: 1 }); side(); rows(); } }, icon("ear"), "Le régler à l’oreille"), h("button.btn.small", { onclick: () => file.click() }, icon("folder"), "Ouvrir un fichier…"), file)), card) });
  d.el.addEventListener("close", () => { bare = false; bus.emit("casque"); }, { once: true });
  const open = act(async () => { const f = file.files[0]; file.value = ""; if (!f) return; const r = await api("phones.read", { text: await f.slice(0, 200000).text() }); ear = false; keep({ on: true, k: 1, name: f.name.replace(/\.\w+$/, "").replace(/ ?(Parametric ?EQ|Fixed ?Band ?EQ)$/i, "") || f.name, by: "", bands: r.bands, mine: null }); side(); rows(); });
  const take = act(async (x) => { busy = x.name; rows(); try { const r = await api("phones.get", { name: x.name }); ear = false; keep({ on: true, k: kept().k ?? 1, name: r.name, by: r.by, bands: r.bands, mine: null }); } finally { busy = ""; side(); rows(); } });
  const line = (x) => { const on = !kept().mine && kept().name === x.name; return h("button.cq-r", { "aria-pressed": String(on), onclick: () => take(x) }, icon(on ? "check" : "phones"), h("span.grow.cq-n", h("b", x.name), h("small", `mesuré par ${x.by}`)), busy === x.name && h("i.spin")); };
  function rows() { const y = list.scrollTop, A = items.filter((x) => x.dj), B = items.filter((x) => !x.dj); fill(list, why && h("p.hint", why), items.length ? [A.length > 0 && h("h3.sect", "Casques de DJ"), A.map(line), A.length > 0 && B.length > 0 && h("h3.sect", "Les autres"), B.map(line)] : h("p.hint.cq-none", busy ? "" : "Je ne trouve pas ce modèle. Essaie avec moins de mots, ou règle-le à l’oreille.")); list.scrollTop = y; }
  const ask = async () => { const my = ++turn, q = i.value.trim(); const r = await api("phones", { q }, { quiet: true }).catch((e) => ({ items: [], why: e.message })); if (my !== turn || !d.el.isConnected) return; items = r.items; why = r.why; list.scrollTop = 0; rows(); }, find = debounce(ask, 220);
  function side() {
    const c = kept(), has = !!c.bands?.length || !!c.mine; if (!has) return void fill(card, h("div.nothing", icon("phones"), h("p", "Chaque casque a ses défauts : trop de basses, une voix en retrait, des aigus qui piquent. Je les corrige."))); const plot = h("div"), draw = () => fill(plot, curve(c.mine ? bandsOf(kept().mine) : kept().bands, kept().k ?? 1)); draw();
    const knob = ([name], n) => { const v = c.mine[n], out = h("b.mono", sign(v)), s = h("input", { type: "range", min: -9, max: 9, step: 0.5, value: v, "aria-label": name, oninput: () => { const m = [...kept().mine]; m[n] = +s.value; s.style.setProperty("--v", (m[n] + 9) / 18); out.textContent = sign(m[n]); keep({ mine: m, bands: bandsOf(m), on: true }); draw(); }, ondblclick: () => { s.value = 0; s.dispatchEvent(new Event("input")); } }); s.style.setProperty("--v", (v + 9) / 18); return h("div.cq-f", h("span", name), s, out); };
    fill(card, h("div.row", h("div.grow.cq-n", h("b.cq-big", named(c)), h("small.dim", c.mine ? "Lance un morceau que tu connais par cœur, et va doucement." : c.by ? `mesuré par ${c.by}` : "depuis ton fichier")), toggle(c.on, (v) => { keep({ on: v }); }, "Corriger le son pour mon casque")), plot, c.mine ? EAR.map(knob) : force(draw),
      h("div.row.wrap", segmented([{ v: "1", label: "Avec" }, { v: "0", label: "Sans" }], bare ? "0" : "1", (v) => { bare = v === "0"; bus.emit("casque"); }, "small"), h("small.dim.grow", "Au même volume, pour comparer juste.")), h("p.hint", "Sur les platines, la correction va seulement dans la sortie casque : les enceintes ne changent jamais. Une vidéo YouTube ne peut pas être corrigée.")); if (animated()) card.animate([{ opacity: 0.4 }, { opacity: 1 }], { duration: 220 });
  }
  side(); fill(list, h("div.skeleton", h("i"), h("i"), h("i"))); await ask(); void ear;
});
const sign = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1).replace(".", DEC)}`;
