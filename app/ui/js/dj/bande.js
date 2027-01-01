/* Enregistrer ce qui sort des platines. Le son part par petits paquets au moteur, qui l'écrit en MP3 au fur et à mesure : rien n'est perdu si le PC s'arrête.
   Il attend le premier son pour commencer, oublie le silence de la fin, et s'arrête tout seul après cinq minutes sans rien. */
import { api, bus, toast } from "../lib.js";
import * as T from "./table.js";

const QUIET = 24, ALONE = 300;                                             // (sur 32767) ; secondes de silence avant de s'arrêter
let id = "", n = 0, rate = 48000, off = null, buf = [], size = 0, calm = 0, chain = Promise.resolve(), t0 = 0, ending = null;
const tell = (ch) => { T.desk.tape = ch ? { ...T.desk.tape, ...ch } : null; bus.emit("djtape"); };

/* Un paquet venu du fil audio : des entiers, gauche et droite alternées. */
function got(x) {
  if (!id) return; let top = 0; for (let i = 0; i < x.length; i += 5) { const v = x[i] < 0 ? -x[i] : x[i]; if (v > top) top = v; }
  if (!t0) { if (top < QUIET) return; t0 = Date.now() - (x.length / 2 / rate) * 1000; tell({ wait: false, at: t0 }); }
  if (top < QUIET) { calm += x.length; if (calm > ALONE * 2 * rate) { const was = id; finish().then((r) => r && was && toast("Plus de son depuis cinq minutes : j’ai fini l’enregistrement.", "info", { action: () => bus.emit("goto", { page: "outils", arg: { view: "sets", id: r.id } }), label: "Voir" })); } return; }
  for (; calm > 0; calm -= 2 * rate) put(new Int16Array(Math.min(calm, 2 * rate))); calm = 0; put(x);
}
function put(x) { buf.push(x); size += x.length; if (size > 1.4 * rate) send(); }
/* Les paquets partent l'un après l'autre, dans l'ordre. */
function send() {
  if (!size) return; const x = new Int16Array(size); let k = 0; for (const b of buf) { x.set(b, k); k += b.length; } buf = []; size = 0; const my = id, num = n++, url = `/rec/${my}?n=${num}&t=${t0 / 1000}`;
  chain = chain.then(async () => { for (let i = 0; i < 5; i++) { try { const r = await (await fetch(url, { method: "POST", body: x.buffer })).json(); if (r.ok) return; break; } catch { await new Promise((ok) => setTimeout(ok, 250 * (i + 1))); } } if (id === my && !ending) { finish(); toast("L’enregistrement s’est arrêté : ton disque est peut-être plein. Ce qui a été joué est gardé.", "error"); } });
}
async function start() {
  if (id || ending) return null; await T.power(); rate = T.context().sampleRate; const r = await api("rec.start", { rate }); id = r.id; n = size = calm = t0 = 0; buf = []; chain = Promise.resolve(); off = await T.pour(got); tell({ on: true, wait: true, at: 0 }); return {};
}
function finish(drop = false) {
  if (!id) return Promise.resolve(null); return (ending ||= (async () => {
    tell({ busy: true }); try { await off?.(); send(); await chain; await T.noteAll(); return (await api("rec.stop", { id, drop })) || {}; } catch (e) { console.warn(e); return null; } finally { id = ""; off = null; ending = null; tell(null); }
  })());
}
T.hooks.rec = (what) => (what === "start" ? start() : finish(what === "drop"));
/* Ce qui est déjà passé dans le set en cours (logiciel relancé entre deux morceaux). */
api("sets.now", {}, { quiet: true }).then(({ uids }) => { if (uids.length && !T.desk.played.length) { T.desk.played = uids.map((uid) => ({ uid, at: 0 })); bus.emit("djplayed"); } }).catch(() => {});
