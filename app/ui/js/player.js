/* Le lecteur : UNE platine pour tout, tes morceaux comme les résultats trouvés en ligne. Plateau qui tourne, CUE et PLAY lumineux, temps de la mesure, niveau de sortie ;
   agrandie, l'onde défile sous la tête de lecture et chaque repère a son pad. */
import { $, h, add, fill, icon, api, act, bus, time, bpm, clamp, raf, rem, menu, toast, lively, tr } from "./lib.js";
import { S, memo, track, keyColor, styleColor } from "./store.js";
import { loadWave, fetchWave, drawBars, sharp, palette, Strip } from "./wave.js";
import { cover, platter } from "./parts.js";
import { passages } from "./sons.js";
import * as hear from "./hear.js";
import { announce } from "./encours.js";
import * as pistes from "./pistes.js";
import { Sortie } from "./sortie.js";
import { heard as phones } from "./casque.js";
export { preview, previewing, previewPart, stopPreview } from "./hear.js";

let audio = new Audio(), spare = new Audio();            // le second n'entre en scène que pour s'enchaîner (enchaine.js)
for (const a of [audio, spare]) a.preload = "auto";
let media = audio;                                       // ce qui joue : un son servi par l'appli, ou le lecteur d'un site (ailleurs.js)
/* `item` : le résultat écouté ; `wait` : son en route ; `clip` : extrait de 30 s ; `twin` : ton morceau, si c'est le même son. */
export const P = { uid: 0, kind: "", queue: [], wave: null, cues: [], dur: 0, big: false, title: "", artist: "", item: null, wait: false, clip: false, twin: 0, note: "", site: "", dead: false, stems: null, get pos() { return media.currentTime || 0; }, get playing() { return !media.paused && !media.ended; }, end: 0, cue: 0 };
let ctx = null, ears = [], bins = null, el = {}, zoom = 6, pendingSeek = null;

/* ------------------------------------------------------------------ niveau de sortie, à gauche et à droite */
let hub = null, cut = null, desk = null, fx = null;      // là où tout le son arrive, la mesure, la table quand les pistes sont séparées, et la sortie (casque, club)
const lines = new Map();
/* Chaque son a son filtre de graves et son volume, puis rejoint les autres. */
function line(a) {
  let l = lines.get(a); if (l) return l; const src = ctx.createMediaElementSource(a), low = ctx.createBiquadFilter(), vol = ctx.createGain(); low.type = "lowshelf"; low.frequency.value = 180; src.connect(low); low.connect(vol); vol.connect(hub);
  l = { low, vol }; lines.set(a, l); return l;
}
function wire(need) {
  if (ctx) { ctx.state === "suspended" && ctx.resume(); return; }
  if (!lively() && !need) return;                        // PC lent : le son va droit aux enceintes, sans mesure
  try {
    ctx = new AudioContext({ latencyHint: "playback" }); hub = ctx.createGain(); cut = ctx.createChannelSplitter(2); fx = new Sortie(ctx, ctx.destination); hub.connect(fx.in); hub.connect(cut); line(audio); tune();
    ears = [0, 1].map((k) => { const a = ctx.createAnalyser(); a.fftSize = 512; cut.connect(a, k); return a; }); bins = new Uint8Array(512);
  } catch (e) { console.warn(e); }
}
/* Le chemin du son : droit aux enceintes, ou par la table quand les pistes sont côte à côte dans le même son. */
function route(kinds) {
  if (!ctx) return; const { vol } = line(audio); vol.disconnect(); desk?.drop(); desk = kinds ? new pistes.Desk(ctx, kinds) : null; if (desk) { vol.connect(desk.input); desk.out.connect(hub); } else vol.connect(hub);
}
/* Ton casque : la correction suit ce que tu règles, même en pleine lecture. */
function tune() { const c = phones(); fx?.eq(c.bands, c.k, c.flat); el.ears?.setAttribute("aria-pressed", String(!!c.bands)); }
bus.on("casque", () => { if (phones().bands && P.kind && media === audio) wire(true); tune(); });
/* Écouter autrement : "mono", "basses", "club", ou "" pour revenir. */
export function room(r) { if (r) wire(true); fx?.place(r); }
/* Un son de l'atelier. À quatre canaux (avant, puis après), `hear` dit ce qu'on entend de chaque : [0, 1] l'après, [1, -1] ce qui a été enlevé. */
export function trial(o, mix = null) { if (busy(0)) return; playUrl({ ...o, kind: "essai" }); if (mix) { wire(true); if (ctx) { if (!desk) route(["avant", "apres"]); desk.mix(mix); } } }
export const listen = (mix) => desk?.mix(mix);
/* De quoi dessiner le son (mode soirée) ; null quand il vient d'un site : on ne peut pas l'écouter. */
let probe = null;
export function tap() { if (media !== audio) return null; if (!probe) { wire(true); if (!ctx) return null; probe = ctx.createAnalyser(); probe.fftSize = 2048; probe.smoothingTimeConstant = 0.72; hub.connect(probe); } return probe; }
/* Couper, remettre ou écouter seule une piste. La première fois, le morceau est remplacé par ses pistes, au même endroit. */
export function stem(i, solo = false) {
  const live = P.stems?.live; if (P.kind !== "track" || !live?.[i]) return;
  if (!desk) { hush(); const at = P.pos, on = P.playing; wire(true); if (!ctx) return; route(live.map((x) => x.k)); audio.src = `/stems/${P.uid}.wav`; pendingSeek = at; if (on) resume(); }
  solo ? desk.solo(i) : desk.set(i, !desk.on[i]); stems();
}
const stems = () => el.stems && pistes.pads(el.stems, P, desk, stem);
/* Écouter une seule piste, depuis le panneau. */
export async function listenStem(uid, k) { if (P.uid !== uid || P.kind !== "track") await play(uid, { at: (track(uid)?.dur || 0) * 0.3 }); if (P.uid !== uid) return; const i = P.stems?.live.findIndex((x) => x.k === k) ?? -1; if (i < 0) return; if (!desk || !desk.on.every((v, n) => v === (n === i))) stem(i, true); resume(); big(true); }

