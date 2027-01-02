/* Page « Outils » : le ménage, les exports, les automatismes et le suivi. */
import { $, $$, h, fill, icon, api, act, bus, num, plural, hours, time, when, base, clamp, cmpText, transition, segmented, confirm, dialog, menu, toast, toggle, calmly, esc, animated, tr, lang, LOC } from "../lib.js";
import { S, all, library, track, set, styleColor, byStyle, fam } from "../store.js";
import { cover, remote, quality, pickFolder, sortLabel, styleTag, shopMenu } from "../parts.js";
import { play, P, toggle as playPause, release, preview, previewing } from "../player.js";
import { arrange } from "./biblio.js";
import { Wheel } from "../wheel.js";
import { manque } from "./manque.js";
import { ambiances } from "./ambiances.js";
import { tonalites } from "./tonalites.js";
import * as oublies from "./oublies.js";
import * as ear from "./oreille.js";
import * as dates from "./concerts.js";
import * as listes from "./listes.js";
import * as sets from "./sets.js";
import * as what from "./quoi.js";
import * as tl from "./tracklist.js";
import * as flash from "./eclair.js";
import * as conv from "./convertir.js";
import * as loud from "./club.js";
import * as dj from "./autres.js";
import * as copie from "./sauvegarde.js";
import * as bulbs from "../ampoules.js";
import { without, make } from "../pochette.js";

let root, els = {}, view = "";
const BAD = ["gonflée", "abîmée", "faible"], VIDEO = /\.(mp4|m4v|mov|mkv|webm|avi|wmv|flv|mpe?g|ts|3gp)$/i;
export function mount(el) {
  root = el; els = { title: h("div.grow"), body: h("div.scroll") }; fill(root, h("header.b-head", els.title), els.body);
  const again = calmly(() => { if (S.page === "outils" && !view) home(true); }, 400); for (const ev of ["library", "tracks", "settings", "job"]) bus.on(ev, again);
  const feel = calmly(() => { if (view === "ambiances" && S.page === "outils") ambiances(head, els.body, true); }, 500); for (const ev of ["library", "tracks", "job"]) bus.on(ev, feel);
  const bak = calmly(() => { if (view === "sauvegarde" && S.page === "outils") copie.refresh(); }, 400); bus.on("backup", bak); bus.on("lamps", again);
  const nap = calmly(() => { if (view === "oublies" && S.page === "outils") oublies.oublies(head, els.body, true); }, 500); bus.on("library", nap); dates.live(); sets.live(); conv.live(); loud.live(); dj.live(); tl.live();
  bus.on("log", (e) => { if (view === "journal" && S.page === "outils") line(e); });
  bus.on("job", (j) => { if (S.page !== "outils") return; if (view === "sauvegarde" && ["sauvegarde", "controle", "restaurer"].includes(j.id)) bak(); if (view === "listes" && j.id === "liste") listes.refresh(); if ({ packs: "packs", longues: "longues", bords: "bords", reperes: "tonalites" }[j.id] === view) live?.(j); if (j.state !== "end") return; if (j.id === "qualite" && !view) home(true); if (view === "historique") historique(); if (j.id === "reorganiser" && view === "packs") packs(); });
  bus.on("packs", (items) => { if (view === "packs" && S.page === "outils") live?.(null, items); }); bus.on("longs", (d) => { if (view === "longues" && S.page === "outils") live?.(null, d); }); bus.on("edges", (d) => { if (view === "bords" && S.page === "outils") live?.(null, d); });
  bus.on("preview", () => $$(".pl", els.body).forEach((e) => fill(e, icon(previewing() === e.dataset.p ? "pause" : "play"))));
}
let live = null;                                       // rafraîchit la vue ouverte pendant une recherche
export const lister = () => null;
const part = (v) => { if (view === "oublies" && v !== view) oublies.leave(els.body); if (view === "oreille" && v !== view) ear.leave(); if (view === "eclair" && v !== view) flash.leave(); if (view === "quoi" && v !== view) what.leave(); };
export function show(arg) { const v = arg?.view && VIEWS[arg.view] ? arg.view : ""; part(v); view = v; render(["eclair", "convertir", "tracklist"].includes(v) ? arg : arg?.id); }
/* Vidéos lâchées sur cette page : conversion directe. */
export function dropped(paths) { if (["quoi", "tracklist"].includes(view) && paths.length === 1 && tl.takes(paths[0])) { show({ view: "tracklist", path: paths[0] }); return true; } if (view === "listes" && paths.length === 1 && listes.dropped(paths[0])) { act(async () => { const r = await api("list.import", { path: paths[0] }); listes.listes(head, els.body, r.id); })(); return true; } if (!paths.length || !paths.every((p) => VIDEO.test(p))) return false; act(() => api("videos", { paths }))(); return true; }
function go(v) { part(v); view = v; transition(() => render(), v ? "swap" : "back", () => els.body); }
const render = (id) => (view ? VIEWS[view](id) : home());
const head = (title, sub, ...right) => fill(els.title, h("div.b-title", view && h("button.ico", { "aria-label": "Retour aux outils", onclick: () => go("") }, icon("left")), h("div", h("h1", title), h("p.dim", sub)), h("span.grow"), ...right));

