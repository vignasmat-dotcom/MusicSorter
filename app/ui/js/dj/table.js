/* La table : deux platines, une console et une sortie casque. Tout ce qui fait du son est dans le fil audio (moteur.js, effets.js) ; ici, on branche les fils et on tient l'état à jour.
   Souris, clavier et contrôleur passent tous par les mêmes fonctions. */
import { api, act, bus, clamp, toast, num, debounce } from "../lib.js";
import { memo, track, styleColor } from "../store.js";
import { loadWave } from "../wave.js";
import { SOUNDS, make } from "./sons.js";
import { Sortie as Oreilles } from "../sortie.js";
import { heard as correction } from "../casque.js";
export { SOUNDS, num };

export const IDS = ["a", "b"], other = (id) => (id === "a" ? "b" : "a"), no = (id) => (id === "a" ? 1 : 2);
export const RANGES = [0.06, 0.1, 0.16, 0.5], PADS = ["reperes", "boucles", "sauts", "pistes", "effets", "effets2", "tons", "sons"];
const db = (x) => 10 ** (x / 20), P0 = { trim: 0.5, hi: 0.5, mid: 0.5, low: 0.5, fx: 0.5, vol: 1 };

class Side {
  constructor(id) { this.id = id; Object.assign(this, P0, { uid: 0, title: "", artist: "", dur: 0, bpm: 0, cam: "", grid: null, cues: [], wave: null, color: "var(--accent)", gain: 1, job: 0, loading: "", pfl: false, range: memo.get("dj", {}).range?.[id] || 0.06, tempo: 1, slider: 0.5, lock: true, quant: true, mode: "reperes", jump: 1, semis: 0, parts: [], cut: [], level: 0, meter: 0, slip: false }); this.rest(); }
  rest() { Object.assign(this, { pos: 0, v: 0, f: 0, playing: false, peek: false, loop: false, sync: this.sync || false, lead: false, touch: false, held: false, rolling: false, in: 0, out: 0, cue: 0, gap: NaN, got: 0 }); }
  /* La position qu'on entend à l'instant : la dernière connue, prolongée. */
  now(t = heardAt()) { const p = this.v && (ctx || away) ? this.pos + this.v * clamp(t - this.f, -0.2, 0.3) : this.pos; return this.loop && this.v > 0 && p >= this.out && this.pos < this.out ? p - (this.out - this.in) : p; }
  get beatLen() { return this.grid ? 60 / this.grid.bpm : 0.5; }
  get live() { return this.grid ? this.grid.bpm * this.tempo : 0; }
}
export const decks = { a: new Side("a"), b: new Side("b") };
export const desk = { cross: 0.5, master: memo.get("dj", {}).master ?? 0.9, phones: 0.8, mix: 0.5, smart: false, colors: false, preset: 0, curve: memo.get("dj", {}).curve || "plein", fx: { kind: "echo", beats: 1, level: 0.5, on: false, a: true, b: true }, vu: [0, 0], limit: 1, on: false, four: false, cueOut: "", played: [], tape: null };
export const prefs = () => memo.get("dj", {}); export const keep = (k) => memo.set("dj", { ...prefs(), ...k });
const say = (id, what = "") => bus.emit("dj", { id, what });

/* ------------------------------------------------------------------ allumer */
let ctx = null, N = {}, starting = null;
export const context = () => ctx;
/* La fenêtre détachée (miroir.js) montre ces mêmes platines sans faire de son : son horloge remplace celle du fil audio. */
let away = null; export const follow = (clock) => { away = clock; }; export const clock = () => heardAt(); export const hooks = { at: null, rec: null };
/* L'instant qui sort des enceintes en ce moment, en secondes du fil audio. */
function heardAt() { if (away) return away(); if (!ctx) return 0; const s = ctx.getOutputTimestamp?.(); return s?.performanceTime ? s.contextTime + (performance.now() - s.performanceTime) / 1000 : ctx.currentTime; }
export function power() { return (starting ||= start().catch((e) => { starting = null; throw e; })); }
export const awake = () => ctx?.state === "running";
export const wake = () => ctx && ctx.state !== "running" && ctx.resume().catch(() => {});
async function start() {
  ctx = new AudioContext({ latencyHint: "interactive" }); await Promise.all([ctx.audioWorklet.addModule("/js/dj/moteur.js"), ctx.audioWorklet.addModule("/js/dj/effets.js")]);
  const G = (v = 1) => { const g = ctx.createGain(); g.gain.value = v; return g; }, node = (n, o) => new AudioWorkletNode(ctx, n, { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [2], channelCount: 2, channelCountMode: "explicit", ...o });
  const pass = (type, f) => { const b = ctx.createBiquadFilter(); b.type = type; b.frequency.value = f; b.Q.value = type === "allpass" ? Math.SQRT1_2 : -3.0103; return b; }, line = (...x) => { x.reduce((p, q) => (p.connect(q), q)); return x; };
  N = { ears: new Oreilles(ctx, null), bus: G(), cue: G(), master: G(desk.master), out: node("sortie"), wet: G(), dry: G(), phones: G(desk.phones), split: ctx.createChannelSplitter(2), four: null };
  for (const id of IDS) {
    const d = node("platine", { numberOfInputs: 0, processorOptions: { id } }), trim = G(), sum = G(), color = node("effet", { processorOptions: { id } }), beat = node("effet", { processorOptions: { id } }), fader = G(), cross = G(), pfl = G(0), ear = ctx.createAnalyser(); ear.fftSize = 1024; ear.smoothingTimeConstant = 0.7;
    /* Trois bandes qui se recollent parfaitement : fermées, elles coupent vraiment. */
    const low = G(), mid = G(), hi = G(), A = 240, B = 2600; d.connect(trim); line(trim, pass("lowpass", A), pass("lowpass", A), pass("allpass", B), low, sum); const up = pass("highpass", A), up2 = pass("highpass", A); line(trim, up, up2); line(up2, pass("lowpass", B), pass("lowpass", B), mid, sum); line(up2, pass("highpass", B), pass("highpass", B), hi, sum);
    line(sum, color, fader, cross, beat, N.bus); color.connect(pfl); pfl.connect(N.cue); color.connect(ear);
    const w = new Worker("/js/dj/chargeur.js", { type: "module" }), c = new MessageChannel(); w.postMessage({ port: c.port1 }, [c.port1]); d.port.postMessage(["feed", c.port2], [c.port2]); w.onmessage = ({ data }) => fed(id, data); d.port.onmessage = ({ data }) => heard(id, data);
    N[id] = { d, trim, low, mid, hi, color, beat, fader, cross, pfl, ear, w, bins: new Float32Array(1024) };
  }
  line(N.bus, N.master, N.out); N.out.port.onmessage = ({ data: [k, a, b, g] }) => { if (k === "vu") { desk.vu = [Math.max(a, desk.vu[0] * 0.8), Math.max(b, desk.vu[1] * 0.8)]; desk.limit = g; } };
  N.cue.connect(N.dry); N.master.connect(N.wet); N.dry.connect(N.phones); N.wet.connect(N.phones); ctx.onstatechange = () => bus.emit("djpower"); ctx.onerror = () => { console.info("La sortie son s’est coupée : je la rouvre."); rescue(); }; tuneEars(); await route(); for (const id of IDS) { for (const k of Object.keys(P0)) set(id, k); if (decks[id].pfl) glide(N[id].pfl.gain, 1); } volumes(); mix(desk.mix); fx(); if (desk.colors) colors(); for (const id of IDS) { order(id, "lock", decks[id].lock); order(id, "quant", decks[id].quant); }
  desk.on = true; bus.emit("djpower"); settle(); setInterval(watch, 500); navigator.mediaDevices?.addEventListener?.("devicechange", debounce(plugged, 400));
}
/* Ce qui sort des deux platines, pour l'enregistrer : pris avant le volume général (baisser le son dans la pièce ne change pas le fichier), avec son propre limiteur (un décibel de marge : un MP3 dépasse toujours un peu).
   `got(paquet)` reçoit le son ; rend de quoi arrêter. */
