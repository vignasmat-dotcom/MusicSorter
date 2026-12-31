/* « Mes règles » (label Drumcode → Techno) et les lignes de conditions, les mêmes que dans les playlists. */
import { $$, h, fill, icon, api, act, bus, num, plural, base, choices, menu, toast, confirm, dialog, debounce, segmented, toggle, cmpText } from "./lib.js";
import { S, library, everyone, track } from "./store.js";
import { release } from "./player.js";
import { moods, moodColor, voices, kicks, kickColor } from "./sons.js";
import { cover, styleItems, artistItems, labelItems, select, styleTag, pickStyle, dragRow } from "./parts.js";

/* ------------------------------------------------------------------ conditions */
const DEF = { choice: ["in", []], range: ["between", null], keys: ["mix", "8A"], days: ["days", 30], text: ["has", ""] };
const RANGE = { bpm: [80, 200], energy: [1, 10], rating: [0, 5], year: [1980, new Date().getFullYear()], duration: [0, 15], plays: [0, 50] };
const QUAL = [["bonne", "Vraie bonne qualité"], ["correcte", "Correcte"], ["gonflée", "Gonflée (faux 320)"], ["faible", "Faible"], ["abîmée", "Abîmée"]];
const OPTS = {
  genre: () => [...styleItems(), { v: S.settings.unknown_genre, label: S.settings.unknown_genre }], main_artist: artistItems, labels: labelItems,
  version: () => ["Original", "Extended", "Radio Edit", "Remix", "Mashup", "Live", "Acapella", "Instrumental"].map((v) => ({ v, label: v })), quality: () => QUAL.map(([v, label]) => ({ v, label })), mood: () => moods().map((v) => ({ v, label: v, swatch: moodColor(v) })), voice: () => [...voices()].reverse().map((v) => ({ v, label: v })), kick: () => kicks().map((v) => ({ v, label: v, swatch: kickColor(v) })),
  label: () => { const n = new Map(); for (const t of everyone()) if (t.label) n.set(t.label, (n.get(t.label) || 0) + 1); return [...n].sort((a, b) => b[1] - a[1] || cmpText(a[0], b[0])).map(([v, c]) => ({ v, label: v, hint: String(c) })); },
};
export const newCond = (f, fields) => { const [op, v] = DEF[fields[f].type]; return { f, op, v: structuredClone(v) }; };

/* Lignes modifiables. `list` est changée sur place, `onchange` est appelé à chaque retouche. */
export function conditions(list, fields, onchange) {
  const rows = h("div.rules");
  const name = (f, v) => (OPTS[f]().find((o) => o.v === v) || { label: v }).label, touch = () => onchange();
  const line = (r, i) => {
    const f = fields[r.f]; let ed;
    if (f.type === "choice") {
      const b = h("button.input", { onclick: () => choices(b, OPTS[r.f](), (v) => { r.v = v; say(); touch(); }, { multi: true, value: r.v, free: !["quality", "mood", "voice", "kick"].includes(r.f) }) }), say = () => fill(b, h("span.ell", r.v?.length ? r.v.map((v) => name(r.f, v)).join(", ") : "Choisir…"), icon("chev")); say();
      ed = [select([["in", "est"], ["not", "n’est pas"]], r.op, (v) => { r.op = v; touch(); }), b];
    } else if (f.type === "range") {
      const [lo, hi] = RANGE[r.f]; r.v = r.v || [lo, hi]; const inp = (k) => h("input.txt.n", { type: "number", min: lo, max: hi, value: r.v[k] ?? "", "aria-label": k ? "maximum" : "minimum", oninput: (e) => { r.v[k] = e.target.value === "" ? null : +e.target.value; touch(); } });
      ed = [h("span.dim", "de"), inp(0), h("span.dim", "à"), inp(1)];
    } else if (f.type === "keys") ed = [h("span.dim", "se mixe avec"), select(Array.from({ length: 24 }, (_, k) => `${(k >> 1) + 1}${k % 2 ? "B" : "A"}`).map((k) => [k, k]), [r.v].flat()[0], (v) => { r.op = "mix"; r.v = v; touch(); })];
    else if (f.type === "days") ed = [h("span.dim", "depuis"), h("input.txt.n", { type: "number", min: 1, value: r.v, oninput: (e) => { r.v = +e.target.value; touch(); } }), h("span.dim", "jours")];
    else ed = [select([["has", "contient"], ["hasnot", "ne contient pas"]], r.op, (v) => { r.op = v; touch(); }), h("input.txt", { value: r.v, spellcheck: "false", placeholder: r.f === "path" ? "mariage, promos…" : "un mot", oninput: (e) => { r.v = e.target.value; touch(); } })];
    return h("div.rule", h("b", f.label), h("div.rule-ed", ed), h("button.ico.small", { "aria-label": "Retirer cette condition", onclick: () => { list.splice(i, 1); draw(); touch(); } }, icon("x")));
  };
  const draw = () => fill(rows, list.map(line), h("button.btn.small.ghost", { onclick: (e) => menu(e.currentTarget, Object.entries(fields).map(([k, f]) => ({ label: f.label, onclick: () => { list.push(newCond(k, fields)); draw(); touch(); const x = rows.querySelectorAll(".rule-ed")[list.length - 1]?.querySelector("input, .input:not(.select)"); x?.tagName === "INPUT" ? x.focus() : x?.click(); } }))) }, icon("plus"), list.length ? "Ajouter une condition" : "Choisir une condition"));
  draw();
  return { el: rows, draw };
}