/* ------------------------------------------------------------------ commandes */
/* Quelqu'un d'autre a la main sur le son (les platines) : `busy(uid)` rend vrai, et rien ne part. */
let busy = () => false;
export const guard = (f) => { busy = f; };
export async function play(uid, { at = 0, queue, stopAt = 0 } = {}) {
  const t = track(uid);
  if (!t || busy(uid)) return;
  if (queue) P.queue = queue;
  P.end = stopAt;
  if (P.uid === uid && P.kind === "track") { if (at) seek(at); resume(); return; }
  P.cues = []; P.cue = 0;
  open({ kind: "track", uid, src: `/audio/${uid}.wav`, dur: t.dur, title: t.title || t.file, artist: t.artist, at });
  const [w, d] = await Promise.all([loadWave(uid, t.cv), api("detail", { uid }, { quiet: true }).catch(() => null)]);
  if (P.uid !== uid) return;
  P.wave = w; P.stems = d?.stems || null; P.cues = d?.cues || []; const g = gridOf(); if (g && g.pos < 4 && !P.cue) P.cue = Math.max(0, g.pos);
  if (w && Math.abs(w.n * w.hop - P.dur) > 3) P.dur = w.n * w.hop;
  paint();
}
/* Autre son : un mix, un aperçu de mashup. draw : dessin de sa forme d'onde. */
export function playUrl({ kind, id, src, dur, title, artist, at = 0, stopAt = 0, cover: cv, paintWith, cues = [], voice = [], parts = null, wave = "" }) {
  if (busy(0)) return; if (P.kind === kind && P.id === id) { P.end = stopAt; seek(at); resume(); return; }
  Object.assign(P, { cues, voice, end: stopAt, cue: 0 });
  open({ kind, uid: 0, id, src, dur, title, artist, at, cv, paintWith, parts });
  if (wave) fetchWave(wave).then((w) => { if (w && P.kind === kind && P.id === id) { P.wave = w; paint(); } });
}
function open({ kind, uid, id, src, dur, title, artist, at, cv, paintWith, parts = null, item = null, far = null, clip = false, note = "", site = "", live = false }) {
  if (!live) hush(); const was = P.kind; if (media !== audio) media.destroy(); if (!far) media = audio;
  if (far || !src) { audio.pause(); if (audio.getAttribute("src")) { audio.removeAttribute("src"); audio.load(); } }
  if (desk) route(null);
  Object.assign(P, { kind, uid, id: id ?? uid, dur, title, artist, wave: null, stems: null, coverSrc: cv, paintWith, parts, item, clip, note, site, twin: 0, dead: false, wait: !!item });
  if (kind === "result" ? was !== "result" : was === "result") bus.emit("preview", ""); if (kind !== "result" && !hear.comparing()) hear.forgetCompare();
  if (far) { media = far; follow(far); } else if (src && !live) audio.src = src; pendingSeek = far || live ? null : at || null;          // (`live` : il joue déjà)
  media.volume = volume(); dock(); build(); if (src && !far && !live) resume(); else { wake(); lights(); }
  bus.emit("playing", P); outside();
}
/* Un résultat trouvé en ligne, sur la même platine. Sans `src` ni `far`, elle s'affiche déjà et attend le son. */
export function openResult(item, { src = "", far = null, dur = 0, at = 0, clip = false, note = "", site = "" } = {}) {
  if (busy(0)) return;
  Object.assign(P, { cues: [], voice: [], end: 0, cue: 0 });
  open({ kind: "result", uid: 0, id: item.id || item.url, src, far, dur: dur || item.dur || 0, title: item.title || "Extrait", artist: item.artist || "", at, cv: item.cover || "", item, clip, note, site });
}
/* Une info arrive après coup : l'onde, les repères du même morceau, un mot à dire. */
export function dress(x) { if (P.kind !== "result") return; const re = "twin" in x || "note" in x || "dead" in x; Object.assign(P, x); if (x.dead) P.wait = false; if (re) { who = ""; build(); } paint(); lights(); bus.emit("preview", hear.previewing()); }
/* Annoncé à Windows. Dans un mix : le morceau qu'on entend, pas le nom du mix. */
const cmd = { play: () => resume(), pause: () => pause(), step: (d) => step(d), jump: (d) => seek(P.pos + d), seek: (s) => seek(s) };
function outside() {
  if (!P.kind) return announce(null);
  const c = P.parts?.reduce((a, x) => (P.pos >= x.start ? x : a), P.parts[0]), t = track(c ? c.uid : P.uid), art = t?.cv && !P.item ? `/cover/${t.uid}?s=512&v=${t.cv}` : c ? "" : (P.coverSrc || "").replace("s=256", "s=512");
  announce({ title: c?.title || P.title, artist: c?.artist || P.artist, album: t?.album || "", cover: art, color: t ? styleColor(t.genre) : "", playing: P.playing, cmd });
}
export function resume() {
  if (P.kind && busy(P.uid)) return;
  if (P.kind === "result" && P.dead) return hear.retry(); if (media === audio) { if (!audio.getAttribute("src")) return; wire(!!phones().bands); }
  if (blend?.in && !blend.over) spare.play().catch(() => {}); const m = media; m.play().catch((e) => { if (m !== media || e.name === "AbortError") return; if (P.kind === "result") { if (e.name === "NotAllowedError") { P.wait = false; lights(); } else hear.noSound(); } else if (!["NotAllowedError", "NotSupportedError"].includes(e.name)) toast("Ce fichier ne peut pas être lu.", "error"); });
}
export const pause = () => { media.pause(); if (blend?.in) spare.pause(); };
export const toggle = () => { if (!P.kind) return playFirst(); P.playing ? pause() : resume(); };
let playFirst = () => {};
export const onEmptyPlay = (f) => { playFirst = f; };
export function seek(s) { hush(); s = clamp(s, 0, Math.max(0, (P.dur || media.duration || 0) - 0.05)); if (media.readyState < 1) pendingSeek = s; else media.currentTime = s; tick(true); }
export function step(d) {
  if (P.kind === "result") return hear.step(d);
  const q = P.queue.filter((u) => track(u)); if (!q.length || P.kind !== "track") return;
  if (d < 0 && P.pos > 4) return seek(0);
  const i = q.indexOf(P.uid), n = q[i + d];
  if (n) play(n); else if (d < 0) seek(0); else last(P.uid);
}
/* Le morceau suivant de la liste (0 : aucun), et quoi faire quand il n'y en a plus. */
export const upNext = () => { const q = P.queue.filter((u) => track(u)); return P.kind === "track" ? q[q.indexOf(P.uid) + 1] || 0 : 0; };
let last = () => {};
export const onLast = (f) => { last = f; };
export function close() { hush(); const res = P.kind === "result"; if (media !== audio) { media.destroy(); media = audio; } audio.pause(); audio.removeAttribute("src"); audio.load(); P.kind = ""; P.uid = 0; P.item = null; P.wait = P.big = false; dock(); if (res) hear.said(); document.documentElement.classList.remove("has-player", "deck-open"); bus.emit("playing", P); outside(); }
/* Avant un rangement : on lâche les fichiers (Windows ne déplace pas un fichier ouvert). */
export function release() { if (P.kind === "track") close(); }
export const volume = () => clamp(+memo.get("vol", 0.85) || 0, 0, 1);
export function setVolume(v) { if (v !== volume()) memo.set("vol", v); media.volume = v; if (blend?.in && ctx) spare.volume = v; el.vol?.style.setProperty("--v", v); }

