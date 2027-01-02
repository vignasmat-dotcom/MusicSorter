/* Morceaux d'interface partagés : pochettes, étoiles, tonalité, énergie, menus et corrections. */
import { h, add, fill, icon, api, act, bus, bpm, num, choices, clamp, dialog, menu, toast, rem, plural, segmented, confirm, base, popover, fold, cmpText, animated, lively } from "./lib.js";
import { S, track, everyone, styleColor, keyColor, set, byStyle, main } from "./store.js";
import { pickMood } from "./sons.js";

/* ------------------------------------------------------------------ pochette nette à toute taille */
const bare = new Set();                               // fichiers sans pochette : on ne redemande pas
const late = (e) => { const x = e.target; if (performance.now() - x._t > 60 && animated() && lively()) x.animate([{ opacity: 0 }, { opacity: 1 }], 160); };
export function cover(t, size = 3, cls = "") {
  const px = Math.ceil(size * rem() * (devicePixelRatio || 1));
  const el = h("div.cover", { class: cls, style: { "--c": styleColor(t?.genre) } });
  const ph = () => h("span.ph", { "aria-hidden": "true" }, (t?.artist || t?.title || "?").trim().charAt(0).toUpperCase());
  el.append(t?.cv && !bare.has(t.uid + t.cv) ? h("img", { src: `/cover/${t.uid}?s=${px}&v=${t.cv}`, alt: "", loading: "lazy", decoding: "async", draggable: false, onload: late, onerror: (e) => { bare.add(t.uid + t.cv); e.target.replaceWith(ph()); } }) : ph()); el.firstChild._t = performance.now();
  return el;
}
/* Un plateau de platine : la pochette au centre, l'anneau, et le repère qui tourne (.mark). */
export function platter(cls = "", art) { const mark = h("i.pt-mark"), halo = h("i.pt-halo"); return Object.assign(h("div.platter", { class: cls, "aria-hidden": "true" }, halo, h("i.pt-rim"), h("div.pt-art", art), mark), { mark, halo }); }
export const remote = (url) => (url ? `/img?u=${encodeURIComponent(url)}` : "");

/* `t` : son morceau, pour signaler une tonalité incertaine, ou contredite par ce que j'entends. */
export const keyPill = (cam, key = "", t = null) => (cam ? h("b.key.mono" + (t?.kh ? ".clash" : t?.kq ? ".maybe" : ""), { style: { "--k": keyColor(cam) }, "data-tip": t?.kh ? `${key} dans le fichier, mais j’entends ${t.kh[1]} (${t.kh[0]})` : t?.kq ? `${key}, sans certitude` : key }, cam) : h("span.none", "–"));
export const energy = (e) => (e ? h("span.nrj", { "data-tip": `Énergie ${e} sur 10`, style: { "--e": e } }, h("i"), h("small.mono", String(e))) : h("span.none", "–"));
/* Cinq étoiles en un seul élément : l'étoile est découpée par la feuille de style. */
export function stars(value, onset, cls = "") {
  const v = value || 0, el = h("span.stars", { class: cls, role: "slider", "aria-label": "Étoiles", "aria-valuemin": "0", "aria-valuemax": "5", "aria-valuenow": String(v), style: { "--note": v } });
  const at = (e) => { const r = el.getBoundingClientRect(); return clamp(Math.ceil(((e.clientX - r.left) / r.width) * 5), 1, 5); }; let seen = 0;
  el.addEventListener("pointermove", (e) => { const n = at(e); if (n !== seen) { seen = n; el.style.setProperty("--note", n); el.classList.add("aim"); } });
  el.addEventListener("pointerleave", () => { seen = 0; el.style.setProperty("--note", v); el.classList.remove("aim"); });
  el.addEventListener("click", (e) => { e.stopPropagation(); const n = at(e); if (animated()) el.animate([{ transform: "scale(1)" }, { transform: "scale(1.12)", offset: 0.4 }, { transform: "scale(1)" }], { duration: 260, easing: "ease-out" }); onset(n === v ? 0 : n); });
  return el;
}
const QC = { "bonne": "good", "correcte": "ok", "gonflée": "fake", "faible": "fake", "abîmée": "broken" };
const QT = { "bonne": "Vraie bonne qualité", "correcte": "Qualité correcte" };
export function quality(t, long = false) {
  if (!t.q) return long ? h("span.none", "pas encore mesurée") : h("span.none", { "data-tip": `${t.br || "?"} kbps annoncés` }, t.ll ? t.ext.toUpperCase() : t.br ? String(t.br) : "–");
  const txt = t.q === "gonflée" ? "FAUX" : t.q === "abîmée" ? "ABÎMÉ" : t.q === "faible" ? "FAIBLE" : t.ll ? t.ext.toUpperCase() : String(t.br || "");
  return h(`span.q.${QC[t.q]}`, { "data-tip": t.qt || QT[t.q] }, long ? t.qt || QT[t.q] : txt);
}
export const chip = (name, onremove) => h("span.chip", name, onremove && h("button", { "aria-label": `Retirer ${name}`, onclick: (e) => { e.stopPropagation(); onremove(); } }, icon("x")));
export const styleTag = (g) => h("span.style-tag", { style: { "--c": styleColor(g) } }, h("i"), g || S.settings.unknown_genre);

