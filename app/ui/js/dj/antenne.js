/* Ce qu'on entend en ce moment : le lecteur, ou la platine qui passe le plus fort. Le mode soirée et les ampoules suivent l'un comme l'autre. */
import { P } from "../player.js";
import { S } from "../store.js";
import * as T from "./table.js";

/* Une platine, vue comme le lecteur : mêmes champs, lus au moment où on les demande. */
class Air {
  constructor(id) { Object.assign(this, { side: id, d: T.decks[id], kind: "track", deck: true, wait: false, queue: [], twin: 0, coverSrc: "" }); }
  get uid() { return this.d.uid; } get id() { return `${this.side}:${this.d.uid}`; } get title() { return this.d.title; } get artist() { return this.d.artist; } get dur() { return this.d.dur; }
  get pos() { return Math.max(0, this.d.now()); } get playing() { return this.d.playing; } get wave() { return this.d.wave; } get rate() { return this.d.playing ? this.d.v || this.d.tempo : 1; }
  get cues() { const { cues, grid } = this.d; if (this.of !== cues || this.by !== grid) { this.of = cues; this.by = grid; this.all = grid ? [{ kind: "grid", ...grid }, ...cues] : cues; } return this.all; }
}
const A = { a: new Air("a"), b: new Air("b") }; let last = P;
/* En pause des deux côtés, on garde le dernier entendu. */
export function air() { const on = T.onAir(); if (on) last = A[on]; else if (P.playing || !last.uid) last = P; return last; }
/* Celui qui attend sur l'autre platine, pas encore passé. */
export const waiting = (x) => { const d = x.deck && T.decks[T.other(x.side)]; return d?.uid && !T.loud(d.id) && !(d.heardJob === d.job && d.heard >= 8) ? d.uid : 0; };
export const loudness = (x) => (x.deck ? T.desk.master : S.settings.volume ?? 1);