/* ------------------------------------------------------------------ accueil */
function home(soft) {
  head("Outils", "Tout ce qui tient ta musique propre, sans y penser."); const lib = library(), unheard = S.info.voice ? lib.filter((t) => t.vk == null).length : 0, edge = lib.filter((t) => t.edge).length, vers = new Set(fam.values()).size, ads = lib.filter((t) => t.ad).length, bad = lib.filter((t) => BAD.includes(t.q)).length, clash = lib.filter((t) => t.kh).length, todo = lib.filter((t) => !t.q).length, vids = all().filter((t) => t.video).length, need = !lib.length && "Range d’abord des morceaux.", watch = S.jobs.has("surveiller"), bare = without(lib).length, nap = lib.filter((t) => !t.pl && !t.lp).length, D = new Date(), year = { y: D.getFullYear() - (D.getMonth() ? 0 : 1) };
  const T = [
    ["Pour la fête", [
      ["party", "Mode soirée", "Plein écran, pochette géante et lumières au rythme de la musique.", () => bus.emit("party")],
      ["bulb", "Ampoules au rythme", S.lamps?.live ? "Elles suivent la musique." : S.lamps?.lamps?.length ? `${plural(S.lamps.lamps.length, "ampoule WiZ trouvée", "ampoules WiZ trouvées")}. Elles dansent sur les temps.` : "Tes ampoules WiZ changent de couleur sur les temps et au drop.", () => bulbs.settings()],
      ["year", `Ton année ${year.y}`, "Tes styles, tes artistes et ton morceau de l’année, en images à partager.", () => bus.emit("year"), need],
      ["image", "Pochettes maison", bare ? `${plural(bare, "morceau n’a", "morceaux n’ont")} pas de pochette : je leur en dessine une.` : "Tous tes morceaux ont une pochette.", () => make(without().map((t) => t.uid)), need || (!bare && "Tous tes morceaux ont déjà une pochette.")],
    ]],
    ["Explorer ta musique", [
      ["mic", "C’est quoi ce morceau ?", "Fais-le écouter au micro : je le cherche dans ta musique, puis en ligne.", () => go("quoi")],
      ["cues", "Tracklist d’un mix", "Un mix, un set ou une vidéo : je retrouve les morceaux, et leur minute.", () => go("tracklist")],
      ["clock", "Mes sets", "Ce que tu as joué sur les platines, à quelle heure, et tes mix enregistrés.", () => go("sets")],
      ["ear", "Entraîne ton oreille", "Cale deux morceaux sans SYNC, retrouve un tempo : un score, et tes progrès.", () => go("oreille"), need],
      ["party", "Qui joue près de chez toi", S.settings.concert_town?.length ? `Les dates autour de ${S.settings.concert_town[0]}, tes artistes en premier.` : "Concerts, soirées et festivals autour de ta ville, tes artistes en premier.", () => go("concerts")],
      ["listin", "Importer une playlist", "Un lien Deezer, une liste ou un fichier : ce que tu as, ce qui te manque.", () => go("listes")],
      ["sleep", "Jamais écoutés", nap ? `${plural(nap, "morceau dort", "morceaux dorment")} dans ta bibliothèque.` : "Tout a été écouté au moins une fois.", () => go("oublies"), need],
      ["cloud", "Voix et ambiance", unheard ? `${plural(unheard, "morceau", "morceaux")} où je n’ai pas encore cherché la voix.` : "Joyeux, sombre, agressif ou planant, chanté ou non : pioche selon l’envie.", () => go("ambiances"), need],
      ["target", "Ce qui te manque", "Les trous de ta collection : tonalités, tempos, énergie à chercher.", () => go("manque"), need],
      ["layers", "Versions d’un même titre", vers ? `${plural(vers, "titre", "titres")} en plusieurs versions : choisis ta préférée.` : "Original, Extended et remixes ensemble, ta préférée en premier.", () => bus.emit("goto", { page: "biblio", arg: { view: "morceaux", group: "version" } }), need],
    ]],
    ["Faire le ménage", [
      ["bolt", "Tri éclair", "Un drop, une touche : tu gardes, tu mets de côté ou tu changes de style.", () => go("eclair"), !lib.length && !all().length && "Analyse d’abord un dossier."],
      ["disc", "Doublons", "Trouve les morceaux en double et garde le meilleur fichier.", () => go("doublons"), need],
      ["wave", "Vraie qualité", !lib.length ? "Démasque les faux 320 et les fichiers abîmés." : todo ? `${plural(todo, "morceau", "morceaux")} à mesurer${bad ? `, ${num(bad)} douteux` : ""}.` : bad ? `${plural(bad, "fichier douteux", "fichiers douteux")} : fais le tri.` : "Tous tes fichiers sont bons.", act(async () => { const r = todo ? await api("quality.scan") : { n: 0 }; if (!r.n) bus.emit("goto", { page: "biblio", arg: { view: "morceaux", filters: { q: true } } }); else toast("Je mesure la qualité de ta bibliothèque…"); }), need],
      ["party", "Test club", "Basses, volume, saturation : est-ce que ça sonnera sur un gros système ?", () => go("club"), need],
      ["image", "Pub des packs", ads ? `${plural(ads, "morceau porte", "morceaux portent")} la pub d’un pack à la place de l’album.` : "Remets le vrai album et la vraie pochette à la place des logos.", () => go("packs"), need],
      ["long", "Versions longues", "Repère tes versions courtes quand l’Extended existe en ligne.", () => go("longues"), need],
      ["cut", "Blancs et fins coupées", edge ? `${plural(edge, "morceau", "morceaux")} à regarder : blanc au début, ou coupé avant la fin.` : "Silences au début et morceaux coupés avant la fin.", () => go("bords"), need],
      ["edit", "Noms de fichiers", "Enlève « Official Video », les numéros et les restes de téléchargement.", () => go("noms"), !all().length && "Analyse d’abord un dossier."],
      ["folder", "Changer le rangement", `Aujourd’hui : un dossier par ${sortLabel()}.`, () => arrange(), need],
      ["tag", "Revoir les styles", "Repasse toute la bibliothèque avec tes corrections. Rien ne bouge avant « Ranger ».", act(async () => { if (await confirm("Revoir les styles de ta bibliothèque ?", [`Les ${num(lib.length)} morceaux reviennent dans « Trier » avec des styles recalculés.`, "Tu vérifies, puis tu cliques sur Ranger pour appliquer."], "Revoir")) { await api("library.restyle"); bus.emit("goto", { page: "trier" }); } }), need],
      ["wheel", "Tonalités", clash ? `${plural(clash, "morceau", "morceaux")} où j’entends autre chose que ce que dit le fichier.` : "Compare la tonalité écrite dans tes fichiers avec celle que j’entends.", () => go("tonalites"), need],
      ["ear", "Réécouter ma bibliothèque", "Repères calés au millième, tonalité et kick, avec la dernière version de l’écoute.", act(async () => { if (!(await confirm("Réécouter ta bibliothèque ?", ["Je refais les repères, la tonalité entendue et la mesure du kick.", "Tes fichiers ne changent pas, et tes repères posés à la main restent."], "Réécouter"))) return; const r = await api("library.relisten", { everything: true }); if (r.n) toast(`Je réécoute ${plural(r.n, "morceau", "morceaux")}…`); }), need],
    ]],
    ["Exporter et convertir", [
      ["save", "rekordbox", "Collection, playlists, repères, couleurs et étoiles.", rekordbox, need],
      ["send", "Serato, Traktor, VirtualDJ", "Tes morceaux, tes repères et tes playlists dans un autre logiciel DJ.", () => go("autres"), need],
      ["swap", "FLAC et WAV en MP3", "Toute ta musique d’un coup, ou un dossier : infos, pochette et repères compris.", () => go("convertir")],
      ["video", "Vidéos en MP3", vids ? `${plural(vids, "vidéo", "vidéos")} dans la liste, prêtes à convertir.` : "Choisis des vidéos, ou lâche-les ici.", (e) => videos(e, vids)],
      ["list", "Tableau CSV", "Toute la bibliothèque pour Excel.", act(async () => { const { paths } = await api("pick", { kind: "csv", title: "Enregistrer le tableau", name: "Ma musique.csv" }); if (!paths[0]) return; const r = await api("csv", { path: paths[0] }); toast(`${plural(r.n, "morceau", "morceaux")} dans « ${base(r.path)} »`, "ok", { action: () => api("open", { path: r.path }), label: "Montrer" }); }), need],
    ]],
    ["Tout seul", [
      ["bolt", "Rangement automatique", watch ? "Actif : tout nouveau fichier est analysé puis rangé." : `Range ce qui arrive dans « ${base(S.settings.source_dir) || "ton dossier"} ».`, act(() => api("watch", { on: !watch })), "", watch],
      ["vault", "Sauvegarde", S.settings.backup_dir ? `Sur « ${base(S.settings.backup_dir) || S.settings.backup_dir} »${S.settings.backup_auto ? ", toute seule" : ""}.` : "Une copie de ta musique sur un autre disque, tenue à jour et vérifiée.", () => go("sauvegarde"), need],
      ["sync", "Synchro entre tes PC", S.settings.sync_dir ? `Dossier partagé : « ${base(S.settings.sync_dir)} ».` : "Étoiles, étiquettes, corrections, playlists et réglages sur tous tes PC.", () => go("synchro")],
    ]],
    ["Suivre", [
      ["chart", "Statistiques", "Styles, tempos, tonalités : le portrait de ta musique.", () => go("stats"), !lib.length && !all().length && "Analyse d’abord un dossier."], ["undo", "Historique", "Tout ce qui a été fait, et le bouton pour revenir en arrière.", () => go("historique")], ["info", "Journal", "Le détail technique, utile en cas de souci.", () => go("journal")],
    ]],
  ];
  const sig = JSON.stringify(T, (_, v) => (typeof v === "function" ? undefined : v)); if (soft && sig === els.sig && $(".tools-page", els.body)) return; els.sig = sig;
  let k = 0; const box = T.map(([n, xs]) => h("section.tl-sec", h("h3.sect", n), h("div.tools", xs.map(([ic, name, text, run, no, on]) => h("button.tool" + (on ? ".on" : ""), { disabled: !!no, "data-tip": no || undefined, style: { "--i": soft ? 0 : k++ }, onclick: run }, h("span.tool-i", icon(ic)), h("span.grow", h("b", name), h("small", text)), on == null ? icon("right", "go-i") : h("span.switch", { "aria-checked": String(!!on) }, h("i")))))));
  const st = els.body.scrollTop; fill(els.body, h("div.tools-page" + (soft ? "" : ".fresh"), box)); if (soft) els.body.scrollTop = st;
}
export const rekordbox = act(async () => { const r = await api("rekordbox.export"); dialog({ title: "Prêt pour rekordbox", sub: `${plural(r.tracks, "morceau", "morceaux")} et ${plural(r.playlists, "playlist")} dans « ${base(r.path)} ».`, body: h("pre.help", r.help), actions: [{ label: "Montrer le fichier", icon: "folder", stay: true, onclick: act(() => api("open", { path: r.path })) }, { label: "Fermer", primary: true }] }); });
function videos(e, n) {
  if (!S.info.ffmpeg) return toast("Il manque l’outil de conversion (FFmpeg) : relance le fichier « Lancer MusicSorter », il l’installe tout seul.", "error");
  const pick = act(async () => { const { paths } = await api("pick", { kind: "videos", title: "Vidéos à convertir en MP3" }); if (paths.length) await api("videos", { paths }); }); if (!n) return pick();
  menu(e.currentTarget, [{ label: `Convertir ${n > 1 ? `les ${n} vidéos` : "la vidéo"} de la liste`, icon: "video", onclick: act(() => api("videos")) }, { label: "Choisir d’autres vidéos…", icon: "folder", onclick: pick }]);
}