export async function pour(got) {
  await power(); wake(); const n = new AudioWorkletNode(ctx, "sortie", { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [2], channelCount: 2, channelCountMode: "explicit", processorOptions: { top: 0.89 } }), mute = ctx.createGain(); mute.gain.value = 0; N.bus.connect(n); n.connect(mute); mute.connect(ctx.destination);
  let end = () => {}; n.port.onmessage = ({ data: [k, x, last] }) => { if (k === "pcm") { if (x.length) got(x); if (last) end(); } }; n.port.postMessage(["rec", true]);
  return () => new Promise((ok) => { const off = () => { clearTimeout(t); n.port.postMessage(["end"]); N.bus.disconnect(n); n.disconnect(); mute.disconnect(); ok(); }, t = setTimeout(off, 800); end = off; n.port.postMessage(["rec", false]); });
}
/* Lancer ou finir l'enregistrement (bande.js) : d'ici, ou de la fenêtre détachée. */
export const record = (what, ...a) => hooks.rec?.(what, ...a);
/* Un ordre pour une platine. */
export const order = (id, ...m) => N[id]?.d.port.postMessage(m);

/* ------------------------------------------------------------------ les sorties : enceintes, et casque */
/* Par nom : le navigateur change ses numéros à chaque lancement. */
export async function outputs() { const L = (await navigator.mediaDevices?.enumerateDevices?.().catch(() => [])) || [], seen = new Set(); return L.filter((d) => d.kind === "audiooutput" && d.label && !["default", "communications"].includes(d.deviceId) && !seen.has(d.label) && seen.add(d.label)).map((d) => ({ id: d.deviceId, label: d.label })); }
let phonesEl = null, stream = null, gear = "", routed = "", lost = "", turn = Promise.resolve();
const quiet = () => !Object.values(decks).some((d) => d.playing);
export const setGear = (name) => { gear = name; settle(); };
/* Une table branchée pendant que ça joue ne prend le son qu'à la première pause. */
const settle = () => { if (desk.on && routed !== gear && quiet()) route(); };
/* Une sortie arrachée en plein mix : la musique passe tout de suite ailleurs, et y revient quand on la rebranche. */
let saving = false;
async function rescue() {
  if (saving) return; saving = true; try { for (let k = 0; k < 20 && ctx.state !== "running"; k++) { await new Promise((r) => setTimeout(r, k ? 400 : 120)); const L = (await outputs()).map((d) => d.label); if (desk.main && !L.includes(desk.main)) { lost ||= desk.main; if (k === 0 || !told) { told = true; toast(`« ${lost} » n’est plus là : le son passe par la sortie de Windows.`, "error"); } } await route(); await ctx.resume().catch(() => {}); } } finally { saving = told = false; }
}
let told = false;
async function plugged() {
  if (ctx.state !== "running" && Object.values(decks).some((d) => d.playing)) return rescue(); const L = (await outputs()).map((d) => d.label); if (lost && L.includes(lost)) { const n = lost; lost = ""; await route(); toast(`Le son est revenu dans « ${n} ».`, "ok"); }
  else if (desk.main && L.length && !L.includes(desk.main)) { lost = desk.main; await route(); toast(`« ${lost} » n’est plus là : le son passe par la sortie de Windows.`, "error"); } else if (quiet()) route(); else bus.emit("djpower");
}
/* `main`, `cue` : noms choisis ("" : automatique). Une table de mixage branchée sert toute seule : enceintes en 1-2, casque en 3-4. */
export const route = (ch) => (turn = turn.catch(() => {}).then(() => wire(ch)));
async function wire(ch) {
  if (ch) keep({ sortie: { ...memo.get("dj", {}).sortie, ...ch } }); if (!N.b) return; const was = gear, w = memo.get("dj", {}).sortie || {}, L = await outputs(), by = (n) => n && L.find((d) => d.label === n), auto = gear && L.find((d) => d.label.includes(gear)), main = by(w.main) || (!w.main && auto) || null;
  try { await ctx.setSinkId?.(main?.id || ""); } catch (e) { console.warn(e); } const max = ctx.destination.maxChannelCount || 2, four = max >= 4 && w.cue !== "split" && (!w.cue || w.cue === "4"), D = ctx.destination;
  for (const n of [N.out, N.phones, N.ears.out]) try { n.disconnect(); } catch { /* pas encore branché */ } N.merge?.disconnect(); if (phonesEl) { phonesEl.pause(); phonesEl.srcObject = null; phonesEl = null; }
  try { D.channelCount = four ? 4 : 2; D.channelCountMode = "explicit"; D.channelInterpretation = four ? "discrete" : "speakers"; } catch (e) { console.warn(e); }
  Object.assign(desk, { four, cueOut: "", main: main?.label || "", max, gear: auto?.label || "" }); const sp = () => { const s = ctx.createChannelSplitter(2); return s; };
  if (four) { const m = (N.merge = ctx.createChannelMerger(4)), a = sp(), b = sp(); N.out.connect(a); toEars(b); a.connect(m, 0, 0); a.connect(m, 1, 1); b.connect(m, 0, 2); b.connect(m, 1, 3); m.connect(D); desk.cueOut = "4"; }
  else if (w.cue === "split") { const m = (N.merge = ctx.createChannelMerger(2)), mono = (n) => { const g = ctx.createGain(); g.channelCount = 1; g.channelCountMode = "explicit"; g.channelInterpretation = "speakers"; n.connect(g); return g; }; mono(N.out).connect(m, 0, 0); N.phones.connect(N.ears.in); mono(N.ears.out).connect(m, 0, 1); m.connect(D); desk.cueOut = "split"; }
  else { N.out.connect(D); const c = by(w.cue); if (c && c.label !== main?.label) { stream ||= ctx.createMediaStreamDestination(); toEars(stream); phonesEl = new Audio(); phonesEl.srcObject = stream.stream; try { await phonesEl.setSinkId(c.id); await phonesEl.play(); desk.cueOut = c.label; } catch (e) { console.warn(e); toast("Cette sortie casque ne s’ouvre pas.", "error"); } } }
  routed = was; bus.emit("djpower");
}
/* La correction de ton casque (casque.js) : dans la sortie casque, et nulle part ailleurs. */
const toEars = (to) => { N.phones.connect(N.ears.in); N.ears.out.connect(to); }, tuneEars = () => { const c = correction(); N.ears?.eq(c.bands, c.k, c.flat); }; bus.on("casque", tuneEars);
/* Un son dans le casque seulement, pour vérifier. */
export async function beep() { await power(); wake(); const o = ctx.createOscillator(), g = ctx.createGain(), t = ctx.currentTime; o.frequency.value = 660; g.gain.setValueAtTime(0, t); for (let i = 0; i < 3; i++) { g.gain.setTargetAtTime(0.25, t + i * 0.3, 0.004); g.gain.setTargetAtTime(0, t + i * 0.3 + 0.12, 0.01); } o.connect(g); g.connect(N.phones); o.start(t); o.stop(t + 1.1); o.onended = () => g.disconnect(); }

