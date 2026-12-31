/* Ce que tu écoutes : une écoute compte après trente secondes (ou la moitié d'un morceau court). Noté sur ton PC, nulle part ailleurs. */
import { bus } from "./lib.js";
import { track } from "./store.js";
import { P } from "./player.js";
import { partAt } from "./temps.js";

const ENOUGH = 30; let uid = 0, sec = 0, todo = 0, counted = false, last = 0, timer = 0, sent = 0;
const now = () => (P.kind === "track" ? P.uid : P.kind === "mix" ? partAt(P)?.uid || 0 : 0);
function send(count = false) { if (!uid || (todo < 1 && !count)) return; const items = [[uid, Math.round(todo), count]]; todo = 0; sent = performance.now(); fetch("/api/play.note", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ items }), keepalive: true }).catch(() => {}); }
function tick() {
  timer = 0; const t = performance.now(), u = now(); if (u !== uid) { send(); uid = u; sec = 0; counted = false; last = t; }
  if (P.playing && !P.wait && uid) { const d = Math.min(20, (t - last) / 1000); sec += d; todo += d; const D = track(uid)?.dur || 240; if (!counted && sec >= Math.min(ENOUGH, D / 2)) { counted = true; send(true); } else if (t - sent > 30000) send(); }
  last = t; if (P.playing) timer = setTimeout(tick, 1000); else send();
}
const go = () => { clearTimeout(timer); if (!P.playing) last = performance.now(); tick(); };
bus.on("playing", go); bus.on("playstate", go); addEventListener("pagehide", () => send());
/* Le même morceau relancé depuis le début : une nouvelle écoute. */
let was = 0; bus.on("time", (pos) => { if (pos < 1.5 && was > 30 && counted) { send(); sec = 0; counted = false; } was = pos; });
