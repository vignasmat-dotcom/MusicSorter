/* Panneau de droite : tout sur le morceau choisi. Infos, autres résultats, et avec quoi le mixer. */
import { $, h, fill, icon, api, act, bus, time, bpm, plural, toast, segmented, animated, day, transition, calmly, choose, when, tr, lang, fold } from "./lib.js";
import { forgetWave } from "./wave.js";
import { S, memo, track, styleColor, fam, prefer } from "./store.js";
import { cover, remote, shopMenu, stars, keyPill, energy, quality, chip, rate, labelPicker, pickStyle, setStyle, confirmStyle, usable, editDialog, trackMenu } from "./parts.js";
import { play, preview, P, toggle, previewing, listenStem } from "./player.js";
import { spotifyDialog } from "./spotify.js";
import { sentence, ruleById, editRule } from "./regles.js";
import { moodTag, voiceTag, kickBar } from "./sons.js";
import * as pistes from "./pistes.js";
import { noteCard, noteChip } from "./notes.js";
import { keyName } from "./wheel.js";
import { yearOf } from "./frise.js";
import { chip as clubChip } from "./club.js";

let box, uids = [], tab = "infos", gen = 0, body, tabs;
export function mount(el) { box = el; }
export const current = () => uids[0] || 0;
export function show(ids, t) {
  const same = ids.length === uids.length && ids.every((x, i) => x === uids[i]);
  uids = [...ids]; if (t) tab = t;
  if (ids.length !== 1 && tab !== "infos") tab = "infos";
  document.documentElement.classList.toggle("has-side", ids.length > 0);
  if (!same || t) { anew = anew || !same; soon(); }
}
/* Avec les flèches du clavier, on passe vite d'un morceau à l'autre : la fiche se refait au plus dix fois par seconde. */
let anew = false, seenUid = 0; const soon = calmly(() => { const f = anew; anew = false; render(f); }, 95);
export const hide = () => show([]);

