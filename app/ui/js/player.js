/* Le lecteur : une platine. Plateau qui tourne, CUE et PLAY lumineux, temps de la mesure, niveau de sortie ;
   agrandie, l'onde défile sous la tête de lecture et chaque repère a son pad. */
import { $, h, add, fill, icon, api, act, bus, time, bpm, clamp, raf, menu, toast, animated, lively } from "./lib.js";
import { S, memo, track, keyColor, styleColor } from "./store.js";
import { loadWave, drawWave, sharp, palette, Strip } from "./wave.js";
import { cover, platter } from "./parts.js";
import { passages } from "./sons.js";
import { stopPreview } from "./hear.js";
import { announce } from "./encours.js";
export { preview, previewing, previewPart, stopPreview } from "./hear.js";

const audio = new Audio();
audio.preload = "auto";
export const P = { uid: 0, kind: "", queue: [], wave: null, cues: [], dur: 0, big: false, title: "", artist: "", get pos() { return audio.currentTime || 0; }, get playing() { return !audio.paused && !audio.ended; }, end: 0, cue: 0 };
let ctx = null, ears = [], bins = null, el = {}, zoom = 6, pendingSeek = null;

/* ------------------------------------------------------------------ niveau de sortie, à gauche et à droite */
function wire() {
  if (ctx) { ctx.state === "suspended" && ctx.resume(); return; }
  if (!lively()) return;                                 // PC lent : le son va droit aux enceintes, sans mesure
  try {
    ctx = new AudioContext({ latencyHint: "playback" });
    const src = ctx.createMediaElementSource(audio), cut = ctx.createChannelSplitter(2); src.connect(ctx.destination); src.connect(cut);
    ears = [0, 1].map((k) => { const a = ctx.createAnalyser(); a.fftSize = 512; cut.connect(a, k); return a; }); bins = new Uint8Array(512);
  } catch (e) { console.warn(e); }
}

/* ------------------------------------------------------------------ commandes */
export async function play(uid, { at = 0, queue, stopAt = 0 } = {}) {
  const t = track(uid);
  if (!t) return;
  if (queue) P.queue = queue;
  P.end = stopAt;
  if (P.uid === uid && P.kind === "track") { if (at) seek(at); resume(); return; }
  P.cues = []; P.cue = 0;
  open({ kind: "track", uid, src: `/audio/${uid}.wav`, dur: t.dur, title: t.title || t.file, artist: t.artist, at });
  const [w, d] = await Promise.all([loadWave(uid, t.cv), api("detail", { uid }, { quiet: true }).catch(() => null)]);
  if (P.uid !== uid) return;
  P.wave = w; P.cues = d?.cues || []; const g = gridOf(); if (g && g.pos < 4 && !P.cue) P.cue = Math.max(0, g.pos);
  if (w && Math.abs(w.n * w.hop - P.dur) > 3) P.dur = w.n * w.hop;
  paint();
}
/* Autre son : un mix, un aperçu de mashup. draw : dessin de sa forme d'onde. */
export function playUrl({ kind, id, src, dur, title, artist, at = 0, stopAt = 0, cover: cv, paintWith, cues = [], voice = [], parts = null }) {
  if (P.kind === kind && P.id === id) { P.end = stopAt; seek(at); resume(); return; }
  Object.assign(P, { cues, voice, end: stopAt, cue: 0 });
  open({ kind, uid: 0, id, src, dur, title, artist, at, cv, paintWith, parts });
}
function open({ kind, uid, id, src, dur, title, artist, at, cv, paintWith, parts = null }) {
  stopPreview();
  Object.assign(P, { kind, uid, id: id ?? uid, dur, title, artist, wave: null, coverSrc: cv, paintWith, parts });
  audio.src = src; pendingSeek = at || null;
  audio.volume = volume(); wire(); build(); resume();
  bus.emit("playing", P); outside();
}
/* Annoncé à Windows. Dans un mix : le morceau qu'on entend, pas le nom du mix. */
const cmd = { play: () => resume(), pause: () => pause(), step: (d) => step(d), jump: (d) => seek(P.pos + d), seek: (s) => seek(s) };
function outside() {
  if (!P.kind) return announce("deck", null);
  const c = P.parts?.reduce((a, x) => (P.pos >= x.start ? x : a), P.parts[0]), t = track(c ? c.uid : P.uid), art = t?.cv ? `/cover/${t.uid}?s=512&v=${t.cv}` : c ? "" : (P.coverSrc || "").replace("s=256", "s=512");
  announce("deck", { title: c?.title || P.title, artist: c?.artist || P.artist, album: t?.album || "", cover: art, color: t ? styleColor(t.genre) : "", playing: P.playing, cmd });
}
export function resume() { stopPreview(); wire(); audio.play().catch((e) => { if (!["AbortError", "NotAllowedError", "NotSupportedError"].includes(e.name)) toast("Ce fichier ne peut pas être lu.", "error"); }); }
export const pause = () => audio.pause();
export const toggle = () => { if (!P.kind) return playFirst(); P.playing ? pause() : resume(); };
let playFirst = () => {};
export const onEmptyPlay = (f) => { playFirst = f; };
export function seek(s) { s = clamp(s, 0, Math.max(0, (P.dur || audio.duration || 0) - 0.05)); if (audio.readyState < 1) pendingSeek = s; else audio.currentTime = s; tick(true); }
export function step(d) {
  const q = P.queue.filter((u) => track(u)); if (!q.length || P.kind !== "track") return;
  if (d < 0 && P.pos > 4) return seek(0);
  const i = q.indexOf(P.uid), n = q[i + d];
  if (n) play(n); else if (d < 0) seek(0);
}
export function close() { audio.pause(); audio.removeAttribute("src"); audio.load(); P.kind = ""; P.uid = 0; P.big = false; document.documentElement.classList.remove("has-player", "deck-open"); bus.emit("playing", P); outside(); }
/* Avant un rangement : on lâche les fichiers (Windows ne déplace pas un fichier ouvert). */
export function release() { if (P.kind === "track") close(); }
export const volume = () => clamp(+memo.get("vol", 0.85) || 0, 0, 1);
export function setVolume(v) { if (v !== volume()) memo.set("vol", v); audio.volume = v; el.vol?.style.setProperty("--v", v); }