/* ------------------------------------------------------------------ listes de choix */
export function styleItems(used = true) {
  const n = new Map();
  for (const t of everyone()) if (t.genre) n.set(t.genre, (n.get(t.genre) || 0) + 1);
  const mine = [...n.keys()].sort((a, b) => n.get(b) - n.get(a)), rest = S.styles.filter((s) => !n.has(s)).sort(cmpText);
  return (used ? [...mine, ...rest] : [...S.styles].sort(cmpText)).map((s) => ({ v: s, label: s, hint: n.get(s) ? String(n.get(s)) : "", swatch: styleColor(s), also: S.also[s] }));
}
/* `heard` : ce que l'oreille propose pour ce morceau, montré en premier. */
export function pickStyle(anchor, value, onpick, heard) {
  const all = styleItems(), top = (heard || []).map(([g, p]) => ({ v: g, label: g, hint: `au son, ${p} %`, swatch: styleColor(g) })), has = new Set(top.map((x) => x.v));
  choices(anchor, [...top, ...all.filter((x) => !has.has(x.v))], onpick, { value, free: true, placeholder: "Style…" });
}
export function artistItems() {
  const n = new Map();
  for (const t of everyone()) if (t.main) n.set(t.main, (n.get(t.main) || 0) + 1);
  return [...n].sort((a, b) => b[1] - a[1] || cmpText(a[0], b[0])).map(([a, c]) => ({ v: a, label: a, hint: String(c) }));
}
export function labelItems() {
  const n = new Map((S.settings.user_labels || []).map((x) => [x, 0]));
  for (const t of everyone()) for (const l of t.labels || []) n.set(l, (n.get(l) || 0) + 1);
  return [...n].map(([v, c]) => ({ v, label: v, hint: c ? String(c) : "" }));
}

/* ------------------------------------------------------------------ actions sur des morceaux */
export const rate = act((uids, rating) => api("mark", { uids, rating }));
export const setStyle = act(async (uids, genre) => { const r = await api("edit", { uids, fields: { genre } }); toast([r.n > 1 ? `${num(r.n)} morceaux en ${genre}` : `1 morceau en ${genre}`, r.spread > 0 && (r.spread > 1 ? `et ${num(r.spread)} autres du même artiste` : "et 1 autre du même artiste")].filter(Boolean).join(" · "), "ok", { action: () => bus.emit("rule", { uids, rule: { then: "style", to: genre } }), label: "En faire une règle", ms: 6500 }); });
/* « C'est bien ça » : le style proposé est gardé, et retenu. */
export const confirmStyle = act(async (uids) => { const r = await api("confirm", { uids }); if (r.n) toast(`${plural(r.n, "style confirmé", "styles confirmés")}`, "ok"); });
export function labelPicker(anchor, uids) {
  const ts = uids.map(track).filter(Boolean), common = ts.length ? (ts[0].labels || []).filter((l) => ts.every((t) => (t.labels || []).includes(l))) : [];
  let cur = new Set(common);
  choices(anchor, labelItems(), act(async (vals) => {
    const next = new Set(vals), addL = vals.filter((v) => !cur.has(v)), rm = [...cur].filter((v) => !next.has(v));
    cur = next; await api("mark", { uids, add: addL, remove: rm });
  }), { value: common, multi: true, free: true, placeholder: "Étiquette (ou nouvelle)…", width: "17rem" });
}
export const usable = (t) => t && !["error", "work", "wait", "video"].includes(t.st);