/* ------------------------------------------------------------------ une règle en toutes lettres */
const few = (v) => { const a = [v].flat(); return a.slice(0, 3).join(", ") + (a.length > 3 ? ` et ${a.length - 3} autres` : ""); };
function cond(c) {
  const f = S.info.ruleFields[c.f]; if (!f) return "";
  const say = (label, value) => [h("span.dim", label + " "), h("b", value)], none = (x) => x == null || x === "";
  if (c.op === "between") {
    const [a, b] = c.v || [];
    if (c.f === "duration") return none(b) ? say("Durée de", `${a} min et plus`) : +a ? say("Durée de", `${a} à ${b} min`) : say("Durée de", `moins de ${+b + 1} min`);
    return say(f.label, none(b) ? `${a} et plus` : none(a) ? `jusqu’à ${b}` : a === b ? `${a}` : `${a} à ${b}`);
  }
  if (c.op === "mix") return say(f.label, `qui se mixe avec ${[c.v].flat()[0]}`);
  if (c.f === "path" || c.f === "text") return say(c.f === "path" ? "Dossier ou nom" : "Titre, artiste ou album", `${c.op === "has" ? "" : "sans "}« ${c.v} »`);
  return say(f.label, `${c.op === "not" ? "sauf " : ""}${few(c.v)}`);
}
const result = (r) => (r.then === "style" ? styleTag(r.to) : r.then === "folder" ? h("span.rl-to", icon("folder"), r.to.split("/").join(" › ")) : r.then === "label" ? h("span.chip", r.to) : h("span.rl-to", icon("ban"), "ne pas ranger"));
export const sentence = (r) => h("span.rl-say", h("span.rl-if", r.if.map((c, i) => [i > 0 && h("i", r.match === "any" ? " ou " : " et "), cond(c)])), icon("right"), result(r));
export const ruleById = (id) => (S.info.rules || []).find((r) => r.id === id);