/* CUE, comme sur une platine : en lecture, retour au point de départ ; en pause, le point est posé ici. Tenu
   appuyé sur ce point, on écoute tant qu'on appuie. */
let held = false;
export function cueDown() { if (!P.kind || held) return; if (P.playing) { pause(); seek(P.cue); } else if (Math.abs(P.pos - P.cue) < 0.03) { held = true; resume(); } else { P.cue = P.pos; lights(); } }
export function cueUp() { if (!held) return; held = false; pause(); seek(P.cue); }
addEventListener("pointerup", cueUp); addEventListener("blur", cueUp);

/* ------------------------------------------------------------------ construction */
function make() {
  const vu = () => h("i", h("b"));
  el = {
    box: $("#player"), jog: h("button.p-jog", { "aria-label": "Agrandir la platine", onclick: () => (P.kind === "mix" ? bus.emit("goto", { page: "mixer", arg: { tab: "mix" } }) : big(!P.big)) }), title: h("div.p-title"), artist: h("div.p-artist"),
    cue: h("button.rd.cue", { "aria-label": "Cue", "data-tip": "Cue : en pause, pose le point de départ ici. En lecture, y retourne.", onpointerdown: (e) => { if (!e.button) cueDown(); } }, h("span", "CUE")), play: h("button.rd.play", { "aria-label": "Lecture", onclick: toggle }, icon("play"), icon("pause")),
    wave: h("div.p-wave", { tabindex: "0", role: "slider", "aria-label": "Position" }), cv: h("canvas"), done: h("i.p-done"), head: h("i.p-head"), hover: h("i.p-hover", h("span")), marks: h("div.p-marks"), sections: h("div.p-sections"), voice: h("div.p-voice"), at: h("i.p-at"),
    now: h("b"), tenth: h("small"), left: h("span"), bpm: h("b"), beats: h("span.beats", h("i"), h("i"), h("i"), h("i")), key: h("div.p-key"), vu: h("span.vu", { "aria-hidden": "true" }, vu(), vu()),
    vol: h("div.vol", { "data-tip": "Volume", role: "slider", "aria-label": "Volume", onpointerdown: volDrag, onwheel: (e) => { e.preventDefault(); setVolume(clamp(volume() - Math.sign(e.deltaY) * 0.05, 0, 1)); } }, h("i")),
    zoom: h("div.deck-wave"), pads: h("div.pads"), bigJog: h("div.dk-jog", { "data-tip": "Tourne-le pour te déplacer" }),
  };
  el.shades = [...el.vu.querySelectorAll("b")]; el.time = h("div.p-time.dg", h("span.p-now", el.now, el.tenth), el.left); el.tempo = h("div.p-bpm.dg", el.bpm, el.beats);
  add(el.wave, [el.cv, el.done, el.voice, el.sections, el.marks, el.at, el.hover, el.head]);
  const jump = (n) => h("button.key", { "data-tip": n < 0 ? `Reculer de ${-n} temps` : `Avancer de ${n} temps`, onclick: () => hop(n) }, n < 0 && icon("left"), String(Math.abs(n)), n > 0 && icon("right"));
  el.jumps = h("div.dk-keys", jump(-16), jump(-4), jump(4), jump(16));
  fill(el.box, h("div.deck", h("div.dk-side", el.bigJog, el.jumps), h("div.dk-main", h("div.dk-wave", el.zoom, h("i.dk-head"), h("div.dk-zoom", h("button.key", { "aria-label": "Voir plus large", "data-tip": "Voir plus large (molette)", onclick: () => zoomBy(1.4) }, icon("minus")), h("button.key", { "aria-label": "Voir de plus près", "data-tip": "Voir de plus près (molette)", onclick: () => zoomBy(0.7) }, icon("plus")))), el.pads)),
    h("div.p-row", el.jog, el.cue, el.play, h("div.p-skip", h("button.key", { "aria-label": "Précédent", onclick: () => step(-1) }, icon("prev")), h("button.key", { "aria-label": "Suivant", onclick: () => step(1) }, icon("next"))), h("div.p-names", el.title, el.artist), el.wave, el.time, el.tempo, el.key, h("div.p-out", el.vu, el.vol),
      h("div.p-end", h("button.ico.small", { "data-tip": "Mini-lecteur", "aria-label": "Mini-lecteur", onclick: () => bus.emit("mini") }, icon("mini")), h("button.ico.small", { "data-tip": "Fermer le lecteur", "aria-label": "Fermer le lecteur", onclick: close }, icon("x")))));
  wavePointer(); deckPointer(); jogPointer();
  el.zoom.append(strip.el); strip.el.append(flags);
  new ResizeObserver(raf(() => { waveW = 0; paint(); })).observe(el.wave); new ResizeObserver(raf(() => { deckW = 0; deck(); })).observe(el.zoom);
  setVolume(volume());
}
/* Ce qui est chargé sur la platine : titre, pochette, tempo, tonalité. */
let who = "";
function build() {
  const t = track(P.uid); if (!el.box) make(); document.documentElement.classList.add("has-player");
  if (P.big && P.kind !== "track") big(false);
  const sig = [P.kind, P.id, P.title, P.artist, P.coverSrc, t?.cv, t?.genre, t?.bpm, t?.cam].join("|"); if (sig === who) return; who = sig;
  const art = () => (P.coverSrc ? h("img", { src: P.coverSrc, alt: "" }) : cover(t, 5));
  fill(el.jog, (el.disc = platter("", art()))); fill(el.bigJog, (el.disc2 = platter("large", P.coverSrc ? art() : cover(t, 11))));
  el.title.textContent = P.title || "Sans titre"; el.artist.textContent = P.artist || ""; el.title.dataset.tip = `${P.artist ? P.artist + " – " : ""}${P.title}`;
  el.bpm.textContent = t?.bpm ? bpm(t.bpm) : P.kind === "mix" ? "MIX" : "–"; el.key.hidden = !t?.cam; if (t?.cam) { el.key.textContent = t.cam; el.key.style.setProperty("--k", keyColor(t.cam)); el.key.dataset.tip = t.key; }
  el.box.style.setProperty("--tint", t ? styleColor(t.genre) : "var(--accent)");
  paint(); lights();
}
function volDrag(e) {
  const r = el.vol.getBoundingClientRect(), mv = (ev) => setVolume(clamp((ev.clientX - r.left) / r.width, 0, 1));
  mv(e); addEventListener("pointermove", mv); addEventListener("pointerup", () => removeEventListener("pointermove", mv), { once: true });
}
/* Voyants : vert quand ça joue, il clignote en pause ; CUE reste allumé quand on est sur son point. */
function lights() {
  if (!el.box) return; const on = P.playing, at = !on && Math.abs(P.pos - P.cue) < 0.03; el.play.dataset.l = on ? "on" : "blink"; el.cue.dataset.l = on ? "" : at ? "on" : "blink"; el.play.setAttribute("aria-label", on ? "Pause" : "Lecture");
  el.at.style.left = `${clamp(P.cue / (P.dur || 1), 0, 1) * 100}%`; el.at.hidden = P.kind !== "track";
}