export function trackMenu(anchor, uids, ctx = {}) {
  const ts = uids.map(track).filter(Boolean); if (!ts.length) return;
  const one = ts.length === 1 ? ts[0] : null, ok = ts.filter(usable), ids = ok.map((t) => t.uid), sess = ts.filter((t) => !t.lib);
  const vids = ts.filter((t) => t.video), song = one && usable(one) && !(one.dur > 1200), split = { label: one ? "Séparer voix et instruments…" : `Séparer ces ${ok.length} morceaux…`, icon: "stems", onclick: () => bus.emit("split-ask", { uids: ids }) };
  const like = [song && one.title && { label: "Dans le même genre…", icon: "spark", onclick: () => bus.emit("voisins-ask", { uid: one.uid }) }, song && { label: "Même kick…", icon: "kick", onclick: () => bus.emit("kicks-ask", { uid: one.uid }) }, one && usable(one) && one.title && { label: "Tous les remixes…", icon: "layers", onclick: () => bus.emit("remixes", { uid: one.uid }) },
    one?.artist && { label: "Voir l’artiste", icon: "artist", onclick: () => setTimeout(() => bus.emit("artist-ask", { anchor, uid: one.uid }), 160) }].filter(Boolean);
  menu(anchor, [
    { title: one ? `${one.artist ? one.artist + " – " : ""}${one.title || one.file}` : plural(ts.length, "morceau", "morceaux") },
    one && usable(one) && { label: "Écouter", icon: "play", key: "Espace", onclick: () => bus.emit("play", { uid: one.uid }) },
    ok.length > 0 && { label: "Changer le style…", icon: "tag", onclick: () => pickStyle(anchor, one?.genre, (g) => setStyle(ids, g), one?.heard) },
    ok.length > 0 && { label: "Étiquettes…", icon: "plus", onclick: () => labelPicker(anchor, ids) },
    one && usable(one) && { label: one.nt ? "Modifier la note…" : "Écrire une note…", icon: "note", onclick: () => setTimeout(() => bus.emit("note-ask", { anchor, uid: one.uid }), 160) },
    ok.length > 0 && { label: "Étoiles", icon: "star", sub: () => [5, 4, 3, 2, 1, 0].map((n) => ({ label: n ? "★".repeat(n) : "Aucune", checked: one && one.rating === n, onclick: () => rate(ids, n) })) },
    ok.some((t) => t.kh) && { label: one ? `Prendre la tonalité entendue (${one.kh[0]})` : `Prendre les tonalités entendues (${ok.filter((t) => t.kh).length})`, icon: "wheel", onclick: act(() => api("keys.take", { uids: ok.filter((t) => t.kh).map((t) => t.uid) })) },
    ok.length > 0 && { label: "Ambiance…", icon: "cloud", onclick: () => pickMood(anchor, ids) },
    ok.length > 0 && { label: one ? "Modifier les infos…" : "Modifier ensemble…", icon: "edit", key: "F2", onclick: () => editDialog(ids) },
    { sep: 1 },
    one && usable(one) && { label: "Ce n'est pas le bon morceau ?", icon: "search", onclick: () => bus.emit("inspect", { uid: one.uid, tab: "resultats" }) },
    one && usable(one) && { label: "Avec quoi le mixer ?", icon: "wheel", onclick: () => bus.emit("inspect", { uid: one.uid, tab: "mixe" }) },
    ok.length > 1 && { label: ok.length === 2 ? "Essayer la transition" : "Mixer ces morceaux", icon: "shuffle", onclick: () => bus.emit("mixwith", { uids: ids }) },
    ok.length > 2 && { label: "Tri éclair de ces morceaux", icon: "bolt", onclick: () => bus.emit("goto", { page: "outils", arg: { view: "eclair", uids: ids } }) },
    one && usable(one) && { label: "Ajouter au mix", icon: "shuffle", onclick: () => bus.emit("mixadd", { uids: ids }) },
    one && usable(one) && !(one.dur > 1200) && { label: "Lancer la radio", icon: "radio", onclick: () => bus.emit("radio-ask", { uid: one.uid }) },
    like.length > 1 ? { label: "Dans le même esprit", icon: "spark", sub: () => like } : like[0],
    one && one.dur > 900 && { label: "Retrouver la tracklist de ce mix", icon: "cues", onclick: () => bus.emit("goto", { page: "outils", arg: { view: "tracklist", uid: one.uid } }) },
    song ? { label: "Atelier", icon: "tools", sub: () => [{ label: "Extended maison…", icon: "long", onclick: () => bus.emit("extended-ask", { uid: one.uid }) }, { label: "Réparer le son…", icon: "bolt", onclick: () => bus.emit("repair-ask", { uid: one.uid }) }, { label: "Écouter comme en club…", icon: "party", onclick: () => bus.emit("club-ask", { uid: one.uid }) }, split] } : ok.length > 0 && split,
    { sep: 1 },
    vids.length > 0 && { label: vids.length > 1 ? `Convertir ${vids.length} vidéos en MP3` : "Convertir en MP3", icon: "video", onclick: act(() => api("videos", { uids: vids.map((t) => t.uid) })) },
    ok.some((t) => t.lib && t.ll) && { label: one ? "Convertir en MP3…" : `Convertir en MP3 (${ok.filter((t) => t.lib && t.ll).length})…`, icon: "swap", onclick: () => bus.emit("goto", { page: "outils", arg: { view: "convertir", uids: ok.filter((t) => t.lib && t.ll).map((t) => t.uid) } }) },
    ts.some((t) => !t.video) && { label: "Réanalyser", icon: "sync", onclick: () => bus.emit("redo", { uids: ts.filter((t) => !t.video).map((t) => t.uid) }) },
    ok.length > 0 && { label: "Chercher plus loin en ligne", icon: "spark", onclick: act(() => api("deep", { uids: ids })) },
    ok.some((t) => !t.cv) && { label: one ? "Fabriquer une pochette…" : "Fabriquer les pochettes qui manquent…", icon: "image", onclick: () => bus.emit("make-cover", { uids: ok.filter((t) => !t.cv).map((t) => t.uid) }) },
    ok.length > 0 && { label: "Mettre une autre pochette…", icon: "image", onclick: act(async () => { const { paths } = await api("pick", { kind: "image", title: "Choisir une pochette" }); if (paths[0]) await api("cover", { uids: ids, path: paths[0] }); }) },
    ok.length > 0 && { label: "Faire une règle…", icon: "rule", onclick: () => bus.emit("rule", { uids: ids }) },
    sess.length > 0 && ok.length > 0 && { label: "Mettre dans un autre dossier…", icon: "folder", onclick: () => bus.emit("movein", { uids: ids, anchor }) },
    ok.some((t) => t.lib) && { label: one ? "Archiver" : `Archiver ces ${ok.filter((t) => t.lib).length} morceaux`, icon: "archive", onclick: act(async () => { const u = ok.filter((t) => t.lib).map((t) => t.uid); if (await confirm(one ? `Archiver « ${one.title || one.file} » ?` : `Archiver ${plural(u.length, "morceau", "morceaux")} ?`, ["Il part dans le dossier « _Archives » de ta bibliothèque, sans être effacé.", "Tu peux annuler dans Outils › Historique."], "Archiver")) { bus.emit("release", u); await api("archive", { uids: u }); toast("Archivé", "ok"); } }) },
    { label: "Montrer dans le dossier", icon: "folder", disabled: !one, onclick: act(() => api("open", { uid: one.uid })) },
    sess.length > 0 && { sep: 1 },
    sess.length > 0 && { label: sess.every((t) => t.excl) ? "Reprendre dans le rangement" : "Ne pas ranger", icon: "ban", key: "Suppr", onclick: act(() => api("exclude", { uids: sess.map((t) => t.uid), value: !sess.every((t) => t.excl) })) },
    sess.length > 0 && { label: "Retirer de la liste", icon: "x", onclick: act(() => api("remove", { uids: sess.map((t) => t.uid) })) },
    ...(ctx.extra || []),
  ].filter((x, i, a) => x && !(x.sep && (!a[i - 1] || a[i - 1].sep))));
}