/* CUE, comme sur une platine : en lecture, retour au point de départ ; en pause, le point est posé ici. Tenu
   appuyé sur ce point, on écoute tant qu'on appuie. */
let held = false;
export function cueDown() { if (!P.kind || held) return; if (P.playing) { pause(); seek(P.cue); } else if (Math.abs(P.pos - P.cue) < 0.03) { held = true; resume(); } else { P.cue = P.pos; lights(); } }
export function cueUp() { if (!held) return; held = false; pause(); seek(P.cue); }
addEventListener("pointerup", cueUp); addEventListener("blur", cueUp);

/* ------------------------------------------------------------------ s'enchaîner */
/* Pour la radio : le morceau suivant entre pendant que celui-ci finit, sur ses temps si les tempos s'y prêtent, et ses graves n'arrivent
   qu'au milieu. `after` donne le suivant ; `blend` : l'enchaînement en cours. */
let after = null, blend = null, easing = 0;
export const chainWith = (f) => { after = f; if (!f) hush(); };
export const blending = () => blend;
const beatOf = (cues) => { const g = (cues || []).find((c) => c.kind === "grid"); return g?.bpm > 0 ? { bpm: g.bpm, one: g.pos + ((((1 - g.beat) % 4) + 4) % 4) * (60 / g.bpm) } : null; };
/* Où sortir : au début de l'outro, sinon seize temps avant la fin ; pile sur un début de mesure. */
function leave() {
  const g = beatOf(P.cues), D = P.dur - 0.25; if (!g) return { at: Math.max(0, D - 6), len: 6, g: null }; const b = 60 / g.bpm, out = P.cues.filter((c) => c.kind === "outro").pop(), bar = (s) => g.one + Math.floor((s - g.one) / (4 * b) + 0.02) * 4 * b;
  const at = bar(out && D - out.pos > 8 * b && D - out.pos < 90 ? out.pos + 0.1 : D - 16 * b), len = Math.min(32, Math.floor((D - at) / b / 4) * 4) * b; return len >= 8 * b - 0.01 && at > 0 ? { at, len, g } : { at: Math.max(0, D - 6), len: 6, g: null };
}
/* Le suivant : son onde, ses repères, et la vitesse qui le met au tempo de celui qui joue. */
async function ready(uid, go) {
  const my = (blend = { uid, ...go, r: 1, p: 0 }), t = track(uid), [w, d] = await Promise.all([loadWave(uid, t.cv), api("detail", { uid }, { quiet: true }).catch(() => null)]); if (blend !== my) return;
  const g = beatOf(d?.cues), r = go.g && g ? [1, 2, 0.5].map((k) => (go.g.bpm * k) / g.bpm).find((x) => Math.abs(x - 1) < 0.08) : 0; if (r) Object.assign(my, { r, p: g.one, held: true }); else Object.assign(my, { at: Math.max(go.at, P.dur - 6.25), len: 6 });
  Object.assign(my, { w, d, set: true }); spare.src = `/audio/${uid}.wav`; spare.playbackRate = my.r; spare.volume = ctx ? volume() : 0;
}
const ramp = (param, v) => { const n = ctx.currentTime; param.cancelScheduledValues(n); param.setValueAtTime(param.value, n); param.linearRampToValueAtTime(v, n + Math.min(1.2, gap * 1.3)); };
/* Le mélange, de 0 (on ne l'entend pas) à 1 (l'autre est parti). `a` entre, `z` sort. */
function level(a, z, x, held) {
  const inn = Math.sin(clamp(x * 2, 0, 1) * 1.5708), out = Math.cos(clamp(x * 2 - 1, 0, 1) * 1.5708); if (!ctx) { a.volume = volume() * inn; z.volume = volume() * out; return; }
  const A = line(a), Z = line(z); ramp(A.vol.gain, inn); ramp(Z.vol.gain, out); if (held) { ramp(A.low.gain, x < 0.47 ? -26 : 0); ramp(Z.low.gain, x < 0.47 ? 0 : -26); }
}
/* Rester sur les temps : un souffle suffit ; un peu plus si le PC a hoqueté. */
const nudge = (off) => { const far = Math.abs(off); if (far < 0.003) return 1; const k = far > 0.012 ? 0.012 : 0.004; return 1 - clamp(off * 0.8, -k, k); };
let gap = 0.05, seen_ = 0;
function watch(pos) {
  const now = performance.now(); gap = clamp((now - seen_) / 1000, 0.04, 1); seen_ = now; if (easing) ease(); if (P.kind !== "track" || media !== audio || !P.playing) return; const b = blend;
  if (!b) { if (!after || desk || !P.wave || P.dur < 30) return; const go = leave(); if (pos < go.at - 20) return; if (pos > go.at - 1.5) { if (P.dur - pos < 8) return; go.at = Math.max(pos + 2, P.dur - 6.25); go.len = Math.max(1, P.dur - go.at - 0.25); go.g = null; } const uid = after(); if (uid && track(uid) && uid !== P.uid) ready(uid, go).catch(() => { blend = { dead: true }; }); return; }
  if (b.dead || !b.set) return;
  if (b.over) { const x = (b.x = Math.min(1, b.x + gap / b.len)); if (b.held && !spare.seeking && !spare.ended) { const o = spare.currentTime - (b.at + (audio.currentTime - b.p) / b.r); if (Math.abs(o) < 0.3) spare.playbackRate = b.z * nudge(o); } level(audio, spare, x, b.held); if (x >= 1 || spare.ended) { rest(); if (Math.abs(audio.playbackRate - 1) > 0.001) easing = now; } return; }
  const k = pos - b.at, want = b.p + k * b.r; if (!b.in) { if (k < -1.6 || want < 0 || spare.readyState < 2) return; b.in = now; b.z = audio.playbackRate; if (ctx) { line(spare).vol.gain.value = 0; line(spare).low.gain.value = b.held ? -26 : 0; } spare.currentTime = Math.max(0, want); spare.play().catch(() => { blend = { dead: true }; }); return; }
  const off = spare.currentTime - want; if (b.held && now - b.in > 250 && now - b.in < 4500 && !spare.seeking) { if (Math.abs(off) > 0.3) spare.currentTime = want + 0.02; else spare.playbackRate = b.r * (Math.abs(off) < 0.006 ? 1 : 1 - clamp(off * 2.5, k < 0.2 ? -0.08 : -0.02, k < 0.2 ? 0.08 : 0.02)); } else if (b.held && !spare.seeking) spare.playbackRate = b.r * nudge(off);
  b.off = off; b.x = clamp(k / b.len, 0, 1); level(spare, audio, b.x, b.held); if (b.x >= 0.5) take(b);
}
/* Au milieu, c'est lui qui a la main : la platine montre le nouveau morceau, l'ancien finit derrière. */
function take(b) {
  const t = track(b.uid); if (!t) return hush(); [audio, spare] = [spare, audio]; media = audio; b.over = true; Object.assign(P, { cues: b.d?.cues || [], cue: Math.max(0, b.p), end: 0 });
  open({ kind: "track", uid: b.uid, src: `/audio/${b.uid}.wav`, dur: isFinite(audio.duration) ? audio.duration : t.dur, title: t.title || t.file, artist: t.artist, live: true }); P.wave = b.w; P.stems = b.d?.stems || null; paint(); bus.emit("playstate", P);
}
/* Le son d'à côté se tait, et chacun retrouve ses graves et son volume. */
function rest() { const on = blend?.in; blend = null; if (!on) { if (spare.getAttribute("src")) { spare.removeAttribute("src"); spare.load(); } return; } spare.pause(); spare.removeAttribute("src"); spare.load(); spare.playbackRate = 1; if (ctx) for (const a of [audio, spare]) { const l = line(a); for (const [p, v] of [[l.vol.gain, 1], [l.low.gain, 0]]) { p.cancelScheduledValues(ctx.currentTime); p.setTargetAtTime(v, ctx.currentTime, 0.02); } } audio.volume = volume(); }
function hush() { if (blend) rest(); if (easing || audio.playbackRate !== 1) { easing = 0; audio.playbackRate = 1; } }
/* Puis il reprend son propre tempo, sans qu'on l'entende : un demi pour cent par seconde. */
function ease() { const r = audio.playbackRate, d = 1 - r, s = 0.005 * gap; audio.playbackRate = Math.abs(d) <= s ? 1 : r + Math.sign(d) * s; if (audio.playbackRate === 1) easing = 0; }