/* ------------------------------------------------------------------ charger un morceau */
const LOUD = -10.5; let jobs = 0;
/* `at` : où se placer ; `play` : partir tout de suite ; `force` : même si la platine joue. */
export const load = act(async (id, uid, { at = null, play = false, force = false } = {}) => {
  const d = decks[id], t = track(uid); if (!t || t.video || t.st === "error") return false; await power(); wake();
  if (d.playing && !force && loud(id)) { toast(`La platine ${no(id)} joue. Mets-la en pause d’abord.`, "info", { action: () => load(id, uid, { at, play, force: true }), label: "Charger quand même" }); return false; }
  order(id, "pause"); const job = (d.job = ++jobs); d.rest(); Object.assign(d, { uid, title: t.title || t.file, artist: t.artist || "", dur: t.dur, bpm: t.bpm || 0, cam: t.cam || "", grid: null, cues: [], slots: [], wave: null, color: styleColor(t.genre), loading: "son", parts: [], cut: [], semis: 0, seen: 0, want: play, ready: 0 }); order(id, "semis", 0); say(id, "load");
  const [x, w] = await Promise.all([api("detail", { uid }, { quiet: true }).catch(() => null), loadWave(uid, t.cv)]); if (d.job !== job) return false;
  const g = x?.cues?.find((c) => c.kind === "grid"); d.cues = (x?.cues || []).filter((c) => c.kind !== "grid"); d.grid = g?.bpm ? { pos: g.pos, bpm: g.bpm, beat: g.beat } : t.bpm ? { pos: 0, bpm: t.bpm, beat: 1, guess: true } : null; slots(d, true); d.wave = w; d.stems = x?.stems?.live || []; d.gain = memo.get("dj", {}).gain === false || !x?.loud ? 1 : db(clamp(LOUD - x.loud, -10, 6)); set(id, "trim");
  const start = at ?? (d.cues.find((c) => c.kind === "intro")?.pos ?? (g && g.pos > 0 && g.pos < 8 ? g.pos : 0)); N[id].w.postMessage({ uid, job, with: { grid: d.grid, at: start } }); say(id, "load"); return true;
});
export function eject(id) { const d = decks[id]; N[id]?.w.postMessage({ stop: 1 }); order(id, "eject"); d.rest(); Object.assign(d, { uid: 0, title: "", artist: "", dur: 0, bpm: 0, cam: "", grid: null, cues: [], slots: [], wave: null, loading: "", job: ++jobs, parts: [], cut: [] }); say(id, "load"); }
/* Ce que dit le chargeur. */
function fed(id, m) {
  const d = decks[id]; if (m.job !== d.job) return; if (m.head) d.rate = m.head.rate;
  else if (m.done != null) { d.loading = d.loading === "son" ? "" : d.loading; d.dur = m.done / d.rate; say(id, "load"); } else if (m.error) { d.loading = ""; toast(`Lecture impossible : « ${d.title} ».`, "error"); eject(id); }
  else if (m.partsDone) { d.loading = ""; say(id, "parts"); } else if (m.partsError) { d.loading = ""; d.parts = []; toast("Les pistes de ce morceau ne s’ouvrent pas.", "error"); say(id, "parts"); }
}
/* Ce que dit le fil audio. */
function heard(id, m) {
  const d = decks[id];
  if (m[0] === "at") {
    const [, f, pos, v, k, pl, pr, a, b, cue, tempo, gap, got] = m, was = `${d.playing}${d.loop}${d.sync}${d.lead}${d.peek}${d.touch}${d.held}`; Object.assign(d, { f: f / ctx.sampleRate, pos, v, playing: !!(k & 1), peek: !!(k & 2), loop: !!(k & 4), sync: !!(k & 8), lead: !!(k & 16), touch: !!(k & 32), held: !!(k & 64), rolling: !!(k & 128), in: a, out: b, cue, tempo, gap, got }); d.level = Math.max(pl, pr); hooks.at?.(id);
    if (was !== `${d.playing}${d.loop}${d.sync}${d.lead}${d.peek}${d.touch}${d.held}`) say(id, "state");
  } else if (m[0] === "loaded") { if (m[1] === d.job) { d.ready = d.job; order(id, "tempo", d.tempo = speedOf(d), true); order(id, "lock", d.lock); order(id, "quant", d.quant); if (d.want) { d.want = false; order(id, "play"); } } } else if (m[0] === "end") { say(id, "end"); bus.emit("djend", id); }
}
/* Le mode des pads, la longueur des sauts et des boucles : choisis à la souris, au clavier ou sur le contrôleur. */
export const setMode = (id, m) => { decks[id].mode = m; bus.emit("djmode", id); }; export const setJump = (id, n) => { decks[id].jump = n; bus.emit("djmode", id); }; export const setSize = (id, n) => { decks[id].size = n; say(id, "loop"); };
/* Le premier temps de la mesure est ici : la grille se recale (le tempo ne change pas). */
export const regrid = act(async (id) => { const d = decks[id], uid = d.uid, r = await api("grid", { uid, pos: d.now() }); if (d.uid !== uid) return; d.grid = r.grid; order(id, "grid", d.grid); say(id, "grid"); toast("Grille recalée", "ok"); });
/* Le navigateur cache le nom des sorties tant qu'on n'a pas dit oui : on demande, et on referme aussitôt (rien n'est écouté). */
export async function names() { try { const s = await navigator.mediaDevices.getUserMedia({ audio: true }); s.getTracks().forEach((t) => t.stop()); return true; } catch { toast("Choisis alors ta sortie dans les réglages de son de Windows.", "info"); return false; } }
/* Entend-on cette platine dans les enceintes ? */
export const loud = (id) => decks[id].playing && N[id] ? N[id].fader.gain.value * N[id].cross.gain.value > 0.04 : false;
/* La platine qu'on entend le plus : c'est elle que suivent les lumières et le mode soirée. */
export function onAir() { const w = (id) => (decks[id].playing ? (N[id]?.fader.gain.value || 0) * (N[id]?.cross.gain.value || 0) : 0), a = w("a"), b = w("b"); return a || b ? (a >= b * (onAir.was === "b" ? 1.15 : 0.87) ? (onAir.was = "a") : (onAir.was = "b")) : null; }
/* Pour les dessins qui bougent au son : tout ce qui part aux enceintes. */
export function tap() { if (!N.b) return null; if (!N.tap) { N.tap = ctx.createAnalyser(); N.tap.fftSize = 2048; N.tap.smoothingTimeConstant = 0.72; N.master.connect(N.tap); } return N.tap; }
export const anyLive = () => IDS.some((id) => decks[id].playing);
export const free = () => (!decks.a.uid ? "a" : !decks.b.uid ? "b" : !decks.a.playing && (decks.b.playing || onAir.was === "b") ? "a" : !decks.b.playing ? "b" : loud("a") && !loud("b") ? "b" : !loud("a") && loud("b") ? "a" : "");

