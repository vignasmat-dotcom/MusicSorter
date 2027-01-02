/* Page « Réglages » : peu de choses, bien rangées. Tout s'applique tout de suite. */
import { $$, h, fill, icon, api, act, bus, num, plural, base, clamp, cmpText, debounce, segmented, toggle, confirm, dialog, toast, transition, choices, tr, lang } from "../lib.js";
import { S, memo, everyone, library, set, styleColor, styleRank } from "../store.js";
import { sortEditor, select, chip, labelItems, pickFolder, dragRow, styleTag } from "../parts.js";
import { arrange } from "./biblio.js";
import { rekordbox } from "./outils.js";
import { rulesPanel, editRule } from "../regles.js";
import { spotifyDialog } from "../spotify.js";
import { panel as majPanel } from "../maj.js";
import { gallery, photoRow } from "../themes.js";
import { P as playing } from "../player.js";
import { anyLive } from "../dj/table.js";
import * as casque from "../casque.js";

let root, tab = "rangement", body, side; try { tab = sessionStorage.getItem("reglages") || tab; sessionStorage.removeItem("reglages"); } catch { /* rien */ }
/* La page se relit dans l'autre langue : ce qui joue s'arrête. */
const speakIn = act(async (v) => { if (v === lang) return; if ((playing.playing || anyLive()) && !(await confirm("Changer de langue ?", "La page se recharge : la musique en cours s’arrête.", "Changer"))) return draw(); await set({ lang: v }); try { sessionStorage.setItem("reglages", tab); } catch { /* rien */ } location.reload(); });
const TABS = { rangement: ["Rangement", "folder"], regles: ["Mes règles", "rule"], apparence: ["Apparence", "sun"], internet: ["Internet", "search"], son: ["Son", "phones"], reperes: ["Repères", "wave"], rekordbox: ["rekordbox", "disc"], styles: ["Styles et étiquettes", "tag"], avance: ["Avancé", "gear"], maj: ["Mises à jour", "dl"] };
export function mount(el) {
  root = el; side = h("nav.set-nav", Object.entries(TABS).map(([k, [n, ic]]) => h("button", { "data-t": k, onclick: () => { tab = k; transition(draw, "swap", () => body); } }, icon(ic), h("span", n)))); body = h("div.scroll.set-body");
  fill(root, h("header.b-head", h("div.grow", h("div.b-title", h("div", h("h1", "Réglages"), h("p.dim", `MusicSorter ${S.info.version} · tout s’applique tout de suite`))))), h("div.set", side, body));
}
export const show = (arg) => { if (arg?.tab) tab = arg.tab; draw(); };
export const lister = () => null;
function draw() { $$("button", side).forEach((b) => b.setAttribute("aria-current", String(b.dataset.t === tab))); fill(body, h("div.set-in", P[tab]())); body.scrollTop = 0; }

const row = (label, hint, ctl, cls = "") => h("div.set-r", { class: cls }, h("div.grow", h("b", label), hint && h("small", hint)), ctl);
const on = (k, label, hint) => row(label, hint, toggle(S.settings[k], (v) => set({ [k]: v }), label));
const sel = (k, label, hint, opts, n) => row(label, hint, select(opts, S.settings[k], (v) => set({ [k]: n ? +v : v })));
const group = (title, ...rows) => h("section.set-g", title && h("h3", title), h("div.set-box", rows));