/* ------------------------------------------------------------------ éditeur */
/* `from` : morceaux qui servent d'exemple (« Faire une règle… » dans le menu d'un morceau). */
export async function editRule(rule, from = []) {
  const F = S.info.ruleFields, ts = from.map(track).filter(Boolean), r = { on: true, match: "all", if: [], then: "style", to: "", ...structuredClone(rule || {}) };
  let ideas = [];
  if (ts.length) {
    const same = (k) => (ts.every((t) => t[k] && t[k] === ts[0][k]) ? ts[0][k] : ""), bpm = ts.map((t) => t.bpm).filter(Boolean), lo = Math.floor(Math.min(...bpm)) - 2, hi = Math.ceil(Math.max(...bpm)) + 2;
    const o = ts[0].lib ? (await api("detail", { uid: ts[0].uid }, { quiet: true }).catch(() => ({}))).origin : same("dir"), dir = ts[0].lib && (ts.length > 1 || o === (ts[0].dest || "").split("/").slice(-2, -1)[0]) ? "" : o, g = same("genre");
    ideas = [["label", "in", same("label") && [same("label")], `Label ${same("label")}`], ["main_artist", "in", same("main") && [same("main")], `Artiste ${same("main")}`], ["path", "has", dir, `Dossier « ${dir} »`], ["bpm", "between", bpm.length && hi - lo < 25 && [lo, hi], `${lo} à ${hi} BPM`], ["genre", "in", g && [g], `Style ${g}`]].filter((x) => x[2]).map(([f, op, v, text]) => ({ c: { f, op, v }, text }));
    if (!rule?.id) { if (!r.if.length && ideas[0]) r.if = [structuredClone(ideas[0].c)]; if (!r.to && g && g !== S.settings.unknown_genre) r.to = g; }
  }
  const prev = h("div.pl-prev"), then = h("div.rl-then"), any = h("div.line"), tips = h("div.chips.rl-tips"), key = (c) => c.f + "|" + JSON.stringify(c.v);
  let dlg, ready = false;
  const look = debounce(act(async () => {
    const x = await api("rule.preview", { rule: r }, { quiet: true }), live = new Set(everyone().map((t) => t.uid)), hit = x.uids.filter((u) => live.has(u)).map(track).filter(Boolean), done = hit.filter((t) => t.lib).length;
    ready = x.ready; fill(prev, !r.if.length ? h("p.hint", "Choisis d’abord une condition.") : !ready ? h("p.hint", "Complète la condition pour voir les morceaux concernés.") : [h("div.pl-count", h("b", num(hit.length)), h("span.dim", hit.length > 1 ? "morceaux" : "morceau")), hit.length ? h("div.pl-covers", hit.slice(0, 12).map((t) => h("span", { "data-tip": `${t.artist} – ${t.title}` }, cover(t, 3)))) : h("p.hint", "Aucun pour l’instant. Elle servira aux prochains."), done > 0 && done < hit.length && h("small.dim", `dont ${plural(done, "déjà rangé", "déjà rangés")}`)]);
    buttons();
  }), 120);
  const change = () => { fill(any, r.if.length > 1 && [h("span", "Il faut"), select([["all", "toutes ces conditions"], ["any", "au moins une condition"]], r.match, (v) => { r.match = v; look(); })]); any.hidden = r.if.length < 2; drawTips(); look(); };
  const C = conditions(r.if, F, () => change());
  const drawTips = () => { tips.hidden = !ideas.length; fill(tips, h("span.dim", "Comme " + (ts.length > 1 ? "ces morceaux" : "ce morceau") + " :"), ideas.map((x) => { const i = r.if.findIndex((c) => key(c) === key(x.c)); return h("button.chip.pick", { "aria-pressed": String(i >= 0), onclick: () => { i >= 0 ? r.if.splice(i, 1) : r.if.push(structuredClone(x.c)); C.draw(); change(); } }, icon(i >= 0 ? "check" : "plus"), x.text); })); };
  const folders = () => [...new Set(library().map((t) => (t.dest || "").split("/").slice(0, -1).join("/")).filter(Boolean))].sort(cmpText).map((v) => ({ v, label: v.split("/").join(" › ") }));
  const keep = {}; let was = r.then;
  const drawThen = () => {
    const pick = (open, show, empty) => { const b = h("button.input.rl-pick", { type: "button", onclick: () => open(b, (v) => { r.to = v; drawThen(); look(); }) }, r.to ? show(r.to) : h("span.dim", empty), icon("chev")); return b; };
    fill(then, r.then === "style" ? pick((b, ok) => pickStyle(b, r.to, ok), styleTag, "Choisir un style…") : r.then === "folder" ? [pick((b, ok) => choices(b, folders(), ok, { free: true, value: r.to, placeholder: "Soirées/Mariage…" }), (v) => h("span.rl-to", icon("folder"), v.split("/").join(" › ")), "Choisir ou créer un dossier…"), h("p.hint", "Dans ta bibliothèque. Une barre « / » crée un sous-dossier.")] :
      r.then === "label" ? pick((b, ok) => choices(b, labelItems(), ok, { free: true, value: r.to, placeholder: "Étiquette (ou nouvelle)…" }), (v) => h("span.chip", v), "Choisir une étiquette…") : h("p.hint", "Ils restent où ils sont, « laissés de côté » dans la liste. Tu peux toujours en reprendre un à la main."));
  };
  const seg = segmented([{ v: "style", label: "Style" }, { v: "folder", label: "Dossier" }, { v: "label", label: "Étiquette" }, { v: "skip", label: "Ne pas ranger" }], r.then, (v) => { keep[was] = r.to; was = r.then = v; r.to = keep[v] || ""; drawThen(); look(); }, "wide");
  const save = act(async () => {
    const x = await api("rule.save", { rule: r }); toast("Règle enregistrée", "ok", x.change ? { action: () => applyRules(x.change), label: `Ranger ${plural(x.change, "morceau", "morceaux")} déjà là`, ms: 12000 } : {}); return true;
  });
  const buttons = () => dlg?.setActions([r.id && { label: "Supprimer", icon: "trash", onclick: act(async () => { await api("rule.delete", { id: r.id }); toast("Règle supprimée"); }) }, { label: "Annuler" }, { label: "Enregistrer", primary: true, disabled: !ready || (r.then !== "skip" && !r.to), onclick: async () => (await save()) === true }].filter(Boolean));
  drawThen();
  dlg = dialog({ title: r.id ? "Modifier la règle" : "Nouvelle règle", cls: "rl-dlg", body: h("div.stack.gapy", tips, h("section.rl-box", h("h3", "Quand un morceau a…"), h("div", any, C.el)), h("section.rl-box", h("h3", "alors"), seg, then), prev), actions: [] });
  buttons(); change();
}
bus.on("rule", ({ rule, uids }) => editRule(rule, uids || []));

