/* Page « Mixer » : composer un mix (seul ou à la main), écouter chaque transition calée sur les temps,
   se repérer sur la roue des tonalités, trouver des mashups. */
import { $, $$, h, fill, icon, api, act, bus, num, plural, time, hours, bpm, clamp, debounce, segmented, transition, animated, popover, closePopover, menu, dialog, choices, toast, toggle, rem, cmpText, tr, LOC, DEC } from "../lib.js";
import { S, memo, track, all, library, set, styleColor, keyColor } from "../store.js";
import { cover, keyPill, energy, usable, select, styleItems, trackMenu, dragRow } from "../parts.js";
import { play, playUrl, P, pause, resume, seek } from "../player.js";
import { TrackList } from "../list.js";
import { Timeline, drawAll, CUE } from "../timeline.js";
import { Wheel, relation, keyName } from "../wheel.js";
import { rangePop } from "./biblio.js";

let root, tab = "mix", els = {}, seg, tl, gen = 0;
const M = { uids: [], links: new Map(), plan: null, edits: {}, name: "", back: null, prep: null };
const B = { minutes: 60, curve: "montée", styles: [], bpm: null, rating: 0 };
const INTRO = "Laisse-moi composer un mix, ou choisis tes morceaux : chaque transition s’écoute.";
const fr = (s) => String(s || "").replace(".", DEC).replace("-", "−"), near = (k) => (/^[+−]\d$/.test(k || "") ? `voisine ${k}` : k);
const pairKey = (i) => `${M.uids[i]}>${M.uids[i + 1]}`;
const pool = () => { const seen = new Set(); return [...library(), ...all()].filter((t) => usable(t) && t.bpm && !seen.has(t.path) && seen.add(t.path)); };

export function mount(el) {
  root = el; B.minutes = S.settings.set_minutes || 60; B.curve = S.settings.set_curve || "montée";
  tab = memo.get("mixer", tab);
  if (!M.uids.length) recall();
  els = { title: h("div.grow"), body: h("div.mx-body") };
  seg = segmented([{ v: "mix", label: "Mix" }, { v: "roue", label: "Tonalités" }, { v: "mashups", label: "Mashups" }], tab, (v) => go(v));
  fill(root, h("header.b-head", els.title, seg), els.body);
  tl = new Timeline({ onseek: (t, force) => (P.kind === "mix" && P.id === M.plan?.id ? (seek(t), force && resume()) : listen(t)), onedit: editor, onmenu: (e, i) => rowMenu(point(e), i) });
  bus.on("mixprep", ({ done, total }) => { if (M.prep) { M.prep = { done, total }; prep(); } });
  bus.on("playing", () => { marks(); if (tab === "roue") wheelSync(); }); bus.on("playstate", marks);
  bus.on("tracks", debounce(() => { if (S.page === "mixer" && tab !== "mix") render(true); }, 200)); bus.on("library", () => { if (!M.uids.length) recall(); else if (M.uids.every(track)) store(); if (S.page === "mixer") render(true); });
  bus.on("frame", loop); bus.on("playstate", loop); bus.on("playing", loop);
}
export const lister = () => (tab === "roue" ? wheelList : null);
export function show(arg) {
  if (arg?.tab === "set" || arg?.tab === "mix" || arg?.uids) tab = "mix"; else if (arg?.tab) tab = arg.tab;
  seg.set(tab);
  if (arg?.uids?.length) return load(arg);
  render();
}
const swap = () => transition(() => render(), "swap", () => els.body);
function go(v) { tab = v; memo.set("mixer", v); swap(); }
function render(soft) { ({ mix, roue, mashups })[tab](soft); }
const head = (title, sub, ...right) => fill(els.title, h("div.b-title", h("div", h("h1", title), h("p.dim", sub)), h("span.grow"), ...right));
const point = (e) => (e.getBoundingClientRect ? e : { getBoundingClientRect: () => ({ left: e.clientX, right: e.clientX, top: e.clientY, bottom: e.clientY, width: 0, height: 0 }) });