/* ------------------------------------------------------------------ fiche à corriger */
export function editDialog(uids) {
  const ts = uids.map(track).filter(usable); if (!ts.length) return;
  const one = ts.length === 1 ? ts[0] : null, ch = {};
  const same = (k) => (ts.every((t) => String(t[k] ?? "") === String(ts[0][k] ?? "")) ? ts[0][k] ?? "" : null);
  const F = (k, label, src = k, extra = {}) => {
    const v = same(src), i = h("input", { value: v === null ? "" : String(v || ""), placeholder: v === null ? "différents" : "", spellcheck: "false", oninput: () => { ch[k] = i.value; }, ...extra });
    return h("label.f", h("span", label), i);
  };
  const styleBtn = h("button.input", { type: "button", onclick: () => pickStyle(styleBtn, ch.genre ?? same("genre"), (g) => { ch.genre = g; fill(styleBtn, styleTag(g), icon("chev")); }) }, same("genre") === null ? "différents" : styleTag(same("genre")), icon("chev"));
  dialog({
    title: one ? "Modifier le morceau" : `Modifier ${plural(ts.length, "morceau", "morceaux")}`, sub: one ? one.file : "Seuls les champs que tu changes sont appliqués.", cls: "edit",
    body: h("div.form", one && F("title", "Titre"), F("artist", "Artiste"), h("div.f", h("span", "Style"), styleBtn), F("album", "Album"), h("div.f3", F("year", "Année"), F("bpm", "BPM"), F("key", "Tonalité")), h("div.f3", F("energy", "Énergie (1-10)"), F("label", "Label"), F("remixer", "Remixeur"))),
    actions: [{ label: "Annuler" }, { label: "Enregistrer", primary: true, onclick: act(async () => { if (Object.keys(ch).length) await api("edit", { uids: ts.map((t) => t.uid), fields: ch }); return true; }) }],
  });
}