/* ------------------------------------------------------------------ construction */
function make() {
  const vu = () => h("i", h("b"));
  el = {
    box: $("#player"), jog: h("button.p-jog", { "aria-label": "Agrandir la platine", onclick: () => (P.kind === "mix" ? bus.emit("goto", { page: "mixer", arg: { tab: "mix" } }) : big(!P.big)) }), title: h("div.p-title"), artist: h("div.p-artist"),
    cue: h("button.rd.cue", { "aria-label": "Cue", "data-tip": "Cue : en pause, pose le point de départ ici. En lecture, y retourne.", onpointerdown: (e) => { if (!e.button) cueDown(); } }, h("span", "CUE")), play: h("button.rd.play", { "aria-label": "Lecture", onclick: toggle }, icon("play"), icon("pause")),
    wave: h("div.p-wave", { tabindex: "0", role: "slider", "aria-label": "Position" }), cv: h("canvas"), done: h("i.p-done"), head: h("i.p-head"), hover: h("i.p-hover", h("span")), marks: h("div.p-marks"), sections: h("div.p-sections"), voice: h("div.p-voice"), at: h("i.p-at"),
    now: h("b"), tenth: h("small"), left: h("span"), bpm: h("b"), beats: h("span.beats", h("i"), h("i"), h("i"), h("i")), key: h("div.p-key"), vu: h("span.vu", { "aria-hidden": "true" }, vu(), vu()),
    vol: h("div.vol", { "data-tip": "Volume", role: "slider", "aria-label": "Volume", onpointerdown: volDrag, onwheel: (e) => { e.preventDefault(); setVolume(clamp(volume() - Math.sign(e.deltaY) * 0.05, 0, 1)); } }, h("i")),
    zoom: h("div.deck-wave"), pads: h("div.pads"), stems: h("div.dk-stems", { role: "group", "aria-label": "Pistes séparées" }), bigJog: h("div.dk-jog", { "data-tip": "Tourne-le pour te déplacer" }),
  };
  el.shades = [...el.vu.querySelectorAll("b")]; el.time = h("div.p-time.dg", h("span.p-now", el.now, el.tenth), el.left); el.tempo = h("div.p-bpm.dg", el.bpm, el.beats);
  add(el.wave, [el.cv, el.done, el.voice, el.sections, el.marks, el.at, el.hover, el.head]);
  const jump = (n) => h("button.key", { "data-tip": n < 0 ? `Reculer de ${-n} temps` : `Avancer de ${n} temps`, onclick: () => hop(n) }, n < 0 && icon("left"), String(Math.abs(n)), n > 0 && icon("right"));
  el.jumps = h("div.dk-keys", jump(-16), jump(-4), jump(4), jump(16));
  /* Seulement pour un résultat : entier ou extrait, comparer avec ton fichier, ouvrir la page, et « C'est lui ». */
  el.mode = h("div.p-mode", { role: "group", "aria-label": "Écouter" }, [["Entier", true, "Le morceau complet, sur YouTube"], ["Extrait", false, "30 secondes, plus rapide"]].map(([l, v, tip]) => h("button", { "data-v": v ? "1" : "0", "data-tip": tip, onclick: () => hear.setWhole(v) }, l)));
  el.ab = h("button.key.p-ab", { onclick: () => hear.compare() }, "A/B"); el.link = h("button.ico.small", { onclick: () => { const u = hear.page(); if (P.playing) pause(); api("web", { url: u }).catch(() => {}); } }, icon("link"));
  el.pick = h("button.btn.small.primary", { onclick: () => bus.emit("pick", { uid: P.item.uid, id: P.item.pick }) }, icon("check"), "C’est lui"); el.res = h("div.p-res", el.mode, el.link, el.pick);
  el.prev = h("button.key", { "aria-label": "Précédent", onclick: () => step(-1) }, icon("prev")); el.next = h("button.key", { "aria-label": "Suivant", onclick: () => step(1) }, icon("next"));
  fill(el.box, h("div.deck", h("div.dk-side", el.bigJog, el.jumps), h("div.dk-main", h("div.dk-wave", el.zoom, h("i.dk-head"), h("div.dk-zoom", h("button.key", { "aria-label": "Voir plus large", "data-tip": "Voir plus large (molette)", onclick: () => zoomBy(1.4) }, icon("minus")), h("button.key", { "aria-label": "Voir de plus près", "data-tip": "Voir de plus près (molette)", onclick: () => zoomBy(0.7) }, icon("plus")))), el.pads), el.stems),
    h("div.p-row", el.jog, el.cue, el.play, h("div.p-skip", el.prev, el.next), h("div.p-names", el.title, el.artist, (el.site = h("small.p-site"))), (el.radio = h("button.p-radio", { onclick: (e) => bus.emit("radio-tap", e.currentTarget) }, icon("radio"), h("span"))), el.time, el.tempo, el.key, el.ab, el.res, h("div.p-out", el.vu, (el.ears = h("button.ico.small.p-ears", { "data-tip": "L’égaliseur de ton casque", "aria-label": "L’égaliseur de ton casque", "aria-pressed": String(!!phones().bands), onclick: (e) => bus.emit("casque-tap", e.currentTarget) }, icon("phones"))), el.vol),
      h("div.p-end", h("button.ico.small.p-party", { "data-tip": "Mode soirée (F11)", "aria-label": "Mode soirée", onclick: () => bus.emit("party") }, icon("party")), h("button.ico.small.p-mini", { "data-tip": "Mini-lecteur", "aria-label": "Mini-lecteur", onclick: () => bus.emit("mini") }, icon("mini")), h("button.ico.small", { "data-tip": "Fermer le lecteur", "aria-label": "Fermer le lecteur", onclick: close }, icon("x")))), el.wave);
  wavePointer(); deckPointer(); jogPointer();
  el.zoom.append(strip.el); strip.el.append(flags);
  new ResizeObserver(raf(() => { waveW = 0; paint(); })).observe(el.wave); new ResizeObserver(raf(() => { deckW = 0; deck(); })).observe(el.zoom);
  setVolume(volume());
}
/* Ce qui est chargé sur la platine : titre, pochette, tempo, tonalité. */
let who = "";
function build() {
  const t = track(P.uid || P.twin); if (!el.box) make(); document.documentElement.classList.add("has-player");
  if (P.big && !["track", "result"].includes(P.kind)) big(false); result();
  const sig = [P.kind, P.id, P.title, P.artist, P.coverSrc, t?.cv, t?.genre, t?.bpm, t?.cam].join("|"); if (sig === who) return; who = sig;
  const art = () => (P.item && !P.coverSrc ? icon("music") : P.coverSrc ? h("img", { src: P.coverSrc, alt: "" }) : cover(t, 5));
  fill(el.jog, (el.disc = platter("", art()))); fill(el.bigJog, (el.disc2 = platter("large", P.coverSrc ? art() : cover(t, 11))));
  el.title.textContent = tr(P.title || "Sans titre"); el.artist.textContent = P.artist || ""; el.title.dataset.tip = `${P.artist ? P.artist + " – " : ""}${P.title}`;
  el.bpm.textContent = tr(t?.bpm ? bpm(t.bpm) : P.kind === "mix" ? "MIX" : "–"); el.key.hidden = !t?.cam; if (t?.cam) { el.key.textContent = t.cam; el.key.style.setProperty("--k", keyColor(t.cam)); el.key.dataset.tip = t.key; }
  el.box.style.setProperty("--tint", t ? styleColor(t.genre) : "var(--accent)");
  paint(); lights();
}
/* Ce que la platine montre en plus pour un résultat. */
function result() {
  const it = P.item, on = !!it; el.box.classList.toggle("online", on); el.ab.hidden = !hear.comparing(); el.ab.dataset.tip = tr(on ? "Écouter ton fichier au même endroit" : "Revenir au résultat"); el.ab.setAttribute("aria-pressed", String(!on && !el.ab.hidden));
  el.res.hidden = !on; el.site.hidden = !on; el.box.classList.toggle("warn", on && !!P.note && !P.wait); if (!on) { el.prev.disabled = el.next.disabled = false; return; }
  el.site.textContent = tr(P.note || P.site); el.mode.hidden = !hear.can(it); for (const b of el.mode.children) b.setAttribute("aria-pressed", String((b.dataset.v === "1") === (P.site ? !P.clip : hear.whole())));
  const u = hear.page(); el.link.hidden = !u; el.link.dataset.tip = tr("Ouvrir la page"); el.link.setAttribute("aria-label", tr("Ouvrir la page")); el.pick.hidden = !it.pick; const i = hear.place(); el.prev.disabled = i < 0; el.next.disabled = i < 0 || i >= hear.many() - 1;
}
/* Une fenêtre est ouverte par-dessus : la platine s'y installe, sinon elle ne serait plus cliquable. */
let home = null;
export function dock() {
  if (!el.box) return; const d = P.kind === "result" ? [...document.querySelectorAll("dialog[open]:not(.out)")].pop() : null, at = d || home; if (!home) home = el.box.parentNode; if (!at || el.box.parentNode === at) return;
  if (d) { d.append(el.box); d.addEventListener("close", () => dock(), { once: true }); } else { const z = $("#dropzone"); home.insertBefore(el.box, z?.parentNode === home ? z : null); } el.box.classList.toggle("in-dlg", !!d); waveW = deckW = 0; if (P.kind) paint();
}
function volDrag(e) {
  const r = el.vol.getBoundingClientRect(), mv = (ev) => setVolume(clamp((ev.clientX - r.left) / r.width, 0, 1));
  mv(e); addEventListener("pointermove", mv); addEventListener("pointerup", () => removeEventListener("pointermove", mv), { once: true });
}
/* Voyants : vert quand ça joue, il clignote en pause ; CUE reste allumé quand on est sur son point. */
function lights() {
  if (!el.box) return; const on = P.playing || P.wait && P.kind === "result", at = !on && Math.abs(P.pos - P.cue) < 0.03; el.play.dataset.l = on ? "on" : "blink"; el.cue.dataset.l = on ? "" : at ? "on" : "blink"; el.play.setAttribute("aria-label", tr(on ? "Pause" : "Lecture"));
  el.at.style.left = `${clamp(P.cue / (P.dur || 1), 0, 1) * 100}%`; el.at.hidden = !["track", "result"].includes(P.kind); el.box.classList.toggle("wait", P.kind === "result" && P.wait);
}

