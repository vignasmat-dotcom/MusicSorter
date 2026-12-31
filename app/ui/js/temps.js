/* Où on en est dans la musique : le temps, la mesure, le passage. Pour un morceau comme pour un mix. */
import { sourceAt } from "./timeline.js";
const KIND = new Set(["intro", "break", "build", "drop", "outro"]);
/* Le morceau d'un mix qu'on entend à cet instant. */
export const partAt = (P, pos = P.pos) => P.parts?.reduce((a, x) => (pos >= (x.swap ?? x.start) ? x : a), P.parts[0]) || null;
/* { n : temps depuis le début (avec sa partie entière), bpm } ou null si le tempo est inconnu. Le premier temps d'une mesure est un multiple de quatre. */
export function beat(P, pos = P.pos) {
  if (P.parts) { const c = partAt(P, pos); if (!c?.barLen) return null; return { n: ((sourceAt(c.map, pos) - c.t0) / c.barLen) * 4, bpm: 240 / c.barLen }; }
  const g = P.cues?.find((c) => c.kind === "grid"); if (!g?.bpm) return null; return { n: ((pos - g.pos) * g.bpm) / 60 + (g.beat || 1) - 1, bpm: g.bpm };
}
/* { kind, into : avancée de 0 à 1, left : secondes restantes, next : le passage suivant } */
export function passage(P, pos = P.pos) {
  const c = P.parts ? partAt(P, pos) : null, L = (c ? c.cues || [] : P.cues || []).filter((x) => KIND.has(x.kind)); if (!L.length) return null;
  let i = -1; while (i + 1 < L.length && L[i + 1].pos <= pos + 0.02) i++; const a = i < 0 ? c?.start || 0 : L[i].pos, n = L[i + 1], b = n ? n.pos : P.dur || a + 1;
  return { kind: i < 0 ? "intro" : L[i].kind, at: a, into: Math.min(1, Math.max(0, (pos - a) / Math.max(0.01, b - a))), left: b - pos, next: n?.kind || "" };
}