/* ------------------------------------------------------------------ doublons */
async function doublons() {
  head("Doublons", "Je cherche…"); fill(els.body, h("div.skeleton.cards", h("i"), h("i"), h("i"))); let r; try { r = await api("duplicates"); } catch { return go(""); } if (view !== "doublons") return;
  const G = r.groups, keep = new Map(G.map((g, i) => [i, g.items.reduce((a, x) => (x.score > a.score ? x : a), g.items[0]).path])), skip = new Set();
  const away = () => G.flatMap((g, i) => (skip.has(i) ? [] : g.items.filter((x) => x.path !== keep.get(i)).map((x) => x.path)));
  const top = () => { const n = away().length; head("Doublons", G.length ? `${plural(G.length, "morceau en double", "morceaux en double")}. Je garde le meilleur fichier, tu peux changer.` : "Aucun doublon : ta bibliothèque est propre.", n > 0 && h("button.btn.primary", { onclick: act(async () => { release(); const x = await api("duplicates.isolate", { paths: away() }); toast(`${plural(x.n, "doublon mis", "doublons mis")} dans « _Doublons ». Rien n’est effacé.`, "ok"); doublons(); }) }, icon("disc"), `Mettre ${num(n)} de côté`)); };
  const grp = (g, i) => { const el = h("div.dup"); const draw = () => fill(el, h("div.dup-h", h("b", g.title || base(g.items[0].path)), h("span.dim", g.artist), g.items.some((x) => x.same) && h("span.chip", { "data-tip": "Les noms sont différents, mais c’est le même enregistrement." }, icon("wave"), "même son"), h("span.grow"), h("button.link.small", { onclick: () => { skip.has(i) ? skip.delete(i) : skip.add(i); draw(); top(); } }, skip.has(i) ? "Trier ce groupe" : "Tout garder")), g.items.map((x) => { const on = skip.has(i) || keep.get(i) === x.path, t = x.track; return h("div.dup-r", { "aria-current": String(on) }, h("button.c-cover", { disabled: !x.uid, "aria-label": "Écouter", onclick: () => (P.uid === x.uid ? playPause() : play(x.uid)) }, cover(t || {}, 2.750), icon("play")), h("div.names", h("b", base(x.path)), h("small", x.path.split("/").slice(0, -1).join(" › "))), t ? quality(t) : h("span"), h("span.mono.dim", x.br ? `${x.br} kbps` : "–"), h("span.mono.dim", x.ext.toUpperCase()), h("span.mono.dim", time(x.dur)), h("button.btn.small" + (on ? ".keep" : ".ghost"), { onclick: () => { skip.delete(i); keep.set(i, x.path); draw(); top(); } }, on && icon("check"), on ? "gardé" : "garder celui-ci")); })); draw(); return el; };
  const more = r.unheard > 0 && h("div.mx-back", icon("wave"), h("span.grow", `${plural(r.unheard, "morceau n’a", "morceaux n’ont")} pas encore été comparé${r.unheard > 1 ? "s" : ""} au son : je peux trouver les copies qui ont un autre nom.`), h("button.btn.small", { onclick: act(async () => { await api("quality.scan"); go(""); toast("J’écoute ta bibliothèque. Reviens dans « Doublons » à la fin.", "ok"); }) }, "Écouter"));
  top(); fill(els.body, more, G.length ? h("div.dups", G.map(grp)) : h("div.nothing.tall", icon("check"), h("p", "Aucun morceau en double.")));
}