/* ------------------------------------------------------------------ onde d'ensemble */
const gridOf = () => P.cues.find((c) => c.kind === "grid"), shown = () => P.cues.filter((c) => c.kind !== "grid");
/* Les passages chantés de ce qui joue (un morceau, ou tout un mix). */
const sungNow = () => (P.kind === "track" ? passages(track(P.uid)) : P.voice || []);
/* L'onde d'un son qu'on ne peut pas lire nous-mêmes (YouTube) : des barres égales, sans faire semblant. */
function plainWave(x, W, H, d) { x.fillStyle = palette().rest; const w = Math.max(1, Math.round(2 * d)), hh = Math.round(H * 0.16); for (let i = 0; i < W; i += w * 2) x.fillRect(i, (H - hh) / 2, w, hh); }
function paint() {
  if (!el.box || !P.kind) return; if (!waveW) waveW = el.wave.clientWidth;
  const [x, W, H, d] = sharp(el.cv);
  if (P.paintWith) P.paintWith(x, W, H, d, false);
  else if (P.wave) drawBars(x, P.wave, W, H, d, { b: Math.min(P.wave.n, P.dur / P.wave.hop), step: (rem() * (H > 110 * d ? 9 : 7)) / 16 });
  else plainWave(x, W, H, d);
  const cues = shown(), D = P.dur || 1, pc = (s) => `${(s / D) * 100}%`;
  fill(el.marks, cues.map((c, i) => h("button.p-cue", { style: { left: pc(c.pos), "--c": c.color }, "aria-label": c.name, "data-tip": `${c.name} · ${time(c.pos)}${i < 8 ? ` · touche ${i + 1}` : ""}`, onclick: (e) => { e.stopPropagation(); seek(c.pos); resume(); }, onpointerdown: (e) => e.stopPropagation(), oncontextmenu: (e) => { e.preventDefault(); e.stopPropagation(); cueMenu(e, c); } })));
  const sec = cues.filter((c) => c.kind !== "rb");
  fill(el.sections, sec.map((c, i) => h("i", { style: { left: pc(c.pos), width: pc((sec[i + 1]?.pos ?? D) - c.pos), "--c": c.color } })));
  fill(el.voice, sungNow().map(([a, b]) => h("i", { style: { left: pc(a), width: pc(b - a) }, "data-tip": "Ici, ça chante" })));
  pads(cues); stems(); el.beats.hidden = !gridOf()?.bpm; el.tempo.classList.toggle("free", el.beats.hidden); ride(); deck(); tick(true);
}
/* Un pad par repère, huit au minimum : un pad éteint attend un repère. */
function pads(cues) {
  const K = "ABCDEFGH", one = (c, i) => h("button.pad", { style: { "--c": c.color }, "data-tip": i < 8 ? `Touche ${i + 1} · clic droit pour déplacer ou supprimer` : "Clic droit pour déplacer ou supprimer", onclick: () => { seek(c.pos); resume(); }, oncontextmenu: (e) => { e.preventDefault(); cueMenu(e, c); } }, h("b", K[i] || String(i + 1)), h("span", c.name), h("small", time(c.pos)));
  fill(el.pads, cues.map(one), P.kind === "track" && Array.from({ length: Math.max(1, 8 - cues.length) }, (_, k) => h("button.pad.off", { "data-tip": "Poser un repère ici", onclick: (e) => addCueMenu(e.currentTarget, P.pos) }, h("b", K[cues.length + k] || ""), icon("plus", K[cues.length + k] ? "" : "see"))));
}
function wavePointer() {
  let r = null; const at = (e) => { r = r || el.wave.getBoundingClientRect(); return clamp((e.clientX - r.left) / r.width, 0, 1) * P.dur; };
  el.wave.addEventListener("pointerenter", () => { r = null; });
  el.wave.addEventListener("pointerdown", (e) => {
    if (e.button) return; r = null;
    const mv = (ev) => seek(at(ev)); mv(e); el.wave.setPointerCapture(e.pointerId);
    el.wave.addEventListener("pointermove", mv); el.wave.addEventListener("pointerup", () => el.wave.removeEventListener("pointermove", mv), { once: true });
  });
  el.wave.addEventListener("pointermove", (e) => { const s = at(e); el.hover.style.transform = `translateX(${(s / (P.dur || 1)) * r.width}px)`; el.hover.firstChild.textContent = time(s); });
  el.wave.addEventListener("contextmenu", (e) => { e.preventDefault(); if (P.kind === "track") addCueMenu(e, at(e)); });
  el.wave.addEventListener("keydown", (e) => { if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); e.stopPropagation(); seek(P.pos + (e.key === "ArrowRight" ? 5 : -5)); } });
}

