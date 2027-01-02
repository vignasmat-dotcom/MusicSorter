/* La radio sans fin : pars d'un morceau, ta musique s'enchaîne par ressemblance et ne s'arrête plus. Le choix est fait par le moteur (core/radio.py),
   l'enchaînement par la platine (player.js). Lancer autre chose à la main l'arrête. */
import { $, h, fill, icon, api, act, bus, popover, closePopover, menu, toast, tr } from "./lib.js";
import { track } from "./store.js";
import { cover, usable } from "./parts.js";
import * as player from "./player.js";
import { cutTitle } from "./dessin.js";

const { P } = player, AHEAD = 6;
export const R = { seed: 0, next: [], done: [], asking: null };
export const on = () => R.seed !== 0;
const name = (uid) => { const t = track(uid); return t ? cutTitle(t.title || t.file)[0] : ""; };
/* De quoi jouer plus loin, et la liste que les touches « précédent » et « suivant » parcourent. */
let mine = null; const line = () => { R.next = R.next.filter((u) => usable(track(u))); P.queue = mine = [...R.done.slice(-30), P.uid, ...R.next]; };
async function more() {
  if (!on() || R.asking || R.next.length >= AHEAD) return R.asking; const seed = R.seed, end = R.next.at(-1) || P.uid;
  R.asking = api("radio", { seed, now: end, played: [...R.done, P.uid, ...R.next].slice(-4000), n: 10 }, { quiet: true }).then((r) => { if (R.seed !== seed) return; R.next.push(...r.items.filter((u) => u !== P.uid && !R.next.includes(u))); line(); draw(); }, () => {}).finally(() => { R.asking = null; });
  return R.asking;
}
export const start = act(async (uid) => {
  uid ||= P.uid || P.twin; const t = track(uid); if (!usable(t)) return toast("Lance d’abord un de tes morceaux.", "info"); Object.assign(R, { seed: uid, next: [], done: [] }); own = uid;
  if (P.uid !== uid || P.kind !== "track") await player.play(uid, { queue: [uid] }); else if (!P.playing) player.resume(); if (P.uid !== uid) return stop(true);            // (les platines ont la main)
  player.chainWith(() => R.next[0] || 0); draw(); await more(); if (on() && !R.next.length) { stop(true); toast("Il me faut au moins deux morceaux pour faire une radio.", "info"); } else if (on()) toast(`Radio lancée : ${name(uid)}, puis ce qui lui ressemble.`, "ok");
});
export function stop(quiet) { if (!on()) return; Object.assign(R, { seed: 0, next: [], done: [] }); own = 0; player.chainWith(null); if (P.queue === mine) P.queue = P.uid ? [P.uid] : []; mine = null; draw(); if (!quiet) toast("La radio s’arrête à la fin de ce morceau.", "info"); }
/* Un autre morceau commence : c'est la suite de la radio, ou toi qui as choisi autre chose. */
let own = 0;
bus.on("playing", () => {
  if (!on()) return draw(); if (P.kind !== "track") return stop(true); if (P.uid === own) return draw(); if (mine && P.queue !== mine) return stop(true);          // (une autre liste : tu as choisi)
  const i = R.next.indexOf(P.uid), j = R.done.lastIndexOf(P.uid);
  if (i >= 0) { R.done.push(own); R.next.splice(0, i + 1); } else if (j >= 0) { R.next.unshift(...R.done.splice(j + 1), own); R.done.splice(j, 1); } else return stop(true); own = P.uid; line(); draw(); more();
});
bus.on("library", () => on() && line());

/* ------------------------------------------------------------------ la pastille du lecteur, et ce qui vient */
function draw() {
  const b = $("#player .p-radio"); if (!b) return; const can = P.kind === "track"; b.hidden = !can && !on(); b.setAttribute("aria-pressed", String(on())); b.dataset.tip = tr(on() ? "Ce qui vient, et l’arrêter" : "Radio : ta musique s’enchaîne par ressemblance, sans s’arrêter"); b.setAttribute("aria-label", tr("Radio")); b.lastChild.textContent = on() ? name(R.seed) : tr("Radio"); bus.emit("radio");
  if (list?.isConnected) rows();
}
let list = null;
const row = (u) => { const t = track(u); return t && h("div.ra-r", h("button.ra-t", { onclick: () => player.play(u) }, h("span.ra-a", cover(t, 2.75)), h("span.names", h("b", t.title || t.file), h("small", t.artist || "Artiste inconnu"))), h("button.ico.small", { "aria-label": "Pas celui-là", "data-tip": "Pas celui-là", onclick: () => { R.done.push(u); R.next = R.next.filter((x) => x !== u); line(); rows(); more(); } }, icon("x"))); };
function rows() { fill(list, R.next.length ? R.next.slice(0, AHEAD).map(row) : h("p.dim.ra-e", "Je choisis la suite…")); }
bus.on("radio-tap", (a) => { if (!on()) return start(); list = h("div.ra-l"); rows(); popover(a, h("div.ra", h("div.ra-h", h("div.names", h("b", "Ensuite"), h("small", `Radio · ${name(R.seed)}`)), h("button.btn.small", { onclick: () => { closePopover(); stop(); } }, "Arrêter la radio")), list), { align: "center" }); });
bus.on("radio-ask", ({ uid }) => start(uid));