/* ------------------------------------------------------------------ pub des packs : vrai album, vraie pochette */
function working(j) {
  let w = $(".wk", els.body); if (!w) fill(els.body, w = h("div.wk", h("i.scan.big"), h("p"), h("small.mono.dim")));
  w.children[1].textContent = tr((j?.label || "Je cherche") + "…"); w.children[2].textContent = j?.total ? `${num(j.done)} / ${num(j.total)}` : "";
}
const packOff = new Set();                              // décochés : ils le restent
async function packs() {
  let d; try { d = await api("packs"); } catch { return go(""); } if (view !== "packs") return;
  let L = d.items, run = d.running; const off = packOff;
  const start = act(async () => { run = true; L = []; off.clear(); top(); draw(); await api("packs.check"); });
  const top = () => {
    const pick = L.filter((x) => !off.has(x.uid)), n = pick.length, found = L.filter((x) => x.ok).length;
    head("Pub des packs", run ? "Je cherche les vrais albums et les vraies pochettes…" : L.length ? `${plural(found, "vrai album ou vraie pochette retrouvé", "vrais albums ou vraies pochettes retrouvés")} sur ${plural(L.length, "morceau", "morceaux")}. Vérifie, puis applique.` : "Les albums « Top Chart - By… », les logos et les adresses de sites.",
      run ? h("button.btn", { onclick: act(() => api("stop", { job: "packs" })) }, icon("x"), "Arrêter") : L.length > 0 && [h("button.btn", { onclick: start }, icon("sync"), "Chercher à nouveau"), n > 0 && h("button.btn.primary", { onclick: act(async () => { release(); await api("packs.apply", { uids: pick.map((x) => x.uid) }); }) }, icon("check"), `Corriger ${plural(n, "morceau", "morceaux")}`)]);
  };
  const row = (x) => {
    const t = track(x.uid) || {}, el = h("div.pk-r" + (off.has(x.uid) ? ".off" : ""), h("button.check", { "aria-pressed": String(!off.has(x.uid)), "aria-label": "Corriger ce morceau", onclick: (e) => { off.has(x.uid) ? off.delete(x.uid) : off.add(x.uid); e.currentTarget.setAttribute("aria-pressed", String(!off.has(x.uid))); el.classList.toggle("off", off.has(x.uid)); top(); } }, icon("check")),
      h("div.pk-art" + (x.was.logo || x.now.cover ? ".two" : ""), h("span" + (x.was.logo || x.now.cover ? ".old" : ""), cover(t, 3.25)), x.now.cover ? h("span.new", h("img", { src: `/cover/${x.uid}?s=128&pack=1&v=${encodeURIComponent(x.now.album)}`, alt: "", loading: "lazy", onerror: (e) => e.target.remove() })) : x.was.logo && h("span.new.no", icon("x"))),
      h("div.names", h("b", t.title), h("small", t.artist)), h("div.pk-alb", x.was.album && h("s", x.was.album), x.now.album ? h("b", x.now.album, x.now.year && h("small.dim", x.now.year)) : h("small.dim", x.was.logo && !x.now.cover ? "Rien trouvé en ligne : la pub et le logo sont effacés." : "Album introuvable : la pub est effacée."))); return el;
  };
  const draw = () => {
    if (!L.length && run) return working(S.jobs.get("packs"));
    if (!L.length) return fill(els.body, h("div.nothing.tall", icon(d.n || !d.done ? "image" : "check"), h("p", d.n ? `${plural(d.n, "morceau porte", "morceaux portent")} la pub d’un pack. Je cherche le vrai album et la vraie pochette, tu vérifies, et rien n’est écrit avant ton accord.` : d.done ? "Plus aucune pub : ta bibliothèque est propre." : "Aucun album de pack en vue. Je peux aussi regarder les pochettes : une même image sur des artistes différents, c’est un logo."), h("button.btn.primary", { onclick: start }, icon("search"), d.n ? "Chercher les vraies infos" : "Regarder les pochettes")));
    const host = $(".pk", els.body) || h("div.pk"); if (!host.isConnected) fill(els.body, host);
    fill(host, L.map(row));
  };
  live = (j, items) => { if (items) { L = items; draw(); top(); } if (j) { run = j.state === "run"; if (run && !L.length) working(j); if (!run) api("packs").then((x) => { d = x; L = x.items; top(); draw(); }); } };
  top(); draw();
}