/* ------------------------------------------------------------------ ce qui bouge */
/* La tête de lecture, le plateau et l'onde agrandie sont des animations longues comme le morceau : c'est la carte
   graphique qui les fait avancer, au rythme du son. Le programme ne fait que les recaler. */
const TURN = 1.8, moves = [];
/* Un halo bat sur chaque temps du morceau, plus fort sur le premier de la mesure. Au-delà de 165 BPM, un temps sur deux. */
const BEAT = (n) => Array.from({ length: n }, (_, k) => [{ opacity: k ? 0.6 : 1, transform: "scale(1)", offset: k / n, easing: "cubic-bezier(.1,.6,.4,1)" }, { opacity: 0, transform: `scale(${k ? 1.11 : 1.18})`, offset: (k + 0.62) / n }, { opacity: 0, transform: "scale(1)", offset: (k + 0.999) / n }]).flat();
function pulse(D) {
  const g = gridOf(); if (!g?.bpm || !lively()) return; const n = g.bpm > 165 ? 2 : 4, bar = 240000 / g.bpm, first = (g.pos + (((1 - g.beat) % 4 + 4) % 4) * (60 / g.bpm)) * 1000 - bar;
  for (const e of [el.disc?.halo, P.big && el.disc2?.halo]) if (e) { const a = e.animate(BEAT(n), { duration: bar, delay: first, iterations: Math.ceil((D * 1000 - first) / bar) }); a.pause(); moves.push(a); }
}
function ride() {
  for (const a of moves.splice(0)) a.cancel(); const D = P.dur; if (!(D > 0) || !el.box) return;
  const go = (e, from, to) => { const a = e.animate([{ transform: from }, { transform: to }], { duration: D * 1000, fill: "both" }); a.pause(); moves.push(a); };
  go(el.head, "translateX(0)", `translateX(${waveW}px)`); go(el.done, "scaleX(1)", "scaleX(0)"); go(el.disc.mark, "rotate(0deg)", `rotate(${(D / TURN) * 360}deg)`);
  if (P.big) { go(el.disc2.mark, "rotate(0deg)", `rotate(${(D / TURN) * 360}deg)`); if (deckW) go(strip.el, "translateX(0)", `translateX(${(-D * deckW) / span()}px)`); }
  pulse(D);
  sync(true);
}
function sync(force) {
  const on = P.playing && media.readyState > 2 && !media.seeking && !P.wait; let t = P.pos * 1000; if (!on && P.big && deckW) { const k = ((deckW / span()) * (devicePixelRatio || 1)) / 1000; t = Math.round(t * k) / k; }      // à l'arrêt : pile sur un pixel, donc net
  for (const a of moves) { if (force || Math.abs(a.currentTime - t) > 28) a.currentTime = t; if (on !== (a.playState === "running")) on ? a.play() : a.pause(); }
}