/* ------------------------------------------------------------------ où trouver un morceau */
export const SHOPS = { Spotify: "https://open.spotify.com/search/", Beatport: "https://www.beatport.com/search?q=", Bandcamp: "https://bandcamp.com/search?q=", SoundCloud: "https://soundcloud.com/search?q=", YouTube: "https://www.youtube.com/results?search_query=" };
/* Fuvi Clan est réservé à ses abonnés : on ouvre le site, le nom est prêt à coller dans leur recherche. */
const pool = act(async (words) => { await navigator.clipboard.writeText(words).catch(() => {}); await api("web", { url: "https://music.fuvi-clan.com/" }); toast("Nom copié : colle-le dans la recherche de Fuvi Clan.", "ok"); });
export const shopMenu = (anchor, words, link) => menu(anchor, [...Object.entries(SHOPS).map(([n, u]) => ({ label: n, icon: "link", onclick: act(() => api("web", { url: u + encodeURIComponent(words) })) })), { label: "Fuvi Clan (avec ton compte)", icon: "link", onclick: () => pool(words) }, link && { sep: 1 }, link && { label: "Deezer (écoute)", icon: "play", onclick: act(() => api("web", { url: link })) }], { align: "end" });

/* ------------------------------------------------------------------ choisir un dossier */
export async function pickFolder(anchor, { title, value, onpick, own = false }) {
  if (S.info.native || S.info.mode === "app") {
    try { const { paths } = await api("pick", { kind: "folder", title, initial: value || "" }, { quiet: true }); if (paths[0]) onpick(paths[0]); return; } catch { /* on propose la version intégrée */ }
  }
  folderPopover(anchor, { title, value, onpick, own });
}
export function folderPopover(anchor, { value, onpick }) {
  popover(anchor, (close) => {
    const inp = h("input", { value: value || "", placeholder: "Colle ou tape un chemin…", spellcheck: "false", autofocus: true, onkeydown: (e) => { if (e.key === "Enter") go(inp.value); } }), list = h("div.choices"), ok = h("button.btn.primary.small", { onclick: () => { close(); onpick(inp.value.trim()); } }, "Choisir ce dossier");
    const go = act(async (p) => { const d = await api("browse", { path: p }); inp.value = d.path; fill(list, d.parent && h("button", { onclick: () => go(d.parent) }, icon("up"), h("span.grow", "Dossier parent")), d.dirs.map((n) => h("button", { onclick: () => go(d.path.replace(/[\\/]$/, "") + (d.path.includes("\\") ? "\\" : "/") + n) }, icon("folder"), h("span.grow", n))), d.audio > 0 && h("p.empty-small", `${plural(d.audio, "fichier")} audio ici`)); });
    const start = async () => { const { places } = await api("places"); fill(list, places.map((p) => h("button", { onclick: () => go(p.path) }, icon("folder"), h("span.grow", p.label), h("small", base(p.path))))); if (value) go(value).catch(() => {}); };
    start().catch(() => {});
    return h("div.choose", { style: { width: "25rem" } }, h("label.field", icon("folder"), inp), list, h("div.row.end", ok));
  }, { cls: "choose-pop" });
}