/* ------------------------------------------------------------------ transport */
/* PLAY pendant que le morceau s'ouvre encore : il partira dès qu'il est là. */
export const play = (id) => { const d = decks[id]; if (!d.uid) return; wake(); if (d.ready !== d.job) d.want = !d.want; else order(id, "toggle"); };
export const cueKey = (id, down) => { if (!decks[id].uid) return; if (down) wake(); order(id, "cue", down); };
export const seek = (id, s, q = false) => order(id, "seek", s, q);
export const jump = (id, beats) => order(id, "beats", beats);
export const hot = (id, pos) => { wake(); order(id, "hot", pos); };
export const quant = (id, on = !decks[id].quant) => { decks[id].quant = on; order(id, "quant", on); say(id, "state"); };
export const lockKey = (id, on = !decks[id].lock) => { decks[id].lock = on; order(id, "lock", on); say(id, "state"); };
export const shift = (id, n) => { decks[id].semis = clamp(n, -12, 12); order(id, "semis", decks[id].semis); say(id, "pads"); };
export const sync = (id, on = !decks[id].sync) => { const d = decks[id]; if (on && !d.grid) return toast("Pas de tempo connu pour ce morceau.", "info"); if (on && !decks[other(id)].grid) toast(`Charge un morceau sur la platine ${no(other(id))} : je m’y calerai.`, "info"); d.sync = on; order(id, "sync", on); if (!on) d.took = false; say(id, "state"); };
export const lead = (id) => { order(id, "master"); order(other(id), "sync", true); };
/* Le même morceau, au même endroit, sur l'autre platine. */
export const double = async (to) => { const s = decks[other(to)]; if (!s.uid) return; const go = s.playing; if (await load(to, s.uid, { at: s.now(), play: false, force: true })) { decks[to].quant && order(to, "sync", true); const wait = setInterval(() => { if (decks[to].got > s.pos + 0.5 || !decks[to].loading) { clearInterval(wait); order(to, "seek", s.now(ctx.currentTime), false); if (go) order(to, "play"); } }, 15); setTimeout(() => clearInterval(wait), 6000); } };

