/* Page « Trier » : trois écrans (d'où, comment, où) et un seul bouton. */
import { $, h, fill, icon, api, act, bus, num, plural, base, menu, choices, toast, animated, lively, popover, debounce, calmly, segmented, confirm, clamp, DEC, tr } from "../lib.js";
import { S, memo, all, track, set, matcher, styleColor, main, byStyle, unsure, library } from "../store.js";
import { cover, platter, pickFolder, sortEditor, sortLabel, usable, styleItems, NAMES } from "../parts.js";
import { TrackList, groupPicker } from "../list.js";
import { release } from "../player.js";
import { FolderTree, dirOf } from "../dossiers.js";
import * as side from "../inspector.js";
import { savedMark, notice, works, lastWorks, row, resume, startOver } from "../travaux.js";

let root, list, tree, dir = null, filter = "all", q = "", count = { n: 0, ok: false }, els = {}, shelfN = new Map(), flying = 0;
const FILTERS = {
  all: { label: "Tous", test: () => true }, ready: { label: "Prêts", test: (t) => t.st === "ready" && !t.review?.length && !t.excl && !t.part }, review: { label: "À vérifier", icon: "eye", test: (t) => t.st === "ready" && t.review?.length > 0 && !t.excl && !t.part }, part: { label: "Pas finis", icon: "clock", test: (t) => t.part },
  dup: { label: "Doublons", test: (t) => t.st === "dup" || t.st === "dupdone" }, fake: { label: "Fausse qualité", test: (t) => ["gonflée", "abîmée", "faible"].includes(t.q) }, video: { label: "Vidéos", test: (t) => t.video }, error: { label: "Illisibles", test: (t) => t.st === "error" }, away: { label: "Introuvables", test: (t) => t.away }, excl: { label: "Laissés de côté", test: (t) => t.excl }, done: { label: "Rangés", test: (t) => ["done", "dupdone", "same"].includes(t.st) },
};
export function mount(el) {
  root = el; const lcd = (k, label, ic, onclick) => { const b = h("b"), n = h("span.lcd-n.mono"), e = h("button.lcd", { "data-k": k, onclick: () => onclick(e) }, icon(ic), h("span.lcd-t", h("small", label), b), n); return Object.assign(e, { b, n }); };
  els = { from: lcd("from", "À trier", "folder", sourceMenu), by: lcd("by", "Rangé par", "layers", sortMenu), to: lcd("to", "Dans", "crates", destMenu), go: h("button.go", { onclick: () => action() }), sub: h("p.sub"), note: h("div.notice"), bar: h("div.bar"), host: h("div.list-host"), shelf: h("div.shelf"), search: h("input", { type: "search", placeholder: "Chercher un titre, un artiste, une clé…", spellcheck: "false" }) };
  els.search.addEventListener("input", debounce(() => { q = els.search.value; relist(); }, 90));
  fill(root, h("header.hero", h("h1.sr", "Trier"), h("div.path", els.from, icon("right", "flow"), els.by, icon("right", "flow"), els.to), els.go), els.sub, els.note, els.bar, els.shelf, h("div.tr-wrap", (tree = new FolderTree({ onpick: (d) => { if (d === "-") { filter = "excl"; dir = null; } else dir = d; relist(); }, onnew: (a) => newFolder(a, [...list.sel]) })).el, els.host));
  list = new TrackList(els.host, { cols: ["title", "wave", "genre", "bpm", "cam", "energy", "mood", "rating", "q", "dest"], group: "style", store: "trier", onselect: (ids) => { side.show(ids); place(); }, empty, drag: { on: () => list.group === "dest", roll: (y) => tree.scroll(y), drop } });
  /* Pendant une analyse, les nouvelles arrivent sans arrêt : les cases changent tout de suite, l'ordre un peu après. */
  const reload = calmly(() => S.page === "trier" && relist(), 60), slow = calmly(() => S.page === "trier" && relist(), 450), top = calmly(header, 160); let state = "";
  bus.on("tracks", (ids) => { if (S.page !== "trier") return; list.update(ids); (main() || S.jobs.has("voix") ? slow : reload)(); });
  for (const ev of ["settings", "source", "library", "work"]) bus.on(ev, () => { header(); if (ev === "settings") reload(); });
  bus.on("job", (j) => { const k = `${main()?.id}${[...S.jobs.keys()]}${j.label}`; if (k !== state) { state = k; header(); if (j.state !== "run") reload(); } else top(); });
  bus.on("cleared", () => { filter = "all"; shelfN.clear(); fill(els.shelf); side.hide(); });
  bus.on("sorted", fly);
  bus.on("movein", ({ uids, anchor }) => { const all_ = [...new Set([...S.tracks.values(), ...library()].map(dirOf).filter((d) => d && !d.startsWith("_")))].sort((a, b) => a.localeCompare(b)); choices(anchor, all_.map((v) => ({ v, label: v.split("/").join(" › "), swatch: styleColor(v.split("/")[0]) })), (v) => drop(uids, v.replace(/\s*[\\/›]\s*/g, "/")), { free: true, placeholder: "Dossier (ou nouveau)…" }); });
  bus.on("applied", applied); bus.on("cleared", () => keptWorks()); keptWorks();
  recount(); if (late) { late = false; requestAnimationFrame(back); }
}
export const show = (arg) => { if (arg?.filter) { filter = arg.filter; dir = null; } header(); relist(); };
/* Les derniers travaux, proposés quand la liste est vide. */
let kept = [];
async function keptWorks() { if (S.tracks.size) return; kept = (await lastWorks()).filter((w) => !w.now && !w.broken).sort((a, b) => (b.source === S.settings.source_dir) - (a.source === S.settings.source_dir)).slice(0, 3); if (!S.tracks.size && S.page === "trier") relist(); }
/* Où on en était : filtre, morceau choisi. Retrouvé au prochain lancement. */
const place = debounce(() => { if (S.work?.id && S.tracks.size) memo.set("ici", { id: S.work.id, filter, uid: list.cursor || 0 }); }, 800);
let late = false;                                                                                              // la page s'ouvre ailleurs : ce sera pour la première visite ici
export function back() { if (!list) { late = true; return; } const p = memo.get("ici"); if (!p || p.id !== S.work?.id || !S.tracks.size) return; if (FILTERS[p.filter]) filter = p.filter; relist(); if (p.uid && S.tracks.has(p.uid)) { list.select([p.uid], p.uid); list.reveal(p.uid, true); } }
export const lister = () => list;
export const focusSearch = () => els.search.focus();

