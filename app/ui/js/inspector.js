/* Panneau de droite : tout sur le morceau choisi. Infos, autres résultats, et avec quoi le mixer. */
import { $, h, fill, icon, api, act, bus, time, bpm, plural, toast, segmented, animated, day, transition, calmly } from "./lib.js";
import { S, memo, track, styleColor, fam, prefer } from "./store.js";
import { cover, remote, shopMenu, stars, keyPill, energy, quality, chip, rate, labelPicker, pickStyle, setStyle, confirmStyle, usable, editDialog, trackMenu } from "./parts.js";
import { play, preview, P, toggle, previewing } from "./player.js";
import { spotifyDialog } from "./spotify.js";
import { sentence, ruleById, editRule } from "./regles.js";
import { moodTag, voiceTag } from "./sons.js";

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
let anew = false; const soon = calmly(() => { const f = anew; anew = false; render(f); }, 95);
export const hide = () => show([]);

function render(fresh) {
  if (!uids.length) { fill(box); return; }
  if (uids.length > 1) return many();
  const t = track(uids[0]); if (!t) return hide();
  const g = ++gen, ok = usable(t);
  const art = h("div.side-art", { style: { "--c": styleColor(t.genre) } }, cover(t, 20), h("button.side-play", { "aria-label": "Écouter", onclick: () => (P.uid === t.uid ? toggle() : play(t.uid)) }, icon(P.uid === t.uid && P.playing ? "pause" : "play")));
  tabs = segmented([{ v: "infos", label: "Infos" }, { v: "resultats", label: "Résultats", tip: "Autres morceaux trouvés en ligne : choisis le bon" }, { v: "mixe", label: "Se mixe avec" }], tab, (v) => { tab = v; const go = () => { box.firstChild.classList.toggle("compact", tab !== "infos"); content(t, ++gen); }; transition(go, "swap", () => body); }, "wide");
  body = h("div.side-body");
  fill(box, h("div.side-in" + (fresh && animated() ? ".fresh" : "") + (ok && tab !== "infos" ? ".compact" : ""), h("button.ico.side-x", { "aria-label": "Fermer le panneau", onclick: () => bus.emit("unselect") }, icon("x")), art,
    h("div.side-head", h("h2", t.title || t.file), h("p", t.artist || "Artiste inconnu"), h("div.side-tags", h("button.c-style", { style: { "--c": styleColor(t.genre) }, onclick: (e) => ok && pickStyle(e.currentTarget, t.genre, (x) => setStyle([t.uid], x), t.heard) }, h("i"), h("span", t.genre || S.settings.unknown_genre), icon("chev")), t.bpm > 0 && h("b.mono", bpm(t.bpm) + " BPM"), keyPill(t.cam, t.key), t.energy > 0 && energy(t.energy), ok && moodTag(t), voiceTag(t)),
      h("div.side-marks", stars(t.rating, (n) => rate([t.uid], n), "big"), h("div.chips", (t.labels || []).map((l) => chip(l, () => act(() => api("mark", { uids: [t.uid], remove: [l] }))())), h("button.chip.add", { onclick: (e) => labelPicker(e.currentTarget, [t.uid]) }, icon("plus"), (t.labels || []).length ? "" : "étiquette")))),
    doubt(t), ear(t), notice(t), ok && tabs, body));
  if (ok) content(t, g); else fill(body, t.err && h("p.note.bad", icon("warn"), t.err));
}
/* Ce que le son raconte : le style reconnu, ou les plus ressemblants. Un clic suffit pour choisir. */
function ear(t) {
  if (t.lib && t.doubt && !t.heard && !asked.has(t.uid)) { asked.add(t.uid); api("heard", { uids: [t.uid] }, { quiet: true }).then(({ items }) => { const x = track(t.uid); if (x && items[t.uid]) { x.heard = items[t.uid]; if (current() === t.uid) render(); } }).catch(() => {}); }
  if (!t.heard?.length) return null;
  return h("div.note.hears", icon("ear"), h("div.grow", h("b", t.byear ? "Style reconnu au son" : "Ça sonne comme"), h("div.hear-l", t.heard.slice(0, 4).map(([g, p]) => { const on = t.byear && g === t.genre; return h("button.hear" + (on ? ".on" : ""), { style: { "--c": styleColor(g), "--p": p / 100 }, "data-tip": on ? "C’est bien ça : je retiens" : `C’est du ${g}`, onclick: () => setStyle([t.uid], g) }, h("span", h("i.dot"), g), h("small.mono", `${p} %`)); }))));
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
  fill(body, h("div.kvs", row("Album", d.album), row("Année", d.year), row("Label", d.label), row("Durée", time(d.dur)), row("Tonalité", d.key && `${d.keyFr || d.key}`), row("Remixeur", d.remixer), h("div.kv", h("span", "Qualité"), quality(d, true)), row("Fichier annoncé", d.br ? `${d.br} kbps · ${d.ext.toUpperCase()}` : d.ext.toUpperCase()), d.problems?.length > 0 && row("Remarque", d.problems.join(", ")), row("Commentaire", d.comment)),
    d.dest && h("div.kv.col", h("span", d.lib ? "Rangé dans" : "Ira dans"), h("div.path-ex", d.dest.split("/").map((p, i, a) => [i > 0 && h("i", "›"), i === a.length - 1 ? h("b", p) : h("span", p)]))),
    others(t), rules.length > 0 && h("div.kv.col", h("span", rules.length > 1 ? "Tes règles" : "Ta règle"), rules.map((r) => h("button.link.left.rl-mini", { "data-tip": "Modifier cette règle", onclick: () => editRule(r) }, sentence(r)))),
    h("div.kv.col", h("span", "Fichier"), h("button.link.left", { "data-tip": d.path, onclick: act(() => api("open", { uid: t.uid })) }, icon("folder"), d.file)),
    d.sources?.length > 0 && h("p.srcs", "Infos trouvées avec : " + d.sources.join(", ")), ads && h("p.srcs", `Pub de pack enlevée : ${ads}.`),
    h("div.row.wrap", h("button.btn.small", { onclick: () => editDialog([t.uid]) }, icon("edit"), "Modifier"), h("button.btn.small", { onclick: (e) => trackMenu(e.currentTarget, [t.uid]) }, icon("dots"), "Plus")));
}

