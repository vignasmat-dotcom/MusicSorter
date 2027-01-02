/* Page « Nouveautés » : les sorties de tes artistes, celles des labels que tu suis, et les classements par style. Tout s'écoute tout de suite. */
import { $, h, fill, icon, api, act, bus, num, plural, time, day, when, dialog, transition, segmented, animated, calmly, choices, menu, toast } from "../lib.js";
import { S, set, styleColor } from "../store.js";
import { remote, SHOPS } from "../parts.js";
import { preview, previewing, previewPart, stopPreview, dock } from "../player.js";
import * as charts from "./classements.js";
import { openArtist } from "../artiste.js";

let root, els = {}, view = "artistes", fresh = new Set(), known = new Set(), only = "all", tracksOf = new Map(), eye, lab = null;
const labels = () => view === "labels", pool = () => (labels() ? lab?.items || [] : S.news || []), here = (v) => S.page === "nouveautes" && view === v;
const TYPE = { single: "Single", ep: "EP", album: "Album", compile: "Compilation" };
export function mount(el) {
  root = el; els = { title: h("div.grow"), body: h("div.scroll") };
  els.days = segmented([{ v: 30, label: "30 jours" }, { v: 60, label: "2 mois" }, { v: 180, label: "6 mois" }], S.settings.news_days, async (v) => { set({ news_days: +v }); const d = await api("news", { days: +v }, { quiet: true }).catch(() => null); if (d) { S.news = d.items; bus.emit("news"); } if (lab) follow(); });
  els.views = segmented([{ v: "artistes", label: "Artistes" }, { v: "labels", label: "Labels" }, { v: "classements", label: "Classements" }], view, (v) => { view = v; transition(() => opened(), "swap", () => els.body); });
  fill(root, h("header.b-head", els.title, els.views, els.days), els.body);
  const again = calmly(() => { if (here("artistes")) render(); }, 250); bus.on("news", again); const own = calmly(() => { if (here("classements")) charts.again(); }, 900); bus.on("library", () => { again(); own(); });
  bus.on("follow", () => follow()); bus.on("job", (j) => { if (j.id === "nouveautes" && here("artistes")) { header(); if (!S.news?.length) again(); } if (j.id === "labels" && here("labels")) { header(); if (!pool().length) render(); } }); charts.live(() => here("classements"));
  bus.on("preview", () => { states(); ring(); });
}
const cards = new Map();                              // une carte déjà faite est gardée : rien ne clignote pendant une recherche
export function show(arg) { if (arg?.view) { view = arg.view; els.views.set(view); } opened(arg); }
function opened(arg) { fresh = new Set(); known.clear(); cards.clear(); eye?.disconnect(); els.days.hidden = view === "classements"; if (view === "classements") return charts.open(els.title, els.body, arg?.style); render(); if (labels()) follow().then(stale); }
/* Pas regardés depuis douze heures : on va voir, sans rien demander. (Une fois par ouverture de l'onglet, jamais en boucle.) */
const stale = () => { if (here("labels") && lab?.follow.length && S.settings.online_lookup && !S.jobs.has("labels") && Date.now() / 1000 - lab.last > 43200) api("follow.check", { force: false, quiet: true }, { quiet: true }).catch(() => {}); };
export const lister = () => null;
const mute = (xs) => { for (const x of pool()) if (xs.has(x.id)) x.vu = true; return api(labels() ? "follow.seen" : "news.seen", { ids: [...xs] }, { quiet: true }); };
const allSeen = () => fresh.size > 0 && h("button.btn.small.ghost", { onclick: act(async () => { const ids = new Set(fresh); fresh.clear(); await mute(ids); labels() ? render() : bus.emit("news"); }) }, icon("check"), "Tout vu");
function header() {
  if (labels()) return labHeader(); const j = S.jobs.get("nouveautes"), n = S.news?.length || 0;
  fill(els.title, h("div.b-title", h("div", h("h1", "Nouveautés"), h("p.dim", j ? `Je regarde les sorties de tes artistes… ${num(j.done)} / ${num(j.total)}` : n ? `${plural(n, "sortie")} chez tes ${num(S.newsArtists)} artistes${S.newsLast ? ` · vérifié ${when(S.newsLast)}` : ""}` : "Les dernières sorties des artistes de ta bibliothèque.")), h("span.grow"),
    allSeen(),
    h("button.btn.small.ghost", { "data-tip": "Leurs dates autour de ta ville", onclick: () => bus.emit("goto", { page: "outils", arg: { view: "concerts" } }) }, icon("party"), "Concerts"),
    h("button.btn.small" + (n ? "" : ".primary"), { disabled: !S.newsArtists, onclick: act(() => (j ? api("stop", { job: "nouveautes" }) : api("news.check", { force: true }))) }, j ? h("i.spin") : icon("sync"), j ? "Arrêter" : n ? "Vérifier" : "Chercher les nouveautés")));
}
function render() {
  const all_ = pool(); for (const x of all_) if (!known.has(x.id)) { known.add(x.id); if (!x.vu && !x.avenir) fresh.add(x.id); } header(); eye?.disconnect(); const top = labels() && strip();
  if (labels() && !all_.length) return fill(els.body, top, labEmpty());
  if (!all_.length && S.jobs.has("nouveautes")) return fill(els.body, h("div.nothing.tall", h("i.scan.big"), h("p", "Les sorties apparaissent ici au fur et à mesure.")));
  if (!all_.length) return fill(els.body, h("div.nothing.tall", icon("spark"), h("p", !S.newsArtists ? "Range ou analyse d’abord des morceaux : je suivrai les sorties de TES artistes." : S.newsLast ? "Rien de neuf sur cette période. Essaie « 6 mois »." : `Je connais ${num(S.newsArtists)} artistes dans ta musique. Clique sur « Chercher les nouveautés » pour voir ce qu’ils ont sorti.`)));
  const now = Date.now(), age = (x) => (now - new Date(x.date + "T12:00:00")) / 864e5, G = [["Bientôt", all_.filter((x) => x.avenir).reverse()], ["Cette semaine", all_.filter((x) => !x.avenir && age(x) < 8)], ["Ce mois-ci", all_.filter((x) => !x.avenir && age(x) >= 8 && age(x) < 31)], ["Plus tôt", all_.filter((x) => !x.avenir && age(x) >= 31)]];
  eye = new IntersectionObserver((es) => { const ids = es.filter((e) => e.isIntersecting).map((e) => +e.target.dataset.id).filter((id) => { const x = pool().find((q) => q.id === id); return x && !x.vu; }), at = view; if (ids.length) setTimeout(() => { if (!here(at)) return; mute(new Set(ids)).catch(() => {}); if (!labels()) badge(); }, 2200); }, { root: els.body, threshold: 0.7 });
  let k = 0; fill(els.body, top, G.filter(([, xs]) => xs.length).map(([n, xs]) => [h("h3.sect.nw-s", n, h("small.mono", num(xs.length))), h("div.nw-grid", xs.map((x) => { const c = `${view}|${x.id}|${fresh.has(x.id)}|${x.pochette}`; k++; return cards.get(c) || cards.set(c, card(x, k)).get(c); }))]));
  root.querySelectorAll(".nw").forEach((e) => eye.observe(e)); states();
}
const badge = () => { const n = S.news.filter((x) => !x.vu && !x.avenir).length, b = $('[data-page="nouveautes"] .badge'); if (b) { b.textContent = n || ""; b.classList.toggle("on", n > 0); } };
function card(x, i) {
  return h("article.nw.enter", { onanimationend: (e) => e.currentTarget.classList.remove("enter"), "data-id": x.id, style: { "--i": Math.min(i, 24) } }, h("div.nw-art", h("button.nw-open", { "aria-label": `Voir ${x.titre}`, onclick: () => open(x) }, h("img", { src: remote(x.pochette), alt: "", loading: "lazy", decoding: "async", onload: (e) => e.target.classList.add("in"), onerror: (e) => e.target.remove() })), !x.avenir && h("button.nw-play", { "aria-label": "Écouter un extrait", "data-id": x.id, onclick: (e) => hear(x, e.currentTarget) }, ringSvg(), icon("play")), fresh.has(x.id) && h("i.nw-new", "nouveau")),
    h("b", { "data-tip": x.titre }, x.titre), h("button.nw-who", { "data-tip": "Voir sa fiche", onclick: (e) => (x.artistes.length > 1 ? menu(e.currentTarget, x.artistes.slice(0, 8).map((n) => ({ label: n, icon: "artist", onclick: () => openArtist(n) }))) : openArtist(x.artistes[0])) }, x.artistes.join(", ")), h("small", x.avenir ? `sort le ${day(x.date)}` : day(x.date), TYPE[x.type] && ` · ${TYPE[x.type]}`), x.label && lab?.follow.length > 1 && h("small.lb-n", x.label));
}
const ringSvg = () => { const s = h("span.ring", { html: '<svg viewBox="0 0 36 36"><circle cx="18" cy="18" r="16.500" pathLength="1"/></svg>' }); return s; };
const load = async (x) => { if (!tracksOf.has(x.id)) tracksOf.set(x.id, (await api("news.tracks", { id: x.id })).items); return tracksOf.get(x.id); };
/* Cherche le morceau de TON artiste dans la sortie (une compilation en contient beaucoup d'autres). */
const best = (x, ts) => { const names = x.artistes.map((a) => a.toLowerCase()); return [...ts].sort((a, b) => !!a.muet - !!b.muet).find((t) => t.extrait && names.some((n) => t.artiste.toLowerCase().includes(n))) || ts.find((t) => t.extrait); };
const sound = (x, t) => ({ url: t.extrait, title: t.titre, artist: t.artiste, cover: remote(x.pochette), source: "Deezer", dur: t.duree, link: t.lien || x.lien });
/* Les sorties affichées, l'une après l'autre : l'extrait de la suivante n'est cherché que si on y va. */
const row = () => [...root.querySelectorAll(".nw")].map((e) => pool().find((x) => x.id === +e.dataset.id)).filter((x) => x && !x.avenir).map((x) => ({ id: x.id, get: async () => { const t = best(x, await load(x)); if (!t) return {}; const b = root.querySelector(`.nw-play[data-id="${x.id}"]`); if (b) b.dataset.p = t.extrait; return sound(x, t); } }));
const hear = act(async (x, btn) => { btn.classList.add("busy"); try { const t = best(x, await load(x)); if (!t) return bus.emit("toast", { msg: "Pas d’extrait pour cette sortie.", kind: "info" }); btn.dataset.p = t.extrait; preview(t.extrait, undefined, { ...sound(x, t), id: x.id, list: row() }); } finally { btn.classList.remove("busy"); } });
function states() { const p = previewing(); document.querySelectorAll(".nw-play, .nt-play").forEach((b) => { const on = !!p && b.dataset.p === p; if (b.classList.contains("on") === on && b.dataset.ok) return; b.dataset.ok = 1; b.classList.toggle("on", on); b.querySelector(".i")?.replaceWith(icon(on ? "pause" : "play")); }); }
let ringing = 0;
function ring() { clearTimeout(ringing); if (!previewing() || S.page !== "nouveautes") return; const c = root.querySelector(".on .ring circle"); if (c) c.style.strokeDashoffset = (1 - previewPart()).toFixed(3); ringing = setTimeout(ring, 120); }
function open(x) {
  const list = h("div.nt", h("div.skeleton", h("i"), h("i"), h("i"))), q = encodeURIComponent(`${x.artistes[0]} ${x.titre}`);
  const d = dialog({ title: x.titre, sub: `${x.artistes.join(", ")} · ${day(x.date)}`, cls: "nw-dlg", onclose: stopPreview,
    body: h("div.nw-in", h("img", { src: remote(x.grande || x.pochette), alt: "" }), h("div.stack", list, h("p.hint", "Où l’écouter en entier ou l’acheter :"), h("div.row.wrap", h("button.btn.small", { onclick: act(() => api("web", { url: x.lien })) }, icon("link"), "Deezer"), Object.entries(SHOPS).map(([n, u]) => h("button.btn.small", { onclick: act(() => api("web", { url: u + q })) }, icon("link"), n))))) });
  load(x).then((ts) => { fill(list, ts.length ? ts.map((t, i) => h("div.nt-row", h("button.ico.small.nt-play", { "data-p": t.extrait, disabled: !t.extrait, "aria-label": "Écouter l’extrait", onclick: () => preview(t.extrait, undefined, { ...sound(x, t), list: ts.filter((y) => y.extrait).map((y) => sound(x, y)) }) }, icon("play")), h("span.mono.dim", String(i + 1)), h("div.names", h("b", t.titre), h("small", t.artiste)), h("span.mono.dim", time(t.duree)))) : h("p.empty-small", "La liste des morceaux n’est pas encore publiée.")); states(); }).catch(() => fill(list, h("p.note", icon("info"), "Impossible de charger les morceaux pour l’instant.")));
  if (previewing()) dock();                           // l'extrait déjà lancé : la platine suit dans la fenêtre
  return d;
}