/* ------------------------------------------------------------------ versions longues à trouver */
async function longues() {
  let d; try { d = await api("longs"); } catch { return go(""); } if (view !== "longues") return; let run = d.running;
  const start = act(async () => { run = true; top(); draw(); await api("longs.check"); });
  const list = () => d.items.map((x) => `${x.long.artist} - ${x.long.title} (${time(x.long.dur)})`).join("\n");
  const top = () => { const n = d.items.length; head("Versions longues", run ? "Je compare tes morceaux courts avec ce qui existe en ligne…" : n ? `${plural(n, "version longue existe", "versions longues existent")} pour tes morceaux courts. Elles se trouvent en magasin : MusicSorter ne télécharge rien.` : `${plural(d.total, "morceau court", "morceaux courts")} dans ta bibliothèque (moins de 4 min 45).`,
    n > 0 && h("button.btn", { onclick: act(async () => { await navigator.clipboard.writeText(list()); toast("Liste copiée", "ok"); }) }, icon("list"), "Copier la liste"), run ? h("button.btn", { onclick: act(() => api("stop", { job: "longues" })) }, icon("x"), "Arrêter") : d.left > 0 && h("button.btn" + (n ? "" : ".primary"), { onclick: start }, icon("search"), n ? `Chercher ${num(d.left)} de plus` : "Chercher")); };
  const longSon = ({ long: L }) => ({ url: L.preview, title: L.title, artist: L.artist, cover: remote(L.cover), source: "Deezer", dur: L.dur, link: L.link });
  const row = (x) => {
    const L = x.long, el = h("div.lg-r", h("button.res-art", { "aria-label": "Écouter l’extrait", "data-tip": L.preview ? "Écouter" : "Pas d’extrait", disabled: !L.preview, onclick: () => preview(L.preview, undefined, { ...longSon(x), list: d.items.filter((y) => y.long.preview).map(longSon) }) }, L.cover ? h("img", { src: remote(L.cover), alt: "", loading: "lazy", onerror: (e) => e.target.remove() }) : icon("music"), L.preview && h("span.pl", { "data-p": L.preview }, icon(previewing() === L.preview ? "pause" : "play"))),
      h("div.names", h("b", L.title), h("small", [L.artist, L.album && L.album !== L.title && L.album].filter(Boolean).join(" · ")), !L.named && h("small.dim", "pas marquée « Extended », à écouter d’abord")), h("div.lg-t", { "data-tip": `Tu as : ${x.mine}` }, h("span.mono.dim", time(x.have)), icon("right"), h("b.mono", time(L.dur))), h("div.row", h("button.btn.small", { onclick: (e) => shopMenu(e.currentTarget, `${x.by.split(",")[0]} ${L.title}`, L.link) }, icon("link"), "Où la trouver"), h("button.ico.small", { "aria-label": "Masquer", "data-tip": "Celle-là ne m’intéresse pas", onclick: act(async () => { d = await api("longs.hide", { key: x.key }); el.classList.add("bye"); setTimeout(() => { top(); draw(); }, 220); toast("Masquée", "info", { action: act(async () => { d = await api("longs.hide", { key: x.key, back: true }); top(); draw(); }), label: "Annuler" }); }) }, icon("x")))); return el;
  };
  /* Rien en ligne : une intro et une outro, faites avec sa propre batterie (atelier.js). */
  const home = () => { const A = (d.alone || []).map(track).filter(Boolean); return A.length > 0 && h("section.lg-own", h("h3.sect", "Pas d’Extended en ligne", h("small.dim", ` ${num(A.length)}`)), h("p.hint", "Je peux t’en fabriquer une : une intro et une outro, avec sa propre batterie."), h("div.lg", A.slice(0, 80).map((t) => h("div.lg-r.ed-r", h("button.res-art", { "aria-label": "Écouter", onclick: () => play(t.uid) }, cover(t, 4), h("span.pl", icon("play"))), h("button.names.left", { onclick: () => bus.emit("inspect", { uid: t.uid }) }, h("b", t.title), h("small", t.artist)), h("span.mono.dim", time(t.dur)), h("div.row", h("button.btn.small", { onclick: () => bus.emit("extended-ask", { uid: t.uid }) }, icon("long"), "La fabriquer")))))); };
  const draw = () => !d.items.length && run ? working(S.jobs.get("longues")) : fill(els.body, d.items.length > 0 && h("div.lg", d.items.map(row)), home(), !d.items.length && !(d.alone?.length > 0 && !d.left) && h("div.nothing.tall", icon(d.left ? "long" : "check"), h("p", d.left ? "Je regarde en ligne si une Extended existe pour chacun. Une seule fois par morceau." : d.total ? "Aucune version longue trouvée pour tes morceaux courts." : "Tous tes morceaux sont déjà en version longue."), d.left > 0 && h("button.btn.primary", { onclick: start }, icon("search"), "Chercher les versions longues")));
  live = (j, x) => { if (x) { Object.assign(d, x); top(); draw(); } if (j) { run = j.state === "run"; if (run && !d.items.length) working(j); if (!run) api("longs").then((y) => { d = y; top(); draw(); }); } };
  top(); draw();
}

/* ------------------------------------------------------------------ blancs et fins coupées */
async function edges() {
  let d; try { d = await api("edges"); } catch { return go(""); } if (view !== "bords") return; let run = d.running;
  const start = act(async () => { run = true; top(); draw(); await api("edges.check"); }), kinds = [["coupe", "Coupés avant la fin", "Le son s’arrête en plein élan, ailleurs que sur une mesure."], ["debut", "Blanc au début", "Le morceau ne démarre pas tout de suite."], ["fin", "Blanc à la fin", ""]];
  const top = () => { const n = new Set(d.items.map((x) => x.uid)).size; head("Blancs et fins coupées", run ? "J’écoute le début et la fin de chaque morceau…" : n ? `${plural(n, "morceau", "morceaux")} à regarder.` : d.left ? `${plural(d.left, "morceau", "morceaux")} à écouter.` : "Tes morceaux sont entiers.", run ? h("button.btn", { onclick: act(() => api("stop", { job: "bords" })) }, icon("x"), "Arrêter") : d.left > 0 && h("button.btn" + (n ? "" : ".primary"), { onclick: start }, icon("ear"), `Écouter ${plural(d.left, "morceau", "morceaux")}`)); };
  const row = (x) => {
    const t = track(x.uid); if (!t) return null; const at = x.kind === "debut" ? 0 : Math.max(0.01, t.dur - 12 - (x.kind === "fin" ? x.sec : 0)), hear = () => play(t.uid, { at, stopAt: x.kind === "debut" ? 12 : 0 });
    const el = h("div.lg-r.ed-r", h("button.res-art", { "aria-label": "Écouter", "data-tip": x.kind === "debut" ? "Écouter le début" : "Écouter la fin", onclick: hear }, cover(t, 4), h("span.pl", icon("play"))), h("button.names.left", { onclick: () => bus.emit("goto", { page: "biblio", arg: { view: "morceaux", filters: { only: [t.uid], onlyLabel: t.title } } }) }, h("b", t.title), h("small", t.artist)), h("div.ed-t", h("b.warnc", x.text.charAt(0).toUpperCase() + x.text.slice(1)), x.kind === "coupe" && x.online > 0 && h("small.dim", `la même version dure ${time(x.online)} en ligne, la tienne ${time(t.dur)}`)),
      h("div.row", x.kind === "coupe" && h("button.btn.small", { onclick: (e) => shopMenu(e.currentTarget, `${t.artist.split(",")[0]} ${t.title}`) }, icon("link"), "Où le trouver"), h("button.btn.small.ghost", { "data-tip": "Ne plus me le montrer", onclick: act(async () => { d = await api("edges.ok", { uid: t.uid }); el.classList.add("bye"); setTimeout(() => { top(); draw(); }, 220); }) }, "C’est normal"))); return el;
  };
  const draw = () => {
    if (run && !d.items.length) return working(S.jobs.get("bords"));
    const G = kinds.map(([k, n, s]) => [n, s, d.items.filter((x) => x.kind === k)]).filter((g) => g[2].length);
    fill(els.body, G.length ? h("div.lg", G.map(([n, s, xs]) => [h("h3.sect.nw-s", n, h("small.mono", num(xs.length))), s && h("p.hint", s), xs.map(row)])) : h("div.nothing.tall", icon(d.left ? "cut" : "check"), h("p", d.left ? "J’écoute le début et la fin de chaque morceau. Pour les fins suspectes, je compare avec la durée de la même version en ligne." : "Rien à signaler : aucun blanc gênant, aucun morceau coupé."), d.left > 0 && h("button.btn.primary", { onclick: start }, icon("ear"), "Écouter ma bibliothèque")));
  };
  live = (j, x) => { if (x) { d = x; top(); draw(); } if (j) { run = j.state === "run"; if (run && !d.items.length) working(j); if (!run) api("edges").then((y) => { d = y; top(); draw(); }); } };
  top(); draw();
}

