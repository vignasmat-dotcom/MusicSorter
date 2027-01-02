/* Les platines vues du reste de l'application : le clavier, la petite barre quand on est sur une autre page, et le lecteur ordinaire qui leur laisse la place. */
import { $, h, fill, icon, bus, time, toast, tr, calmly } from "../lib.js";
import { S, track } from "../store.js";
import { cover } from "../parts.js";
import * as player from "../player.js";
import * as T from "./table.js";
import { fader } from "./boutons.js";
import * as page from "../pages/platines.js";
import { onDeck } from "../themes.js";

const { decks, IDS } = T, html = document.documentElement;
/* Une platine joue : le lecteur ordinaire se tait, et ne peut pas couvrir le mix par erreur. */
player.guard((uid) => { if (!T.anyLive()) return false; const to = T.free(); toast("Tes platines jouent.", "info", uid && to ? { action: () => { T.load(to, uid); bus.emit("goto", { page: "platines" }); }, label: `Charger sur la ${T.no(to)}` } : { action: () => bus.emit("goto", { page: "platines" }), label: "Les voir" }); return true; });
let was = false, at = 0;
const V = {}; let cross = null;
function dock() {
  const box = $("#djdock"); if (!box) return; if (!box.firstChild) { for (const k of IDS) { const v = (V[k] = { art: h("span.dj-art"), t: h("b"), a: h("small"), l: h("span.mono") }); v.el = h("div.dd", h("b.dj-n", String(T.no(k))), v.art, h("div.names", v.t, v.a), v.l); } cross = fader({ label: "Crossfader", axis: "x", reset: 0.5, get: () => T.desk.cross, set: (x) => T.cross(x) }); fill(box, V.a.el, cross, V.b.el, h("button.btn.small", { onclick: () => bus.emit("goto", { page: "platines" }) }, icon("decks"), "Platines")); }
  for (const k of IDS) { const d = decks[k], v = V[k], sig = `${d.uid}|${d.title}`; if (v.sig !== sig) { v.sig = sig; fill(v.art, d.uid ? cover(track(d.uid), 3) : icon("disc")); v.t.textContent = tr(d.title || "Vide"); v.a.textContent = d.artist; } const s = d.uid ? "−" + time(Math.max(0, d.dur - d.now())) : ""; if (v.l.textContent !== s) v.l.textContent = s; v.el.classList.toggle("off", !d.playing); } cross.sync();
}
let apart = false; bus.on("detached", (on) => { apart = on; live(); });
function live() { const on = T.anyLive(), show = on && (S.page !== "platines" || apart); html.classList.toggle("dj-live", show); if (on && !was && player.P.kind) player.close(); if (on !== was) { was = on; bus.emit("djlive", on); } if (show) { dock(); clearTimeout(at); at = setTimeout(live, 500); } }
bus.on("dj", ({ what }) => { if (what === "state" || what === "load" || what === "end") live(); }); bus.on("djknob", ({ k }) => { if (k === "cross" && html.classList.contains("dj-live")) dock(); }); bus.on("page", live);
/* Toute l'application prend la couleur de la platine qu'on entend le plus : elle bascule avec le crossfader. */
const air = calmly(() => { const k = T.onAir(); if (k && decks[k].uid) onDeck(decks[k].uid, document.querySelector(`.dj-lane[data-drop="${k}"]`)); }, 240); bus.on("dj", air); bus.on("djknob", air);

/* ------------------------------------------------------------------ le clavier, sur la page des platines */
/* Espace : lecture ; C : cue (tenu) ; S : synchro ; 1 à 8 : pads ; flèches gauche et droite : pousser ou retenir ; haut et bas : la liste ; Entrée : charger ; Tab : l'autre platine. */
let held = null;
export function key(e) {
  const k = page.current, c = e.code, eat = () => { e.preventDefault(); return true; }, inList = e.target.closest?.(".t-view"), slider = e.target.closest?.('[role="slider"]');
  if (e.key === " ") { if (e.target.closest?.("button")) e.target.blur(); if (!e.repeat) T.play(k); return eat(); } if (e.key === "Tab" && !e.shiftKey && !e.target.closest?.("button, input, [role=slider]")) { page.focus(T.other(k)); return eat(); }
  if (/^Digit[1-8]$/.test(c)) { if (!e.repeat) pad(k, +c.slice(5) - 1, true, e.shiftKey); return eat(); } if (e.key.toLowerCase() === "c") { if (!e.repeat) { held = k; T.cueKey(k, true); } return eat(); }
  if (e.key.toLowerCase() === "s") { if (!e.repeat) T.sync(k); return eat(); } if (e.key.toLowerCase() === "l") { if (!e.repeat) T.auto(k, decks[k].size || 4); return eat(); }
  if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && !slider) { if (!e.repeat) { const s = e.key === "ArrowRight" ? 1 : -1; decks[k].playing && !e.shiftKey ? T.hold(k, 0.04 * s) : T.jump(k, e.shiftKey ? 16 * s : s); } return eat(); }
  if ((e.key === "ArrowUp" || e.key === "ArrowDown") && !inList && !slider) { page.browse(e.key === "ArrowDown" ? 1 : -1); return eat(); } if (e.key === "Enter" && !e.target.closest?.("button")) { const u = page.chosen(); if (u) e.shiftKey ? T.load(k, u) : page.into(u); return eat(); } if (e.key === "ArrowLeft" || e.key === "ArrowRight") return true; return false;
}
const down = new Set();
export function keyUp(e) { if (e.key.toLowerCase() === "c" && held) { T.cueKey(held, false); held = null; } if (e.key === "ArrowLeft" || e.key === "ArrowRight") for (const k of IDS) T.hold(k, 0); if (/^Digit[1-8]$/.test(e.code)) for (const x of [...down]) { const [k, i] = x.split("|"); if (+i === +e.code.slice(5) - 1) { down.delete(x); pad(k, +i, false); } } }
/* Le pad `i` d'une platine, selon son mode : la même chose pour la souris, le clavier et le contrôleur. */
export function pad(k, i, on, alt = false, m = decks[k].mode) {
  const d = decks[k]; if (m === "effets" || m === "effets2") { if (on) down.add(`${k}|${i}`); return T.press(k, m, i, on); } if (!on) return; if (m === "sons") return T.sound(i); if (!d.uid) return;
  if (m === "reperes") alt ? T.dropPad(k, i) : T.cuePad(k, i); else if (m === "boucles") T.loopSize(k, [0.25, 0.5, 1, 2, 4, 8, 16, 32][i]); else if (m === "sauts") { if (alt && i > 5) T.setJump(k, i === 6 ? 1 : 16); else T.jump(k, [-1, 1, -2, 2, -4, 4, -8, 8][i] * d.jump); }
  else if (m === "pistes") { if (!d.stems?.length) return i === 0 && T.part(k, 0); i < 4 ? i < d.stems.length && T.part(k, i, alt) : i - 4 < d.stems.length && T.part(k, i - 4, true); } else if (m === "tons") T.shift(k, alt ? (i === 6 ? d.semis - 1 : i === 7 ? d.semis + 1 : -[4, 5, 6, 7, 0, 1, 2, 3][i]) : [4, 5, 6, 7, 0, 1, 2, 3][i]);
}