/* Le tempo. Le curseur va de 0 (lent) à 1 (rapide). */
const speedOf = (d) => 1 + (d.slider * 2 - 1) * d.range;
export function tempo(id, x, hard = false) {
  const d = decks[id]; if (d.held) { d.slider = clamp((d.tempo - 1) / d.range / 2 + 0.5, 0, 1); if (!hard) toast("SYNC est allumé : c’est l’autre platine qui donne le tempo.", "info"); return; }
  /* curseur de la machine : il reprend la main quand il repasse sur la valeur en cours */
  if (hard) { const at = (d.tempo - 1) / d.range / 2 + 0.5; if (!d.took && d.playing && Math.abs(x - at) > 0.012 && !(d.hw != null && (d.hw - at) * (x - at) < 0)) { d.hw = x; return say(id, "take"); } d.hw = x; d.took = true; } else d.took = false;
  d.slider = clamp(x, 0, 1); d.tempo = speedOf(d); order(id, "tempo", d.tempo); say(id, "tempo");
}
export const bpmTo = (id, b) => { const d = decks[id]; if (!d.grid) return; const v = b / d.grid.bpm, r = RANGES.find((x) => Math.abs(v - 1) <= x + 1e-9) || 0.5; if (r > d.range) range(id, r); d.took = false; d.slider = clamp((v - 1) / d.range / 2 + 0.5, 0, 1); d.tempo = v; order(id, "tempo", v); say(id, "tempo"); };
export function range(id, r) { const d = decks[id]; d.range = r || RANGES[(RANGES.indexOf(d.range) + 1) % RANGES.length]; d.slider = clamp((d.tempo - 1) / d.range / 2 + 0.5, 0, 1); d.took = false; keep({ range: { a: decks.a.range, b: decks.b.range } }); say(id, "tempo"); }
export const hold = (id, x) => order(id, "hold", x);
/* Le plateau : `turns` tours, 33 tours par minute. */
export const jog = (id, turns, coarse = false) => order(id, "jog", turns * (coarse ? 32 : decks[id].playing && !decks[id].touch ? 0.26 * (memo.get("dj", {}).jog || 1) : 1.8), coarse);
export const touch = (id, on) => { order(id, "touch", on); };

/* ------------------------------------------------------------------ boucles */
export const loopIn = (id) => { const d = decks[id]; d.mark = d.quant && d.grid ? d.grid.pos + Math.round((d.now() - d.grid.pos) / d.beatLen) * d.beatLen : d.now(); d.in = d.mark; say(id, "loop"); };
export const loopOut = (id) => { const d = decks[id]; if (d.mark == null) return; order(id, "loop", d.mark, Math.max(d.now(), d.mark + d.beatLen / 4)); };
export const auto = (id, n = 4) => { const d = decks[id]; if (d.loop) return order(id, "loopon", false); d.size = n; order(id, "auto", n); };
export const loopSize = (id, n) => { const d = decks[id], now = Math.round(((d.out - d.in) / d.beatLen) * 64) / 64; if (d.loop && now === n) return order(id, "loopon", false); d.size = n; order(id, "auto", n); };
export const reloop = (id) => order(id, "loopon", !decks[id].loop);
export const loopX = (id, k) => order(id, "loopx", k);
export const roll = (id, n) => order(id, "roll", n);

/* ------------------------------------------------------------------ repères */
/* Huit pads. Un repère posé sur un pad y reste, même après avoir rechargé le morceau ; les autres remplissent les pads libres dans l'ordre. Pendant qu'on joue, rien ne change de place. */
function slots(d, fresh) {
  const L = Array(8).fill(null), left = []; for (const c of d.cues) { const was = fresh ? -1 : (d.slots || []).findIndex((x) => x && Math.abs(x.pos - c.pos) < 0.002), i = c.slot >= 0 && c.slot < 8 ? c.slot : was; if (i >= 0 && !L[i]) L[i] = c; else left.push(c); }
  const room = L.filter((x) => !x).length, P = { intro: 0, drop: 1, outro: 2, break: 3, custom: 3, build: 4 }, best = [...left].sort((a, b) => (P[a.kind] ?? 5) - (P[b.kind] ?? 5) || a.pos - b.pos).slice(0, room).sort((a, b) => a.pos - b.pos); for (const c of best) L[L.indexOf(null)] = c; d.slots = L;
}
export const pads = (id) => decks[id].slots || [];
/* Un pad : y aller, ou poser un repère ici. */
export const cuePad = act(async (id, i) => { const d = decks[id], c = pads(id)[i]; if (!d.uid) return; if (c) return hot(id, c.pos); await mark(id, "add", { kind: "cue", pos: d.now(), slot: i }); });
export const dropPad = act(async (id, i) => { const c = pads(id)[i]; if (!c || c.kind === "rb") return; await mark(id, "delete", { pos: c.pos }); });
export const mark = async (id, action, a = {}) => { const d = decks[id], uid = d.uid; if (!uid) return; const r = await api("cues", { uid, action, ...a }); if (d.uid !== uid) return; const g = r.cues.find((c) => c.kind === "grid"); d.cues = r.cues.filter((c) => c.kind !== "grid"); slots(d); if (g?.bpm) { d.grid = { pos: g.pos, bpm: g.bpm, beat: g.beat }; order(id, "grid", d.grid); } bus.emit("djcues", uid); say(id, "pads"); };
/* Repère d'avant ou d'après. */
export const step = (id, dir) => { const d = decks[id], p = d.now(), L = d.cues.map((c) => c.pos), n = dir > 0 ? L.find((x) => x > p + 0.05) : [...L].reverse().find((x) => x < p - (d.playing ? 0.6 : 0.05)); if (n == null) return dir < 0 ? seek(id, 0) : 0; if (d.playing) hot(id, n); else { seek(id, n); order(id, "setcue", n, false); } };