/* ------------------------------------------------------------------ titre et artiste inversés */
async function inverses() {
  let r; try { r = await api("inverted"); } catch { return go(""); } if (view !== "inverses") return;
  const L = r.items, off = new Set(), val = new Map(L.map((x) => [x.uid, { uid: x.uid, artist: x.artist, title: x.title }]));
  const send = (items, ok) => act(async (e) => { e.currentTarget.disabled = true; release(); const x = await api("inverted.fix", { items, ok }); if (x.n) toast(`${plural(x.n, "morceau remis", "morceaux remis")} à l’endroit`, "ok"); view = ""; bus.emit("goto", { page: "biblio" }); });
  const top = () => { const n = L.length - off.size; head("Titre et artiste inversés", L.length ? "Rangés dans le mauvais sens par une ancienne version. Décoche ceux qui sont bons." : "Tout est à l’endroit.", L.length > 0 && h("button.btn", { onclick: send([], L.map((x) => x.uid)) }, "Tout laisser"), n > 0 && h("button.btn.primary", { onclick: (e) => send(L.filter((x) => !off.has(x.uid)).map((x) => val.get(x.uid)), [...off])(e) }, icon("swap"), `Remettre ${num(n)} à l’endroit`)); };
  const field = (x, k, l) => h("input.txt", { value: x[k], "aria-label": l, spellcheck: "false", oninput: (e) => { val.get(x.uid)[k] = e.target.value; } });
  top(); fill(els.body, L.length ? h("div.ren", L.map((x) => { const row = h("div.ren-r.inv", h("button.check", { "aria-pressed": "true", "aria-label": "Remettre ce morceau à l’endroit", onclick: (e) => { off.has(x.uid) ? off.delete(x.uid) : off.add(x.uid); e.currentTarget.setAttribute("aria-pressed", String(!off.has(x.uid))); row.classList.toggle("off", off.has(x.uid)); top(); } }, icon("check")), h("span.ren-a", x.was.join(" – ")), icon("right"), field(x, "artist", "Artiste"), field(x, "title", "Titre")); return row; })) : h("div.nothing.tall", icon("check"), h("p", "Rien à corriger.")));
}

/* ------------------------------------------------------------------ styles ajoutés par une mise à jour */
async function restyle() {
  let r; try { r = await api("restyle"); } catch { return go(""); } if (view !== "restyle") return;
  const L = r.items.map((x) => ({ ...x, t: track(x.uid) })).filter((x) => x.t).sort((a, b) => cmpText(a.to, b.to) || cmpText(a.t.artist, b.t.artist)), off = new Set();
  const send = (uids, ok) => act(async (e) => { e.currentTarget.disabled = true; release(); const x = await api("restyle.fix", { uids, ok }); if (x.n) toast(`${plural(x.n, "morceau changé", "morceaux changés")} de style`, "ok"); view = ""; bus.emit("goto", { page: "biblio" }); });
  const top = () => { const n = L.length - off.size; head("Nouveaux styles", L.length ? "Rangés avant que ces styles existent dans MusicSorter. Décoche ceux qui sont bien où ils sont." : "Tout est déjà dans le bon style.", L.length > 0 && h("button.btn", { onclick: send([], L.map((x) => x.uid)) }, "Tout laisser"), n > 0 && h("button.btn.primary", { onclick: (e) => send(L.filter((x) => !off.has(x.uid)).map((x) => x.uid), [...off])(e) }, icon("tag"), `Changer ${num(n)} ${n > 1 ? "styles" : "style"}`)); };
  top(); fill(els.body, L.length ? h("div.ren", L.map((x) => { const row = h("div.ren-r.sty", h("button.check", { "aria-pressed": "true", "aria-label": "Changer le style de ce morceau", onclick: (e) => { off.has(x.uid) ? off.delete(x.uid) : off.add(x.uid); e.currentTarget.setAttribute("aria-pressed", String(!off.has(x.uid))); row.classList.toggle("off", off.has(x.uid)); top(); } }, icon("check")), h("button.ico.small", { "aria-label": "Écouter", onclick: () => (P.uid === x.uid ? playPause() : play(x.uid)) }, icon("play")), h("span.ren-a", [x.t.artist, x.t.title].filter(Boolean).join(" – ")), h("small.dim", x.why), styleTag(x.t.genre), icon("right"), styleTag(x.to)); return row; })) : h("div.nothing.tall", icon("check"), h("p", "Rien à changer.")));
}

/* ------------------------------------------------------------------ noms de fichiers */
let nameMode = "clean";
async function noms() {
  const seg = segmented([{ v: "clean", label: "Nettoyer le nom actuel" }, { v: "tags", label: "Artiste - Titre" }], nameMode, (v) => { nameMode = v; noms(); });
  let r; try { r = await api("names.plan", { mode: nameMode }); } catch { return go(""); } if (view !== "noms") return; const off = new Set(), names = new Map(r.items.map((x) => [x.id, x.to]));
  const top = () => { const n = r.items.length - off.size; head("Noms de fichiers", r.items.length ? `${plural(r.items.length, "nom à améliorer", "noms à améliorer")}. Corrige si besoin.` : "Tous les noms sont déjà propres.", seg, n > 0 && h("button.btn.primary", { onclick: act(async () => { release(); const x = await api("names.apply", { items: Object.fromEntries([...names].filter(([k]) => !off.has(k))) }); toast(`${plural(x.n, "fichier renommé", "fichiers renommés")}`, "ok"); noms(); }) }, icon("edit"), `Renommer ${num(n)}`)); };
  top(); fill(els.body, r.items.length ? h("div.ren", r.items.slice(0, 1500).map((x) => { const row = h("div.ren-r", h("button.check", { "aria-pressed": "true", "aria-label": "Renommer ce fichier", onclick: (e) => { off.has(x.id) ? off.delete(x.id) : off.add(x.id); e.currentTarget.setAttribute("aria-pressed", String(!off.has(x.id))); row.classList.toggle("off", off.has(x.id)); top(); } }, icon("check")), h("span.ren-a", { html: diff(x.from, x.to) }), icon("right"), h("input.txt", { value: x.to, spellcheck: "false", oninput: (e) => names.set(x.id, e.target.value) })); return row; })) : h("div.nothing.tall", icon("check"), h("p", "Rien à nettoyer dans cette liste.")));
}
/* Ce qui disparaît du nom est barré. */
function diff(a, b) { const keep = new Set(b.toLowerCase().split(/[^\p{L}\p{N}]+/u)); return a.split(/([^\p{L}\p{N}]+)/u).map((w) => (/^[\p{L}\p{N}]+$/u.test(w) && !keep.has(w.toLowerCase()) ? `<s>${esc(w)}</s>` : esc(w))).join(""); }