/* Les autres versions du même titre, ta préférée en premier. */
function others(t) {
  const g = fam.get(t.uid), ts = (g?.uids || []).map(track).filter(Boolean); if (ts.length < 2) return null;
  return h("div.kv.col.vers", h("span", `${ts.length} versions de ce titre`), ts.map((o, i) => h("div.cmp" + (o.uid === t.uid ? ".me" : ""), h("button.c-cover", { "aria-label": "Écouter", onclick: () => play(o.uid) }, cover(o, 2.500), icon("play")), h("button.names.left", { onclick: () => o.uid !== t.uid && bus.emit("inspect", { uid: o.uid, tab: "infos" }) }, h("b", o.title), h("small", [o.ver, time(o.dur), o.genre, o.lib ? "" : "à ranger"].filter(Boolean).join(" · "))), h("button.pin" + (i ? "" : ".on"), { "aria-label": "Ma version préférée", "data-tip": i ? "En faire ma préférée" : "Passe devant les autres", onclick: act(() => prefer(o.uid)) }, icon("heart")))));
}
bus.on("families", () => { if (uids.length === 1 && tab === "infos" && (fam.has(uids[0]) || $(".vers", box))) content(track(uids[0]), ++gen); });

/* ------------------------------------------------------------------ Résultats : choisir le bon morceau */
let shown = null; bus.on("pick", ({ uid, url }) => { if (shown?.uid === uid && current() === uid && tab === "resultats") return shown.take(url); show([uid], "resultats"); toast("Retrouve-le dans la liste, puis clique sur « C’est lui ».", "info"); });
const pause_ = (ms) => new Promise((ok) => setTimeout(ok, ms));
async function resultats(t, g, q = "") {
  fill(body, h("p.hint", S.settings.use_youtube ? `Je cherche sur Deezer, Apple Music, YouTube${S.settings.has_spotify_secret && S.settings.use_spotify ? ", Spotify" : ""} et Audius…` : "Recherche des autres résultats…"), h("div.skeleton.cards", h("i"), h("i"), h("i")));
  if (!q) await pause_(220); if (g !== gen) return;                // on ne cherche en ligne que si on s'arrête dessus
  let r; try { r = await api("matches", { uid: t.uid, q }, { quiet: true, only: "panneau" }); } catch (e) { if (g === gen) fill(body, h("p.note", icon("info"), e.message)); return; }
  if (g !== gen) return;
  const parts = new Set(memo.get("useparts", ["cover", "album", "style"]));
  const P2 = { cover: "Pochette", album: "Album, année, label", style: "Style", identity: "Titre et artiste" };
  const checks = h("div.checks", Object.entries(P2).map(([k, l]) => h("button.check", { "aria-pressed": String(parts.has(k)), onclick: (e) => { parts.has(k) ? parts.delete(k) : parts.add(k); e.currentTarget.setAttribute("aria-pressed", String(parts.has(k))); memo.set("useparts", [...parts]); } }, icon("check"), l)));
  const use = act(async (m, card) => { if (!parts.size) return toast("Coche au moins une info à reprendre.", "error"); card?.classList.add("busy"); try { const x = await api("use", { uid: t.uid, index: m.i, parts: [...parts] }); toast(x.done.length ? `Repris${x.from ? ` depuis ${x.from}` : ""} : ${x.done.join(", ")}` : "Ces infos étaient déjà en place.", "ok"); } finally { card?.classList.remove("busy"); } if (current() === t.uid) render(); });
  const tube = (m) => m.source === "YouTube", spot = (m) => m.source === "Spotify", src = { iTunes: "Apple Music" };
  const son_ = (m) => ({ url: m.preview, title: m.title, artist: m.artist, cover: spot(m) ? m.thumb : remote(m.thumb), source: m.source, link: m.link, dur: m.dur, whole: m.whole, mine: m.used && !m.approx, uid: t.uid, pick: m.used ? "" : m.preview }), seen = () => [...r.items.filter((m) => !spot(m)), ...r.items.filter(spot)].filter((m) => m.preview && (!only || m.source === only)).map(son_), listen = (m) => preview(m.preview, () => sync(), { ...son_(m), list: seen() });
  shown = { uid: t.uid, take: (url) => { const m = r.items.find((x) => x.preview === url); if (m) use(m, null); } };
  const card = (m) => { const c = h("div.res" + (m.used ? ".used" : "") + (tube(m) ? ".tube" : ""), h("button.res-art", { "aria-label": tube(m) ? "Écouter sur YouTube" : "Écouter", disabled: !m.preview, onclick: () => listen(m) }, m.thumb ? h("img", { src: remote(m.thumb), alt: "", loading: "lazy", onerror: (e) => e.target.remove() }) : icon("music"), m.preview && h("span.pl", { "data-p": m.preview }, icon("play"))),
    h("div.res-txt", h("b", m.title), h("span", m.artist), h("small", [m.album, m.year].filter(Boolean).join(" · ")), h("small.dim", [src[m.source] || m.source, m.style, m.dur ? time(m.dur) + (Math.abs(m.dur - t.dur) <= 3 ? " (même\u00a0durée)" : "") : ""].filter(Boolean).join(" · "))),
    m.used ? h("span.okc.used-tag", icon("check"), "utilisé") : h("button.btn.small", { onclick: () => use(m, c) }, "C’est lui")); return c; };
  const sync = () => plays(body);
  /* Filtrer par site, et chercher avec d'autres mots. */
  const by = [...new Set(r.items.map((m) => m.source))].sort((a, b) => (a === "Spotify") - (b === "Spotify")), list = h("div.stack"); let only = "";
  /* Spotify : à part, avec son nom, sa pochette intacte et le lien vers la page du morceau. */
  const scard = (m) => { const c = h("div.res.spot", h("img.sp-art", { src: m.thumb, alt: "", loading: "lazy", onerror: (e) => (e.target.style.visibility = "hidden") }), h("div.res-txt", h("b", m.title), h("span", m.artist), h("small", [m.album, m.year].filter(Boolean).join(" · ")), h("small.dim", m.dur ? time(m.dur) + (Math.abs(m.dur - t.dur) <= 3 ? " (même\u00a0durée)" : "") : "")),
    h("div.sp-act", h("button.ico.small.res-art", { "aria-label": "Écouter sur Spotify", onclick: () => listen(m) }, h("span.pl", { "data-p": m.preview }, icon("play"))), h("button.ico.small", { "aria-label": "Ouvrir dans Spotify", "data-tip": "Ouvrir dans Spotify", onclick: act(() => api("web", { url: m.link })) }, icon("link")), h("button.btn.small", { "data-tip": "Prend les infos du même morceau sur Deezer ou Apple Music", onclick: () => use(m, c) }, "C’est lui"))); return c; };
  const draw = () => { const A = r.items.filter((m) => !spot(m) && (!only || m.source === only)), B = r.items.filter((m) => spot(m) && (!only || only === "Spotify")); fill(list, A.length > 0 && h("div.results", A.map(card)), B.length > 0 && h("div.results.sp-list", h("p.sp-h", h("b", "Spotify"), h("span", "infos fournies par Spotify")), B.map(scard))); sync(); };
  const plus = !r.spotify?.ready && h("button.chip.plus", { "data-tip": "Chercher aussi sur Spotify", onclick: () => spotifyDialog(() => resultats(t, ++gen, q)) }, icon("plus"), "Spotify");
  const sites = (by.length > 1 || plus) && h("div.chips.sites", (by.length > 1 ? ["", ...by] : by).map((s) => h("button.chip", { "aria-pressed": String(!s), onclick: (e) => { only = s; e.currentTarget.parentNode.querySelectorAll(".chip").forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget))); draw(); } }, s ? src[s] || s : "Tous", h("small", String(s ? r.items.filter((m) => m.source === s).length : r.items.length)))), plus);
  const box_ = h("input", { type: "search", value: q || r.q, "aria-label": "Chercher avec d’autres mots", spellcheck: "false" }), again = () => { const v = box_.value.trim(); if (v) resultats(t, ++gen, v); };
  const form = h("form.row.res-q", { onsubmit: (e) => { e.preventDefault(); again(); } }, h("label.field.grow", icon("search"), box_), h("button.btn.small", { type: "submit" }, "Chercher"));
  fill(body, h("p.hint", "Mauvais morceau, mauvaise pochette ? Écoute et choisis le bon. Ce qui sera repris :"), checks, form, sites, r.items.length ? list : h("p.empty-small", "Rien trouvé. Essaie avec moins de mots."), !r.youtube && S.settings.use_youtube && h("p.note", icon("info"), "YouTube ne répond plus pour l’instant. Réessaie dans un quart d’heure."), r.spotify?.why && h("p.note", icon("info"), h("span", r.spotify.why, " ", h("button.link", { onclick: () => spotifyDialog(() => resultats(t, ++gen, q)) }, "Revoir la clé"))),
    h("div.row.wrap", h("button.btn.small.ghost", { onclick: act(() => api("deep", { uids: [t.uid] })) }, icon("spark"), "Chercher plus loin"), h("button.btn.small.ghost", { onclick: (e) => shopMenu(e.currentTarget, box_.value.trim() || r.q) }, icon("link"), "Ouvrir ailleurs"))); draw();
}