/* ------------------------------------------------------------------ pistes séparées */
export const part = (id, i, solo = false) => {
  const d = decks[id]; if (!d.stems?.length) return bus.emit("split-ask", { uids: [d.uid] }); if (!d.cut.length) { d.cut = d.stems.map(() => true); d.parts = d.stems.map((x) => x.k); d.loading = "pistes"; N[id].w.postMessage({ uid: d.uid, job: d.job, parts: true }); }
  if (solo) { const only = d.cut.every((x, k) => x === (k === i)); d.cut = d.cut.map((_, k) => only || k === i); } else d.cut[i] = !d.cut[i]; const go = () => d.cut.forEach((on, k) => order(id, "stem", k, on ? 1 : 0)); go(); setTimeout(go, 120); setTimeout(go, 500); say(id, "pads");
};

/* ------------------------------------------------------------------ la console */
/* De fermé (0) à +6 dB (1), normal au milieu. */
const eq = (x) => (x <= 0.004 ? 0 : x < 0.5 ? (2 * x) ** 2.2 : 1 + (x - 0.5) * 2 * (db(6) - 1)), gainOf = (x) => (x < 0.5 ? db(-26 * (1 - 2 * x) ** 1.2) * (x < 0.004 ? 0 : 1) : db(9 * (2 * x - 1)));
const glide = (p, v, t = 0.008) => p.setTargetAtTime(v, ctx.currentTime, t);
/* k : trim, hi, mid, low, fx (couleur), vol ; x de 0 à 1. `hard` : vient de la machine. */
export function knob(id, k, x, hard = false) {
  const d = decks[id]; x = clamp(x, 0, 1); if (hard && d["m_" + k] && Math.abs(x - d[k]) > 0.04 && !(d["h_" + k] != null && (d["h_" + k] - d[k]) * (x - d[k]) < 0)) { d["h_" + k] = x; return; } d["m_" + k] = !hard && d["h_" + k] != null; if (hard) d["h_" + k] = x; d[k] = x; set(id, k); bus.emit("djknob", { id, k });
}
function set(id, k) { const n = N[id], d = decks[id], x = d[k]; if (!n) return; if (k === "trim") glide(n.trim.gain, d.gain * gainOf(x)); else if (k === "vol") volumes(); else if (k === "fx") n.color.port.postMessage(["knob", Math.abs(x - 0.5) < 0.012 ? 0 : x * 2 - 1]); else tone(id, k); }
const duck = { a: 1, b: 1 }, tone = (id, k) => glide(N[id][k].gain, eq(decks[id][k]) * (k === "low" ? duck[id] : 1), 0.006);
export const pfl = (id, on = !decks[id].pfl) => { decks[id].pfl = on; if (N[id]) glide(N[id].pfl.gain, on ? 1 : 0); if (on && ctx && !desk.cueOut) toast("Pas de sortie casque pour l’instant : choisis-la dans « Son ».", "info", { action: () => bus.emit("djsound"), label: "Choisir" }); say(id, "state"); };
/* Le crossfader : 0, tout à gauche ; 1, tout à droite. */
const CURVES = { plein: (x) => Math.min(1, 2 * (1 - x)) ** 1.3, doux: (x) => Math.cos((x * Math.PI) / 2), coupe: (x) => (x > 0.965 ? 0 : 1) };
export const curve = (c) => { desk.curve = c; keep({ curve: c }); volumes(); bus.emit("djknob", { k: "curve" }); };
export function cross(x, hard = false) { if (hard && desk.m_cross && Math.abs(x - desk.cross) > 0.04 && !(desk.h_cross != null && (desk.h_cross - desk.cross) * (x - desk.cross) < 0)) { desk.h_cross = x; return; } desk.m_cross = !hard && desk.h_cross != null; if (hard) desk.h_cross = x; const was = desk.cross; desk.cross = clamp(x, 0, 1); volumes(); if (desk.smart) smart(was); bus.emit("djknob", { k: "cross" }); }
function volumes() { if (!N.b) return; const f = CURVES[desk.curve] || CURVES.plein; for (const id of IDS) { glide(N[id].fader.gain, decks[id].vol ** 1.5, 0.006); glide(N[id].cross.gain, f(id === "a" ? desk.cross : 1 - desk.cross), desk.curve === "coupe" ? 0.0015 : 0.006); } }
export const mix = (x) => { desk.mix = clamp(x, 0, 1); if (N.wet) { glide(N.dry.gain, Math.cos((desk.mix * Math.PI) / 2)); glide(N.wet.gain, Math.sin((desk.mix * Math.PI) / 2)); } bus.emit("djknob", { k: "mix" }); };
export const master = (x) => { desk.master = clamp(x, 0, 1); keep({ master: desk.master }); if (N.master) glide(N.master.gain, desk.master ** 1.4); bus.emit("djknob", { k: "master" }); };
export const phones = (x) => { desk.phones = clamp(x, 0, 1); if (N.phones) glide(N.phones.gain, desk.phones ** 1.4 * 1.2); bus.emit("djknob", { k: "phones" }); };

