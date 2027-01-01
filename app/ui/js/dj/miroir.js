/* La table, vue de la fenêtre détachée : mêmes noms que table.js, mais ici rien ne fait de son. L'état arrive de la fenêtre principale (lien.js),
   et chaque commande y repart. Le moteur sert ce fichier à la place de table.js aux pages qui commencent par « /m/ ». */
import { api, bus, toast } from "../lib.js";
import { S, memo } from "../store.js";
import { loadWave } from "../wave.js";
import * as R from "./vrai.js";
export * from "./vrai.js";

const { decks, desk } = R, post = "BroadcastChannel" in window ? new BroadcastChannel("platines") : null, clock = () => performance.now() / 1000; let slow = !post, linked = false, n = 0; const wait = new Map();
R.follow(clock); desk.meters = [0, 0]; desk.on = true;
const say = (m) => { m.to = "main"; slow ? api("relay", { msg: m }, { quiet: true }).catch(() => {}) : post.postMessage(m); };
const clean = (a) => a.filter((x) => !(x instanceof Event)).map((x) => (x && typeof x === "object" ? JSON.parse(JSON.stringify(x)) : x));
const ask = (fn, ms = 9000) => (...a) => new Promise((ok) => { const id = ++n; wait.set(id, ok); say({ k: "do", id, fn, a: clean(a) }); setTimeout(() => { if (wait.delete(id)) ok(null); }, ms); }), tell = (fn) => (...a) => { say({ k: "do", fn, a: clean(a) }); };

export const [power, outputs, load, names, regrid, mark, double, route] = ["power", "outputs", "load", "names", "regrid", "mark", "double", "route"].map((x) => ask(x)), record = ask("record", 90000);
export const [wake, order, beep, eject, play, cueKey, seek, jump, hot, quant, lockKey, shift, sync, lead, tempo, bpmTo, range, hold, jog, touch] = ["wake", "order", "beep", "eject", "play", "cueKey", "seek", "jump", "hot", "quant", "lockKey", "shift", "sync", "lead", "tempo", "bpmTo", "range", "hold", "jog", "touch"].map(tell);
export const [loopIn, loopOut, auto, loopSize, reloop, loopX, roll, cuePad, dropPad, step, part, pfl, curve, setSmart, fx, fxStep, fxBeat, fxRelease, press, sound, colors, setMode, setJump, setSize, keep] = ["loopIn", "loopOut", "auto", "loopSize", "reloop", "loopX", "roll", "cuePad", "dropPad", "step", "part", "pfl", "curve", "setSmart", "fx", "fxStep", "fxBeat", "fxRelease", "press", "sound", "colors", "setMode", "setJump", "setSize", "keep"].map(tell);
/* Les boutons qu'on tient bougent tout de suite sous la souris, sans attendre la réponse. */
const now = (fn, set) => (...a) => { set(...a); say({ k: "do", fn, a: clean(a) }); };
export const knob = now("knob", (id, k, x) => { decks[id][k] = x; bus.emit("djknob", { id, k }); }), cross = now("cross", (x) => { desk.cross = x; bus.emit("djknob", { k: "cross" }); }), mix = now("mix", (x) => { desk.mix = x; }), master = now("master", (x) => { desk.master = x; }), phones = now("phones", (x) => { desk.phones = x; });
export const loud = (id) => !!desk.loud?.[id], onAir = () => desk.air || null, free = () => desk.free ?? "a", prefs = () => desk.prefs || memo.get("dj", {}), meter = (id) => desk.meters?.[id === "a" ? 0 : 1] || 0, awake = () => true, context = () => null, tap = () => null, setGear = () => {};

/* ------------------------------------------------------------------ ce qui arrive */
const waves = { a: 0, b: 0 }; let pages = null; export const pageIs = (p) => { pages = p; };
async function got(m) {
  if (m?.to !== "pf") return;
  if (m.k === "st") {
    linked = true; const t0 = performance.timeOrigin; ["a", "b"].forEach((id, i) => { const d = decks[id]; if (m[id]) Object.assign(d, m[id]); if (m[id]?.gap === null) d.gap = NaN; d.f = (m.w[i] - t0) / 1000; }); if (m.desk) Object.assign(desk, m.desk); if (m.vu) { desk.vu = m.vu; desk.meters = m.met; } if (m.midi) { const same = JSON.stringify(S.midi) === JSON.stringify(m.midi); S.midi = m.midi; if (!same) bus.emit("midi"); }
    for (const id of ["a", "b"]) if (decks[id].uid !== waves[id]) { const u = (waves[id] = decks[id].uid); decks[id].wave = null; bus.emit("dj", { id, what: "load" }); if (u) loadWave(u).then((w) => { if (waves[id] === u) { decks[id].wave = w; bus.emit("dj", { id, what: "load" }); } }).catch(() => {}); }
    for (const [e, p] of m.evs || []) if (e !== "djknob" || p) bus.emit(e, p); if (m.desk) bus.emit("djknob", {});
  } else if (m.k === "re") { const f = wait.get(m.id); wait.delete(m.id); f?.(m.v); } else if (m.k === "pg") pages?.[m.fn]?.(...(m.a || [])); else if (m.k === "toast") toast(m.msg, m.kind); else if (m.k === "close") shut();
}
post?.addEventListener("message", (e) => got(e.data)); bus.on("relay", got);
export const shut = () => { api("window", { action: "platines-fin" }, { quiet: true }).catch(() => {}); window.close(); };
export const at = (uid) => say({ k: "at", uid }), goto = (page, arg) => say({ k: "goto", page, arg });
/* Bonjour, jusqu'à la réponse : d'abord en direct, puis par le moteur. Ensuite, un signe de vie. */
export { isLinked as linked };
function isLinked() { return linked; }
export function hello() { let k = 0; const go = () => { if (linked) return; if (++k > 4) slow = true; say({ k: "hello", slow }); setTimeout(go, 350); }; go(); setInterval(() => say({ k: "here" }), 3000); addEventListener("pagehide", () => say({ k: "bye" })); }