/* ------------------------------------------------------------------ Se mixe avec */
async function mixe(t, g) {
  fill(body, h("div.skeleton", h("i"), h("i"), h("i")));
  let r; try { r = await api("compatible", { uid: t.uid }, { quiet: true, only: "panneau" }); } catch (e) { if (g === gen) fill(body, h("p.note", icon("info"), e.message)); return; }
  if (g !== gen) return;
  if (!r.items.length) return fill(body, h("p.empty-small", "Aucun morceau compatible pour l’instant : analyse ou range plus de musique."));
  fill(body, h("p.hint", `${plural(r.items.length, "morceau", "morceaux")} dans la bonne tonalité et au bon tempo.`), h("div.compat", r.items.map((m) => { const o = track(m.uid); return o && h("div.cmp", h("button.c-cover", { "aria-label": "Écouter", onclick: () => play(o.uid) }, cover(o, 2.500), icon("play")), h("div.names", h("b", o.title), h("small", o.artist)), h("div.cmp-m", keyPill(o.cam, m.key), h("small.mono", { "data-tip": m.tempo }, bpm(o.bpm))), h("button.btn.small.try", { "data-tip": "Écouter la transition", onclick: () => bus.emit("mixwith", { uids: [t.uid, o.uid] }) }, icon("shuffle"))); })));
}