function render(fresh) {
  if (!uids.length) { seenUid = 0; fill(box); return; }
  if (uids.length > 1) { seenUid = 1; return many(); }
  const t = track(uids[0]); if (!t) return hide();
  const g = ++gen, ok = usable(t);
  const art = h("div.side-art", { style: { "--c": styleColor(t.genre) } }, cover(t, 20), h("button.side-play", { "aria-label": "Écouter", onclick: () => (P.uid === t.uid ? toggle() : play(t.uid)) }, icon(P.uid === t.uid && P.playing ? "pause" : "play")));
  tabs = segmented([{ v: "infos", label: "Infos" }, { v: "resultats", label: "Résultats", tip: "Autres morceaux trouvés en ligne : choisis le bon" }, { v: "mixe", label: "Se mixe avec" }], tab, (v) => { tab = v; const go = () => { box.firstChild.classList.toggle("compact", tab !== "infos"); content(t, ++gen); }; transition(go, "swap", () => body); }, "wide");
  body = h("div.side-body");
  fill(box, h("div.side-in" + (animated() ? (fresh && !seenUid ? ".fresh" : fresh ? ".next" : "") : "") + (ok && tab !== "infos" ? ".compact" : ""), h("button.ico.side-x", { "aria-label": "Fermer le panneau", onclick: () => bus.emit("unselect") }, icon("x")), art,
    h("div.side-head", h("h2", t.title || t.file), t.artist ? h("button.side-who", { "data-tip": "Sa fiche : ce qui te manque, ses sorties, ses concerts", onclick: (e) => bus.emit("artist-ask", { anchor: e.currentTarget, uid: t.uid }) }, t.artist) : h("p", "Artiste inconnu"), h("div.side-tags", h("button.c-style", { style: { "--c": styleColor(t.genre) }, onclick: (e) => ok && pickStyle(e.currentTarget, t.genre, (x) => setStyle([t.uid], x), t.heard) }, h("i"), h("span", t.genre || S.settings.unknown_genre), icon("chev")), t.bpm > 0 && h("b.mono", bpm(t.bpm) + " BPM"), keyPill(t.cam, t.key, t), t.energy > 0 && energy(t.energy), ok && moodTag(t), voiceTag(t)),
      h("div.side-marks", stars(t.rating, (n) => rate([t.uid], n), "big"), h("div.chips", (t.labels || []).map((l) => chip(l, () => act(() => api("mark", { uids: [t.uid], remove: [l] }))())), h("button.chip.add", { onclick: (e) => labelPicker(e.currentTarget, [t.uid]) }, icon("plus"), (t.labels || []).length ? "" : "étiquette"), ok && noteChip(t))), noteCard(t)),
    doubt(t), ear(t), ok && clash(t), notice(t), ok && tabs, body));
  seenUid = t.uid; if (ok) content(t, g); else fill(body, t.err && h("p.note.bad", icon("warn"), t.err));
}
/* Ce que le son raconte : le style reconnu, ou les plus ressemblants. Un clic suffit pour choisir. */
function ear(t) {
  if (t.lib && t.doubt && !t.heard && !asked.has(t.uid)) { asked.add(t.uid); api("heard", { uids: [t.uid] }, { quiet: true }).then(({ items }) => { const x = track(t.uid); if (x && items[t.uid]) { x.heard = items[t.uid]; if (current() === t.uid) render(); } }).catch(() => {}); }
  if (!t.heard?.length) return null;
  return h("div.note.hears", icon("ear"), h("div.grow", h("b", t.byear ? "Style reconnu au son" : "Ça sonne comme"), h("div.hear-l", t.heard.slice(0, 4).map(([g, p]) => { const on = t.byear && g === t.genre; return h("button.hear" + (on ? ".on" : ""), { style: { "--c": styleColor(g), "--p": p / 100 }, "data-tip": on ? "C’est bien ça : je retiens" : `C’est du ${g}`, onclick: () => setStyle([t.uid], g) }, h("span", h("i.dot"), g), h("small.mono", `${p} %`)); }))));
}
/* La tonalité du fichier n'est pas celle que j'entends. */
function clash(t) {
  if (!t.kh) return null; const [cam, key, pct] = t.kh;
  return h("div.note.hears", icon("wheel"), h("div.grow", h("b", "Tonalité à vérifier"), h("span.block.ky-n", "Le fichier dit ", keyPill(t.cam, t.key), ", j’entends ", keyPill(cam, key), h("small.mono", `${pct} %`)), h("div.row", h("button.btn.small", { onclick: act(() => api("keys.take", { uids: [t.uid] })) }, `Prendre ${cam}`), h("button.btn.small.ghost", { onclick: act(() => api("keys.keep", { uids: [t.uid] })) }, `Garder ${t.cam}`))));
}
const asked = new Set();                               // morceaux déjà écoutés pour « Ça sonne comme »
/* Pourquoi il est à vérifier, et le bouton pour dire que c'est bon. */
function doubt(t) {
  if (!t.doubt) return null; const known = t.genre && t.genre !== S.settings.unknown_genre;
  return h("div.note.dbt", icon("eye"), h("div.grow", h("b", "À vérifier"), h("span.block", t.doubt.charAt(0).toUpperCase() + t.doubt.slice(1) + (/[?!]$/.test(t.doubt) ? "" : "."))), known && h("button.btn.small", { onclick: () => confirmStyle([t.uid]) }, icon("check"), "C’est bon"));
}
function notice(t) {
  if (t.st === "dup") return h("p.note.warnc", icon("disc"), h("span", h("b", "Doublon"), ` de ${t.dup}. Il ira dans « _Doublons ».`));
  if (t.q === "gonflée" || t.q === "abîmée") return h("p.note.warnc", icon("warn"), h("span", h("b", t.qt), t.q === "gonflée" ? " : ce fichier annonce une qualité qu’il n’a pas." : ""));
  if (t.edge?.length) return h("p.note", icon("cut"), h("span", h("b", t.edge[0].startsWith("s'arrête") ? "Sûrement coupé : " : ""), t.edge.join(", "), "."));
  const rev = (t.review || []).filter((x) => x !== t.doubt && !x.startsWith("style "));             // (déjà dit juste au-dessus)
  if (rev.length) return h("p.note", icon("eye"), h("span", h("b", "À vérifier : "), rev.join(", ")));
  return null;
}
const content = (t, g) => ({ infos, resultats, mixe }[tab])(t, g);