/* ------------------------------------------------------------------ statistiques */
function stats() {
  const lib = library(), ts = lib.length ? lib : all().filter((t) => !["error", "work", "wait", "video"].includes(t.st)), n = ts.length || 1; const count = (f) => { const m = new Map(); for (const t of ts) for (const k of [f(t)].flat()) if (k !== "" && k != null && k !== 0) m.set(k, (m.get(k) || 0) + 1); return m; };
  const sty = [...count((t) => t.genre || S.settings.unknown_genre)].sort((a, b) => b[1] - a[1]), art = [...count((t) => t.main)].sort((a, b) => b[1] - a[1] || cmpText(a[0], b[0])).slice(0, 12), bs = ts.map((t) => t.bpm).filter(Boolean).sort((a, b) => a - b), q = count((t) => t.q), cams = Object.fromEntries(count((t) => t.cam)), yr = count((t) => (+t.year > 1949 ? Math.floor(t.year / 5) * 5 : ""));
  head("Statistiques", lib.length ? "Le portrait de ta bibliothèque." : "Le portrait de la liste en cours.");
  const card = (t, ...k) => h("section.st-card", h("h3", t), ...k), bars = (rows, max, onclick) => h("div.st-bars", rows.map(([k, v, c], i) => h("button.st-bar", { "data-tip": `${k} : ${plural(v, "morceau", "morceaux")} (${Math.round((v / n) * 100)} %)`, onclick: () => onclick?.(k), style: { "--v": v / max, "--i": i } }, h("span", c && h("i.dot", { style: { "--c": c } }), k), h("i.st-t", h("i")), h("b.mono", num(v)))));
  const cols = (rows, lab) => { const max = Math.max(...rows.map((r) => r[1]), 1); return h("div.st-cols", rows.map(([k, v], i) => h("div.st-col", { "data-tip": `${lab(k)} : ${plural(v, "morceau", "morceaux")}`, style: { "--v": v / max, "--i": i } }, h("i"), h("small.mono", (rows.length <= 14 || i % Math.ceil(rows.length / 10) === 0) && String(k))))); };
  const step = bs.length && bs[bs.length - 1] - bs[0] > 70 ? 5 : 2, hist = new Map(); for (const b of bs) { const k = Math.floor(b / step) * step; hist.set(k, (hist.get(k) || 0) + 1); } const H = []; if (bs.length) for (let k = Math.floor(bs[0] / step) * step; k <= bs[bs.length - 1]; k += step) H.push([k, hist.get(k) || 0]);
  const E = Array.from({ length: 10 }, (_, i) => [i + 1, ts.filter((t) => t.energy === i + 1).length]), Y = [...yr].sort((a, b) => a[0] - b[0]), wheel = new Wheel((k) => bus.emit("goto", { page: "mixer", arg: { tab: "roue" } }));
  const big = (v, l) => h("div.st-n", h("b", v), h("span", l)), all_ = [...q.values()].reduce((a, b) => a + b, 0), Q = [["bonne", "Vraie bonne qualité", "good"], ["correcte", "Correcte", "ok"], ["gonflée", "Gonflée (faux 320)", "fake"], ["faible", "Faible", "fake"], ["abîmée", "Abîmée", "broken"]].filter(([k]) => q.get(k)), bag = (k) => bus.emit("goto", { page: "biblio", arg: { view: "styles", open: { kind: "genre", name: k } } });
  fill(els.body, h("div.stats", h("div.st-nums", big(num(ts.length), "morceaux"), big(hours(ts.reduce((a, t) => a + t.dur, 0)), "de musique"), big(num(count((t) => t.main).size), "artistes"), big(num(sty.length), "styles"), big(bs.length ? String(Math.round(bs[bs.length >> 1])) : "–", "BPM au milieu")),
    h("div.st-grid", h("div.st-side", card("Styles", bars(sty.slice(0, 16).map(([k, v]) => [k, v, styleColor(k)]), sty[0]?.[1] || 1, lib.length ? bag : null), sty.length > 16 && h("p.hint", `et ${plural(sty.length - 16, "autre style", "autres styles")}`)), card("Artistes les plus présents", bars(art, art[0]?.[1] || 1, lib.length ? (k) => bus.emit("goto", { page: "biblio", arg: { view: "artistes", open: { kind: "main", name: k } } }) : null))),
      h("div.st-side", card("Tempo", H.length ? cols(H, (k) => `${k} à ${k + step} BPM`) : h("p.hint", "Pas encore de tempo.")), card("Tonalités", h("div.st-wheel", wheel.el)), card("Énergie", cols(E, (k) => `Énergie ${k} sur 10`)), Y.length > 1 && card("Années", cols(Y, (k) => `${k} à ${k + 4}`)), all_ > 0 && card("Vraie qualité", h("div.st-q", Q.map(([k, , c]) => h("i", { class: "sq-" + c, style: { flex: q.get(k) }, "data-tip": `${plural(q.get(k), "morceau", "morceaux")}` }))), h("div.st-leg", Q.map(([k, l, c]) => h("span", h("i", { class: "sq-" + c }), l, h("b.mono", num(q.get(k)))))))))));
  wheel.set(cams, "");
}

/* ------------------------------------------------------------------ historique */
const HK = { corriger: "edit", ranger: "folder", doublons: "disc", renommer: "edit", reorganiser: "folder", convertir: "swap", mp3: "swap", reparer: "bolt", extended: "long", archiver: "archive", set: "list", export: "save", analyse: "wave" };
async function historique() {
  head("Historique", "Tout ce qui a été fait. Annuler une action annule aussi les plus récentes, dans l’ordre."); const { items } = await api("history").catch(() => ({ items: [] })); if (view !== "historique") return; let last = "";
  fill(els.body, items.length ? h("div.hist", items.map((e, i) => { const d = new Date(e.time * 1000).toLocaleDateString(LOC, { weekday: "long", day: "numeric", month: "long" }), ops = h("div.ops"), row = h("div.hs" + (e.undone ? ".undone" : ""), { style: { "--i": Math.min(i, 24) } }, h("span.tool-i", icon(HK[e.kind] || "clock")), h("button.grow.hs-t", { onclick: act(async () => { if (ops.childElementCount) return fill(ops); const r = await api("history.ops", { id: e.id }); fill(ops, r.ops.length ? r.ops.map((o) => h("span", o)) : h("span", "Aucun fichier modifié.")); }) }, h("b", e.text), h("small", [when(e.time), e.count > 0 && plural(e.count, "fichier"), e.undone && "annulé"].filter(Boolean).join(" · "))), e.undoable && h("button.btn.small", { onclick: act(async () => { const more = items.slice(0, i).filter((x) => x.undoable).length; if (await confirm("Annuler cette action ?", [e.effect, more ? `${plural(more, "action plus récente sera", "actions plus récentes seront")} aussi annulée${more > 1 ? "s" : ""}.` : ""].filter(Boolean), "Annuler l’action")) { release(); await api("undo", { id: e.id }); } }) }, icon("undo"), lang === "fr" ? "Annuler" : "Défaire")); const out = [d !== last && h("h3.sect.hs-d", d), row, ops]; last = d; return out; })) : h("div.nothing.tall", icon("clock"), h("p", "Rien pour l’instant.")));
}