/* ------------------------------------------------------------------ plusieurs morceaux */
function many() {
  const ts = uids.map(track).filter(Boolean), ok = ts.filter(usable), ids = ok.map((t) => t.uid);
  const bs = ok.map((t) => t.bpm).filter(Boolean).sort((a, b) => a - b), labs = [...new Set(ok.flatMap((t) => t.labels || []))], r = ok.length && ok.every((t) => t.rating === ok[0].rating) ? ok[0].rating : 0;
  gen++;
  fill(box, h("div.side-in", h("button.ico.side-x", { "aria-label": "Fermer le panneau", onclick: () => bus.emit("unselect") }, icon("x")), h("div.fan", ts.slice(0, 5).map((t, i) => h("span", { style: { "--i": i, "--n": Math.min(5, ts.length) } }, cover(t, 9)))),
    h("div.side-head", h("h2", plural(ts.length, "morceau", "morceaux")), h("p", [time(ts.reduce((a, t) => a + t.dur, 0)), bs.length && `${bpm(bs[0])}–${bpm(bs[bs.length - 1])} BPM`].filter(Boolean).join(" · ")), h("div.side-marks", stars(r, (n) => rate(ids, n), "big"), h("div.chips", labs.slice(0, 8).map((l) => chip(l, () => act(() => api("mark", { uids: ids, remove: [l] }))())), h("button.chip.add", { onclick: (e) => labelPicker(e.currentTarget, ids) }, icon("plus"), "étiquette")))),
    h("div.stack", h("button.btn", { onclick: (e) => pickStyle(e.currentTarget, "", (g) => setStyle(ids, g)) }, icon("tag"), "Changer le style"), h("button.btn", { onclick: () => editDialog(ids) }, icon("edit"), "Modifier ensemble"), h("button.btn", { onclick: () => bus.emit("mixwith", { uids: ids }) }, icon("shuffle"), ok.length === 2 ? "Essayer la transition" : "Mixer ces morceaux"), h("button.btn", { onclick: (e) => trackMenu(e.currentTarget, uids) }, icon("dots"), "Plus"))));
}