/* ------------------------------------------------------------------ Infos */
async function infos(t, g) {
  fill(body, h("div.skeleton", h("i"), h("i"), h("i")));
  const d = await api("detail", { uid: t.uid }, { quiet: true, only: "panneau" }).catch(() => null);
  if (g !== gen || !d) return;
  const row = (k, v) => v && h("div.kv", h("span", k), h("b", v)), rules = [...new Set(Object.values(d.ruled || {}))].map(ruleById).filter(Boolean);
  const ads = d.ads && [d.ads.album && `album « ${d.ads.album} »`, "cover" in d.ads && "logo à la place de la pochette", d.ads.comment && "commentaire"].filter(Boolean).join(", ");
  fill(body, h("div.kvs", row("Album", d.album), t.lib && yearOf(d) ? h("div.kv", h("span", "Année"), h("button.link.small", { "data-tip": "Ta musique de cette année-là", onclick: () => bus.emit("goto", { page: "biblio", arg: { view: "annees", year: yearOf(d) } }) }, d.year)) : row("Année", d.year), labelRow(d.label), row("Durée", time(d.dur)), row("Écouté", d.pl ? `${d.pl} fois${d.lp ? `, ${when(d.lp)}` : ""}` : ""), row("Tonalité", d.key && `${(lang === "fr" ? d.keyFr : keyName(d.cam || t.cam, true)) || d.key}${t.kq ? " (pas sûr)" : ""}`), d.kick > 0 && h("div.kv", h("span", "Kick"), h("span.row", h("button.link.small", { "data-tip": "Ceux de ta musique qui tapent pareil", onclick: () => bus.emit("kicks-ask", { uid: t.uid }) }, "les mêmes"), kickBar(d))), row("Remixeur", d.remixer), h("div.kv", h("span", "Qualité"), quality(d, true)), !d.video && !(d.dur > 1200) && h("div.kv", h("span", "En club"), h("button.link.small", { "data-tip": d.club ? "Voir pourquoi" : "Ses basses, son volume, ses crêtes : ce qu’il donnera sur un gros système", onclick: () => bus.emit("club-ask", { uid: t.uid }) }, d.club ? clubChip(d.club) : "Tester")), row("Fichier annoncé", d.br ? `${d.br} kbps · ${d.ext.toUpperCase()}` : d.ext.toUpperCase()), d.problems?.length > 0 && row("Remarque", d.problems.join(", ")), row("Commentaire", d.comment)),
    d.dest && h("div.kv.col", h("span", d.lib ? "Rangé dans" : "Ira dans"), h("div.path-ex", d.dest.split("/").map((p, i, a) => [i > 0 && h("i", "›"), i === a.length - 1 ? h("b", p) : h("span", p)]))),
    pistes.panel(t, d, (k) => listenStem(t.uid, k)), others(t), rules.length > 0 && h("div.kv.col", h("span", rules.length > 1 ? "Tes règles" : "Ta règle"), rules.map((r) => h("button.link.left.rl-mini", { "data-tip": "Modifier cette règle", onclick: () => editRule(r) }, sentence(r)))),
    h("div.kv.col", h("span", "Fichier"), h("button.link.left", { "data-tip": d.path, onclick: act(() => api("open", { uid: t.uid })) }, icon("folder"), d.file)),
    d.sources?.length > 0 && h("p.srcs", "Infos trouvées avec : " + d.sources.join(", ")), ads && h("p.srcs", `Pub de pack enlevée : ${ads}.`),
    h("div.row.wrap", h("button.btn.small", { onclick: () => editDialog([t.uid]) }, icon("edit"), "Modifier"), h("button.btn.small", { "data-tip": "Refait toute l’analyse : son, nom, style, pochette", onclick: () => redo([t.uid]) }, icon("sync"), "Réanalyser"), !d.stems && !d.video && !pistes.now().queue?.includes(t.uid) && h("button.btn.small", { "data-tip": "Voix, batterie, basse et mélodie, chacune dans son fichier", onclick: () => pistes.splitDialog([t.uid]) }, icon("stems"), "Séparer"), h("button.btn.small", { onclick: (e) => trackMenu(e.currentTarget, [t.uid]) }, icon("dots"), "Plus")));
}

/* Les autres versions du même titre, ta préférée en premier. */
function others(t) {
  const g = fam.get(t.uid), ts = (g?.uids || []).map(track).filter(Boolean); if (ts.length < 2) return null;
  return h("div.kv.col.vers", h("span", `${ts.length} versions de ce titre`), ts.map((o, i) => h("div.cmp" + (o.uid === t.uid ? ".me" : ""), h("button.c-cover", { "aria-label": "Écouter", onclick: () => play(o.uid) }, cover(o, 2.500), icon("play")), h("button.names.left", { onclick: () => o.uid !== t.uid && bus.emit("inspect", { uid: o.uid, tab: "infos" }) }, h("b", o.title), h("small", [o.ver, time(o.dur), o.genre, o.lib ? "" : "à ranger"].filter(Boolean).join(" · "))), h("button.pin" + (i ? "" : ".on"), { "aria-label": "Ma version préférée", "data-tip": i ? "En faire ma préférée" : "Passe devant les autres", onclick: act(() => prefer(o.uid)) }, icon("heart")))));
}
bus.on("families", () => { if (uids.length === 1 && tab === "infos" && (fam.has(uids[0]) || $(".vers", box))) content(track(uids[0]), ++gen); });

/* ------------------------------------------------------------------ Résultats : choisir le bon morceau */
/* Ce que l'analyse sait déjà s'affiche tout de suite ; les sites s'ajoutent à mesure qu'ils répondent (événement « results »),
   puis le son de chaque extrait est comparé à ton fichier. Une carte garde sa place dans la page tant que la souris est dessus. */
