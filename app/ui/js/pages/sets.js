/* « Mes sets » : ce que tu as joué sur les platines, à quelle heure, et tes mix enregistrés. */
import { $, $$, h, fill, icon, api, act, bus, num, plural, time, hours, menu, confirm, dialog, toast, calmly, tr, hold, LOC } from "../lib.js";
import { S, track, styleColor } from "../store.js";
import { cover, keyPill, trackMenu } from "../parts.js";
import { play, playUrl, P, toggle as playPause, close } from "../player.js";

let head = () => {}, body = null, cur = null, all = null;
const at = (t) => new Date(t * 1000), hm = (t) => at(t).toLocaleTimeString(LOC, { hour: "2-digit", minute: "2-digit" }), F = (t, o) => at(t).toLocaleDateString(LOC, o).replace(".", ""), mo = (n) => `${num(Math.max(1, Math.round(n / 1048576)))} ${tr("Mo")}`;
/* Sans nom choisi : sa date. */
export const named = (x) => x.title || cap(F(x.t, { weekday: "long", day: "numeric", month: "long", ...(at(x.t).getFullYear() === new Date().getFullYear() ? {} : { year: "numeric" }) }));
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1), lines = (x, r) => (r ? r.rows.map((y) => `${stamp(y.at)} ${x.items[y.i].artist} - ${x.items[y.i].title}`) : x.items.map((i, k) => `${k + 1}. ${i.artist} - ${i.title}`)).join("\n");
/* L'heure dans un mix, comme YouTube et SoundCloud la lisent. */
export const stamp = (s) => { s = Math.floor(s); const m = Math.floor(s / 60); return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}` : `${m}:${String(s % 60).padStart(2, "0")}`; };
const copy = act(async (x, r) => { await navigator.clipboard.writeText(lines(x, r)); toast("Tracklist copiée", "ok"); }), show = act((r) => api("open", { path: r.path }));
const facts = (x) => [hours(x.u - x.t), plural(x.n, "morceau", "morceaux"), x.bpm.length && (Math.round(x.bpm[0]) === Math.round(x.bpm[1]) ? `${Math.round(x.bpm[0])} BPM` : `${Math.round(x.bpm[0])} à ${Math.round(x.bpm[1])} BPM`)].filter(Boolean).join(" · ");

/* ------------------------------------------------------------------ écouter un mix, dans le lecteur du bas */
export function listen(x, r, from = 0) {
  if (!r.size) return toast("Le fichier de ce mix n’est plus à sa place.", "error"); if (P.kind === "set" && P.id === r.id && !from) return playPause(); const C = (i) => { const c = styleColor(track(i.uid)?.genre || i.g); return /^#/.test(c) ? c : "#ff7a1a"; }, first = r.rows[0] && track(x.items[r.rows[0].i].uid);
  playUrl({ kind: "set", id: r.id, src: `/set/${r.id}.mp3`, wave: `/onde/set/${r.id}`, dur: r.d, title: x.title || r.file, artist: [...new Set(r.rows.map((y) => x.items[y.i].artist.split(",")[0]))].slice(0, 5).join(", "), at: from, cover: first?.cv ? `/cover/${first.uid}?s=256&v=${first.cv}` : "",
    parts: r.rows.map((y) => ({ start: y.at, uid: x.items[y.i].uid, title: x.items[y.i].title, artist: x.items[y.i].artist })), cues: r.rows.slice(1).map((y) => ({ kind: "rb", pos: y.at, name: `${x.items[y.i].artist} – ${x.items[y.i].title}`, color: C(x.items[y.i]) })) });
}
const going = (r) => P.kind === "set" && P.id === r.id && P.playing;
bus.on("playstate", () => $$("[data-rec]").forEach((b) => { const on = P.kind === "set" && P.id === b.dataset.rec && P.playing; fill(b, icon(on ? "pause" : "play")); b.classList.toggle("on", on); }));
const button = (x, r, big) => h("button.se-play" + (big ? ".big" : "") + (going(r) ? ".on" : ""), { "data-rec": r.id, "aria-label": "Écouter ce mix", "data-tip": r.size ? "Écouter ce mix" : "Le fichier n’est plus à sa place", disabled: !r.size, onclick: act(async (e) => { e.stopPropagation(); const full = r.rows ? x : await api("sets.one", { id: x.id }); hold(full); listen(full, full.recs.find((y) => y.id === r.id)); }) }, icon(going(r) ? "pause" : "play"));

/* ------------------------------------------------------------------ la liste */
export async function sets(hd, bd, id = "") { head = hd; body = bd; if (id) return open(id); cur = null; await home(); }
const open = act(async (id) => { cur = await api("sets.one", { id }); detail(); });
async function home() {
  cur = null; head("Mes sets", "Ce que tu as joué sur les platines, à quelle heure, et tes mix enregistrés."); all = await api("sets", {}, { quiet: true }).catch(() => ({ items: [] })); if (cur || !body) return; list();
}
function list() {
  const L = all.items, months = new Map(); for (const x of L) { const k = F(x.t, { month: "long", year: "numeric" }); (months.get(k) || months.set(k, []).get(k)).push(x); } const mixes = L.reduce((a, x) => a + x.recs.length, 0), played = L.reduce((a, x) => a + x.u - x.t, 0);
  head("Mes sets", L.length ? [plural(L.length, "set"), `${hours(played)} sur les platines`, mixes && plural(mixes, "enregistrement")].filter(Boolean).join(" · ") : "Ce que tu as joué sur les platines, à quelle heure, et tes mix enregistrés.", h("button.btn.small", { onclick: () => bus.emit("goto", { page: "platines" }) }, icon("decks"), "Platines"));
  if (!L.length) return fill(body, h("div.nothing.tall", icon("decks"), h("p", "Joue deux morceaux sur les platines : ton set s’écrit ici tout seul. Le bouton REC, en haut des platines, l’enregistre en MP3."), h("button.btn.primary", { onclick: () => bus.emit("goto", { page: "platines" }) }, "Ouvrir les platines")));
  fill(body, all.fav && h("button.se-fav", { disabled: !all.fav.uid, onclick: () => play(all.fav.uid) }, all.fav.uid ? cover(track(all.fav.uid), 3) : icon("star"), h("span.names", h("small", "Le plus joué dans tes sets"), h("b", all.fav.title), h("small", all.fav.artist)), h("span.grow"), h("b.mono", String(all.fav.n)), h("small", "sets")), [...months].map(([k, xs]) => [h("h3.sect", k), h("div.cc-l", xs.map(card))]));
}
function card(x) {
  const C = x.covers.map((u) => track(u)).filter(Boolean);
  return h("article.cc.se", { role: "button", tabindex: "0", style: { "--c": styleColor(x.styles[0]) }, onclick: () => open(x.id), onkeydown: (e) => { if (e.key === "Enter" && e.target === e.currentTarget) open(x.id); } }, h("div.cc-d", h("small", F(x.t, { weekday: "short" })), h("b.mono", String(at(x.t).getDate())), h("small", hm(x.t))), h("div.se-c", { style: { "--n": C.length } }, C.map((t) => cover(t, 3))),
    h("div.cc-t", h("b", x.title || `Set de ${hm(x.t)}`), h("span", facts(x)), x.styles.length > 0 && h("div.se-s", x.styles.map((g) => h("span.style-tag", { style: { "--c": styleColor(g) } }, h("i"), g)))), x.recs.length > 0 && h("div.se-r", x.recs.slice(0, 2).map((r) => h("div", button(x, r), h("span.mono", stamp(r.d))))), icon("right", "go-i"));
}

/* ------------------------------------------------------------------ un set */
function detail() {
  const x = cur, mine = x.items.filter((i) => i.uid), R = x.recs[0], when = (i, k) => { const r = x.recs.find((y) => y.rows.some((z) => z.i === k)), z = r?.rows.find((y) => y.i === k); return z ? { r, at: z.at } : null; };
  head(named(x), [`${hm(x.t)} → ${hm(x.u)}`, facts(x)].join(" · "), h("button.btn.small", { onclick: home }, icon("left"), "Mes sets"), h("button.btn.small", { onclick: (e) => (x.recs.length > 1 ? menu(e.currentTarget, x.recs.map((r) => ({ label: `${r.file} (${stamp(r.d)})`, icon: "list", onclick: () => copy(x, r) }))) : copy(x, R)) }, icon("list"), "Copier la tracklist"),
    h("button.ico", { "aria-label": "Plus", onclick: (e) => menu(e.currentTarget, [{ label: "Renommer", icon: "edit", onclick: () => rename(x) }, { label: "En faire une playlist", icon: "save", disabled: !mine.length, onclick: act(async () => { const r = await api("set.save", { uids: mine.map((i) => i.uid), name: named(x) }); toast(`Playlist enregistrée : ${plural(mine.length, "morceau", "morceaux")}, dans l’ordre`, "ok", { action: () => api("open", { path: r.path }), label: "Montrer" }); }) }, { label: "Ouvrir dans le Mixer", icon: "wheel", disabled: mine.length < 2, onclick: () => bus.emit("goto", { page: "mixer", arg: { uids: mine.map((i) => i.uid), name: named(x) } }) }, { sep: 1 }, { label: "Oublier ce set", icon: "trash", danger: true, onclick: () => forget(x) }], { align: "end" }) }, icon("dots")));
  const st = $(".se-d", body) ? body.scrollTop : 0;
  fill(body, h("div.se-d", x.recs.map((r) => h("div.se-rec", button(x, r, true), h("div.names", h("b", r.file), h("small", r.size ? `${stamp(r.d)} · ${mo(r.size)} · ${plural(r.rows.length, "morceau", "morceaux")}` : "Le fichier n’est plus à sa place.")), h("span.grow"), h("button.btn.small", { disabled: !r.size, onclick: () => show(r) }, icon("folder"), "Montrer le fichier"), h("button.ico.small", { "aria-label": "Supprimer cet enregistrement", "data-tip": "Supprimer cet enregistrement", onclick: act(async () => { if (!(await confirm("Supprimer cet enregistrement ?", [`« ${r.file}.mp3 » est effacé pour de bon.`, "Le set reste dans ton historique."], "Supprimer", { danger: true }))) return; if (P.kind === "set" && P.id === r.id) close(); await api("sets.delete", { id: x.id, rec: r.id, files: true }); reopen(); }) }, icon("trash")))),
    x.items.map((i, k) => { const t = track(i.uid), w = when(i, k); return h("div.se-i" + (t ? "" : ".lost"), { style: { "--c": styleColor(t?.genre || i.g) } }, h("button.mono.se-t", { disabled: !w, "data-tip": w ? "Écouter le mix à partir d’ici" : "", onclick: () => listen(x, w.r, w.at) }, w ? stamp(w.at) : hm(i.t)), h("button.res-art", { "aria-label": "Écouter le morceau", disabled: !t, onclick: () => play(i.uid, { queue: mine.map((y) => y.uid) }) }, t ? cover(t, 2.5) : icon("music"), t && h("span.pl", icon("play"))), h("div.names", h("b", i.title), h("small", i.artist)), h("span.mono.dim", i.bpm ? `${Math.round(i.bpm)}` : ""), keyPill(i.cam), h("span.mono.dim.se-l", { "data-tip": "Temps passé dans les enceintes" }, time(i.s)),
      h("button.ico.small", { "aria-label": "Plus", onclick: (e) => menu(e.currentTarget, [{ label: "Enlever de la tracklist", icon: "x", onclick: act(async () => { cur = await api("sets.edit", { id: x.id, drop: i.t }); detail(); }) }, t && { label: "Plus d’actions…", icon: "dots", onclick: ((a) => () => setTimeout(() => trackMenu(a, [i.uid]), 160))(e.currentTarget) }], { align: "end" }) }, icon("dots"))); })));
  body.scrollTop = st;
}
const reopen = () => cur && open(cur.id);
function rename(x) {
  const i = h("input.txt", { value: x.title || "", placeholder: named(x), maxlength: 120, autofocus: true, "aria-label": "Nom du set" }); const go = act(async () => { if (P.kind === "set") close(); cur = await api("sets.edit", { id: x.id, name: i.value }); detail(); });
  dialog({ title: "Renommer ce set", sub: x.recs.length ? "Le fichier MP3 prend le même nom." : "", cls: "small", body: i, actions: [{ label: "Annuler" }, { label: "Renommer", primary: true, onclick: go }] }); setTimeout(() => i.select(), 40);
}
const forget = act(async (x) => {
  const files = x.recs.some((r) => r.size); if (!(await confirm("Oublier ce set ?", [files ? "Il quitte ton historique. Ses MP3 restent dans ton dossier « _Mix »." : "Il quitte ton historique. Tes morceaux ne bougent pas."], "Oublier"))) return; await api("sets.delete", { id: x.id }); home();
});
/* Un morceau vient de passer, ou un mix vient d'être rangé : la page ouverte suit. */
const again = calmly(() => { if (!body?.isConnected || S.page !== "outils" || !$(".se-d, .cc.se, .nothing", body)) return; cur ? reopen() : home(); }, 700);
export const live = () => { bus.on("sets", () => again()); };

/* ------------------------------------------------------------------ un mix vient d'être enregistré */
export function done(x) {
  hold(x); const r = x.recs.find((y) => y.id === x.rec) || x.recs[x.recs.length - 1]; if (!r) return; const box = h("div.se-rows"), name = h("input.txt", { value: x.title || r.file, maxlength: 120, "aria-label": "Nom du mix", onkeydown: (e) => { if (e.key === "Enter") name.blur(); } });
  const save = act(async () => { const v = name.value.trim(); if (!v || v === (x.title || r.file)) return; Object.assign(x, await api("sets.edit", { id: x.id, name: v })); Object.assign(r, x.recs.find((y) => y.id === r.id)); name.value = x.title || r.file; }); name.addEventListener("change", save);
  const rows = () => fill(box, r.rows.length ? r.rows.map((y) => { const i = x.items[y.i]; return h("div", h("span.mono.dim", stamp(y.at)), h("div.names", h("b", i.title), h("small", i.artist)), h("button.ico.small", { "aria-label": "Enlever de la tracklist", "data-tip": "Enlever de la tracklist", onclick: act(async () => { Object.assign(x, await api("sets.edit", { id: x.id, drop: i.t })); Object.assign(r, x.recs.find((z) => z.id === r.id)); rows(); }) }, icon("x"))); }) : h("p.dim", "Aucun morceau assez long pour la tracklist (il faut 20 secondes).")); rows();
  dialog({ title: "Ton mix est prêt", sub: `${stamp(r.d)} · ${mo(r.size)} · MP3 320`, cls: "se-done", body: h("div.stack", h("label.se-name", h("small", "Nom du mix"), name), box, r.rows.length > 0 && h("p.hint", "La tracklist est aussi écrite dans le MP3 (chapitres) et dans un fichier texte à côté.")), actions: [{ label: "Copier la tracklist", icon: "list", stay: true, disabled: !r.rows.length, onclick: () => copy(x, r) }, { label: "Montrer le fichier", icon: "folder", stay: true, onclick: () => show(r) }, { label: "Fermer", primary: true, onclick: save }] });
}