/* ------------------------------------------------------------------ synchro */
async function synchro() {
  head("Synchro entre tes PC", "Un dossier partagé (OneDrive, Google Drive, clé USB…) suffit : pas de compte, pas de serveur."); const info = await api("sync.places").catch(() => ({ places: [], last: 0, pc: "" })); if (view !== "synchro") return;
  const out = h("div.sy-out"), dir = S.settings.sync_dir, setDir = async (p) => { await set({ sync_dir: p }); synchro(); }, name = h("input.txt", { value: S.settings.pc_name || info.pc, onchange: () => set({ pc_name: name.value.trim() }) });
  const go_ = act(async (e) => { const b = e.currentTarget; b.disabled = true; try { const r = await api("sync"); const g = r.recu, got = [g.marques && plural(g.marques, "note ou étiquette", "notes et étiquettes"), g.corrections && plural(g.corrections, "correction de style", "corrections de style"), g.playlists && plural(g.playlists, "playlist"), g.regles && plural(g.regles, "règle"), g.reglages.length && plural(g.reglages.length, "réglage")].filter(Boolean); fill(out, h("p.okc.sy-ok", icon("check"), got.length ? `Reçu : ${got.join(", ")}.` : "Tout est à jour."), h("div.sy-pcs", [{ nom: r.pc, t: r.t, me: true }, ...r.autres].map((x) => h("div.sy-pc", icon("grid"), h("b", x.nom), h("small", x.me ? "ce PC" : x.t ? when(x.t) : ""))))); if (!r.autres.length) out.append(h("p.hint", "Fais la même chose sur ton autre PC avec le même dossier : ils se retrouveront tout seuls.")); } finally { b.disabled = false; } });
  fill(els.body, h("div.sy", h("section.st-card", h("h3", "1. Le dossier partagé"), dir ? h("div.line", h("span.sy-dir", icon("folder"), dir), h("div.row", h("button.btn.small", { onclick: (e) => pickFolder(e.currentTarget, { title: "Dossier partagé", value: dir, onpick: setDir }) }, "Changer"), h("button.btn.small.ghost", { onclick: () => setDir("") }, "Arrêter"))) : h("div.row.wrap", info.places.map((p) => h("button.btn", { "data-tip": p.dossier, onclick: () => setDir(p.dossier) }, icon("folder"), p.nom)), h("button.btn" + (info.places.length ? "" : ".primary"), { onclick: (e) => pickFolder(e.currentTarget, { title: "Dossier partagé entre tes PC", value: "", onpick: setDir }) }, icon("folder"), info.places.length ? "Un autre dossier…" : "Choisir un dossier")), h("label.f", h("span", "Nom de ce PC"), name)),
    h("section.st-card" + (dir ? "" : ".off"), h("h3", "2. C’est parti"), h("button.btn.primary", { disabled: !dir, onclick: go_ }, icon("sync"), "Synchroniser maintenant"), out, h("p.hint", info.last ? `Dernière synchro ${when(info.last)}. ` : "", "Ensuite ça se fait tout seul à l’ouverture et à la fermeture.")),
    h("section.st-card.sy-what", h("h3", "Ce qui voyage"), h("ul", ["Tes étoiles et tes étiquettes", "Tes corrections de style", "Tes playlists intelligentes", "Tes règles de rangement", "Tes réglages (sauf les dossiers)"].map((x) => h("li", icon("check"), x))), h("h3", "Ce qui reste ici"), h("ul.no", ["Les fichiers de musique", "Tes clés d’accès (Last.fm, Discogs…)"].map((x) => h("li", icon("x"), x))))));
}

/* ------------------------------------------------------------------ journal */
let logBox = null;
const line = (e) => { if (!logBox?.isConnected) return; const near = els.body.scrollHeight - els.body.scrollTop - els.body.clientHeight < 80; logBox.append(row(e)); if (near) els.body.scrollTop = 1e9; };
const row = (e) => h("p" + (/^⚠|erreur/i.test(e.m || "") ? ".warnc" : ""), h("span.mono.dim", new Date(e.t * 1000).toLocaleTimeString(LOC)), h("span", e.m || ""));
function journal() { head("Journal", "Ce que MusicSorter a fait depuis l’ouverture.", h("button.btn.small", { onclick: act(() => api("open", { folder: "data" })) }, icon("folder"), "Dossier des réglages"), h("button.btn.small", { onclick: act(async () => { await navigator.clipboard.writeText(S.logs.map((e) => e.m).join("\n")); toast("Journal copié", "ok"); }) }, icon("list"), "Copier")); logBox = h("div.log", S.logs.length ? S.logs.map(row) : h("p.dim", "Rien à signaler.")); fill(els.body, logBox); els.body.scrollTop = 1e9; }

const VIEWS = { doublons, packs, longues, tonalites: () => tonalites({ head, body: els.body, open: () => view === "tonalites" && S.page === "outils", live: (f) => { live = f; }, working }), bords: edges, manque: () => manque(head, els.body), ambiances: (soft) => ambiances(head, els.body, soft), inverses, restyle, noms, stats, historique, synchro, journal, oublies: () => oublies.oublies(head, els.body), oreille: () => ear.oreille(head, els.body), concerts: () => dates.concerts(head, els.body), sets: (id) => sets.sets(head, els.body, typeof id === "string" ? id : ""), eclair: (arg) => flash.eclair(head, els.body, arg), convertir: (arg) => conv.convertir(head, els.body, arg), autres: () => dj.autres(head, els.body), club: () => loud.testClub(head, els.body), listes: () => listes.listes(head, els.body), sauvegarde: () => copie.sauvegarde(head, els.body), quoi: () => what.quoi(head, els.body), tracklist: (arg) => tl.tracklist(head, els.body, arg) };
export { $, $$, clamp, byStyle, styleTag, track, toggle, animated };