/* « Smart Fader » : le crossfader échange aussi les basses, glisse d'un tempo à l'autre, et finit en écho. */
export function setSmart(on) { desk.smart = on; if (!on) { duck.a = duck.b = 1; for (const id of IDS) { if (N[id]) { tone(id, "low"); N[id].beat.port.postMessage(["set", "echo", { on: false }]); } } desk.from = null; } else if (N.b) smart(desk.cross); bus.emit("djknob", { k: "smart" }); }
function smart(was) {
  const x = desk.cross, A = decks.a, B = decks.b, ease = (u) => { u = clamp(u, 0, 1); return u * u * (3 - 2 * u); }, both = A.playing && B.playing; duck.a = both ? 1 - ease((x - 0.46) / 0.08) : 1; duck.b = both ? ease((x - 0.46) / 0.08) : 1; tone("a", "low"); tone("b", "low");
  if (both && A.grid && B.grid && Math.abs(Math.log2(A.grid.bpm / B.grid.bpm)) < 0.17) { const b = A.grid.bpm + (B.grid.bpm - A.grid.bpm) * ease((x - 0.12) / 0.76), m = A.held ? B : A; if (!A.held && !B.held) sync(x < 0.5 ? "b" : "a", true); m.tempo = b / m.grid.bpm; order(m.id, "tempo", m.tempo); m.took = false; m.slider = clamp((m.tempo - 1) / m.range / 2 + 0.5, 0, 1); say(m.id, "tempo"); }
  const go = x > was ? "a" : "b", u = go === "a" ? x : 1 - x; for (const id of IDS) if (!desk.fx.on) N[id].beat.port.postMessage(["set", "echo", { on: both && id === go && u > 0.78 && u < 0.995, level: clamp((u - 0.78) / 0.22, 0, 1) * 0.6, beats: 0.5 }]);
}

/* ------------------------------------------------------------------ effets */
export const FX = [["echo", "Écho"], ["reverb", "Réverb"], ["flanger", "Flanger"], ["phaser", "Phaser"], ["filtre", "Filtre"], ["hachoir", "Hachoir"]], BEATS = [0.125, 0.25, 0.5, 0.75, 1, 2, 4, 8, 16];
export const beatName = (n) => ({ 0.03125: "1/32", 0.0625: "1/16", 0.125: "1/8", 0.25: "1/4", 0.5: "1/2", 0.75: "3/4" }[n] || num(n));
export function fx(ch = {}) {
  const f = desk.fx, was = f.kind; Object.assign(f, ch); if (ch.kind && ch.kind !== was) { if (N.b) for (const id of IDS) N[id].beat.port.postMessage(["set", was, { on: false }]); f.beats = { flanger: 8, phaser: 8, filtre: 4, hachoir: 0.5, reverb: 1, echo: 0.75 }[f.kind]; }
  if (N.b) for (const id of IDS) N[id].beat.port.postMessage(["set", f.kind, { on: f.on && f[id], level: f.level, beats: f.beats, alone: true }]); bus.emit("djknob", { k: "fx" });
}
export const fxStep = (d) => { const i = FX.findIndex(([k]) => k === desk.fx.kind); fx({ kind: FX[(i + d + FX.length) % FX.length][0] }); };
export const fxBeat = (d) => fx({ beats: BEATS[clamp(BEATS.indexOf(desk.fx.beats) + d, 0, BEATS.length - 1)] });
/* Couper l'effet en laissant un écho mourir derrière. */
export const fxRelease = () => { const f = desk.fx; if (!f.on || !N.b) return fx({ on: false }); for (const id of IDS) if (f[id]) { N[id].beat.port.postMessage(["set", "echo", { on: true, level: 0.75, beats: 0.5 }]); setTimeout(() => N[id].beat.port.postMessage(["set", "echo", { on: false }]), 260); } fx({ on: false }); };
/* Un effet tant qu'on appuie. */
export const HOLDS = { effets: [["Roll 1", "roll", 1], ["Roll 1/2", "roll", 0.5], ["Roll 1/4", "roll", 0.25], ["Roll 1/8", "roll", 0.125], ["Écho", "echo", 0.5], ["Écho 3/4", "echo", 0.75], ["Réverb", "reverb", 1], ["Frein", "frein", 0]], effets2: [["Haché 1/2", "hachoir", 0.5], ["Haché 1/4", "hachoir", 0.25], ["Haché 1/8", "hachoir", 0.125], ["À l’envers", "envers", 0], ["Flanger", "flanger", 4], ["Phaser", "phaser", 4], ["Écrasé", "crush", 1], ["Bruit", "bruit", 1]] };
export function press(id, bank, i, down) {
  const [, k, n] = HOLDS[bank][i], d = decks[id]; if (!d.uid) return; if (k === "roll") return roll(id, down ? n : 0); if (k === "envers") return order(id, "reverse", down); if (k === "frein") { if (down) order(id, "brake", d.beatLen * 2); return; }
  const p = N[id].beat.port; if (k === "bruit" && down) { let v = 0.15; clearInterval(d.up); p.postMessage(["set", k, { on: true, level: v }]); d.up = setInterval(() => p.postMessage(["set", k, { on: true, level: (v = Math.min(1, v + 0.012)) }]), 60); return; } clearInterval(d.up); p.postMessage(["set", k, { on: down, level: k === "crush" ? 0.7 : k === "hachoir" ? 1 : 0.72, beats: n }]);
}
/* Un son de DJ, par-dessus tout. Le même pad relancé repart du début. */
const tapes = new Map(), going = new Map();
export async function sound(i) {
  await power(); wake(); const d = decks[onAir() || "a"], beat = d.live ? 60 / d.live : 0.47, key = i === 2 ? `2:${beat.toFixed(3)}` : String(i); let b = tapes.get(key); if (!b) { const y = make(i, ctx.sampleRate, beat); b = ctx.createBuffer(1, y.length, ctx.sampleRate); b.copyToChannel(y, 0); tapes.set(key, b); if (tapes.size > 14) tapes.delete(tapes.keys().next().value); }
  const was = going.get(i); if (was) { was.g.gain.setTargetAtTime(0, ctx.currentTime, 0.006); was.s.stop(ctx.currentTime + 0.05); } const s = ctx.createBufferSource(), g = ctx.createGain(); s.buffer = b; g.gain.value = 0.55; s.connect(g); g.connect(N.bus); s.start(); going.set(i, { s, g }); s.onended = () => { g.disconnect(); if (going.get(i)?.s === s) { going.delete(i); bus.emit("djsample", i); } }; bus.emit("djsample", i);
}
export const sounding = (i) => going.has(i);
/* « Smart CFX » : le bouton de couleur ajoute quelque chose au filtre, de chaque côté. */
export const PRESETS = [["Écho et espace", { k: "echo", beats: 0.5, gain: 0.75 }, { k: "reverb", gain: 0.8 }], ["Dub", { k: "echo", beats: 0.75, gain: 0.95 }, { k: "echo", beats: 0.75, gain: 0.95 }], ["Bruit blanc", { k: "bruit", gain: 0.8 }, { k: "bruit", gain: 1 }], ["Écrasé", { k: "crush", gain: 0.9 }, { k: "reverb", gain: 0.7 }], ["Hachoir", { k: "hachoir", beats: 0.5, gain: 1 }, { k: "hachoir", beats: 0.25, gain: 1 }], ["Cathédrale", { k: "reverb", gain: 1 }, { k: "reverb", gain: 1 }]];
export function colors(on = desk.colors, i = desk.preset) { desk.colors = on; desk.preset = (i + PRESETS.length) % PRESETS.length; if (N.b) for (const id of IDS) N[id].color.port.postMessage(["with", on ? PRESETS[desk.preset].slice(1) : null]); bus.emit("djknob", { k: "colors" }); }