/* ------------------------------------------------------------------ rangement : « par style » ou « par artiste » */
export const LEVELS = { "": "Rien de plus", artist: "Artiste", style: "Style", version: "Version (Extended, Remix…)", camelot: "Tonalité", energy: "Énergie", mood: "Ambiance", voice: "Voix (chanté ou non)", bpm: "Tempo", decade: "Décennie", album: "Album", label: "Label" };
export const NAMES = { artist_title: "Artiste - Titre", title: "Titre", title_artist: "Titre - Artiste", camelot_artist_title: "8A - Artiste - Titre", bpm_artist_title: "128 - Artiste - Titre", camelot_bpm_artist_title: "8A - 128 - Artiste - Titre" };
export const sortLabel = (s = S.settings) => (s.sort_by === "custom" ? "mon modèle" : (s.sort_by === "artist" ? "artiste" : "style") + (s.sort_then ? ` puis ${LEVELS[s.sort_then].split(" (")[0].toLowerCase()}` : ""));
export function sortEditor({ onchange, values = S.settings } = {}) {
  const v = { sort_by: values.sort_by, sort_then: values.sort_then, name_format: values.name_format, template: values.template, artist_min: values.artist_min };
  const ex = h("div.path-ex"), more = h("div.sort-more"), box = h("div.sorter");
  const save = (k) => { Object.assign(v, k); if (v.sort_then === v.sort_by) v.sort_then = ""; draw(); (onchange || set)({ ...k, sort_then: v.sort_then }); };
  const card = (k, name, text, ic) => h("button.sort-card", { "aria-pressed": String(v.sort_by === k), onclick: () => save({ sort_by: k }) }, h("div.mini-tree", ic.map((x, i) => h("span", { style: { "--i": i } }, icon("folder"), x))), h("b", name), h("small", text));
  const styles = ["Tech House", "Trance", "Hardstyle"], arts = (artistItems().slice(0, 3).map((a) => a.label).concat(["Avicii", "Fisher", "Armin van Buuren"])).slice(0, 3);
  const draw = () => {
    fill(box, h("div.sort-cards", card("style", "Par style", "Un dossier par style de musique", styles), card("artist", "Par artiste", "Un dossier par artiste", arts)),
      v.sort_by !== "custom" ? h("div.sort-rows", h("label.line", h("span", "Puis, dans chaque dossier"), select(Object.entries(LEVELS).filter(([k]) => k !== v.sort_by).map(([k, l]) => [k, l]), v.sort_then, (x) => save({ sort_then: x }))), h("label.line", h("span", "Nom des fichiers"), select(Object.entries(NAMES), v.name_format, (x) => save({ name_format: x }))),
        v.sort_by === "artist" && h("label.line", h("span", "Un dossier à partir de"), select([[1, "1 morceau"], [2, "2 morceaux"], [3, "3 morceaux"], [5, "5 morceaux"]], v.artist_min, (x) => save({ artist_min: +x })))) :
        h("div.sort-rows", h("label.line.col", h("span", "Modèle de dossiers"), h("input", { value: v.template, spellcheck: "false", onchange: (e) => save({ template: e.target.value }) })), h("p.hint", "Champs : " + Object.keys(S.info.templateFields || {}).map((k) => `{${k}}`).join(" "))),
      h("div.path-line", icon("folder"), ex), h("button.link.small", { onclick: () => save({ sort_by: v.sort_by === "custom" ? "style" : "custom" }) }, v.sort_by === "custom" ? "Revenir au choix simple" : "Écrire mon propre modèle"));
    api("example", v, { quiet: true }).then((r) => { const parts = (r.path || "").split("/"); fill(ex, parts.map((p, i) => [i > 0 && h("i", "›"), i === parts.length - 1 ? h("b", p) : h("span", p)])); }).catch(() => {});
  };
  draw();
  return box;
}
export function select(opts, value, onchange) {
  const cur = opts.find(([k]) => String(k) === String(value)) || opts[0];
  const b = h("button.input.select", { type: "button", onclick: () => menu(b, opts.map(([k, l]) => ({ label: l, checked: String(k) === String(value), onclick: () => { value = k; fill(b, l, icon("chev")); onchange(k); } })), { align: "end" }) }, cur?.[1] ?? "", icon("chev"));
  return b;
}
/* Déplacer une ligne à la souris : les autres s'écartent. done(de, vers) si elle a changé de place. */
export function dragRow(e, el, rows, done) {
  if (e.button) return; e.preventDefault(); const list = rows(), i = list.indexOf(el), H = list[1] ? list[1].offsetTop - list[0].offsetTop : el.offsetHeight, y0 = e.clientY, sc = el.closest(".scroll, .so-list") || document.body, s0 = sc.scrollTop; let to = i, last = e.clientY, id = 0;
  el.classList.add("drag");
  const put = () => { const dy = last - y0 + sc.scrollTop - s0; el.style.transform = `translateY(${dy}px)`; to = Math.min(list.length - 1, Math.max(0, Math.round(i + dy / H))); list.forEach((r, k) => { if (r !== el) r.style.transform = k > i && k <= to ? `translateY(${-H}px)` : k < i && k >= to ? `translateY(${H}px)` : ""; }); };
  const roll = () => { const r = sc.getBoundingClientRect(), v = last < r.top + 40 ? -9 : last > r.bottom - 40 ? 9 : 0; if (v) { sc.scrollTop += v; put(); } id = requestAnimationFrame(roll); };
  const mv = (ev) => { last = ev.clientY; put(); }; id = requestAnimationFrame(roll); addEventListener("pointermove", mv);
  addEventListener("pointerup", () => { removeEventListener("pointermove", mv); cancelAnimationFrame(id); el.classList.remove("drag"); if (to === i) return list.forEach((r) => { r.style.transform = ""; }); done(i, to); }, { once: true });
}
export { segmented, confirm, fold, byStyle, main, add };