/* ------------------------------------------------------------------ les labels que tu suis */
const follow = async () => { const d = await api("follow", { days: S.settings.news_days }, { quiet: true }).catch(() => null); if (!d) return; lab = d; if (here("labels")) render(); };
const take = act(async (name, on = true) => { lab = await api("follow.label", { name, on }); render(); if (!on) toast(`${name} : tu ne le suis plus.`, "info", { action: () => take(name), label: "Annuler" }); });
function labHeader() {
  const j = S.jobs.get("labels"), f = lab?.follow.length || 0, n = pool().length;
  fill(els.title, h("div.b-title", h("div", h("h1", "Nouveautés"), h("p.dim", j ? (j.total > 1 ? `Je regarde les sorties de tes labels… ${num(j.done)} / ${num(j.total)}` : "Je regarde les sorties de ce label…") : f ? [plural(f, "label suivi", "labels suivis"), plural(n, "sortie"), lab.last > 0 && `vérifié ${when(lab.last)}`].filter(Boolean).join(" · ") : "Les sorties des labels que tu suis, même d’artistes que tu ne connais pas.")), h("span.grow"), allSeen(),
    f > 0 && h("button.btn.small", { onclick: act(() => (j ? api("stop", { job: "labels" }) : api("follow.check", { force: true }))) }, j ? h("i.spin") : icon("sync"), j ? "Arrêter" : "Vérifier")));
}
const pick = (e) => choices(e.currentTarget, (lab?.ideas || []).map((x) => ({ v: x.name, label: x.name, hint: x.n ? plural(x.n, "morceau", "morceaux") : x.style, swatch: x.style ? styleColor(x.style) : undefined })), (v) => take(v), { free: true, placeholder: "Un label : le tien, ou un autre…", width: "22rem" });
const strip = () => lab?.follow.length > 0 && h("div.chips.lb-f", lab.follow.map((n) => h("span.chip.lb-c", n, h("button", { "aria-label": `Ne plus suivre ${n}`, "data-tip": "Ne plus suivre", onclick: () => take(n, false) }, icon("x")))), h("button.chip.pick", { onclick: pick }, icon("plus"), "Suivre un label"));
function labEmpty() {
  if (!lab) return h("div.nothing.tall", h("i.scan.big")); if (S.jobs.has("labels")) return h("div.nothing.tall", h("i.scan.big"), h("p", "Je lis ses sorties des derniers mois. La première fois peut prendre une minute."));
  if (lab.follow.length) return h("div.nothing.tall", icon("disc"), h("p", "Rien de neuf sur cette période. Essaie « 6 mois »."));
  const own = lab.ideas.filter((x) => x.n).slice(0, 9), more = lab.ideas.filter((x) => !x.n).slice(0, 12), one = (x) => h("button.lb-i", { style: { "--c": x.style ? styleColor(x.style) : "var(--accent)" }, onclick: () => take(x.name) }, icon("plus"), h("div.names", h("b", x.name), h("small", x.n ? plural(x.n, "morceau chez toi", "morceaux chez toi") : x.style)));
  return h("div.lb-e", h("div.lb-t", h("h2", "Suis un label"), h("p.dim", "Ses nouvelles sorties arrivent ici, avec un extrait de chacune."), h("button.btn.primary", { onclick: pick }, icon("search"), "Chercher un label")), own.length > 0 && [h("h3.sect", "Déjà dans ta musique"), h("div.lb-g", own.map(one))], more.length > 0 && [h("h3.sect", "Connus dans tes styles"), h("div.lb-g", more.map(one))]);
}
export { only, transition, animated, open as openRelease };