/* ------------------------------------------------------------------ niveaux, et ce qui a été joué */
/* Le niveau d'une voie avant son fader, de 0 à 1. Le volume moyen, pas les pointes : un morceau normal arrive au bord de l'orange. */
export const scale = (rms) => (rms > 1e-3 ? clamp((20 * Math.log10(rms) + 33) / 30, 0, 1) : 0);
export function meter(id) { const n = N[id], d = decks[id]; if (!n) return 0; let m = 0; if (d.playing || d.touch) { n.ear.getFloatTimeDomainData(n.bins); for (const x of n.bins) m += x * x; m = Math.sqrt(m / n.bins.length); } const v = scale(m); return (d.meter = Math.max(v, d.meter - 0.055)); }
export const analyser = (id) => N[id]?.ear;
/* Deux fois par seconde : un morceau entendu trente secondes compte comme joué ; après vingt, il entre dans l'historique de tes sets. (L'exercice d'oreille ne compte pas.) */
const plays = {}, post = (name, body) => fetch(`/api/${name}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), keepalive: true }).catch(() => {}); let beat = 0;
const jot = (p) => { if (p && p.s >= 20 && p.s > p.said) { p.said = p.s; return post("sets.note", { items: [[p.uid, p.t, p.e, p.s]] }); } };
/* Tout ce qui joue encore est noté maintenant (fin d'un enregistrement, fenêtre qui se ferme). */
export const noteAll = () => Promise.all(IDS.map((id) => jot(plays[id])));
function watch() {
  settle(); if (document.documentElement.classList.contains("in-ear")) return; const ms = performance.now(), dt = beat ? Math.min(3, (ms - beat) / 1000) : 0.5, now = Date.now() / 1000; beat = ms;
  for (const id of IDS) {
    const d = decks[id], on = d.uid && loud(id); let p = plays[id]; if (p && (p.job !== d.job || (!on && now - p.e > 4))) jot(p); if (p && p.job !== d.job) p = plays[id] = null; if (!on) continue;
    if (d.heardJob !== d.job) { d.heardJob = d.job; d.heard = 0; } p ||= plays[id] = { uid: d.uid, job: d.job, t: now - dt, e: now, s: 0, said: 0 }; const was = d.heard; d.heard += dt; p.s += dt; p.e = now; const past = (x) => was < x && d.heard >= x;
    if (past(20)) { if (desk.played[desk.played.length - 1]?.uid !== d.uid) desk.played.push({ uid: d.uid, at: Math.round(p.t * 1000) }); jot(p); bus.emit("djplayed"); } else if (p.s - p.said >= 30) jot(p);
    if (past(30)) post("play.note", { items: [[d.uid, 30, true]] }); else if (d.heard > 30 && Math.floor(d.heard / 30) > Math.floor(was / 30)) post("play.note", { items: [[d.uid, 30, false]] });
  }
}
addEventListener("pagehide", noteAll);
bus.on("release", (uids) => { for (const id of IDS) if (uids.includes(decks[id].uid) && !decks[id].playing && decks[id].loading) eject(id); });
bus.on("tracks", (ids) => { for (const id of IDS) { const d = decks[id], t = ids.has(d.uid) && track(d.uid); if (t) { Object.assign(d, { title: t.title || t.file, artist: t.artist || "", cam: t.cam || "", color: styleColor(t.genre) }); say(id, "names"); if (!!t.stems !== d.stems?.length > 0 && !d.cut.length) api("detail", { uid: d.uid }, { quiet: true }).then((x) => { if (x && d.uid === t.uid) { d.stems = x.stems?.live || []; say(id, "pads"); } }).catch(() => {}); } } });