const SITES = { iTunes: "Apple Music" }, site = (s) => SITES[s] || s, spot = (m) => m.source === "Spotify", tube = (m) => m.source === "YouTube";
const PARTS = { cover: "Pochette", album: "Album, année, label", style: "Style", identity: "Titre et artiste" };
let V = null;                                          // la vue ouverte : { uid, q, r, only, cards, … }
bus.on("results", (d) => { if (V && d.uid === V.uid && d.search === V.q && V.root.isConnected) showResults(d); });
bus.on("pick", ({ uid, id }) => { const m = V?.uid === uid && V.root.isConnected && V.r?.items.find((x) => x.id === id); if (m) return useMatch(m); show([uid], "resultats"); toast("Retrouve-le dans la liste, puis clique sur « C’est lui ».", "info"); });
const pause_ = (ms) => new Promise((ok) => setTimeout(ok, ms));

async function resultats(t, g, q = "", again = false) {
  const parts = new Set(memo.get("useparts", ["cover", "album", "style"]));
  const v = V = { uid: t.uid, q, r: null, only: "", cards: new Map(), parts, open: new Set(), root: h("div.stack.res-v"), over: false };
  v.verdict = h("div.res-say"); v.sites = h("div.chips.sites"); v.list = h("div.results", { onpointerenter: () => { v.over = true; }, onpointerleave: () => { v.over = false; if (v.late) { v.late = false; showResults(v.r); } } }); v.spots = h("div.results.sp-list"); v.empty = h("p.empty-small", { hidden: true }); v.notes = h("div");
  v.box = h("input", { type: "search", value: q, placeholder: "Artiste et titre", "aria-label": "Chercher avec d’autres mots", spellcheck: "false" });
  const search = (e) => { e.preventDefault(); const x = v.box.value.trim(); if (x) resultats(t, ++gen, x === v.name ? "" : x, x === v.name); };
  const checks = h("div.checks", Object.entries(PARTS).map(([k, l]) => h("button.check", { "aria-pressed": String(parts.has(k)), onclick: (e) => { parts.has(k) ? parts.delete(k) : parts.add(k); e.currentTarget.setAttribute("aria-pressed", String(parts.has(k))); memo.set("useparts", [...parts]); } }, icon("check"), l)));
  fill(v.root, v.verdict, h("form.row.res-q", { onsubmit: search }, h("label.field.grow", icon("search"), v.box), h("button.btn.small", { type: "submit" }, "Chercher")), v.sites, v.list, v.empty, v.spots, v.notes,
    h("details.res-take", { open: memo.get("resparts", false) || undefined, ontoggle: (e) => memo.set("resparts", e.currentTarget.open) }, h("summary", "« C’est lui » reprend…"), checks),
    h("div.row.wrap", h("button.btn.small", { "data-tip": "Refait toute l’analyse de ce morceau : son, nom, style, pochette", onclick: () => redo([t.uid]) }, icon("sync"), "Réanalyser"), h("button.btn.small.ghost", { onclick: act(() => api("deep", { uids: [t.uid] })) }, icon("spark"), "Chercher plus loin"), h("button.btn.small.ghost", { onclick: (e) => shopMenu(e.currentTarget, v.box.value.trim() || v.name) }, icon("link"), "Ouvrir ailleurs")));
  fill(v.list, [0, 1, 2].map(() => h("div.res.ghost-r", h("i"), h("i")))); fill(body, v.root);
  if (!q && !again) await pause_(90); if (g !== gen) return;               // on ne cherche en ligne que si on s'arrête dessus
  let r; try { r = await api("matches", { uid: t.uid, q, again }, { quiet: true, only: "panneau" }); } catch (e) { if (g === gen) fill(body, h("p.note", icon("info"), e.message)); return; }
  if (g === gen && V === v) showResults(r);
}
const soundOf = (m) => ({ id: m.id, url: m.preview, title: m.title, artist: m.artist, cover: spot(m) ? m.thumb : remote(m.thumb), source: m.source, link: m.link, dur: m.dur, whole: m.whole, heard: m.heard, at: m.at, speed: m.speed, mine: m.used && !m.approx, uid: V.uid, pick: m.used ? "" : m.id });
const visible = (r) => r.items.filter((m) => !V.only || m.source === V.only);
const listen = (m) => preview(m.preview, () => {}, { ...soundOf(m), list: visible(V.r).filter((x) => x.preview).map(soundOf) });