/* Refait seulement si quelque chose de visible a changé. */
const face = () => uids.map((u) => JSON.stringify(track(u), (k, v) => (k.startsWith("_") || k === "vs" ? undefined : v))).join(); let last = "";
bus.on("tracks", (ids) => { if (uids.length && uids.some((u) => ids.has(u))) { const f = face(); if (f === last) return; last = f; const left = uids.filter((u) => track(u)); if (!left.length) return bus.emit("unselect"); uids = left; if (tab === "resultats" && uids.length === 1 && $(".results", box)) headOnly(); else render(); } });
bus.on("rules", () => { if (uids.length === 1 && tab === "infos") render(); });
bus.on("playstate", () => { const b = $(".side-play", box); if (b && uids.length === 1) fill(b, icon(P.uid === uids[0] && P.playing ? "pause" : "play")); });
/* Boutons d'écoute : lecture ou pause, et la carte en cours est éclairée. */
const plays = (el) => el?.querySelectorAll(".pl").forEach((e) => { const on = previewing() === e.dataset.p; fill(e, icon(on ? "pause" : "play")); e.closest(".res")?.classList.toggle("on", on); });
bus.on("preview", () => plays(box));
function headOnly() { const t = track(uids[0]), a = $(".side-art", box); if (t && a) a.firstChild.replaceWith(cover(t, 20)); }
export { day };