/* ------------------------------------------------------------------ les trois écrans et le bouton */
export async function recount() { const p = S.settings.source_dir; count = p ? await api("count", { path: p }, { quiet: true }).catch(() => ({ n: 0, ok: false })) : { n: 0, ok: false }; header(); if (!S.tracks.size && S.ready) relist(); }
const say = (el, text) => { text = tr(text); if (el.textContent !== text) el.textContent = text; };
/* Un nom de dossier s'affiche tel qu'il est sur le disque, dans toutes les langues. */
function lcd(el, text, n, todo, tip) { if (!todo && el !== els.by) { if (el.b.textContent !== text) el.b.textContent = text; } else say(el.b, text); say(el.n, n); el.classList.toggle("todo", todo); tip = tr(tip); if (el.dataset.tip !== tip) el.dataset.tip = tip; }
const cap = (x) => x.charAt(0).toUpperCase() + x.slice(1);
function header() {
  if (!els.go || !S.ready) return;
  const s = S.settings, job = main(); let ready = 0, done = 0, apart = 0;
  for (const t of S.tracks.values()) { if (!t.excl && !t.part && (t.st === "ready" || t.st === "dup" || t.st === "same")) ready++; if (t.st === "done" || t.st === "dupdone") done++; if (!t.excl && !t.part && (t.st === "ready" || t.st === "dup") && unsure(t)) apart++; }
  const some = S.tracks.size, n = some || count.n;
  lcd(els.from, some && S.source && !S.source.startsWith(s.source_dir) ? base(S.source) : s.source_dir ? base(s.source_dir) : "Choisir un dossier", n ? num(n) + (count.more && !some ? "+" : "") : "", !s.source_dir, s.source_dir || "Le dossier à trier");
  lcd(els.by, cap(sortLabel()), "", false, "Changer le rangement"); lcd(els.to, s.dest_dir ? base(s.dest_dir) : "Choisir un dossier", "", !s.dest_dir, s.dest_dir || "Où ranger ta musique");
  const move = s.mode === "move", sig = [move, apart, S.jobs.has("affiner"), S.jobs.has("oreille"), S.jobs.has("voix") && !job, S.jobs.has("surveiller"), S.work?.id, S.work?.error].join();
  if (els.sub.dataset.sig !== sig) els.sub.dataset.sig = sig, fill(els.sub, h("button.link.small", { "data-tip": move ? "Les fichiers quittent leur dossier d’origine." : "Les originaux restent où ils sont.", onclick: (e) => modeMenu(e.currentTarget) }, icon(move ? "right" : "plus"), move ? "Les fichiers sont déplacés" : "Les originaux sont gardés (copie)"), apart > 0 && h("button.link.small.warnc", { "data-tip": "Leur style n’est pas sûr : ils vont à part au lieu d’un mauvais dossier. Clique pour les voir.", onclick: () => { filter = "review"; relist(); } }, icon("eye"), `${plural(apart, "ira", "iront")} dans « ${S.info.doubtsDir} »`),
    S.jobs.has("affiner") && h("span.fine", h("i.led"), "précisions en ligne en cours, tu peux déjà ranger"), S.jobs.has("oreille") && h("span.fine", { "data-tip": "J’écoute une seule fois ce que tu as déjà rangé, pour reconnaître les styles à l’oreille." }, h("i.led"), "j’apprends le son de ta bibliothèque"), S.jobs.has("voix") && !job && h("span.fine", { "data-tip": "Le trait rose sur la forme d’onde montre où ça chante. Tu peux déjà ranger." }, h("i.led"), "je cherche où ça chante"), S.jobs.has("surveiller") && h("button.link.small.okc", { onclick: act(() => api("watch", { on: false })) }, h("i.led.ok"), "Rangement automatique actif · arrêter"), savedMark());
  notice(els.note); button(job, ready, done);
}
/* Le bouton : bleu pour analyser, vert pour ranger. Pendant le travail, une rangée de voyants s'allume. */
function button(job, ready, done) {
  const g = els.go, s = S.settings, k = job ? "run" : ready ? "ready" : S.work?.left ? "resume" : done ? "done" : "start", put = (cls, label, sub, ic) => { g.className = "go " + cls; els.gb = h("b"); els.gs = h("small"); els.gl = null; fill(g, h("span.go-txt", els.gb, els.gs), ic); };
  if (els.k !== k) { els.k = k; if (job) { put("run", "", "", h("span.stop", icon("x"), "Arrêter")); els.gs.className = "mono"; g.append(h("span.leds", (els.gl = h("i")))); } else put({ ready: "ranger", done: "calm", start: "" }[k], "", "", icon(k === "done" ? "sync" : k === "ready" ? "right" : "play")); }
  g.disabled = !job && k === "start" && !s.source_dir;
  if (job) { say(els.gb, job.id === "ranger" ? "Je range" : job.id === "analyse" ? (job.label === "Lecture des fichiers" ? "Je lis" : "J’écoute") : job.label); say(els.gs, job.total ? `${num(job.done)} / ${num(job.total)}` : "…"); els.gl.style.transform = `scaleX(${job.total ? (job.done / job.total).toFixed(4) : 0})`; } else if (k === "ready") { say(els.gb, "Ranger"); say(els.gs, plural(ready, "morceau", "morceaux")); } else if (k === "resume") { say(els.gb, "Reprendre"); say(els.gs, plural(S.work.left, "restant")); } else if (k === "done") { say(els.gb, "Tout est rangé"); say(els.gs, "analyser à nouveau"); } else { say(els.gb, "Analyser"); say(els.gs, s.source_dir ? "rien n’est déplacé" : "choisis un dossier"); }
  const l = job ? tr("Arrêter") : `${els.gb.textContent}, ${els.gs.textContent}`; if (g.getAttribute("aria-label") !== l) g.setAttribute("aria-label", l);
}
const sortMenu = (a) => popover(a, (close) => h("div.stack", sortEditor(), h("button.link.small.rl-link", { onclick: () => { close(); bus.emit("goto", { page: "reglages", arg: { tab: "regles" } }); } }, icon("rule"), S.info.rules?.length ? `Mes règles (${S.info.rules.length})` : "Ajouter mes propres règles")), { cls: "sort-pop" });
const action = act(async () => {
  const job = main(); if (job) return api("stop");
  const ts = all(), ready = ts.filter((t) => ["ready", "dup", "same"].includes(t.st) && !t.excl && !t.part);
  if (!ready.length) return S.work?.left ? resume() : startOver();
  if (S.settings.organize && !S.settings.dest_dir) return destMenu(els.to);
  if (S.settings.mode === "move" && !memo.get("okmove")) { if (!(await confirm("Déplacer tes fichiers ?", [`${plural(ready.length, "morceau va", "morceaux vont")} quitter « ${base(S.settings.source_dir)} » pour aller dans « ${base(S.settings.dest_dir)} ».`, "Tu peux tout annuler ensuite dans Outils › Historique."], "Ranger"))) return; memo.set("okmove", true); }
  release(); shelfN.clear(); fill(els.shelf);
  await api("apply");
});
export const go = () => action();
function sourceMenu(a) {
  const pick = () => pickFolder(a, { title: "Dossier à trier", value: S.settings.source_dir, onpick: async (p) => { await set({ source_dir: p }); if (all().length) await api("clear", {}, { quiet: true }).catch(() => {}); recount(); keptWorks(); } });
  menu(a, [{ label: "Choisir un dossier…", icon: "folder", onclick: pick }, S.settings.source_dir && { label: "Ouvrir ce dossier", icon: "eye", onclick: act(() => api("open", { folder: "source" })) }, { label: "Avec les sous-dossiers", icon: "list", checked: S.settings.recursive, onclick: () => set({ recursive: !S.settings.recursive }).then(recount) }, all().length > 0 && { sep: 1 }, all().length > 0 && { label: "Analyser à nouveau", icon: "sync", onclick: act(startOver) }, all().length > 0 && { label: "Vider la liste", icon: "x", onclick: act(async () => { const { kept: k } = await api("clear"); if (k) toast("Liste vidée. Ton travail reste dans « Travaux enregistrés ».", "ok", { action: works, label: "Voir" }); }) }, { sep: 1 }, { label: "Travaux enregistrés…", icon: "save", onclick: works }, { label: S.jobs.has("surveiller") ? "Arrêter le rangement automatique" : "Ranger tout seul les nouveaux fichiers", icon: "bolt", checked: S.jobs.has("surveiller"), onclick: act(() => api("watch", { on: !S.jobs.has("surveiller") })) }]);
}
function destMenu(a) {
  const pick = () => pickFolder(a, { title: "Où ranger ta musique ?", value: S.settings.dest_dir, onpick: (p) => set({ dest_dir: p }) });
  if (!S.settings.dest_dir) return pick();
  menu(a, [{ label: "Choisir un autre dossier…", icon: "folder", onclick: pick }, { label: "Ouvrir ma bibliothèque", icon: "eye", onclick: act(() => api("open", { folder: "dest" })) }]);
}
const modeMenu = (a) => menu(a, [{ label: "Copier : les originaux restent en place", checked: S.settings.mode === "copy", onclick: () => set({ mode: "copy" }) }, { label: "Déplacer : le dossier d’origine se vide", checked: S.settings.mode === "move", onclick: () => set({ mode: "move" }) }]);