/* Ce qui est déjà rangé suit les règles : on montre combien, puis on déplace (annulable). */
export const applyRules = act(async (n) => {
  if (!(await confirm("Appliquer tes règles à la bibliothèque ?", [`${plural(n, "morceau déjà rangé change", "morceaux déjà rangés changent")} de style, de dossier ou d’étiquette.`, "Tu peux tout annuler ensuite dans Outils › Historique."], "Appliquer"))) return;
  release(); await api("rules.apply");
});

/* ------------------------------------------------------------------ page « Mes règles » des réglages */
const IDEAS = [
  { t: "Un label dans un style", s: "Label Drumcode dans Techno", r: { if: [{ f: "label", op: "in", v: [] }], then: "style" } },
  { t: "Un tempo dans un style", s: "Plus de 150 BPM dans Hard Techno", r: { if: [{ f: "bpm", op: "between", v: [150, 200] }], then: "style", to: "Hard Techno" } },
  { t: "Un mot dans un dossier", s: "« mariage » dans Soirées › Mariage", r: { if: [{ f: "path", op: "has", v: "mariage" }], then: "folder", to: "Soirées/Mariage" } },
  { t: "Laisser de côté", s: "Moins de 2 minutes : ne pas ranger", r: { if: [{ f: "duration", op: "between", v: [0, 1] }], then: "skip" } },
];
let refresh = null;
const again = debounce(() => refresh?.(), 200); bus.on("rules", again); bus.on("library", again);
export function rulesPanel() {
  const box = h("div.stack.gapy"); let L = [], change = 0;
  const load = (d) => { L = d.items; change = d.change; draw(); }, get = () => api("rules", {}, { quiet: true }).then(load).catch(() => {});
  const order = (i, to) => { L.splice(to, 0, L.splice(i, 1)[0]); draw(); api("rules.order", { ids: L.map((r) => r.id) }).then(load); };
  const row = (r, i, host) => {
    const n = r.list + r.lib, el = h("div.rl-r" + (r.on ? "" : ".off"), h("button.mx-grip", { "aria-label": "Déplacer", onpointerdown: (e) => dragRow(e, el, () => $$(".rl-r", host), order) }, icon("drag")), h("button.rl-open", { "data-tip": "Modifier", onclick: () => editRule(r) }, sentence(r)),
      h("small.dim", { "data-tip": n ? `${num(r.list)} dans la liste, ${num(r.lib)} dans la bibliothèque` : "Aucun morceau pour l’instant" }, n ? plural(n, "morceau", "morceaux") : "–"), toggle(r.on, async (v) => load(await api("rule.save", { rule: { ...r, on: v } })), "Activer cette règle"));
    return el;
  };
  const draw = () => {
    const host = h("div.rl-list"); fill(host, L.map((r, i) => row(r, i, host)));
    fill(box, L.length ? host : h("div.ideas", IDEAS.map((x) => h("button.idea", { onclick: () => editRule(x.r) }, h("b", x.t), h("small", x.s), icon("plus")))), change > 0 && h("div.mx-back", icon("folder"), h("span.grow", `${plural(change, "morceau déjà rangé ne suit", "morceaux déjà rangés ne suivent")} pas encore tes règles.`), h("button.btn.small", { onclick: () => applyRules(change) }, "Les ranger")));
  };
  refresh = () => box.isConnected && get();
  get(); return box;
}
export { base };