/* ------------------------------------------------------------------ onde d'ensemble */
const gridOf = () => P.cues.find((c) => c.kind === "grid"), shown = () => P.cues.filter((c) => c.kind !== "grid");
/* Les passages chantés de ce qui joue (un morceau, ou tout un mix). */
const sungNow = () => (P.kind === "track" ? passages(track(P.uid)) : P.voice || []);
function paint() {
  if (!el.box || !P.kind) return; if (!waveW) waveW = el.wave.clientWidth;
  const [x, W, H, d] = sharp(el.cv);
  if (P.paintWith) P.paintWith(x, W, H, d, false);
  else if (P.wave) drawWave(x, P.wave, W, H, { bar: Math.max(1, Math.round(d)), b: P.dur / P.wave.hop });
  else { x.fillStyle = palette().rest; for (let i = 0; i < W; i += 4 * d) x.fillRect(i, H / 2 - d, 2 * d, 2 * d); }
  const cues = shown(), D = P.dur || 1, pc = (s) => `${(s / D) * 100}%`;
  fill(el.marks, cues.map((c, i) => h("button.p-cue", { style: { left: pc(c.pos), "--c": c.color }, "aria-label": c.name, "data-tip": `${c.name} · ${time(c.pos)}${i < 8 ? ` · touche ${i + 1}` : ""}`, onclick: (e) => { e.stopPropagation(); seek(c.pos); resume(); }, onpointerdown: (e) => e.stopPropagation(), oncontextmenu: (e) => { e.preventDefault(); e.stopPropagation(); cueMenu(e, c); } })));
  const sec = cues.filter((c) => c.kind !== "rb");
  fill(el.sections, sec.map((c, i) => h("i", { style: { left: pc(c.pos), width: pc((sec[i + 1]?.pos ?? D) - c.pos), "--c": c.color } })));
  fill(el.voice, sungNow().map(([a, b]) => h("i", { style: { left: pc(a), width: pc(b - a) }, "data-tip": "Ici, ça chante" })));
  pads(cues); el.beats.hidden = !gridOf()?.bpm; el.tempo.classList.toggle("free", el.beats.hidden); ride(); deck(); tick(true);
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
function ride() {
  for (const a of moves.splice(0)) a.cancel(); const D = P.dur; if (!(D > 0) || !el.box) return;
  const go = (e, from, to) => { const a = e.animate([{ transform: from }, { transform: to }], { duration: D * 1000, fill: "both" }); a.pause(); moves.push(a); };
  go(el.head, "translateX(0)", `translateX(${waveW}px)`); go(el.done, "scaleX(0)", "scaleX(1)"); go(el.disc.mark, "rotate(0deg)", `rotate(${(D / TURN) * 360}deg)`);
  if (P.big) { go(el.disc2.mark, "rotate(0deg)", `rotate(${(D / TURN) * 360}deg)`); if (deckW) go(strip.el, "translateX(0)", `translateX(${(-D * deckW) / span()}px)`); }
  sync(true);
}
function sync(force) {
  const on = P.playing && audio.readyState > 2 && !audio.seeking; let t = P.pos * 1000; if (!on && P.big && deckW) { const k = ((deckW / span()) * (devicePixelRatio || 1)) / 1000; t = Math.round(t * k) / k; }      // à l'arrêt : pile sur un pixel, donc net
  for (const a of moves) { if (force || Math.abs(a.currentTime - t) > 28) a.currentTime = t; if (on !== (a.playState === "running")) on ? a.play() : a.pause(); }
}

/* ------------------------------------------------------------------ platine agrandie */
export function big(on) { P.big = on; document.documentElement.classList.toggle("deck-open", on); el.jog.setAttribute("aria-label", on ? "Réduire la platine" : "Agrandir la platine"); if (on) requestAnimationFrame(() => { deckW = 0; deck(); }); ride(); }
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
  if (!P.kind || !el.box) return; const pos = P.pos, D = P.dur || audio.duration || 1, s = Math.floor(pos), t = lively() ? Math.floor(pos * 10) : s;
  if (force || t !== lastT) { lastT = t; el.tenth.textContent = lively() ? "." + (t % 10) : ""; if (force || s !== lastS) { lastS = s; el.now.textContent = time(s); el.left.textContent = "−" + time(Math.max(0, D - pos)); el.wave.setAttribute("aria-valuetext", time(s)); bus.emit("time", pos); } }
  const g = gridOf(); if (g?.bpm) { const n = Math.floor(((pos - g.pos) * g.bpm) / 60 + 0.05) + g.beat - 1, b = ((n % 4) + 4) % 4; if (b !== lastB) { lastB = b; el.beats.dataset.b = b; } }
  sync(force); if (P.big) deck(); bus.emit("frame", force); if (force) lights(); if (P.end && pos >= P.end) { P.end = 0; pause(); }
}
/* Niveau : la crête du moment, en décibels, sur douze voyants. */
function meter() {
  let live = false; ears.forEach((a, k) => { let v = 0; if (P.playing) { a.getByteTimeDomainData(bins); let m = 0; for (let i = 0; i < bins.length; i++) { const y = Math.abs(bins[i] - 128); if (y > m) m = y; } v = m > 1 ? clamp(1 + (20 * Math.log10(m / 128)) / 33, 0, 1) : 0; } lv[k] = Math.max(v, lv[k] - 0.09); const q = Math.round(lv[k] * 12); if (q !== lq[k]) { lq[k] = q; el.shades[k].style.transform = `scaleY(${1 - q / 12})`; } if (q) live = true; });
  return live;
}
function loop() {
  timer = 0; if (!P.kind || !el.box) return; const on = P.playing; if (on && !document.hidden) tick(); else if (on) { if (P.end && P.pos >= P.end) { P.end = 0; pause(); } }
  const live = ears.length > 0 && lively() && meter(); if (on || live) timer = setTimeout(loop, 50);
}
const wake = () => { if (!timer) timer = setTimeout(loop, 0); };
audio.addEventListener("loadedmetadata", () => { if (pendingSeek != null) { audio.currentTime = pendingSeek; pendingSeek = null; } const was = P.dur; if (audio.duration && isFinite(audio.duration)) P.dur = audio.duration; if (Math.abs(P.dur - was) > 0.2) paint(); else tick(true); });
for (const ev of ["play", "pause", "ended"]) audio.addEventListener(ev, () => { document.documentElement.classList.toggle("is-playing", P.playing); lights(); wake(); tick(true); bus.emit("playstate", P); outside(); });
audio.addEventListener("timeupdate", () => { if (P.parts) outside(); });
for (const ev of ["seeked", "playing", "waiting"]) audio.addEventListener(ev, () => sync(true));
audio.addEventListener("ended", () => { if (P.kind === "track") step(1); });
audio.addEventListener("error", () => { if (!audio.getAttribute("src")) return; const w = S.work || {}; toast(w.away?.length || w.lib ? "Lecture impossible : son disque n’est pas branché." : "Lecture impossible : le fichier a peut-être été déplacé.", "error"); if (!w.away?.length && !w.lib) api("look", {}, { quiet: true }).catch(() => {}); });
bus.on("tracks", (ids) => { if (P.uid && ids.has(P.uid)) { const t = track(P.uid); if (!t) return close(); P.title = t.title || t.file; P.artist = t.artist; const v = t.vs; build(); outside(); if (v !== P.vs) { P.vs = v; paint(); } } });
bus.on("library", () => { if (P.uid < 0 && !track(P.uid)) close(); });
bus.on("palette", () => { waveW = deckW = 0; strip.sig = ""; paint(); });
export const redraw = () => paint();
export const reloadCues = async () => { if (P.kind !== "track") return; const d = await api("detail", { uid: P.uid }, { quiet: true }).catch(() => null); if (d) { P.cues = d.cues; paint(); } };