/* ------------------------------------------------------------------ dossiers : glisser un morceau de l'un à l'autre */
const drop = act(async (uids, to, el) => {
  const ids = uids.filter((u) => usable(track(u)) && !["done", "dupdone"].includes(track(u).st)); if (!ids.length) return;
  if (to === "-") { await api("exclude", { uids: ids, value: true }); return toast(`${plural(ids.length, "morceau laissé", "morceaux laissés")} de côté`, "ok"); }
  if (to === "+") return newFolder(el, ids);
  const r = await api("move_to", { uids: ids, folder: to }); if (r.n) toast(`${plural(r.n, "morceau", "morceaux")} dans « ${to.split("/").join(" › ")} »${r.style ? ", style retenu" : ""}`, "ok");
});
function newFolder(a, uids) {
  const ids = uids.filter((u) => usable(track(u))); if (!ids.length) return toast("Choisis d’abord des morceaux, puis clique ici, ou glisse-les dessus.");
  const have = new Set(tree.rows.keys()), items = S.settings.sort_by === "style" ? styleItems().filter((x) => !have.has(x.v)).map((x) => ({ ...x, hint: "" })) : [];
  choices(a, items, (v) => drop(ids, v.replace(/\s*[\\/›]\s*/g, "/"), a), { free: true, placeholder: "Nom du dossier…", width: "17rem" });
}