/* ------------------------------------------------------------------ le mix en cours */
const store = () => memo.set("mix", { paths: M.uids.map((u) => track(u)?.path).filter(Boolean), name: M.name });
function recall() { const d = memo.get("mix", {}), by = new Map([...all(), ...library()].map((t) => [t.path, t.uid])); M.uids = (d.paths || []).map((p) => by.get(p)).filter(Boolean); M.name = d.name || ""; }
async function load({ uids, now, order, name }) {
  const same = uids.length === M.uids.length && uids.every((u, i) => u === M.uids[i]);
  if (!same) {
    if (M.uids.length && now && uids.length === 2) M.back = M.back || { uids: M.uids, edits: M.edits, name: M.name }; else M.back = null;
    M.uids = [...uids]; M.edits = {}; M.plan = null; M.name = name || ""; tl.plan = null;                  // (un autre mix : on le revoit en entier)
  }
  render(); if (order && uids.length > 2) await arrange(true); else await replan(); if (now && uids.length === 2 && M.plan) hear(0);
}
export function addTracks(uids) { const add = uids.filter((u) => !M.uids.includes(u)); M.uids.push(...add); if (root) { store(); if (S.page === "mixer") { render(); replan(); } else M.plan = null; } return add.length; }
const options = () => ({ bars: S.settings.mix_bars, kind: M.kind || "auto", bassSwap: S.settings.mix_bass_swap, level: S.settings.mix_level, playBars: M.back ? 0 : S.settings.mix_play_bars, edits: Object.fromEntries(M.uids.map((_, i) => [i, M.edits[pairKey(i)]]).filter(([, e]) => e)) });
async function replan() {
  const my = ++gen; store(); M.uids = M.uids.filter((u) => track(u));
  if (!M.uids.length) { M.plan = null; return render(); }
  M.prep = { done: 0, total: M.uids.length }; prep();
  try {
    const uids = [...M.uids];                               // les accords s'affichent tout de suite, le calage suit
    api("set.links", { uids }, { quiet: true }).then(({ items }) => { if (my !== gen) return; M.links = new Map(items.map((x, i) => [uids[i - 1] + ">" + x.uid, x])); if (M.prep && tab === "mix" && els.list?.isConnected) rows(); }).catch(() => {});
    const plan = await api("mix.plan", { uids, options: options() }, { only: "mix" });
    if (my !== gen || plan.old) return;
    M.plan = plan; M.prep = null; if (tab !== "mix") return;
    if (!els.list?.isConnected) render(); else { tl.set(plan, true); rows(); title(); prep(); }
  } catch { if (my === gen) { M.prep = null; prep(); } }
}
const later = debounce(replan, 260);
function prep() { const b = $(".mx-prep", root); if (!b) return; b.classList.toggle("on", !!M.prep); if (M.prep) { b.style.setProperty("--f", M.prep.total ? M.prep.done / M.prep.total : 0); b.lastChild.textContent = tr(`Calage sur les temps… ${M.prep.done} / ${M.prep.total}`); } }