/* ------------------------------------------------------------------ platine agrandie */
let opening = 0;
export function big(on) { P.big = on; document.documentElement.classList.toggle("deck-open", on); if (on) { el.box.classList.add("opening"); clearTimeout(opening); opening = setTimeout(() => el.box.classList.remove("opening"), 620); } el.jog.setAttribute("aria-label", tr(on ? "Réduire la platine" : "Agrandir la platine")); if (on) requestAnimationFrame(() => { deckW = 0; deck(); }); ride(); }
const strip = new Strip(), flags = h("div.dk-flags"), span = () => zoom * 2; let deckW = 0, deckH = 0, flagSig = "";
const zoomBy = (k) => { zoom = clamp(zoom * k, 1.5, 30); deck(true); };
/* Avancer ou reculer d'un nombre de temps, calé sur le tempo. */
function hop(n) { const g = gridOf(), b = g?.bpm || track(P.uid)?.bpm; seek(P.pos + (b ? (n * 60) / b : n / 2)); }
function deck(moved) {
  if (!P.big || !el.zoom) return; if (!deckW) { deckW = el.zoom.clientWidth; deckH = el.zoom.clientHeight; moved = true; } if (!deckW) return;
  const d = devicePixelRatio || 1, pps = deckW / span(); strip.el.hidden = !P.wave;
  if (P.wave) { strip.use(P.wave, pps * d, Math.round(deckH * d), d, gridOf()); strip.show(P.pos - span() / 2, P.pos + span() / 2); }
  const sig = JSON.stringify([pps, P.cues.map((c) => [c.name, c.pos, c.color, c.kind]), P.vs, P.uid, P.id]);
  if (sig !== flagSig) { flagSig = sig; const px = (s) => `${(s * pps).toFixed(2)}px`; fill(flags, sungNow().map(([a, b]) => h("i.dk-vo", { style: { left: px(a), width: px(b - a) } })), shown().map((c) => h("i.dk-cue", { style: { left: px(c.pos), "--c": c.color } }, h("span", c.name)))); }
  if (moved) ride();
}
function deckPointer() {
  el.zoom.addEventListener("wheel", (e) => { e.preventDefault(); zoomBy(e.deltaY > 0 ? 1.18 : 0.85); }, { passive: false });
  el.zoom.addEventListener("pointerdown", (e) => {
    if (e.button) return; const was = P.playing, x0 = e.clientX, p0 = P.pos, k = span() / el.zoom.clientWidth; let moved = false;
    el.zoom.setPointerCapture(e.pointerId); el.zoom.classList.add("grab");
    const mv = (ev) => { if (!moved && Math.abs(ev.clientX - x0) <= 3) return; if (!moved) pause(); moved = true; seek(p0 - (ev.clientX - x0) * k); };
    el.zoom.addEventListener("pointermove", mv);
    el.zoom.addEventListener("pointerup", () => { el.zoom.removeEventListener("pointermove", mv); el.zoom.classList.remove("grab"); if (moved && was) resume(); if (!moved) toggle(); }, { once: true });
  });
  el.zoom.addEventListener("contextmenu", (e) => { e.preventDefault(); if (P.kind !== "track") return; const r = el.zoom.getBoundingClientRect(); addCueMenu(e, P.pos - span() / 2 + ((e.clientX - r.left) / r.width) * span()); });
}
/* Le plateau se tourne à la main : un tour vaut 1,8 seconde, comme un vinyle à 33 tours. */
function jogPointer() {
  const J = el.bigJog, ang = (e, r) => Math.atan2(e.clientY - r.top - r.height / 2, e.clientX - r.left - r.width / 2);
  J.addEventListener("pointerdown", (e) => {
    if (e.button || !P.kind) return; const r = J.getBoundingClientRect(), was = P.playing; let a = ang(e, r), pos = P.pos, moved = false; J.setPointerCapture(e.pointerId); J.classList.add("grab");
    const mv = (ev) => { const b = ang(ev, r); let d = b - a; if (d > Math.PI) d -= 2 * Math.PI; if (d < -Math.PI) d += 2 * Math.PI; if (!moved && Math.abs(d) < 0.03) return; if (!moved) pause(); moved = true; a = b; pos = clamp(pos + (d / (2 * Math.PI)) * TURN, 0, P.dur); seek(pos); };
    J.addEventListener("pointermove", mv); J.addEventListener("pointerup", () => { J.removeEventListener("pointermove", mv); J.classList.remove("grab"); if (moved && was) resume(); if (!moved) toggle(); }, { once: true });
  });
}