/* ------------------------------------------------------------------ filtres et liste */
function relist() {
  if (!list) return;
  const ts = all(), names = Object.keys(FILTERS), counts = {}; for (const k of names) counts[k] = 0; for (const t of ts) for (const k of names) if (FILTERS[k].test(t)) counts[k]++;
  if (filter !== "all" && !counts[filter]) filter = "all";
  const chips = $(".chips-row", els.bar), sig = JSON.stringify([counts, filter]);
  if (!chips) fill(els.bar, h("div.chips-row"), h("span.grow"), h("button.ico", { "aria-label": "Tri éclair", "data-tip": "Tri éclair : un drop, une touche", onclick: () => bus.emit("goto", { page: "outils", arg: { view: "eclair", src: "todo" } }) }, icon("bolt")), h("label.field.search", icon("search"), els.search), groupPicker(list, [{ v: "style", label: "Styles", tip: "Grouper par style" }, { v: "artist", label: "Artistes", tip: "Grouper par artiste" }, { v: "dest", label: "Dossiers", tip: "Voir les dossiers avant de ranger, et y glisser des morceaux" }, { v: "none", label: "Aucun", tip: "Liste simple" }], () => { dir = tree.dir = null; relist(); }));
  els.bar.hidden = !ts.length;
  if (els.bar.dataset.sig !== sig) { els.bar.dataset.sig = sig; fill($(".chips-row", els.bar), Object.entries(FILTERS).filter(([k]) => k === "all" || counts[k]).map(([k, f]) => h("button.filter", { "aria-pressed": String(k === filter), "data-k": k, onclick: () => { filter = k; relist(); place(); } }, f.icon && icon(f.icon), f.label, h("small.mono", num(counts[k]))))); }
  const m = matcher(q), f = FILTERS[filter].test, folders = list.group === "dest" && ts.length > 0; root.classList.toggle("with-tree", folders);
  if (folders) { tree.update(ts, library()); if (dir && !tree.dir) dir = null; } const inside = (t) => !folders || !dir || (dirOf(t) + "/").startsWith(dir + "/");
  list.setItems(S.order.filter((u) => { const t = S.tracks.get(u); return t && f(t) && m(t) && inside(t); }));
  header();
}
function empty() {
  if (all().length) return h("div.nothing", icon("search"), h("p", "Aucun morceau ne correspond."), h("button.btn.small", { onclick: () => { filter = "all"; q = els.search.value = ""; relist(); } }, "Tout afficher"));
  const recent = S.settings.source_dir;
  return h("div.drop", platter("big", h("div.pt-in", icon("dl"))), h("h2", "Dépose ta musique ici"), h("p", "Un dossier, des fichiers, même des vidéos. MusicSorter écoute chaque morceau, trouve son style, sa tonalité et sa pochette, puis range tout."), h("div.row.center", h("button.btn.primary", { onclick: (e) => pickFolder(e.currentTarget, { title: "Dossier à trier", value: S.settings.source_dir, onpick: act(async (p) => { await set({ source_dir: p }); await recount(); }) }) }, icon("folder"), recent ? "Choisir un autre dossier" : "Choisir un dossier"), recent && count.n > 0 && h("button.btn", { onclick: () => action() }, icon("play"), `Analyser « ${base(recent)} »`)), kept.length > 0 && h("div.wk-l.wk-home", h("p.dim", "Ou reprends où tu en étais"), kept.map((w) => row(w, () => {}, keptWorks))));
}

