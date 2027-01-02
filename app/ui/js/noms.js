/* Les noms d'artistes dans un titre ou un champ « artiste ». Rien que du texte ici (essayé hors du navigateur par tests/noms.mjs). */
export const fold = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

const SEP = "(?:,|;|/|\\+|&|\\(|\\)|\\[|\\]|\\b(?:x|vs|feat|ft|featuring|with|and|et|pres|presents)\\b\\.?)", CUT = new RegExp(`\\s*${SEP}\\s*`, "i"), safe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const WORK = "(?:remix|bootleg|rework|refix|flip|mashup|edit|mix|version|vip|dub)", REMIX = new RegExp(`[([]([^()[\\]]+?)(?:['’]s?)?\\s+(?:(?:extended|club|festival|radio|vip|original|official|short|full)\\s+)*${WORK}\\b`, "i");
const PLAIN = /^(?:radio|extended|original|club|festival|vip|short|full|clean|dirty|instrumental|album|single|video|dub|live|official|dj|dj tool|intro|outro|main|long|hard|deep|acoustic|speed|techno|hardstyle|rawstyle|house|trance)$/i;
/* `par(nom)(morceau)` : 1, c'est lui (seul ou avec d'autres) ; 2, il l'a remixé ; 0, non. */
export function par(name) {
  const k = safe(fold(name)), one = new RegExp(`(?:^|${SEP})\\s*${k}\\s*(?:$|${SEP})`), mix = new RegExp(`[([\\-–]\\s*(?:[^()[\\]]*${SEP}\\s*)?${k}(?:['’]s?)?\\s[^()[\\]]*\\b${WORK}\\b`);
  return (t) => (t.main === name || one.test((t._fa ??= fold(t.artist))) ? 1 : mix.test((t._ft ??= fold(t.title))) ? 2 : 0);
}
/* Ses artistes : le principal, les autres, et celui qui l'a remixé. */
export function named(t) {
  const out = [], add = (s) => { const n = s.replace(/^[\s.]+|\s+$/g, ""); if (n.length > 1 && !out.some((o) => fold(o) === fold(n))) out.push(n); };
  if (t?.artist) { const main = t.main || t.artist; add(main); for (const x of t.artist.split(main).join(",").split(CUT)) add(x); }
  const r = REMIX.exec(t?.title || ""); if (r) for (const x of r[1].split(CUT)) if (!PLAIN.test(x.trim())) add(x);
  return out;
}
