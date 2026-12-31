/* Va chercher le son d'une platine, le découpe et le donne directement au fil audio : l'interface n'est jamais freinée, et on peut jouer dès le premier morceau reçu. */
import { Hits } from "./coups.js";
const BLOCK = 65536; let port = null, stop = null, stop2 = null;
async function read(url, w, signal, head, give) {
  const r = await fetch(url, { signal }); if (!r.ok) throw new Error(String(r.status)); const rate = +r.headers.get("X-Rate"), frames = +r.headers.get("X-Frames"), ch = +r.headers.get("X-Channels") || 2, size = BLOCK * ch; head({ rate, frames, ch });
  const rd = r.body.getReader(); let x = new Int16Array(size), b = new Uint8Array(x.buffer), at = 0, i = 0;
  for (;;) { const { done, value } = await rd.read(); if (done) break; for (let o = 0; o < value.length;) { const k = Math.min(value.length - o, b.length - at); b.set(value.subarray(o, o + k), at); at += k; o += k; if (at === b.length) { give(i++, x); x = new Int16Array(size); b = new Uint8Array(x.buffer); at = 0; } } }
  const last = Math.floor(at / 2 / ch); if (last) give(i, x.slice(0, last * ch)); return i * BLOCK + last;
}
async function track(m) {
  stop?.abort(); stop2?.abort(); const c = (stop = new AbortController()), H = new Hits();
  try {
    const n = await read(`/pcm/${m.uid}`, 2, c.signal, (h) => { port.postMessage({ load: { ...m.with, job: m.job, frames: h.frames, rate: h.rate } }); postMessage({ job: m.job, head: h }); }, (i, x) => { const tr = Int32Array.from(H.push(x)); port.postMessage({ job: m.job, i, x, tr }, [x.buffer, tr.buffer]); });
    port.postMessage({ job: m.job, done: n }); postMessage({ job: m.job, done: n });
  } catch (e) { if (!c.signal.aborted) postMessage({ job: m.job, error: String(e.message || e) }); }
}
async function parts(m) {
  stop2?.abort(); const c = (stop2 = new AbortController());
  try { await read(`/pcm/${m.uid}?pistes=1`, 8, c.signal, (h) => { port.postMessage({ job: m.job, parts: h.ch / 2 }); postMessage({ job: m.job, parts: h.ch / 2 }); }, (i, x) => port.postMessage({ job: m.job, stems: true, i, x }, [x.buffer])); postMessage({ job: m.job, partsDone: true }); } catch (e) { if (!c.signal.aborted) postMessage({ job: m.job, partsError: String(e.message || e) }); }
}
onmessage = ({ data: m }) => { if (m.port) port = m.port; else if (m.stop) { stop?.abort(); stop2?.abort(); } else if (m.parts) parts(m); else track(m); };