/* ------------------------------------------------------------------ les pochettes glissent vers leur dossier */
/* Par petits groupes : ranger 2 000 morceaux ne coûte pas plus qu'en ranger 20. */
const queue = []; let pumping = 0;
function fly(t) { queue.push(t); if (!pumping) pumping = setTimeout(pump, 40); }
function pump() {
  pumping = 0; const last = new Map(); for (const t of queue.splice(0, Math.max(1, Math.ceil(queue.length / 10)))) { const b = bin((t.dest || "").split("/")[0] || "Bibliothèque"); b.n++; last.set(b, t); }
  if (S.page === "trier" && !document.hidden) for (const [b, t] of last) send(b, t); else for (const [b, t] of last) land(b, t);
  if (queue.length) pumping = setTimeout(pump, 90);
}
function bin(folder) {
  let b = shelfN.get(folder); if (b) return b;
  b = { n: 0, el: h("button.bin", { "data-tip": "Voir ce dossier", onclick: () => bus.emit("goto", { page: "biblio", arg: S.settings.sort_by === "artist" ? { view: "artistes", open: { kind: "main", name: folder } } : { view: "styles", open: { kind: "genre", name: folder } } }), style: { "--c": S.settings.sort_by === "style" ? styleColor(folder) : "var(--accent)" } }, h("span.bin-art"), h("b", folder), h("small.mono", "0")) };
  shelfN.set(folder, b); els.shelf.append(b.el); els.shelf.classList.add("on"); return b;
}
function land(b, t) { $("small", b.el).textContent = num(b.n); fill($(".bin-art", b.el), cover(t, 2)); if (animated()) b.el.animate([{ transform: "scale(1.05)" }, { transform: "none" }], { duration: 200, easing: "ease-out" }); }
function send(b, t) {
  const from = lively() && flying < 6 && list.rowEl(t.uid)?.querySelector(".cover"); if (!from) return land(b, t);
  const a = from.getBoundingClientRect(), z = b.el.getBoundingClientRect(); if (!a.width || z.left > innerWidth) return land(b, t);
  const g = h("div.fly", { style: { left: `${a.left}px`, top: `${a.top}px`, width: `${a.width}px`, height: `${a.height}px` } }, from.cloneNode(true)), k = z.height / a.height; document.body.append(g); flying++;
  g.animate([{ transform: "none", opacity: 1 }, { transform: `translate(${z.left - a.left}px, ${z.top - a.top}px) scale(${k.toFixed(3)})`, opacity: 0.7 }], { duration: 380, easing: "cubic-bezier(.4,0,.3,1)" }).finished.catch(() => {}).finally(() => { g.remove(); flying--; land(b, t); });
}
function applied({ stats, undo, seconds }) {
  recount();
  const n = stats["rangés"] || 0, d = stats["doublons"] || 0;
  const sec = String(seconds).replace(".", DEC); toast(`${n > 1 ? `${num(n)} morceaux rangés en ${sec} s` : `${n} morceau rangé en ${sec} s`}${d ? ` · ${plural(d, "doublon mis", "doublons mis")} de côté` : ""}${stats["erreurs"] ? ` · ${plural(stats["erreurs"], "erreur")}` : ""}${stats["introuvables"] ? ` · ${plural(stats["introuvables"], "fichier introuvable", "fichiers introuvables")}` : ""}`, "ok", { action: undo ? act(() => api("undo", { id: undo })) : null, label: "Annuler", ms: 12000 });
}
export { track, menu, segmented, NAMES, byStyle, usable };