function showResults(r) {
  const v = V, t = track(v.uid); if (!t) return; v.r = r; v.name = r.q; if (!v.q && !v.box.value && document.activeElement !== v.box) v.box.value = r.q;
  /* ce que le son en dit, en une phrase */
  const used = r.items.find((m) => m.used), good = r.items.find((m) => m.heard === "oui"), busy = r.busy.length > 0;
  const say = t.idea ? ["ear", "", `Au son, on dirait « ${t.idea} ».`] : used?.heard === "oui" ? ["check", "good", "Vérifié au son : c’est exactement ce morceau."] : good && !used ? ["check", "good", "Un résultat a exactement le même son que ton fichier : c’est le premier."] : good && used ? ["eye", "warnc", "Un autre résultat a exactement le même son que ton fichier : c’est lui, le bon."]
    : used?.heard === "non" && !r.listening ? ["eye", "warnc", "Le résultat utilisé n’a pas le même son que ton fichier. Écoute avant de lui faire confiance."] : r.listening ? ["ear", "", "Je compare le son des extraits à ton fichier…"]
    : !busy && !good && (!used || t.doubt) ? ["ear", "", "Encore un doute ? Lance le morceau, fais-le écouter à Shazam sur ton téléphone, puis tape le nom ci-dessous."] : null;
  fill(v.verdict, say && h("p.say" + (say[1] ? "." + say[1] : ""), icon(say[0]), h("span.grow", say[2]), t.idea && h("span.row", h("button.btn.small", { onclick: act(async () => { await api("idea", { uid: t.uid, ok: true }); toast("Nom repris.", "ok"); }) }, icon("check"), "C’est ça"), h("button.btn.small.ghost", { onclick: act(() => api("idea", { uid: t.uid, ok: false })) }, "Non"))));
  /* un site par pastille : combien de résultats, ou en train de répondre */
  const n = (s) => r.items.filter((m) => m.source === s).length, names = [...new Set([...r.items.map((m) => m.source), ...r.busy])].sort((a, b) => (a === "Spotify") - (b === "Spotify")); if (v.only && !names.includes(v.only)) v.only = "";
  const chip_ = (s, label, count, wait) => h("button.chip" + (wait ? ".wait" : ""), { "aria-pressed": String(v.only === s), onclick: () => { v.only = s; showResults(v.r); } }, label, h("small", wait ? "…" : String(count)));
  fill(v.sites, names.length > 1 && chip_("", "Tous", r.items.length), names.map((s) => chip_(s, site(s), n(s), r.busy.includes(s))), !r.spotify?.ready && h("button.chip.plus", { "data-tip": "Chercher aussi sur Spotify", onclick: () => spotifyDialog(() => resultats(track(v.uid), ++gen, v.q, true)) }, icon("plus"), "Spotify"));
  /* les cartes : celles qui changent sont refaites, les autres ne bougent pas */
  const L = visible(r), B = L.filter(spot), seen = new Set(L.map((m) => m.id)), A = folded(L.filter((m) => !spot(m)));
  const put = (box, items) => {
    if (v.over && box === v.list && [...box.children].some((c) => c.dataset.id)) { v.late = true; const have = [...box.children].map((c) => c.dataset.id); items = [...have.map((id) => items.find((m) => m.id === id)).filter(Boolean), ...items.filter((m) => !have.includes(m.id))]; }   // la souris est dessus : rien ne saute
    const want = items.map((m) => { const sig = JSON.stringify([m, t.dur, r.listening && !m.heard, used?.heard === "oui"]), old = v.cards.get(m.id); if (old?.sig === sig) return old.el; const el = (spot(m) ? spotCard : card)(m, t, r); el.dataset.id = m.id; v.cards.set(m.id, { sig, el }); return el; });
    [...box.children].forEach((c) => { if (!want.includes(c)) c.remove(); }); want.forEach((c, i) => { if (box.children[i] !== c) box.insertBefore(c, box.children[i] || null); });
  };
  put(v.list, A); v.spots.hidden = !B.length; if (B.length) { if (!v.sphead) v.sphead = h("p.sp-h", h("b", "Spotify"), h("span", "infos fournies par Spotify")); v.sphead.remove(); put(v.spots, B); v.spots.prepend(v.sphead); }
  for (const id of [...v.cards.keys()]) if (!seen.has(id) && !r.items.some((m) => m.id === id)) v.cards.delete(id);
  if (!A.length && busy) fill(v.list, [0, 1].map(() => h("div.res.ghost-r", h("i"), h("i"))));
  v.empty.hidden = L.length > 0 || busy; v.empty.textContent = tr(r.q ? "Rien trouvé. Essaie avec moins de mots." : "Ce fichier n’a pas de nom utile. Écris ce que tu sais au-dessus, ou colle une clé AcoustID (gratuite) dans Réglages › Internet pour le reconnaître au son.");
  if (/^(piste|track|audio|titre)?[\s_-]*\d*$/i.test(r.q.trim()) && !L.length) v.empty.textContent = tr(`« ${r.q} » ne dit pas ce que c’est. Écris le vrai titre au-dessus${S.settings.has_acoustid_key || S.settings.has_audd_token ? "." : ", ou ajoute une clé AcoustID (gratuite) dans Réglages › Internet : je le reconnaîtrai au son."}`);
  fill(v.notes, !r.youtube && S.settings.use_youtube && h("p.note", icon("info"), "YouTube ne répond plus pour l’instant. Réessaie dans un quart d’heure."), r.silent.length > 0 && h("p.note", icon("info"), `Pas de réponse de ${r.silent.map(site).join(", ")}.`), r.why?.map((w) => h("p.note", icon("info"), w)), r.spotify?.why && h("p.note", icon("info"), h("span", r.spotify.why, " ", h("button.link", { onclick: () => spotifyDialog(() => resultats(track(v.uid), ++gen, v.q, true)) }, "Revoir la clé"))));
  plays(v.root);
}
/* Le même titre sorti sur dix compilations : une seule carte, les autres albums se déplient. */
function folded(L) {
  const G = new Map(); for (const m of L) { const k = `${m.source}|${m.title}|${m.artist}|${m.heard === "non"}`.toLowerCase(); (G.get(k) || G.set(k, []).get(k)).push(m); }
  return [...G].flatMap(([k, g]) => { const head = { ...(g.find((m) => m.used) || g[0]) }; if (g.length < 2) return [head]; head.more = g.length - 1; head.key = k; head.open = V.open.has(k); return head.open ? [head, ...g.filter((m) => m.id !== head.id)] : [head]; });
}
const long = (m, t) => m.dur ? time(m.dur) + (Math.abs(m.dur - t.dur) <= 3 ? " (même\u00a0durée)" : "") : "";
const verdict = (m, r) => m.heard === "oui" ? h("span.same.yes", { "data-tip": m.speed && Math.abs(m.speed - 1) > 0.004 ? `Ton fichier est joué ${Math.abs((m.speed - 1) * 100).toFixed(1)} % plus ${m.speed > 1 ? "vite" : "lentement"}` : "L’extrait se retrouve exactement dans ton fichier" }, icon("check"), "même son") : m.heard === "non" ? h("span.same.no", { "data-tip": "L’extrait n’est pas dans ton fichier : autre version, ou autre morceau" }, "autre son") : r.listening && ["Deezer", "iTunes", "Audius"].includes(m.source) && m.preview ? h("span.same.wait", icon("ear")) : null;
function card(m, t, r) {
  const c = h("div.res" + (m.used ? ".used" : "") + (tube(m) ? ".tube" : "") + (m.heard === "non" ? ".far" : ""), h("button.res-art", { "aria-label": tube(m) ? "Écouter sur YouTube" : "Écouter", disabled: !m.preview, onclick: () => listen(m) }, m.thumb ? h("img", { src: remote(m.thumb), alt: "", loading: "lazy", onerror: (e) => e.target.remove() }) : icon("music"), m.preview && h("span.pl", { "data-p": m.preview }, icon("play"))),
    h("div.res-txt", h("b", m.title), h("span", m.artist), h("small", [m.album, m.year].filter(Boolean).join(" · ")), h("small.dim", [site(m.source), m.style, long(m, t)].filter(Boolean).join(" · ")), m.more > 0 && h("button.link.small.left", { onclick: () => { V.open.has(m.key) ? V.open.delete(m.key) : V.open.add(m.key); V.over = false; showResults(V.r); } }, m.open ? "Replier" : `${plural(m.more, "autre album", "autres albums")}`)),
    h("div.res-do", verdict(m, r), m.used ? h("span.okc.used-tag", icon("check"), "utilisé") : h("button.btn.small" + (m.heard === "oui" && !r.items.some((x) => x.used && x.heard === "oui") ? ".primary" : ""), { onclick: () => useMatch(m, c) }, "C’est lui"))); return c;
}
/* Spotify : à part, avec son nom, sa pochette intacte et le lien vers la page du morceau. */
function spotCard(m, t) {
  const c = h("div.res.spot", h("img.sp-art", { src: m.thumb, alt: "", loading: "lazy", onerror: (e) => (e.target.style.visibility = "hidden") }), h("div.res-txt", h("b", m.title), h("span", m.artist), h("small", [m.album, m.year].filter(Boolean).join(" · ")), h("small.dim", long(m, t))),
    h("div.sp-act", h("button.ico.small.res-art", { "aria-label": "Écouter sur Spotify", onclick: () => listen(m) }, h("span.pl", { "data-p": m.preview }, icon("play"))), h("button.ico.small", { "aria-label": "Ouvrir dans Spotify", "data-tip": "Ouvrir dans Spotify", onclick: act(() => api("web", { url: m.link })) }, icon("link")), m.used ? h("span.okc.used-tag", icon("check"), "utilisé") : h("button.btn.small", { "data-tip": "Prend les infos du même morceau sur Deezer ou Apple Music", onclick: () => useMatch(m, c) }, "C’est lui"))); return c;
}
const useMatch = act(async (m, c) => {
  const v = V; if (!v.parts.size) return toast("Coche au moins une info à reprendre.", "error"); c?.classList.add("busy");
  try { const x = await api("use", { uid: v.uid, id: m.id, parts: [...v.parts] }); toast(x.done.length ? `Repris${x.from ? ` depuis ${x.from}` : ""} : ${x.done.join(", ")}` : "Ces infos étaient déjà en place.", "ok"); } finally { c?.classList.remove("busy"); }
});
/* Tout refaire, comme si le morceau venait d'arriver. */
export const redo = act(async (ids) => {
  const mine = ids.map(track).filter((t) => t?.edited).length; let keep = true;
  if (mine) { const a = await choose("Réanalyser", [`${plural(ids.length, "morceau", "morceaux")}. ${mine > 1 ? `Tu en as corrigé ${mine}` : "Tu l’as corrigé"} à la main.`], [{ label: "Repartir de zéro", value: "zero" }, { label: "Garder mes corrections", value: "keep", primary: true }]); if (!a) return; keep = a === "keep"; }
  await api("reanalyze", { uids: ids, keep }); if (ids.length === 1) box?.querySelector(".side-in")?.classList.add("redoing");
});
bus.on("redo", ({ uids: L }) => redo(L));
bus.on("redone", ({ uids: L }) => { for (const u of L) forgetWave(u); if (V && L.includes(V.uid)) V = null; if (uids.length === 1 && L.includes(uids[0])) render(); });
/* La séparation avance : la ligne du panneau suit, sans tout redessiner. */
let splitSig = "";
bus.on("split", () => {
  if (uids.length !== 1 || tab !== "infos" || !body) return; const n = pistes.now(), u = uids[0], sig = [u, n.uid === u, n.queue?.includes(u)].join();
  const run = body.querySelector(".st-run"); if (sig === splitSig && run) { const x = pistes.panel(track(u), {}, null); if (x) body.querySelector(".st-p").replaceWith(x); return; }
  if (sig !== splitSig) { const was = splitSig; splitSig = sig; if (was || n.queue?.includes(u)) infos(track(u), ++gen); }
});
bus.on("job", (j) => { if (j.id === "approfondir" && j.state !== "run") box?.querySelector(".redoing")?.classList.remove("redoing"); });