const P = {
  /* ---------------------------------------------------------------- */
  rangement: () => [
    group("Mes dossiers", h("div.set-pad", sortEditor(), h("p.hint", library().length ? "Pour ranger de la même façon ce qui l’est déjà : " : "", library().length > 0 && h("button.link.small.inline", { onclick: () => arrange() }, "réorganiser la bibliothèque")))),
    group("Ma bibliothèque", row("Dossier", S.settings.dest_dir || "pas encore choisi", h("button.btn.small", { onclick: (e) => pickFolder(e.currentTarget, { title: "Où ranger ta musique ?", value: S.settings.dest_dir, onpick: async (p) => { await set({ dest_dir: p }); draw(); } }) }, "Changer")),
      row("Fichiers d’origine", "Copier garde les originaux. Déplacer vide le dossier de départ.", segmented([{ v: "copy", label: "Copier" }, { v: "move", label: "Déplacer" }], S.settings.mode, (v) => set({ mode: v }), "small")), on("recursive", "Regarder dans les sous-dossiers"), on("doubts_apart", "Mettre les doutes à part", "Un style pas sûr ? Le morceau va dans « À vérifier » au lieu d’un mauvais dossier."), sel("version_first", "Version préférée d’un titre", "Quand tu l’as en plusieurs versions, celle-ci passe devant.", [["Extended", "Extended"], ["Original", "Original"], ["Radio Edit", "Radio Edit"]]), on("detect_duplicates", "Mettre les doublons de côté", "Ils vont dans « _Doublons », rien n’est effacé."), on("make_playlists", "Créer une playlist par dossier", "Des fichiers .m3u8. Inutile avec rekordbox, qui a déjà les siennes.")),
    group("Dans les fichiers", on("write_tags", "Écrire les infos trouvées", "Titre, artiste, style, BPM, tonalité, pochette."), on("clean_titles", "Nettoyer les titres", "Enlève « Official Video », « HD », « Free Download »…"), on("strip_ads", "Enlever la pub des packs", "« Top Chart - By… », logos, adresses de sites : remplacés par le vrai album et la vraie pochette."), on("overwrite_tags", "Remplacer l’album et l’année déjà présents"), on("fetch_covers", "Mettre une pochette", "En bonne qualité, trouvée en ligne."), on("replace_existing_cover", "Remplacer les pochettes déjà présentes"), on("embed_cover_on_analysis", "Mettre la pochette dès l’analyse", "Sans attendre le rangement."), on("convert_videos", "Convertir les vidéos toutes seules", "Pendant l’analyse. La vidéo est gardée."), sel("mp3_bitrate", "Qualité des MP3 créés", "Pour les vidéos et les mix.", [[320, "320 kbps"], [256, "256 kbps"], [192, "192 kbps"]], true)),
  ],
  /* ---------------------------------------------------------------- */
  regles: () => [group("Mes règles", h("div.set-pad.stack.gapy", h("div.row", h("p.hint.grow", "Elles passent avant ce que MusicSorter devine, jamais avant un style que tu as choisi toi-même. Si deux règles se contredisent, celle du haut gagne."), h("button.btn.small.primary", { onclick: () => editRule() }, icon("plus"), "Nouvelle règle")), rulesPanel()))],
  /* ---------------------------------------------------------------- */
  apparence: () => {
    const C = [["#1f93ff", "Bleu platine"], ["#18c7e8", "Cyan"], ["#2fe270", "Vert play"], ["#b6e82c", "Citron"], ["#ffd02e", "Jaune"], ["#ffa01a", "Ambre cue"], ["#ff7a1a", "Orange"], ["#ff4d42", "Rouge"], ["#ff5fae", "Rose"], ["#c266ff", "Violet"], ["#8b7bff", "Indigo"], ["#f1f4f7", "Blanc"]];
    const colour = () => {
      const auto = S.settings.skin === "couleur", key = auto ? "tint" : "accent", cur = (S.settings[key] || "").toLowerCase(), pick = (c) => { set({ [key]: c }); for (const b of $$(".acc button", body)) b.setAttribute("aria-pressed", String(b.dataset.c === c)); }, own = h("input", { type: "color", value: cur || "#2132ff", "aria-label": "Autre couleur", oninput: debounce(() => pick(own.value), 60) });
      return row(auto ? "Couleur" : "Couleur des touches", auto ? "Elle suit la pochette du morceau. Tu peux aussi en garder une pour de bon." : "", h("div.acc", auto && h("button.chip.acc-auto", { "data-c": "", "aria-pressed": String(!cur), onclick: () => pick("") }, icon("image"), "La pochette"), C.map(([c, n]) => h("button", { "data-c": c, "aria-pressed": String(c === cur), "aria-label": n, "data-tip": n, style: { "--c": c }, onclick: () => pick(c) })), h("label", { "data-tip": "Une autre couleur" }, icon("plus"), own)));
    };
    let line = colour(); const again = () => { const n = colour(); line.replaceWith(n); line = n; };
    const size = h("input", { type: "range", min: 80, max: 200, step: 5, value: S.settings.ui_scale, oninput: () => { lab.textContent = `${size.value} %`; size.style.setProperty("--v", (size.value - 80) / 120); }, onchange: () => set({ ui_scale: +size.value }) }), lab = h("b.mono", `${S.settings.ui_scale} %`); size.style.setProperty("--v", (S.settings.ui_scale - 80) / 120);
    return [group("Ambiance", h("div.set-pad", gallery(again)), ...photoRow(draw)), group("", row("Langue", document.createTextNode({ fr: "Language · Taal", en: "Langue · Taal", nl: "Langue · Language" }[lang]), select([["fr", "Français"], ["en", "English"], ["nl", "Nederlands"]], lang, speakIn)), line, row("Taille", "Tout reste net, même sur un écran 4K ou 8K.", h("div.row.set-size", size, lab)), sel("touch_mode", "Mode tactile", "De gros boutons pour le doigt. Doigt posé sur un morceau : le menu. Automatique l’allume sur une tablette.", [["auto", "Automatique"], ["on", "Toujours"], ["off", "Jamais"]]), sel("anim_mode", "Animations", "Légères : rien ne tourne en boucle, pour un PC un peu juste. Automatique choisit tout seul.", [["auto", "Automatique"], ["full", "Complètes"], ["lite", "Légères"], ["off", "Aucune"]]), on("mini_on_minimize", "Mini-lecteur quand je réduis la fenêtre", "Seulement pendant l’écoute."))];
  },
  /* ---------------------------------------------------------------- */
  internet: () => {
    const key = (k, name, hint, url) => { const has = S.settings["has_" + k], i = h("input.txt", { type: "password", autocomplete: "off", spellcheck: "false", placeholder: has ? "enregistrée" : "colle ta clé ici", onchange: act(async () => { if (!i.value.trim()) return; await api("settings.set", { changes: { [k]: i.value.trim() } }); toast(`Clé ${name} enregistrée`, "ok"); draw(); }) }); return row(name, hint, h("div.row", i, has ? h("button.ico.small", { "aria-label": "Retirer la clé", "data-tip": "Retirer", onclick: act(async () => { await api("settings.set", { changes: { [k]: "" } }); draw(); }) }, icon("x")) : h("button.link.small", { onclick: act(() => api("web", { url })) }, "l’obtenir")), "set-key"); };
    return [group("Recherche", on("online_lookup", "Chercher les infos en ligne", "Style, pochette, album, année, label."), on("deep_search", "Insister quand le style est flou"), on("prefer_online_genre", "Le style en ligne passe avant celui du fichier"), on("guess_style_bpm", "Deviner le style d’après le tempo", "Quand internet ne dit que « Électro »."), on("news_auto", "Chercher les nouveautés à l’ouverture")),
      group("Où chercher", on("use_deezer", "Deezer"), on("use_itunes", "Apple Music"), on("use_youtube", "YouTube", "Bootlegs, mashups, vieux titres. Rien n’est téléchargé."), on("use_audius", "Audius", "Jeunes producteurs et remixes."), row("Spotify", S.settings.has_spotify_secret ? "Relié. Dans l’onglet Résultats d’un morceau." : "Dans l’onglet Résultats. Il faut un compte Premium.", S.settings.has_spotify_secret ? h("div.row", h("button.btn.small.ghost", { onclick: act(async () => { await api("settings.set", { changes: { spotify_id: "", spotify_secret: "" } }); draw(); }) }, "Oublier la clé"), toggle(S.settings.use_spotify, (v) => set({ use_spotify: v }), "Spotify")) : h("button.btn.small", { onclick: () => spotifyDialog(draw) }, "Relier")), on("use_musicbrainz", "MusicBrainz"), on("use_discogs", "Discogs", "Avec la clé gratuite ci-dessous.")),
      group("Reconnaître au son", on("check_sound", "Vérifier les résultats au son", "Compare l’extrait de 30 s des sites à ton fichier, comme Shazam : fini les homonymes. Tout se passe sur ton PC."),
        key("acoustid_key", "AcoustID", "Donne le nom d’un fichier « Piste 01 ». Gratuit : crée une « application », puis colle sa clé.", "https://acoustid.org/new-application"),
        key("audd_token", "AudD", "Pour ce qu’AcoustID ne connaît pas. Un essai de 300 recherches, payant ensuite. Reçoit 12 s du morceau.", "https://dashboard.audd.io")),
      group("Clés gratuites, facultatives", key("discogs_token", "Discogs", "La plus utile : styles très précis.", "https://www.discogs.com/settings/developers"), key("lastfm_key", "Last.fm", "Styles des morceaux rares.", "https://www.last.fm/api/account/create"), h("p.hint.set-pad", "Une clé enregistrée reste sur ce PC et ne s’affiche plus."))];
  },
  /* ---------------------------------------------------------------- */
  son: () => {
    const c = memo.get("casque", {}), has = c.bands?.length > 0 || c.mine; return [group("Ton casque", row(has ? casque.who() : "Égaliseur", has ? "Le son est corrigé pour lui, partout où tu écoutes. Sur les platines, seulement dans la sortie casque." : "Choisis ton modèle parmi 6 000 : le son est corrigé pour lui.", h("div.row", h("button.btn.small" + (has ? "" : ".primary"), { onclick: () => bus.emit("casque-ask") }, icon("phones"), has ? "Régler" : "Choisir mon casque"), has && toggle(c.on, (v) => { memo.set("casque", { ...memo.get("casque", {}), on: v }); bus.emit("casque"); }, "Corriger le son pour mon casque")))),
      group("Platines", row("Enceintes et casque", "Où sort le son des platines, et où tu prépares le morceau suivant.", h("button.btn.small", { onclick: () => bus.emit("goto", { page: "platines", arg: { sound: true } }) }, "Choisir les sorties"))),
      h("p.hint.set-pad", "Les corrections viennent d’AutoEq, le projet libre de Jaakko Pasanen, d’après des mesures d’oratory1990, crinacle, Rtings et d’autres.")];
  },
  /* ---------------------------------------------------------------- */
  reperes: () => {
    const kinds = h("div.chips"), drawK = () => fill(kinds, S.info.cueKinds.map((k) => h("button.chip", { "aria-pressed": String(S.settings.cue_kinds.includes(k.id)), onclick: async () => { const c = S.settings.cue_kinds; await set({ cue_kinds: c.includes(k.id) ? c.filter((x) => x !== k.id) : S.info.cueKinds.map((x) => x.id).filter((x) => c.includes(x) || x === k.id) }); drawK(); } }, h("i.dot", { style: { "--c": k.color } }), k.label))); drawK();
    return [group("", on("auto_cues", "Placer les repères tout seul", "Pendant l’analyse. Ceux que tu poses à la main restent toujours."), row("Lesquels", "Décocher un repère le cache, il n’est pas perdu.", kinds)), group("Dans rekordbox", on("cue_hot", "Aussi en hot cues A à H", "En plus des memory cues."), on("cue_loops", "Boucles prêtes à l’intro et à l’outro"), sel("cue_loop_beats", "Longueur de ces boucles", "", [[4, "4 temps"], [8, "8 temps"], [16, "16 temps"], [32, "32 temps"]], true), on("rb_grid", "Envoyer la grille de tempo", "Utile si rekordbox se trompe de premier temps.")), h("p.hint", "Sur la forme d’onde : clic droit pour poser, déplacer ou supprimer un repère. Touches 1 à 8 pour y sauter.")];
  },
  /* ---------------------------------------------------------------- */
  rekordbox: () => [
    group("", on("rb_export", "Créer rekordbox.xml après chaque rangement", "Collection, playlists, repères, couleurs, étoiles."), h("div.set-r", h("div.grow", h("b", "Exporter maintenant"), h("small", "Avec le mode d’emploi.")), h("button.btn.small", { disabled: !library().length, onclick: rekordbox }, "Exporter"))),
    group("Reprendre mon travail dans rekordbox", on("rb_use_data", "Garder BPM, tonalité, couleurs et cues de rekordbox"), row("Ma collection exportée", S.settings.rb_xml || "Dans rekordbox : Fichier › Exporter la collection au format xml.", h("div.row", S.settings.rb_xml && h("button.ico.small", { "aria-label": "Retirer", onclick: async () => { await set({ rb_xml: "" }); draw(); } }, icon("x")), h("button.btn.small", { onclick: act(async () => { const { paths } = await api("pick", { kind: "xml", title: "Collection rekordbox (xml)" }); if (paths[0]) { await set({ rb_xml: paths[0], rb_use_data: true }); draw(); } }) }, "Choisir")))),
    group("Dans les morceaux", sel("rb_key_notation", "Écriture de la tonalité", "", [["auto", "Automatique"], ["classic", "Am, F♯…"], ["camelot", "8A, 11B…"]]), sel("color_mode", "Couleurs", "", [["energy", "Selon l’énergie"], ["genre", "Selon le style"], ["none", "Aucune"]]), on("replace_colors", "Remplacer mes couleurs"), sel("comment_mode", "Commentaire", "Visible sur les platines.", [["none", "Ne pas toucher"], ["camelot_energy", "8A - Énergie 7"], ["camelot_bpm_energy", "8A - 128 - Énergie 7"], ["camelot_energy_mood", "8A - Énergie 7 - Planant"]]), on("labels_in_comment", "Ajouter mes étiquettes au commentaire"), on("notes_in_comment", "Ajouter mes notes au commentaire", "Pour les revoir dans rekordbox et sur les platines d’un club.")),
  ],
  /* ---------------------------------------------------------------- */
  styles: () => [
    group("L’ordre de mes styles", h("div.set-pad", order())),
    S.info.ear && group("Reconnaissance au son", on("style_by_ear", "Reconnaître les styles au son", "Quand internet ne connaît pas un morceau, je le compare à ce que tu as déjà rangé."), hearing()),
    group("Mes étiquettes", h("div.set-pad", labels())),
    group("Mes corrections", on("learn_corrections", "Retenir les styles que je corrige", "Pour ce morceau, et pour le même artiste."), corrections(), row("Un style qui manque ?", "La liste complète est dans un fichier que tu peux modifier.", h("button.btn.small", { onclick: act(() => api("open", { folder: "styles" })) }, "Ouvrir"))),
  ],
  /* ---------------------------------------------------------------- */
  maj: () => majPanel(),
  /* ---------------------------------------------------------------- */
  avance: () => [
    group("Écoute des morceaux", on("audio_analysis", "Écouter chaque morceau", "Pour le BPM, la tonalité, les repères et la qualité."), on("reanalyze", "Recalculer même si le fichier a déjà ses infos"), on("compute_energy", "Mesurer l’énergie de 1 à 10"), S.info.voice && on("find_voice", "Repérer où ça chante", "En arrière-plan, juste après l’analyse : le trait rose sur la forme d’onde."), sel("workers", "Morceaux écoutés en même temps", "", [[0, "Automatique"], [1, "1"], [2, "2"], [4, "4"], [6, "6"], [8, "8"], [12, "12"], [16, "16"]], true)),
    group("Séparer voix et instruments", splitter()),
    group("Rangement", on("organize", "Ranger dans des dossiers", "Sinon, seules les infos sont écrites, les fichiers ne bougent pas."), row("Nom du dossier des styles inconnus", "", h("input.txt.w", { value: S.settings.unknown_genre, onchange: (e) => e.target.value.trim() && set({ unknown_genre: e.target.value.trim() }) })), on("save_folder_cover", "Une image de pochette dans chaque dossier"), sel("cover_size", "Taille des pochettes", "", [[600, "600 px"], [1000, "1000 px"], [1400, "1400 px"], [3000, "La plus grande"]], true)),
    group("Entretien", row("Mémoire des recherches", "À vider si une info reste fausse.", h("button.btn.small", { onclick: act(async () => { await api("cache.clear"); toast("Mémoire des recherches vidée", "ok"); }) }, "Vider")), row("Dossier des réglages", "Réglages, corrections, historique.", h("button.btn.small", { onclick: act(() => api("open", { folder: "data" })) }, icon("folder"), "Ouvrir")), row("Pays d’Apple Music", "", h("input.txt.w", { value: S.settings.itunes_country, maxLength: 2, onchange: (e) => set({ itunes_country: e.target.value.trim().toUpperCase() || "US" }) })), row("Contact pour MusicBrainz", "Une adresse e-mail, demandée par leur règlement.", h("input.txt.w", { value: S.settings.contact_email, onchange: (e) => set({ contact_email: e.target.value.trim() }) }))),
  ],
};
/* Le module de séparation : téléchargé seulement si on s'en sert. */
function splitter() {
  const box = h("div.set-r"), redo = async () => {
    const r = await api("stems", {}, { quiet: true }).catch(() => null); if (!r) return; const mo = num(Math.round(r.size / 1e6));
    fill(box, h("div.grow", h("b", "Module de séparation"), h("small", !r.supported ? "Il faut MusicSorter installé avec son installateur, sur Windows 64 bits." : r.ready ? "Prêt. Clic droit sur un morceau, puis « Séparer voix et instruments ». Tout se passe sur ton PC." : `Se télécharge la première fois que tu sépares un morceau (${mo} Mo).`)),
      r.ready && h("button.btn.small.ghost", { onclick: act(async () => { if (!(await confirm("Effacer le module de séparation ?", "Il libère environ 370 Mo et se retéléchargera au besoin. Les pistes déjà séparées restent.", "Effacer"))) return; const x = await api("stems.forget"); toast(`${num(x.mo)} Mo libérés`, "ok"); redo(); }) }, icon("trash"), "Effacer"));
  }; redo(); return box;
}
/* ------------------------------------------------------------------ ordre des styles, à la souris */
let absent = false;
function order() {
  const box = h("div.so"), n = new Map(); for (const t of everyone()) if (t.genre) n.set(t.genre, (n.get(t.genre) || 0) + 1); let list;
  const load = () => { const r = styleRank(); list = [...new Set([...n.keys(), ...(absent || !n.size ? S.styles : [])])].sort((a, b) => r(a) - r(b) || cmpText(a, b)); };
  const save = debounce(() => set({ style_order: [...list, ...(S.settings.style_order || []).filter((s) => !list.includes(s))] }), 250), move = (i, to) => { list.splice(to, 0, list.splice(i, 1)[0]); show_(); save(); };
  const show_ = () => { const host = h("div.so-list", list.map((s, i) => { const el = h("div.so-r", h("button.mx-grip", { "aria-label": "Déplacer", onpointerdown: (e) => dragRow(e, el, () => $$(".so-r", host), move) }, icon("drag")), h("span.mono.dim", String(i + 1)), styleTag(s), h("span.grow"), h("small.mono.dim", n.get(s) ? num(n.get(s)) : ""), h("button.ico.small", { "aria-label": "Tout en haut", "data-tip": "Tout en haut", onclick: () => move(i, 0) }, icon("up"))); return el; })), st = box.querySelector(".so-list")?.scrollTop || 0; fill(box, h("div.row.wrap", h("p.hint.grow", "Glisse un style à sa place. La liste, la bibliothèque et les playlists rekordbox suivent cet ordre."), h("button.btn.small", { onclick: () => { list.sort(cmpText); show_(); save(); } }, "A à Z"), h("button.btn.small", { onclick: () => { list.sort((a, b) => (n.get(b) || 0) - (n.get(a) || 0) || cmpText(a, b)); show_(); save(); } }, "Par nombre"), h("button.filter", { "aria-pressed": String(absent), onclick: () => { absent = !absent; load(); show_(); } }, "Tous les styles")), host); host.scrollTop = st; };
  load(); show_(); return box;
}
function labels() {
  const box = h("div.stack"), draw_ = () => { const i = h("input.txt", { placeholder: "Nouvelle étiquette…", onkeydown: (e) => { if (e.key === "Enter" && i.value.trim()) { const v = i.value.trim(); if (!S.settings.user_labels.includes(v)) set({ user_labels: [...S.settings.user_labels, v] }); draw_(); box.querySelector("input").focus(); } } }); fill(box, h("p.hint", "Elles s’ajoutent d’un clic sur un morceau, et servent dans les filtres et les playlists."), h("div.chips", S.settings.user_labels.map((l) => chip(l, () => { set({ user_labels: S.settings.user_labels.filter((x) => x !== l) }); draw_(); }))), i); }; draw_(); return box;
}
/* Ce que l'oreille connaît, et sa fiabilité mesurée sur ta musique à toi. */
function hearing() {
  const r = row("Ce que j’ai appris", "…", h("div.row")), say = (d) => {
    const t = r.querySelector("small"), busy = S.jobs.has("oreille"); if (!d.ready) return r.remove();
    t.textContent = tr([d.n ? plural(d.n, "morceau", "morceaux") : "Rien encore : range d’abord des morceaux", d.n > 0 && plural(d.styles, "style"), d.said >= 5 && `${Math.round(d.right * 100)} % de bonnes réponses sur ta musique, quand je me prononce`].filter(Boolean).join(" · ") + ".");
    fill(r.lastChild, d.n > 0 && h("button.btn.small", { onclick: () => dialog({ title: "Ce que je reconnais au son", sub: "Plus tu ranges de morceaux dans un style, mieux je l’entends.", body: h("div.corr", d.top.map(([g, n]) => h("div.kv", styleTag(g), h("b.mono", num(n))))) }) }, "Voir"), d.deaf > 0 && h("button.btn.small", { disabled: busy, onclick: act(async (e) => { e.currentTarget.disabled = true; await api("ear.learn"); toast("J’écoute ta bibliothèque. Tu peux continuer à travailler."); }) }, busy ? h("i.spin") : icon("ear"), `Écouter ${plural(d.deaf, "morceau", "morceaux")}`));
  };
  const get = () => api("ear", {}, { quiet: true }).then(say).catch(() => {}); get(); heardAgain = () => r.isConnected && get(); return r;
}
let heardAgain = null; bus.on("job", (j) => { if (j.id === "oreille" && j.state === "end") heardAgain?.(); });
function corrections() {
  const r = row("Ce que j’ai retenu", "…", h("div.row")); api("corrections", {}, { quiet: true }).then((c) => { r.querySelector("small").textContent = tr(c.n ? plural(c.n, "correction") : "Rien pour l’instant."); if (!c.n) return; fill(r.lastChild, h("button.btn.small", { onclick: () => dialog({ title: "Mes corrections", body: h("div.corr", c.items.map((x) => h("div.kv", h("span", [x.artist, x.title].filter(Boolean).join(" – ") || x.key), styleTag(x.style)))) }) }, "Voir"), h("button.btn.small.ghost", { onclick: act(async () => { if (await confirm("Oublier toutes tes corrections ?", "Les morceaux déjà rangés ne changent pas.", "Tout oublier", { danger: true })) { await api("corrections.forget"); draw(); } }) }, "Tout oublier")); }).catch(() => {}); return r;
}
export { base, clamp, choices, labelItems, styleColor };
