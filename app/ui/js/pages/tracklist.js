/* « Tracklist d'un mix » : les morceaux d'un mix, d'un set ou d'une vidéo, et leur minute. D'abord avec ta musique ; le reste en ligne, si tu le demandes. */
import { $, $$, h, fill, icon, api, act, bus, num, plural, time, clamp, menu, confirm, dialog, toast, calmly, tr, hold } from "../lib.js";
import { S, track, styleColor } from "../store.js";
import { cover, remote, keyPill, trackMenu, shopMenu } from "../parts.js";
import { play, playUrl, P, toggle as playPause, close, preview, previewing } from "../player.js";
import { fetchWave, drawWave, sharp } from "../wave.js";
import { learning } from "./quoi.js";
import { stamp } from "./sets.js";

let head = () => {}, body = null, cur = null, all = [], run = null, info = {}, edit = null, wave = null, ro = null;
const here = () => !!body?.isConnected && S.page === "outils" && !!$(".tk", body), busy = () => S.jobs.get("tracklist"), seeking = () => S.jobs.get("enligne"), goto = (view) => bus.emit("goto", { page: "outils", arg: { view } });
const mine = (x) => P.kind === "lu" && P.id === x?.id, colour = (r) => { const c = styleColor(track(r.uid)?.genre || ""); return track(r.uid) && /^#/.test(c) ? c : "#97a1ab"; }, one = (r) => (r.artist ? `${r.artist} – ` : "") + r.title;
const SOUND = /\.(mp3|wav|flac|m4a|aac|aiff?|ogg|opus|wma|mp4|m4v|mov|mkv|webm|avi|3gp|mpe?g|ts)$/i;
export const takes = (p) => SOUND.test(p);

export async function tracklist(hd, bd, arg) {
  head = hd; body = bd; edit = null; cur = null; ready();
  if (arg?.path || arg?.uid) return start(arg.path || "", false, arg.uid || 0); const id = typeof arg === "string" ? arg : arg?.id; if (id) return open(id); await home();
}
const ready = () => api("hear.ready", {}, { quiet: true }).then((d) => { info = d; if (here() && cur && edit == null) detail(); }).catch(() => {});
const start = act(async (path, again, uid = 0) => { let r; try { r = await api("tl.start", { path, again: !!again, uid }); } catch (e) { if (!cur) home(); throw e; } if (r.old) { await open(r.id); return toast("Ce mix a déjà sa tracklist : la voici.", "info", { action: () => start(path, true, uid), label: "Chercher à nouveau" }); } run = { id: r.id, n: 0 }; cur = null; home(); });
const open = act(async (id) => { const x = await api("tl", { id }); if (cur?.id !== id) { wave = null; if (x.here) fetchWave(`/onde/lu/${id}`).then((w) => { if (cur?.id === id) { wave = w; paint(); } }); } cur = x; run = null; detail(); });
const reopen = act(async () => { if (!cur) return; const x = await api("tl", { id: cur.id }, { quiet: true }); if (cur?.id === x.id) { cur = x; detail(); } });

/* ------------------------------------------------------------------ l'écouter, dans le lecteur du bas */
function listen(x, from = 0) {
  if (!x.here) return toast("Le fichier de ce mix n’est plus à sa place.", "error"); if (mine(x) && !from) return playPause(); const first = track(x.rows.find((r) => r.uid)?.uid);
  playUrl({ kind: "lu", id: x.id, src: `/lu/${x.id}`, wave: `/onde/lu/${x.id}`, dur: x.d, title: x.title, artist: [...new Set(x.rows.map((r) => r.artist.split(",")[0]).filter(Boolean))].slice(0, 5).join(", "), at: from, cover: first?.cv ? `/cover/${first.uid}?s=256&v=${first.cv}` : "",
    parts: x.rows.length ? x.rows.map((r) => ({ start: r.s, uid: r.uid, title: r.title, artist: r.artist })) : null, cues: x.rows.filter((r) => r.s > 1).map((r) => ({ kind: "rb", pos: r.s, name: one(r), color: colour(r) })) });
}
const going = (x) => mine(x) && P.playing;
const button = (x, big) => h("button.se-play" + (big ? ".big" : "") + (going(x) ? ".on" : ""), { "data-lu": x.id, "aria-label": "Écouter ce mix", "data-tip": x.here ? "Écouter ce mix" : "Le fichier n’est plus à sa place", disabled: !x.here, onclick: act(async (e) => { e.stopPropagation(); const full = x.rows ? x : await api("tl", { id: x.id }); hold(full); listen(full); }) }, icon(going(x) ? "pause" : "play"));
bus.on("playstate", () => $$("[data-lu]").forEach((b) => { const on = P.kind === "lu" && P.id === b.dataset.lu && P.playing; fill(b, icon(on ? "pause" : "play")); b.classList.toggle("on", on); }));
let lit = null;
bus.on("time", () => { if (!cur || !here()) return; const on = mine(cur), b = $(".tk-at", body); if (b) { b.hidden = !on; if (on) b.style.left = `${clamp(P.pos / (cur.d || 1), 0, 1) * 100}%`; } const r = on ? [...$$(".tk-i[data-s]", body)].reduce((a, e) => (+e.dataset.s <= P.pos + 0.05 ? e : a), null) : null; if (r !== lit) { lit?.classList.remove("now"); r?.classList.add("now"); lit = r; } });

/* ------------------------------------------------------------------ choisir un mix, et ceux déjà faits */
async function home() {
  cur = null; wave = null; head("Tracklist d’un mix", "Un mix, un set ou une vidéo : je retrouve les morceaux, et leur minute.", h("button.btn.small", { onclick: () => goto("quoi") }, icon("mic"), "C’est quoi ce morceau ?"));
  const d = await api("tls", {}, { quiet: true }).catch(() => ({ items: [] })); if (cur || !body) return; all = d.items; list();
}
function list() {
  const go = run || busy(); fill(body, h("div.tk", go ? h("div.m3-run.tk-run", h("b.mono"), h("p"), h("i.m3-bar"), h("button.btn", { onclick: act(async () => { await api("stop", { job: "tracklist" }); }) }, "Arrêter")) : chooser(), learning(), all.length > 0 && h("h3.sect", "Tes tracklists"), all.length > 0 && h("div.cc-l", all.map(card)))); if (go) progress(busy());
}
const chooser = () => h("button.tk-new", { onclick: act(async () => { const { paths } = await api("pick", { kind: "mix", title: "Quel mix ?" }); if (paths[0]) start(paths[0]); }) }, h("span.tk-disc", icon("cues")), h("span.grow", h("b", "Choisis un mix, ou lâche-le ici"), h("small", "MP3, WAV, FLAC ou vidéo. Même un set filmé au téléphone : je cherche malgré le bruit.")), icon("right", "go-i"));
function progress(j) {
  const b = $(".tk-run", body); if (!b) return; b.style.setProperty("--p", j?.total ? j.done / j.total : 0); const n = run?.n || 0; $("b", b).textContent = n ? plural(n, "morceau trouvé", "morceaux trouvés") : j ? `${Math.round((100 * (j.done || 0)) / (j.total || 100))} %` : "…"; $("p", b).textContent = tr(j && !/«/.test(j.label) ? j.label : "Je lis le mix");
}
function card(x) {
  const C = x.covers.map((u) => track(u)).filter(Boolean), c = styleColor(C[0]?.genre || "");
  return h("article.cc.se", { role: "button", tabindex: "0", style: { "--c": c }, onclick: () => open(x.id), onkeydown: (e) => { if (e.key === "Enter" && e.target === e.currentTarget) open(x.id); } }, button(x), h("div.se-c", { style: { "--n": C.length } }, C.length ? C.map((t) => cover(t, 3)) : h("span.tk-none", icon("cues"))),
    h("div.cc-t", h("b", x.title), h("span", [plural(x.n, "morceau", "morceaux"), x.gaps.length && plural(x.gaps.length, "passage sans nom", "passages sans nom")].filter(Boolean).join(" · "))), h("span.mono.dim", stamp(x.d)), icon("right", "go-i"));
}

/* ------------------------------------------------------------------ une tracklist */
const save = act(async (kind) => { const r = await api("tl.save", { id: cur.id, kind }); toast(kind === "cue" ? "Feuille CUE enregistrée" : "Fichier texte enregistré", "ok", { action: () => api("open", { path: r.path }), label: "Montrer" }); });
function detail() {
  const x = cur, own = x.rows.filter((r) => r.uid), gaps = x.gaps, st = $(".tk-d", body) ? body.scrollTop : 0, asked = seeking();
  head(x.title, [stamp(x.d), plural(x.n, "morceau", "morceaux"), gaps.length && plural(gaps.length, "passage sans nom", "passages sans nom")].filter(Boolean).join(" · "), h("button.btn.small", { onclick: home }, icon("left"), "Tes tracklists"), h("button.btn.small", { disabled: !x.n, onclick: act(async () => { await navigator.clipboard.writeText((await api("tl.text", { id: x.id })).text); toast("Tracklist copiée", "ok"); }) }, icon("list"), "Copier la tracklist"),
    h("button.ico", { "aria-label": "Plus", onclick: (e) => menu(e.currentTarget, [{ label: "Renommer", icon: "edit", onclick: rename }, { label: "En faire une playlist", icon: "save", disabled: !own.length, onclick: act(async () => { const r = await api("set.save", { uids: [...new Set(own.map((y) => y.uid))], name: x.title }); toast(`Playlist enregistrée : ${plural(own.length, "morceau", "morceaux")}, dans l’ordre`, "ok", { action: () => api("open", { path: r.path }), label: "Montrer" }); }) }, { label: "Ouvrir dans le Mixer", icon: "wheel", disabled: own.length < 2, onclick: () => bus.emit("goto", { page: "mixer", arg: { uids: own.map((y) => y.uid), name: x.title } }) }, { sep: 1 }, { label: "Enregistrer en fichier texte", icon: "list", disabled: !x.n, onclick: () => save("txt") }, { label: "Enregistrer une feuille CUE", icon: "cut", disabled: !x.n, onclick: () => save("cue") }, { label: "Montrer le mix", icon: "folder", disabled: !x.here, onclick: act(() => api("open", { path: x.path })) }, { label: "Chercher à nouveau", icon: "sync", disabled: !x.here, onclick: () => start(x.path, true) }, { sep: 1 }, { label: "Oublier cette tracklist", icon: "trash", danger: true, onclick: forget }], { align: "end" }) }, icon("dots")));
  const tries = (x.tries || []).reduce((a, n) => a + n, 0), many = gaps.length > 1, lack = many ? `${num(gaps.length)} passages ne sont pas dans ta musique` : "Un passage n’est pas dans ta musique", help = gaps.length > 0 && (info.online ? h("div.tk-ask", icon("search"), h("div.grow", h("b", lack), h("small", many ? "Je peux les chercher en ligne : j’envoie 12 secondes de chacun à AudD." : "Je peux le chercher en ligne : j’envoie 12 secondes à AudD.")), h("button.btn.small" + (asked ? "" : ".primary"), { disabled: !!asked || !x.here, onclick: () => online() }, asked ? h("i.spin") : icon("search"), asked ? "Je cherche…" : `Chercher en ligne (${plural(tries, "essai", "essais")})`)) : info.n != null && h("div.tk-ask", icon("search"), h("div.grow", h("b", lack), h("small", info.key ? info.why || "AudD ne répond pas pour l’instant." : many ? "Écris leur nom si tu le connais. Avec une clé AudD (300 essais gratuits, puis payant), je les cherche en ligne." : "Écris son nom si tu le connais. Avec une clé AudD (300 essais gratuits, puis payant), je le cherche en ligne.")), !info.key && h("button.btn.small", { onclick: () => bus.emit("goto", { page: "reglages", arg: { tab: "internet" } }) }, "Ajouter ma clé")));
  const late = x.less > 0 && h("div.tk-ask", icon("ear"), h("div.grow", h("b", "Je ne connaissais pas encore toute ta musique"), h("small", `${plural(x.less, "morceau restait", "morceaux restaient")} à apprendre quand j’ai cherché.`)), h("button.btn.small", { disabled: !x.here || S.jobs.has("annuaire"), onclick: () => start(x.path, true) }, icon("sync"), "Chercher à nouveau"));
  const L = [...x.rows.map((r) => ({ ...r })), ...gaps.map(([a, b], k) => ({ s: a, e: b, gap: k }))].sort((a, b) => a.s - b.s);
  fill(body, h("div.tk.tk-d", h("div.tk-top", button(x, true), h("div.tk-wave", h("canvas"), L.map((r) => h("button.tk-seg" + (r.gap != null ? ".none" : ""), { style: { left: `${(r.s / x.d) * 100}%`, width: `${((r.e - r.s) / x.d) * 100}%`, "--c": r.gap != null ? "" : colour(r) }, "aria-label": r.gap != null ? "Passage sans nom" : one(r), "data-tip": r.gap != null ? "Passage sans nom" : one(r), onclick: () => listen(x, r.s || 0.01) })), h("i.tk-at", { hidden: true }))), late, learning(), help, h("div.tk-l", L.map((r) => (r.gap != null ? gap(x, r, asked) : row(x, r))))));
  lit = null; ro?.disconnect(); ro = new ResizeObserver(calmly(paint, 120)); ro.observe($(".tk-wave", body)); paint(); body.scrollTop = st; const i = $(".tk-edit", body); if (i) { i.focus(); i.select(); }
}
function paint() { const c = $(".tk-wave canvas", body); if (!c || !wave || !c.clientWidth) return; const [x, W, H, d] = sharp(c); drawWave(x, wave, W, H, { bar: Math.max(1, Math.round(1.5 * d)), gap: Math.max(1, Math.round(0.75 * d)) }); }
const times = (x, r) => h("button.mono.se-t", { disabled: !x.here, "data-tip": x.here ? "Écouter le mix à partir d’ici" : "", onclick: () => listen(x, r.s || 0.01) }, stamp(r.s));
function row(x, r) {
  const t = track(r.uid), s = Math.round((r.speed - 1) * 1000) / 10, hear = () => (t ? play(t.uid, { at: 0, queue: x.rows.filter((y) => y.uid).map((y) => y.uid) }) : preview(r.preview, undefined, { title: r.title, artist: r.artist, cover: r.cover, dur: r.dur, source: "Deezer", link: r.link }));
  return h("div.tk-i", { "data-s": r.s, style: { "--c": colour(r) } }, times(x, r), h("button.res-art", { "aria-label": "Écouter le morceau", disabled: !t && !r.preview, onclick: hear }, t ? cover(t, 2.5) : r.cover ? h("img", { src: remote(r.cover), alt: "", loading: "lazy", onerror: (e) => e.target.remove() }) : icon("music"), (t || r.preview) && h("span.pl", { "data-p": t ? "" : r.preview }, icon(!t && r.preview && previewing() === r.preview ? "pause" : "play"))),
    edit === r.s ? field(x, r) : h("div.names", h("b", r.title), h("small", r.artist)), edit === r.s ? null : h("div.tk-m", !r.sure && h("span.chip.warnc", { "data-tip": "Le son est trop brouillé pour en être sûr. Écoute, puis corrige si besoin." }, "Peut-être"), !t && h("button.btn.small", { onclick: (e) => shopMenu(e.currentTarget, `${r.artist} ${r.title}`, r.link) }, "Où le trouver")),
    h("span.mono.dim", t?.bpm ? String(Math.round(t.bpm)) : ""), t ? keyPill(t.cam, t.key, t) : h("span"), h("span.mono.dim", { "data-tip": Math.abs(s) >= 0.1 && t ? "Vitesse dans le mix, par rapport à ton fichier" : "" }, t && Math.abs(s) >= 0.1 ? `${s > 0 ? "+" : "−"}${num(Math.abs(s))} %` : ""), h("span.mono.dim", time(r.e - r.s)),
    h("button.ico.small", { "aria-label": "Plus", onclick: (e) => { const a = e.currentTarget, at = mine(x) ? P.pos : 0; menu(a, [{ label: "Corriger le nom", icon: "edit", onclick: () => { edit = r.s; detail(); } }, { label: at ? `Le faire commencer à ${stamp(at)}` : "Le faire commencer ici (en écoutant)", icon: "cut", disabled: !at || at >= r.e - 1, onclick: act(async () => { cur = await api("tl.edit", { id: x.id, start: [r.s, at] }); detail(); }) }, { label: "Ce n’est pas ce morceau", icon: "x", onclick: act(async () => { cur = await api("tl.edit", { id: x.id, drop: r.s }); detail(); }) }, t && { sep: 1 }, t && { label: "Plus d’actions…", icon: "dots", onclick: () => setTimeout(() => trackMenu(a, [t.uid]), 160) }].filter(Boolean), { align: "end" }); } }, icon("dots")));
}
/* Un passage que je ne reconnais pas : l'écouter, l'écrire soi-même, ou le demander en ligne. */
function gap(x, r, asked) {
  return h("div.tk-i.gap", { "data-s": r.s }, times(x, r), h("span.tk-q", "?"), edit === r.s ? field(x, r) : h("div.names", h("b", "Passage sans nom"), h("small", "Pas dans ta musique, ou trop mélangé")), edit === r.s ? null : h("div.tk-m", h("button.btn.small", { onclick: () => { edit = r.s; if (x.here && !(mine(x) && P.playing && P.pos >= r.s && P.pos <= r.e)) listen(x, r.s || 0.01); detail(); } }, icon("edit"), "Écrire son nom"), info.online && h("button.btn.small", { disabled: !!asked || !x.here, "data-tip": `${plural(x.tries[r.gap], "essai", "essais")} de ta clé AudD`, onclick: () => online(r.s) }, asked ? h("i.spin") : icon("search"), "En ligne")), h("span"), h("span"), h("span"), h("span.mono.dim", time(r.e - r.s)), h("span"));
}
function field(x, r) {
  const done = () => { edit = null; detail(); }, i = h("input.txt.tk-edit", { value: r.title ? (r.artist ? `${r.artist} - ${r.title}` : r.title) : "", placeholder: "Artiste - Titre", maxlength: 200, "aria-label": "Nom du morceau", spellcheck: "false", onkeydown: (e) => { e.stopPropagation(); if (e.key === "Enter") ok(); if (e.key === "Escape") done(); } });
  const ok = act(async () => { if (!i.value.trim()) return done(); cur = await api("tl.name", { id: x.id, s: r.s, e: r.e, text: i.value }); done(); const n = await api("tl.cover", { id: x.id }, { quiet: true }).catch(() => ({ n: 0 })); if (n.n && cur?.id === x.id && edit == null) reopen(); }); return h("div.tk-f", i, h("button.btn.small.primary", { onclick: ok }, "OK"), h("button.ico.small", { "aria-label": "Annuler", onclick: done }, icon("x")));
}
const online = act(async (s) => { await api("tl.online", { id: cur.id, ...(s == null ? {} : { s }) }); });
function rename() { const i = h("input.txt", { value: cur.title, maxlength: 120, autofocus: true, "aria-label": "Nom de la tracklist" }); dialog({ title: "Renommer cette tracklist", sub: "Le fichier du mix garde son nom.", cls: "small", body: i, actions: [{ label: "Annuler" }, { label: "Renommer", primary: true, onclick: act(async () => { cur = await api("tl.edit", { id: cur.id, name: i.value }); detail(); }) }] }); setTimeout(() => i.select(), 40); }
const forget = act(async () => { if (!(await confirm("Oublier cette tracklist ?", "Ton mix et tes morceaux ne bougent pas.", "Oublier"))) return; if (mine(cur)) close(); await api("tl.delete", { id: cur.id }); home(); });

/* ------------------------------------------------------------------ ce qui arrive du moteur */
export const live = () => {
  bus.on("tl", (e) => {
    if (run && e.id === run.id && !e.done) { run.n = e.n; if (here() && !cur) progress(busy()); return; }
    if (cur?.id === e.id && here()) return reopen(); if (!e.done || !(run?.id === e.id)) return; run = null; if (here() && !cur) return open(e.id);
    toast(`Tracklist prête : ${plural(e.n, "morceau trouvé", "morceaux trouvés")}`, "ok", { action: () => bus.emit("goto", { page: "outils", arg: { view: "tracklist", id: e.id } }), label: "Voir" });
  });
  bus.on("job", (j) => { if (j.id === "enligne" && cur && here() && edit == null) return j.state !== "run" ? ready() : $(".tk-ask .spin", body) ? undefined : detail(); if (j.id !== "tracklist") return; if (j.state !== "run" && run) setTimeout(() => { if (run) { run = null; if (here() && !cur) home(); } }, 300); if (here() && !cur) j.state === "run" && $(".tk-run", body) ? progress(j) : j.state === "run" && list(); });
  bus.on("preview", () => { if (here()) $$(".tk-i .pl, .qm .pl", body).forEach((e) => { if (e.dataset.p) fill(e, icon(previewing() === e.dataset.p ? "pause" : "play")); }); });
  bus.on("library", calmly(() => { if (cur && here() && edit == null) reopen(); }, 600));
};