/* Son label, et de quoi le suivre : ses sorties arrivent dans « Nouveautés ». */
const plain = (s) => fold(s).replace(/['’]/g, "").replace(/\b(records?|recordings?|recs?|music|label)\b/g, "").replace(/\s+/g, " ").trim();
function labelRow(l) {
  if (!l) return null; const on = () => S.settings.follow_labels.some((x) => plain(x) === plain(l)), b = h("button.link.small", { onclick: act(async () => { const go = !on(); await api("follow.label", { name: l, on: go }); said(); toast(go ? `Tu suis ${l}. Ses sorties arrivent dans « Nouveautés ».` : `${l} : tu ne le suis plus.`, go ? "ok" : "info", go ? { action: () => bus.emit("goto", { page: "nouveautes", arg: { view: "labels" } }), label: "Voir" } : {}); }) });
  const said = () => { b.textContent = tr(on() ? "ne plus suivre" : "suivre"); b.dataset.tip = tr(on() ? "" : "Voir ses prochaines sorties dans « Nouveautés »"); }; said(); return h("div.kv", h("span", "Label"), h("b.kv-l", l, b));
}

/* ------------------------------------------------------------------ Se mixe avec */
const alike = (t) => t.title && !(t.dur > 1200) && h("button.btn.vo-go", { onclick: () => bus.emit("voisins-ask", { uid: t.uid }) }, icon("spark"), "Dans le même genre");
async function mixe(t, g) {
  fill(body, h("div.skeleton", h("i"), h("i"), h("i")));
  let r; try { r = await api("compatible", { uid: t.uid }, { quiet: true, only: "panneau" }); } catch (e) { if (g === gen) fill(body, h("p.note", icon("info"), e.message)); return; }
  if (g !== gen) return;
  if (!r.items.length) return fill(body, h("p.empty-small", "Aucun morceau compatible pour l’instant : analyse ou range plus de musique."), alike(t));
  fill(body, h("p.hint", `${plural(r.items.length, "morceau", "morceaux")} dans la bonne tonalité et au bon tempo.`), h("div.compat", r.items.map((m) => { const o = track(m.uid); return o && h("div.cmp", h("button.c-cover", { "aria-label": "Écouter", onclick: () => play(o.uid) }, cover(o, 2.500), icon("play")), h("div.names", h("b", o.title), h("small", o.artist)), h("div.cmp-m", keyPill(o.cam, m.key), h("small.mono", { "data-tip": m.tempo }, bpm(o.bpm))), h("button.btn.small.try", { "data-tip": "Écouter la transition", onclick: () => bus.emit("mixwith", { uids: [t.uid, o.uid] }) }, icon("shuffle"))); })), alike(t));
}

/* ------------------------------------------------------------------ plusieurs morceaux */
function many() {
  const ts = uids.map(track).filter(Boolean), ok = ts.filter(usable), ids = ok.map((t) => t.uid);
  const bs = ok.map((t) => t.bpm).filter(Boolean).sort((a, b) => a - b), labs = [...new Set(ok.flatMap((t) => t.labels || []))], r = ok.length && ok.every((t) => t.rating === ok[0].rating) ? ok[0].rating : 0;
  gen++;
  fill(box, h("div.side-in", h("button.ico.side-x", { "aria-label": "Fermer le panneau", onclick: () => bus.emit("unselect") }, icon("x")), h("div.fan", ts.slice(0, 5).map((t, i) => h("span", { style: { "--i": i, "--n": Math.min(5, ts.length) } }, cover(t, 9)))),
    h("div.side-head", h("h2", plural(ts.length, "morceau", "morceaux")), h("p", [time(ts.reduce((a, t) => a + t.dur, 0)), bs.length && `${bpm(bs[0])}–${bpm(bs[bs.length - 1])} BPM`].filter(Boolean).join(" · ")), h("div.side-marks", stars(r, (n) => rate(ids, n), "big"), h("div.chips", labs.slice(0, 8).map((l) => chip(l, () => act(() => api("mark", { uids: ids, remove: [l] }))())), h("button.chip.add", { onclick: (e) => labelPicker(e.currentTarget, ids) }, icon("plus"), "étiquette")))),
    h("div.stack", h("button.btn", { onclick: (e) => pickStyle(e.currentTarget, "", (g) => setStyle(ids, g)) }, icon("tag"), "Changer le style"), h("button.btn", { onclick: () => editDialog(ids) }, icon("edit"), "Modifier ensemble"), h("button.btn", { onclick: () => redo(ids) }, icon("sync"), "Réanalyser"), h("button.btn", { onclick: () => bus.emit("mixwith", { uids: ids }) }, icon("shuffle"), ok.length === 2 ? "Essayer la transition" : "Mixer ces morceaux"), h("button.btn", { onclick: (e) => trackMenu(e.currentTarget, uids) }, icon("dots"), "Plus"))));
}

/* Refait seulement si quelque chose de visible a changé. */
const face = () => uids.map((u) => JSON.stringify(track(u), (k, v) => (k.startsWith("_") || k === "vs" ? undefined : v))).join(); let last = "";
bus.on("tracks", (ids) => { if (uids.length && uids.some((u) => ids.has(u))) { const f = face(); if (f === last) return; last = f; const left = uids.filter((u) => track(u)); if (!left.length) return bus.emit("unselect"); uids = left; if (tab === "resultats" && uids.length === 1 && $(".res-v", box)) headOnly(); else render(); } });
bus.on("rules", () => { if (uids.length === 1 && tab === "infos") render(); });
bus.on("playstate", () => { const b = $(".side-play", box); if (b && uids.length === 1) fill(b, icon(P.uid === uids[0] && P.playing ? "pause" : "play")); });
/* Boutons d'écoute : lecture ou pause, et la carte en cours est éclairée. */
const plays = (el) => el?.querySelectorAll(".pl").forEach((e) => { const on = previewing() === e.dataset.p; fill(e, icon(on ? "pause" : "play")); e.closest(".res")?.classList.toggle("on", on); });
bus.on("preview", () => plays(box));
function headOnly() {
  const t = track(uids[0]), a = $(".side-art", box), hd = $(".side-head", box); if (!t || !a) return; a.firstChild.replaceWith(cover(t, 20)); a.style.setProperty("--c", styleColor(t.genre));
  if (hd) { $("h2", hd).textContent = t.title || t.file; $("p", hd).textContent = tr(t.artist || "Artiste inconnu"); const c = $(".c-style", hd); if (c) { c.style.setProperty("--c", styleColor(t.genre)); $("span", c).textContent = tr(t.genre || S.settings.unknown_genre); } }
  const old = $(".dbt", box), d = doubt(t); if (old && d) old.replaceWith(d); else if (old) old.remove(); if (V?.r && V.uid === t.uid && V.root.isConnected) showResults(V.r);
}
export { day };