/* ------------------------------------------------------------------ repères */
const point = (e) => (e.getBoundingClientRect ? e : { getBoundingClientRect: () => ({ left: e.clientX, right: e.clientX, top: e.clientY, bottom: e.clientY, width: 0, height: 0 }) });
const cueDo = act(async (args) => { const uid = P.uid; const r = await api("cues", { uid, ...args }); if (P.uid === uid) { P.cues = r.cues; paint(); } });
function addCueMenu(e, pos) {
  menu(point(e), [{ title: `Repère à ${time(pos)} (calé sur la mesure)` }, ...S.info.cueKinds.map((k) => ({ label: k.label, swatch: k.color, onclick: () => cueDo({ action: "add", kind: k.id, pos }) })), { sep: 1 },
    { label: "Trouver les repères tout seul", icon: "spark", onclick: () => cueDo({ action: "detect" }) }, P.cues.length > 0 && { label: "Effacer tous les repères", icon: "trash", danger: true, onclick: () => cueDo({ action: "clear" }) }]);
}
function cueMenu(e, c) {
  if (c.kind === "rb") return;
  menu(point(e), [{ title: `${c.name} · ${time(c.pos)}` }, { label: "Écouter d'ici", icon: "play", onclick: () => { seek(c.pos); resume(); } }, { label: "Déplacer à la position actuelle", icon: "drag", onclick: () => cueDo({ action: "move", pos: c.pos, to: P.pos }) }, { label: "Supprimer", icon: "trash", danger: true, onclick: () => cueDo({ action: "delete", pos: c.pos }) }]);
}
export const jumpCue = (n) => { const c = shown()[n]; if (c) { seek(c.pos); resume(); el.pads?.children[n]?.animate([{ filter: "brightness(1.8)" }, { filter: "none" }], 260); } };

/* ------------------------------------------------------------------ afficheur */
/* Vingt fois par seconde pendant la lecture : les chiffres, les temps, le niveau. En pause, plus rien ne travaille. */
let waveW = 0, lastT = -1, lastS = -1, lastB = -2, lv = [0, 0], lq = [-1, -1], timer = 0;
function tick(force) {
  if (!P.kind || !el.box) return; const pos = P.pos, D = P.dur || media.duration || 1, s = Math.floor(pos), t = lively() ? Math.floor(pos * 10) : s;
  if (force || t !== lastT) { lastT = t; el.tenth.textContent = lively() ? "." + (t % 10) : ""; if (force || s !== lastS) { lastS = s; el.now.textContent = time(s); el.left.textContent = "−" + time(Math.max(0, D - pos)); el.wave.setAttribute("aria-valuetext", time(s)); bus.emit("time", pos); } }
  const g = gridOf(); if (g?.bpm) { const n = Math.floor(((pos - g.pos) * g.bpm) / 60 + 0.05) + g.beat - 1, b = ((n % 4) + 4) % 4; if (b !== lastB) { lastB = b; el.beats.dataset.b = b; } }
  watch(pos); sync(force); if (P.big) deck(); bus.emit("frame", force); if (force) lights(); if (P.end && pos >= P.end) { P.end = 0; pause(); }
}
/* Niveau : la crête du moment, en décibels, sur douze voyants. */
function meter() {
  let live = false; ears.forEach((a, k) => { let v = 0; if (P.playing) { a.getByteTimeDomainData(bins); let m = 0; for (let i = 0; i < bins.length; i++) { const y = Math.abs(bins[i] - 128); if (y > m) m = y; } v = m > 1 ? clamp(1 + (20 * Math.log10(m / 128)) / 33, 0, 1) : 0; } lv[k] = Math.max(v, lv[k] - 0.09); const q = Math.round(lv[k] * 12); if (q !== lq[k]) { lq[k] = q; el.shades[k].style.transform = `scaleY(${1 - q / 12})`; } if (q) live = true; });
  return live;
}
function loop() {
  timer = 0; if (!P.kind || !el.box) return; const on = P.playing; if (on && !document.hidden) tick(); else if (on) { watch(P.pos); if (P.end && P.pos >= P.end) { P.end = 0; pause(); } }
  let live = ears.length > 0 && lively() && meter(); if (desk && P.big && pistes.meter(el.stems, desk, on)) live = true; if (on || live) timer = setTimeout(loop, 50);
}
const wake = () => { if (!timer) timer = setTimeout(loop, 0); };
/* Les mêmes réactions, que le son vienne de l'appli ou d'un site. */
function follow(m) {
  const on = (ev, f) => m.addEventListener(ev, () => m === media && f());
  for (const ev of ["loadedmetadata", "durationchange"]) on(ev, () => { if (pendingSeek != null) { m.currentTime = pendingSeek; pendingSeek = null; } const was = P.dur; if (m.duration && isFinite(m.duration)) P.dur = m.duration; if (Math.abs(P.dur - was) > 0.2) paint(); else tick(true); });
  for (const ev of ["play", "pause", "ended"]) on(ev, () => { if (ev !== "play") P.wait = false; document.documentElement.classList.toggle("is-playing", P.playing); lights(); wake(); tick(true); bus.emit("playstate", P); if (P.kind === "result") hear.said(); outside(); });
  on("timeupdate", () => { if (P.parts) outside(); });
  for (const ev of ["seeked", "playing", "waiting"]) on(ev, () => { if (P.kind === "result" && ev !== "seeked") { P.wait = ev === "waiting"; lights(); if (!P.wait) hear.said(); } sync(true); });
}
for (const a of [audio, spare]) {
  follow(a); a.addEventListener("ended", () => { if (a === media && P.kind === "track") step(1); });
  a.addEventListener("error", () => { if (a !== audio) return blend && !blend.over && (blend = { dead: true }); if (!a.getAttribute("src") || media !== a) return; if (P.kind === "result") return hear.noSound(); const w = S.work || {}; toast(w.away?.length || w.lib ? "Lecture impossible : son disque n’est pas branché." : "Lecture impossible : le fichier a peut-être été déplacé.", "error"); if (!w.away?.length && !w.lib) api("look", {}, { quiet: true }).catch(() => {}); });
}
bus.on("tracks", (ids) => { if (P.uid && ids.has(P.uid)) { const t = track(P.uid); if (!t) return close(); P.title = t.title || t.file; P.artist = t.artist; const v = t.vs; build(); outside(); if (v !== P.vs) { P.vs = v; paint(); } } });
bus.on("split", stems); bus.on("tracks", (ids) => { if (P.kind === "track" && ids.has(P.uid) && !!track(P.uid)?.stems !== !!P.stems) reloadStems(); });
const reloadStems = async () => { const uid = P.uid, d = await api("detail", { uid }, { quiet: true }).catch(() => null); if (!d || P.uid !== uid) return; if (desk && !d.stems) { const at = P.pos, on = P.playing; route(null); audio.src = `/audio/${uid}.wav`; pendingSeek = at; if (on) resume(); } P.stems = d.stems || null; stems(); };
bus.on("library", () => { if (P.uid < 0 && !track(P.uid)) close(); });
bus.on("palette", () => { waveW = deckW = 0; strip.sig = ""; paint(); });
export const redraw = () => paint();