/* ------------------------------------------------------------------ écoute */
const mixName = () => M.name || (M.uids.length === 2 ? "Transition" : `Mix de ${M.uids.length} morceaux`);
function listen(at = 0, stopAt = 0) {
  const p = M.plan; if (!p) return;
  const w = tl.waves; api("mix.warm", { id: p.id, pos: at }, { quiet: true }).catch(() => {});
  playUrl({ kind: "mix", id: p.id, src: `/mix/${p.id}.wav`, dur: p.duration, title: mixName(), artist: p.clips.map((c) => c.artist).filter((x, i, a) => a.indexOf(x) === i).slice(0, 5).join(", "), at, stopAt, cover: p.clips[0] && track(p.clips[0].uid)?.cv ? `/cover/${p.clips[0].uid}?s=256&v=${track(p.clips[0].uid).cv}` : "",
    parts: p.clips.map((c, i) => ({ start: c.start, uid: c.uid, title: c.title, artist: c.artist, swap: i ? p.transitions[i - 1].swap : c.start, map: c.map, t0: c.t0, barLen: c.barLen, cues: c.cues })), voice: p.clips.flatMap((c) => c.voice || []), paintWith: (x, W, H, d, dim) => drawAll(x, p, w, W, H, d, dim), cues: p.clips.slice(1).map((c) => ({ kind: "rb", pos: c.start, name: `${c.artist} – ${c.title}`, color: /^#/.test(styleColor(c.genre)) ? styleColor(c.genre) : "#ff7a1a" })) });
}
/* Une transition : quelques mesures avant, jusqu'à ce que le nouveau morceau soit installé. */
function hear(i) { const t = M.plan?.transitions[i]; if (!t) return; const bar = M.plan.clips[i].barLen, a = Math.max(0, t.start - 4 * bar), b = Math.min(M.plan.duration, t.end + 8 * bar); if (M.plan.clips.length > 2 || M.plan.duration > 240) tl.focus(t.start, t.end); listen(a, b); }
let warmed = "";
function loop() {
  if (S.page !== "mixer" || !tl) return;
  const on = P.kind === "mix" && P.id === M.plan?.id, pos = on ? P.pos : -1; if (tab === "mix" && (on || tl.pos >= 0)) tl.tick(pos, P.playing);
  if (on && P.playing) { const n = M.plan.transitions.find((t) => t.end > pos); if (n && n.start - pos < 30 && warmed !== `${P.id}:${n.i}`) { warmed = `${P.id}:${n.i}`; api("mix.warm", { id: P.id, pos: n.start }, { quiet: true }).catch(() => {}); } const cur = M.plan.clips.reduce((a, c) => (pos >= c.start ? c.i : a), 0); if (cur !== loop.cur) { loop.cur = cur; $$(".mx-row", root).forEach((r, k) => r.classList.toggle("cur", k === cur)); } }
}
function marks() { const on = P.kind === "mix" && P.id === M.plan?.id; const b = $(".mx-play", root); if (b) fill(b, icon(on && P.playing ? "pause" : "play"), on && P.playing ? "Pause" : "Écouter"); if (!on) { loop.cur = -1; $$(".mx-row.cur", root).forEach((r) => r.classList.remove("cur")); } }

/* ------------------------------------------------------------------ onglet Mix */
function title() {
  const p = M.plan, bs = p?.clips.map((c) => c.bpm).filter(Boolean) || [], lo = Math.min(...bs), hi = Math.max(...bs);
  head(M.uids.length === 2 && M.back ? "Essai de transition" : M.uids.length ? mixName() : "Mixer", p ? [hours(p.duration), bs.length && (hi - lo < 1 ? `${Math.round(lo)} BPM` : `${Math.round(lo)} à ${Math.round(hi)} BPM`), plural(p.transitions.length, "transition")].filter(Boolean).join(" · ") : INTRO,
    M.uids.length > 0 && h("button.btn.small", { onclick: (e) => settings(e.currentTarget) }, icon("mix"), "Réglages"), M.uids.length > 1 && h("button.btn.small", { onclick: (e) => saveMenu(e.currentTarget) }, icon("save"), "Enregistrer"), p && h("button.btn.small.primary.mx-play", { onclick: () => (P.kind === "mix" && P.id === p.id ? (P.playing ? pause() : resume()) : listen(0)) }, icon("play"), "Écouter"));
  marks();
}
function mix() {
  if (!M.uids.length) { head("Mixer", INTRO); return fill(els.body, welcome()); }
  title(); els.list = h("div.mx-list", { role: "list" });
  fill(els.body, M.back && h("div.mx-back", icon("info"), h("span.grow", `C’est un essai. Ton mix de ${plural(M.back.uids.length, "morceau", "morceaux")} t’attend.`), h("button.btn.small", { onclick: () => { const u = M.uids[1]; Object.assign(M, { uids: M.back.uids.includes(u) ? M.back.uids : [...M.back.uids, u], edits: M.back.edits, name: M.back.name, back: null, plan: null }); render(); replan(); } }, icon("plus"), "Ajouter le 2ᵉ morceau à mon mix"), h("button.btn.small", { onclick: () => { Object.assign(M, { ...M.back, back: null, plan: null }); render(); replan(); } }, "Revenir à mon mix")),
    tl.el, h("div.mx-prep", h("i"), h("span")), h("div.scroll.mx-scroll", els.list, h("div.row.mx-add", h("button.btn.small", { onclick: (e) => adder(e.currentTarget) }, icon("plus"), "Ajouter un morceau"), h("button.btn.small", { onclick: (e) => suggest(e.currentTarget) }, icon("spark"), "Proposer la suite"), M.uids.length > 3 && h("button.btn.small.ghost", { onclick: () => arrange() }, icon("wheel"), "Meilleur ordre"), h("span.grow"), h("button.btn.small.ghost", { onclick: () => { M.back = null; Object.assign(M, { uids: [], edits: {}, plan: null, name: "" }); tl.plan = null; store(); swap(); } }, icon("x"), "Vider"))));
  rows(); if (M.plan) tl.set(M.plan, true); else if (!M.prep) replan(); prep();
}
/* Lignes : on garde les positions d'avant pour que chaque morceau glisse à sa nouvelle place. */
function rows() {
  if (!els.list) return; const was = new Map($$(".mx-row", els.list).map((r) => [r.dataset.uid, r.getBoundingClientRect().top]));
  fill(els.list, M.uids.map((u, i) => { const t = track(u); return t && row(t, i); }));
  if (animated() && was.size) $$(".mx-row", els.list).forEach((r) => { const y = was.get(r.dataset.uid); if (y == null) return r.animate([{ opacity: 0, transform: "translateX(-1rem)" }, { opacity: 1, transform: "none" }], { duration: 320, easing: "cubic-bezier(.22,.8,.2,1)" }); const d = y - r.getBoundingClientRect().top; if (Math.abs(d) > 1) r.animate([{ transform: `translateY(${d}px)` }, { transform: "none" }], { duration: 420, easing: "cubic-bezier(.22,.8,.2,1)" }); });
  loop.cur = -1;
}
function row(t, i) {
  const c = M.plan?.clips[i], tr = M.plan?.clips.length === M.uids.length ? M.plan.transitions[i] : null, nt = track(M.uids[i + 1]), next = nt && M.links.get(t.uid + ">" + nt.uid), rel = nt && relation(t.cam, nt.cam), edited = M.edits[pairKey(i)];
  const far = rel && next?.free, link = i < M.uids.length - 1 && h("button.mx-link", { "data-r": rel && !far ? rel.r : 0, "data-tip": rel ? `${rel.label}${next?.tempo ? ` · ${fr(next.tempo)}` : ""}` : "Tonalités qui ne s’accordent pas : préfère une transition courte", onclick: (e) => (tr ? editor(e.currentTarget, i) : null) }, h("i"), h("span", far ? "tempos éloignés" : rel ? near(next?.key) || rel.label : "tonalités éloignées"), next?.tempo && h("small.mono", fr(next.tempo)), edited && h("em", "réglée"));
  const r = h("div.mx-row", { role: "listitem", "data-uid": t.uid, style: { "--c": styleColor(t.genre) }, oncontextmenu: (e) => { e.preventDefault(); rowMenu(point(e), i); }, ondblclick: (e) => { if (!e.target.closest("button") && c) listen(c.start); } },
    h("button.mx-grip", { "aria-label": "Déplacer", tabindex: "-1", onpointerdown: (e) => drag(e, r) }, icon("drag")), h("span.mx-n.mono", String(i + 1)), h("button.c-cover", { "aria-label": "Écouter à partir d’ici", onclick: () => (c ? listen(c.start) : play(t.uid)) }, cover(t, 2.750), icon("play")), h("div.names", h("b", t.title || t.file), h("small", t.artist)),
    h("span.mono.mx-at", { "data-tip": "Entre dans le mix à" }, c ? time(c.start) : "–"), h("span.mono.num", bpm(t.bpm) || "–"), keyPill(t.cam, t.key), energy(t.energy), h("div.mx-next", link, tr?.voices >= 1.500 && h("span.sing-w", { "data-tip": `Deux voix en même temps pendant ${Math.round(tr.voices)} s` }, icon("mic")), tr && h("button.ico.small", { "aria-label": "Écouter la transition", "data-tip": "Écouter la transition", onclick: () => hear(i) }, icon("shuffle"))), h("button.ico.small.more", { "aria-label": "Retirer du mix", onclick: () => remove(i) }, icon("x")));
  return r;
}
function change(uids) { M.uids = uids; rows(); later(); }
const remove = (i) => { const u = M.uids.filter((_, k) => k !== i); if (!u.length) { M.plan = null; M.uids = []; store(); return swap(); } change(u); };
const drag = (e, el) => dragRow(e, el, () => $$(".mx-row", els.list), (i, to) => { const u = [...M.uids]; u.splice(to, 0, u.splice(i, 1)[0]); change(u); });
const rowMenu = (a, i) => { const c = M.plan?.clips[i], t = M.plan?.transitions[i]; menu(a, [{ title: track(M.uids[i])?.title || "" }, c && { label: "Écouter à partir d’ici", icon: "play", onclick: () => listen(c.start) }, t && { label: "Écouter la transition vers la suite", icon: "shuffle", onclick: () => hear(i) }, i > 0 && { label: "Commencer le mix par ce morceau", icon: "up", onclick: () => { const u = [...M.uids]; u.unshift(u.splice(i, 1)[0]); change(u); } }, { sep: 1 }, { label: "Plus d’actions…", icon: "dots", onclick: () => setTimeout(() => trackMenu(a, [M.uids[i]]), 160) }, { label: "Retirer du mix", icon: "x", onclick: () => remove(i) }]); };

/* ------------------------------------------------------------------ régler une transition */
function editor(anchor, i) {
  const a = track(M.uids[i]), b = track(M.uids[i + 1]); if (!a || !b || !M.plan) return;
  const box = h("div.tr-ed"), k = pairKey(i), cur = () => M.plan.transitions[i], put = async (ch) => { const e = { ...(M.edits[k] || {}), ...ch }; for (const x of Object.keys(e)) if (e[x] == null) delete e[x]; if (Object.keys(e).length) M.edits[k] = e; else delete M.edits[k]; const on = P.kind === "mix" && P.playing; await replan(); if (M.plan && box.isConnected) draw(); if (on && M.plan) hear(i); };
  const steps = (label, val, field, lo) => h("div.line.tr-step", h("span", label), h("div.row", [-8, -1].map((n) => h("button.btn.small", { onclick: () => put({ [field]: Math.max(lo, val + n) }) }, String(n).replace("-", "−"))), h("b.mono", { "data-tip": "Mesure" }, `${val + 1}`), [1, 8].map((n) => h("button.btn.small", { onclick: () => put({ [field]: val + n }) }, `+${n}`))));
  const draw = () => { const t = cur(), A = M.plan.clips[i], C = M.plan.clips[i + 1], e = M.edits[k] || {}, echo = t.kind === "echo";
    fill(box, h("div.tr-head", h("span", cover(a, 2.500)), h("div.names", h("b", a.title), h("small", bpm(A.bpm), " BPM · ", A.camelot)), icon("right"), h("span", cover(b, 2.500)), h("div.names", h("b", b.title), h("small", bpm(C.bpm), " BPM · ", C.camelot))),
      t.note && h("p.note", icon("info"), t.note === "tempos trop différents" ? "Tempos trop différents pour les caler : le premier s’en va en écho." : t.note === "pas de tempo franc" ? "Un des deux n’a pas de tempo régulier : le premier s’en va en écho." : t.note.startsWith("décalée") ? "Décalée de quelques mesures : les deux voix ne se mélangent pas." : `Réglage adapté : ${t.note}.`),
      t.voices >= 1.500 && h("p.note.warnc", icon("mic"), `Deux voix en même temps pendant ${Math.round(t.voices)} s. Essaie une transition plus courte, ou une autre mesure d’entrée.`),
      segmented([{ v: "auto", label: "Auto" }, { v: "fondu", label: "Fondu", tip: "Les basses passent de l’un à l’autre au milieu" }, { v: "drop", label: "Drop", tip: "Coupe nette, pile sur le drop du suivant" }, { v: "echo", label: "Écho", tip: "Le premier s’éloigne en écho" }], e.kind || "auto", (v) => put({ kind: v === "auto" ? null : v }), "wide small"),
      !echo && h("div.line", h("span", "Longueur"), segmented([4, 8, 16, 32].map((n) => ({ v: n, label: String(n) })), t.bars, (v) => put({ bars: +v }), "small"), h("span", "mesures")), steps("Le premier sort à la mesure", A.outBar, "out", 1), steps("Le suivant entre à la mesure", C.inBar, "in", 0),
      !echo && Math.abs(t.ratio) > 0.05 && h("p.hint", `« ${b.title} » est ${t.ratio > 0 ? "accéléré" : "ralenti"} de ${Math.abs(t.ratio).toFixed(1).replace(".", DEC)} % (même tonalité), puis revient à son tempo.`),
      h("div.row.end", M.edits[k] && h("button.btn.small.ghost", { onclick: () => { M.edits[k] = undefined; put({}); } }, icon("undo"), "Automatique"), h("button.btn.small.primary", { onclick: () => hear(i) }, icon("play"), "Écouter")));
  };
  const t = cur(); if (M.plan.duration > 240) tl.focus(t.start, t.end);
  draw(); popover({ isConnected: true, contains: (n) => anchor.contains(n), getBoundingClientRect: () => { const r = tl.el.getBoundingClientRect(); return { left: r.left, right: r.right, width: r.width, top: r.top, bottom: r.bottom, height: r.height }; } }, box, { cls: "tr-pop", align: "center" });
}
function settings(a) {
  const ch = (k) => { set(k); later(); };
  popover(a, h("div.tr-ed", h("div.line", h("span", "Transitions de"), segmented([8, 16, 32].map((n) => ({ v: n, label: `${n} mesures` })), S.settings.mix_bars, (v) => ch({ mix_bars: +v }), "small")), h("div.line", h("span", "Manière"), segmented([{ v: "auto", label: "Fondu" }, { v: "drop", label: "Sur le drop" }, { v: "echo", label: "Écho" }], M.kind || "auto", (v) => { M.kind = v; later(); }, "small")),
    h("div.line", h("span", "Chaque morceau passe"), select([[32, "≈ 1 minute"], [64, "≈ 2 minutes"], [96, "≈ 3 minutes"], [128, "≈ 4 minutes"], [0, "presque en entier"]], S.settings.mix_play_bars, (v) => ch({ mix_play_bars: +v }))), h("div.line", h("span", "Échanger les basses au milieu"), toggle(S.settings.mix_bass_swap, (v) => ch({ mix_bass_swap: v }), "Échanger les basses")), h("div.line", h("span", "Éviter deux voix en même temps"), toggle(S.settings.mix_voices, (v) => ch({ mix_voices: v }), "Éviter deux voix en même temps")), h("div.line", h("span", "Même volume pour tous"), toggle(S.settings.mix_level, (v) => ch({ mix_level: v }), "Même volume"))), { align: "end", cls: "tr-pop" });
}
function saveMenu(a) {
  const name = h("input.txt", { value: M.name || `Mix du ${new Date().toLocaleDateString(LOC, { day: "numeric", month: "long" })}`, autofocus: true }), go = (fn) => act(async () => { M.name = name.value.trim(); store(); closePopover(); await fn(M.name); title(); });
  popover(a, h("div.tr-ed", h("label.f", h("span", "Nom"), name), h("button.btn.primary", { disabled: !M.plan, onclick: go((n) => api("mix.export", { id: M.plan.id, name: n })) }, icon("dl"), "Le mix en MP3"), h("button.btn", { onclick: go(async (n) => { const r = await api("set.save", { uids: M.uids, name: n }); dialog({ title: "Playlist enregistrée", sub: r.path, body: h("div.steps", h("h3", "Dans rekordbox"), h("ol", h("li", "Menu Fichier › Importer › Importer la playlist."), h("li", "Choisis ce fichier : il est dans le dossier « _Playlists » de ta bibliothèque."), h("li", "Le set apparaît dans « Playlists », dans le bon ordre, prêt pour ta clé USB.")), h("p.hint", "Serato, VirtualDJ, Traktor, djay : glisse le fichier dans la liste des playlists.")), actions: [{ label: "Copier le chemin", stay: true, onclick: () => { navigator.clipboard.writeText(r.path).then(() => toast("Chemin copié", "ok")).catch(() => {}); } }, { label: "Montrer", icon: "folder", stay: true, onclick: act(() => api("open", { path: r.path })) }, { label: "Fermer", primary: true }] }); }) }, icon("list"), "La playlist"), h("p.hint", "Le MP3 est ton mix joué en entier, avec la liste des morceaux et leurs minutes à côté.")), { align: "end", cls: "tr-pop" });
}

/* ------------------------------------------------------------------ choisir des morceaux */
function adder(a) { const ts = pool().filter((t) => !M.uids.includes(t.uid)).sort((x, y) => cmpText(x.artist, y.artist) || cmpText(x.title, y.title)); choices(a, ts.map((t) => ({ v: t.uid, label: `${t.artist} – ${t.title}`, hint: `${t.cam || "–"} · ${bpm(t.bpm)}`, swatch: keyColor(t.cam) })), (u) => { change([...M.uids, u]); }, { width: "27rem", placeholder: "Titre, artiste…" }); }
const suggest = (a) => act(async () => { const last = M.uids[M.uids.length - 1], r = await api("compatible", { uid: last, limit: 60 }), hits = r.items.filter((x) => !M.uids.includes(x.uid) && track(x.uid)).slice(0, 8); if (!hits.length) return toast("Aucun autre morceau ne s’enchaîne bien avec le dernier."); menu(a, [{ title: "S’enchaîne bien avec le dernier" }, ...hits.map((x) => { const t = track(x.uid); return { label: `${t.artist} – ${t.title}`, swatch: keyColor(t.cam), key: `${t.cam} ${bpm(t.bpm)}`, onclick: () => change([...M.uids, t.uid]) }; })]); })();
async function arrange(first) {
  try { const mins = M.uids.reduce((s, u) => s + (track(u)?.dur || 300), 0) / 60 + 30, r = await api("set.build", { uids: M.uids, minutes: Math.ceil(mins), curve: B.curve, start: first ? 0 : M.uids[0] }, { quiet: true }); const got = r.items.map((x) => x.uid), rest = M.uids.filter((u) => !got.includes(u)); M.uids = [...got, ...rest]; rows(); } catch { /* on garde l'ordre d'origine */ }
  await replan();
}
const CV = { "montée": (x) => 0.2 + 0.8 * x, "vague": (x) => 0.25 + 0.6 * x + 0.15 * Math.sin(x * 3 * Math.PI), "pic": (x) => (x <= 0.75 ? 0.25 + x : 1 - 0.4 * ((x - 0.75) / 0.25)), "plateau": () => 0.7 };
const NAMES = { "montée": "Montée", "vague": "Vagues", "pic": "Un sommet", "plateau": "Régulier" };
function curveIcon(k) { const pts = Array.from({ length: 41 }, (_, i) => `${((i / 40) * 100).toFixed(1)},${(38 - CV[k](i / 40) * 32).toFixed(1)}`).join(" "); return h("span.cv", { html: `<svg viewBox="0 0 100 40" preserveAspectRatio="none"><polygon points="0,40 ${pts} 100,40"/><polyline points="${pts}" pathLength="1"/></svg>` }); }
/* Écran d'accueil : un mix tout fait, ou l'essai d'une transition. */
function welcome() {
  const ts = pool(), left = h("div.mx-card"), right = h("div.mx-card"), two = [0, 0];
  if (ts.length < 2) return h("div.nothing.tall", icon("shuffle"), h("p", "Pour mixer, il me faut au moins deux morceaux écoutés. Commence par analyser un dossier."), h("button.btn.primary", { onclick: () => bus.emit("goto", { page: "trier" }) }, "Aller trier"));
  const mins = h("b.mx-min"), sl = h("input", { type: "range", min: 15, max: 240, step: 15, value: B.minutes, oninput: () => { B.minutes = +sl.value; lab(); } }), lab = () => { mins.textContent = tr(B.minutes < 60 ? `${B.minutes} min` : `${Math.floor(B.minutes / 60)} h${B.minutes % 60 ? " " + (B.minutes % 60) : ""}`); sl.style.setProperty("--v", (B.minutes - 15) / 225); };
  const chips = h("div.chips"), styles = styleItems().filter((x) => x.hint).slice(0, 14), drawChips = () => fill(chips, styles.map((s) => h("button.chip", { "aria-pressed": String(B.styles.includes(s.v)), onclick: () => { B.styles = B.styles.includes(s.v) ? B.styles.filter((x) => x !== s.v) : [...B.styles, s.v]; drawChips(); } }, s.label))), bs = ts.map((t) => t.bpm).sort((a, b) => a - b), tempo = h("button.chip.add", { onclick: () => rangePop(tempo, { lo: Math.floor(bs[0]), hi: Math.ceil(bs[bs.length - 1]) + 1, value: B.bpm, label: "BPM", onchange: (v) => { B.bpm = v; fill(tempo, v ? `${v[0]} à ${v[1]} BPM` : "Tous les BPM"); } }) }, B.bpm ? `${B.bpm[0]} à ${B.bpm[1]} BPM` : "Tous les BPM");
  const cv = h("div.mx-curves"), drawCv = () => fill(cv, Object.keys(CV).map((k) => h("button", { "aria-pressed": String(B.curve === k), "data-tip": S.info.curves?.[k], onclick: () => { B.curve = k; drawCv(); } }, curveIcon(k), h("span", NAMES[k]))));
  const make = act(async (e) => { const b = e.currentTarget; b.disabled = true; try { const r = await api("set.build", { minutes: B.minutes, curve: B.curve, styles: B.styles, bpm: B.bpm, rating: B.rating }); Object.assign(M, { uids: r.items.map((x) => x.uid), edits: {}, plan: null, back: null, name: "" }); tl.plan = null; await transition(() => render(), "down", () => els.body); } finally { b.disabled = false; } });
  drawChips(); drawCv(); lab();
  fill(left, h("h2", "Un mix tout seul"), h("p.dim", "Je choisis les morceaux, je les enchaîne dans la bonne tonalité et je cale chaque transition sur les temps."), h("div.mx-dur", mins, sl), h("span.mx-l", "L’énergie du set"), cv, h("span.mx-l", "Styles ", h("small.dim", "(aucun = tous)")), chips, h("div.row", tempo), h("button.btn.primary.mx-go", { onclick: make }, icon("spark"), "Composer le mix"));
  const slot = (n) => { const b = h("button.mx-slot", { onclick: () => pickFor(n, b) }); const t = track(two[n]); fill(b, t ? [h("span", cover(t, 4)), h("div.names", h("b", t.title), h("small", t.artist), h("small.mono", `${bpm(t.bpm)} BPM · ${t.cam || "–"}`))] : [h("span.ph2", icon("plus")), h("div.names", h("b", n ? "Le suivant" : "Le premier morceau"), h("small", n ? "celui qui arrive" : "celui qui joue"))]); return b; };
  const pickFor = act(async (n, b) => { let list = ts, hint = (t) => `${t.cam || "–"} · ${bpm(t.bpm)}`; const other = track(two[1 - n]); if (other) { const r = await api("compatible", { uid: other.uid, limit: 60 }, { quiet: true }).catch(() => ({ items: [] })), good = r.items.map((x) => track(x.uid)).filter(Boolean), g = new Set(good.map((t) => t.uid)); list = [...good, ...ts.filter((t) => !g.has(t.uid) && t.uid !== other.uid)]; hint = (t) => `${g.has(t.uid) ? "✓ " : ""}${t.cam || "–"} · ${bpm(t.bpm)}`; } choices(b, list.map((t) => ({ v: t.uid, label: `${t.artist} – ${t.title}`, hint: hint(t), swatch: keyColor(t.cam) })), (u) => { two[n] = u; drawTwo(); }, { width: "26rem", placeholder: "Titre, artiste…" }); });
  const drawTwo = () => fill(right, h("h2", "Essayer une transition"), h("p.dim", "Deux morceaux : écoute tout de suite si l’enchaînement marche."), slot(0), h("div.mx-arrow", icon("chev")), slot(1), h("button.btn.primary.mx-go", { disabled: !(two[0] && two[1]), onclick: () => load({ uids: two, now: true }) }, icon("shuffle"), "Écouter la transition"));
  drawTwo(); return h("div.scroll", h("div.mx-welcome", left, right));
}

/* ------------------------------------------------------------------ onglet Tonalités */
let wheel, wheelList, keySel = "", keyBpm = null, follow = true;
function roue(soft) {
  const ts = pool().filter((t) => t.cam); if (!ts.length) { head("Tonalités", "La roue s’allume quand tes morceaux ont été écoutés."); return fill(els.body, h("div.nothing.tall", icon("wheel"), h("p", "Analyse ou range des morceaux : je trouve leur tonalité tout seul."))); }
  const counts = {}; for (const t of ts) counts[t.cam] = (counts[t.cam] || 0) + 1;
  const cur = track(P.uid)?.cam; if (!keySel) keySel = cur || Object.entries(counts).sort((a, b) => b[1] - a[1])[0][0];
  head("Tonalités", "Deux clés de la même zone s’enchaînent sans fausse note. Clique, la clé passe en haut.");
  if (!soft || !wheel?.el.isConnected) {
    wheel = new Wheel((k) => { keySel = k; follow = false; wheelDraw(); }); const host = h("div.list-host");
    fill(els.body, h("div.wh-page", h("div.wh-left", wheel.el), h("div.wh-right", h("div.bar.wh-bar"), host)));
    wheelList?.destroy(); wheelList = new TrackList(host, { cols: ["title", "bpm", "cam", "energy", "genre"], sort: null, menu: (ids) => [{ sep: 1 }, { label: "Commencer un mix avec", icon: "shuffle", onclick: () => load({ uids: ids }) }], empty: () => h("div.nothing", icon("music"), h("p", "Aucun morceau dans ces tonalités.")) });
  }
  wheelDraw();
}
function wheelSync() { const c = track(P.uid)?.cam; if (c && follow) keySel = c; wheelDraw(); }
function wheelDraw() {
  if (!wheel?.el.isConnected) return; const ts = pool().filter((t) => t.cam && (!keyBpm || (t.bpm >= keyBpm[0] && t.bpm <= keyBpm[1]))), counts = {}; for (const t of ts) counts[t.cam] = (counts[t.cam] || 0) + 1;
  const live = track(P.uid)?.cam || ""; wheel.set(counts, keySel, live);
  const hits = ts.map((t) => [relation(keySel, t.cam)?.r || 9, t]).filter(([r]) => r <= 3).sort((a, b) => a[0] - b[0] || a[1].bpm - b[1].bpm).map((x) => x[1].uid), near = track(P.uid)?.bpm;
  const bar = $(".wh-bar", root); fill(bar, h("b.wh-t", keyPill(keySel), keyName(keySel, true)), h("span.dim", plural(hits.length, "morceau", "morceaux")), h("span.grow"), near > 0 && h("button.filter", { "aria-pressed": String(!!keyBpm && Math.abs((keyBpm[0] + keyBpm[1]) / 2 - near) < 1), onclick: () => { keyBpm = keyBpm ? null : [Math.floor(near * 0.95), Math.ceil(near * 1.05)]; wheelDraw(); } }, `autour de ${Math.round(near)} BPM`), h("button.filter", { "aria-pressed": String(!!keyBpm), onclick: (e) => { const bs = pool().map((t) => t.bpm); rangePop(e.currentTarget, { lo: Math.floor(Math.min(...bs)), hi: Math.ceil(Math.max(...bs)), value: keyBpm, label: "BPM", onchange: (v) => { keyBpm = v; wheelDraw(); } }); } }, keyBpm ? `${keyBpm[0]}–${keyBpm[1]} BPM` : "BPM"), h("button.filter", { "aria-pressed": String(follow), "data-tip": "La roue suit le morceau que tu écoutes", onclick: () => { follow = !follow; wheelSync(); wheelDraw(); } }, "Suivre la lecture"));
  wheelList.setItems(hits);
}

/* ------------------------------------------------------------------ onglet Mashups */
const MS = { uid: 0, items: null };
function mashups(soft) {
  const s = S.settings; head("Mashups", "Deux morceaux joués en même temps : mêmes notes, même tempo.");
  if (soft && $(".ms-grid", els.body)) return;
  const grid = h("div.ms-grid"), who = h("button.btn.small", { onclick: () => choices(who, [{ v: 0, label: "Tous mes morceaux" }, ...pool().sort((a, b) => cmpText(a.artist, b.artist)).map((t) => ({ v: t.uid, label: `${t.artist} – ${t.title}`, hint: `${t.cam} · ${bpm(t.bpm)}` }))], (v) => { MS.uid = v; name(); look(); }, { width: "26rem" }) }), name = () => { const t = track(MS.uid); fill(who, icon("music"), t ? `Avec ${t.title}` : "Tous mes morceaux", icon("chev")); };
  const look = act(async () => { fill(grid, Array.from({ length: 6 }, () => h("div.ms-card.wait"))); const r = await api("mashups", { uid: MS.uid, max_pct: S.settings.mashup_max_pct, same_style: S.settings.mashup_same_style }).catch(() => ({ items: [] })); MS.items = r.items; draw(); });
  const draw = () => fill(grid, MS.items.length ? MS.items.slice(0, 90).map(card) : h("div.nothing", icon("search"), h("p", "Aucune paire assez proche. Élargis l’écart de tempo.")));
  const card = (m, i) => { const a = track(m.a), b = track(m.b); if (!a || !b) return null; const c = h("div.ms-card", { style: { "--i": Math.min(i, 20), "--c": styleColor(a.genre), "--d": styleColor(b.genre) } }, h("div.ms-art", h("span", cover(b, 6)), h("span", cover(a, 6)), h("button.side-play", { "aria-label": "Écouter ce mashup", onclick: (e) => hearMash(m, e.currentTarget) }, icon("play"))), h("div.names", h("b", a.title), h("small", a.artist)), h("span.ms-x", icon("plus")), h("div.names", h("b", b.title), h("small", b.artist)), h("div.ms-info", h("span", m.key), h("span.mono", Math.abs(m.pct) < 0.05 ? "même tempo" : `${m.pct > 0 ? "+" : "−"}${Math.abs(m.pct).toFixed(1).replace(".", DEC)} %`))); return c; };
  name(); fill(els.body, h("div.bar.wrap", who, h("span.dim.small", "Écart de tempo"), segmented([2, 4, 6].map((n) => ({ v: n, label: `${n} %` })), s.mashup_max_pct, (v) => { set({ mashup_max_pct: +v }); look(); }, "small"), h("button.filter", { "aria-pressed": String(!!s.mashup_same_style), onclick: (e) => { const v = !S.settings.mashup_same_style; e.currentTarget.setAttribute("aria-pressed", String(v)); set({ mashup_same_style: v }); look(); } }, "Même style"), h("span.grow"), h("span.dim.small", "Basses"), segmented([{ v: "a", label: "du premier" }, { v: "b", label: "du second" }, { v: "both", label: "des deux" }], s.mashup_bass, (v) => set({ mashup_bass: v }), "small")), h("div.scroll", grid));
  look();
}
const hearMash = act(async (m, btn) => {
  const a = track(m.a), b = track(m.b), id = `${m.a}|${m.b}|${S.settings.mashup_bass}`; if (P.kind === "mashup" && P.id === id) return P.playing ? pause() : resume();
  fill(btn, h("i.spin")); try { const r = await api("mashup.render", { a: m.a, b: m.b, factor: m.factor, bass: S.settings.mashup_bass }); playUrl({ kind: "mashup", id, src: `/render/${r.id}.wav`, dur: r.duration, title: `${a.title} × ${b.title}`, artist: `${a.artist} × ${b.artist}`, cover: a.cv ? `/cover/${a.uid}?s=256&v=${a.cv}` : "", cues: r.drop ? [{ kind: "rb", pos: r.drop, name: "Drop", color: CUE.drop }] : [] }); } finally { fill(btn, icon("play")); }
});
export { num, rem, dialog };
