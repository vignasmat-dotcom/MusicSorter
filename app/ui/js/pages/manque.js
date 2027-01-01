/* « Ce qui te manque » : les trous de ta collection. Quels morceaux n'ont presque rien pour s'enchaîner, et
   quelle tonalité, quel tempo ou quelle énergie les débloquerait. Tout est calculé ici, avec ta bibliothèque. */
import { h, fill, icon, act, bus, num, plural, clamp, toast, cmpText } from "../lib.js";
import { S, library, styleColor, unsure } from "../store.js";
import { styleTag, shopMenu } from "../parts.js";

const KEYS = Array.from({ length: 24 }, (_, i) => `${(i % 12) + 1}${i < 12 ? "A" : "B"}`), AT = new Map(KEYS.map((k, i) => [k, i]));
/* Tonalités qui se mixent : la même, ses deux voisines, et sa relative. */
const near = KEYS.map((_, i) => { const r = i < 12 ? 0 : 12, n = i % 12; return [i, r + ((n + 11) % 12), r + ((n + 1) % 12), i < 12 ? i + 12 : i - 12]; });
const median = (a) => { const b = [...a].sort((x, y) => x - y); return b.length ? b[b.length >> 1] : 0; };
const ENOUGH = 3;                                      // en dessous de 3 enchaînements possibles, un morceau est coincé

/* Un style : ce qui s'enchaîne, ce qui est coincé, et ce qu'il faudrait chercher. */
export function study(name, all) {
  const ts = all.filter((t) => t.bpm > 0 && AT.has(t.cam)), n = ts.length, K = ts.map((t) => AT.get(t.cam)), B = ts.map((t) => t.bpm), links = new Uint16Array(n), count = new Array(24).fill(0);
  for (let i = 0; i < n; i++) { count[K[i]]++; for (let j = i + 1; j < n; j++) if (Math.abs(B[i] - B[j]) <= 0.06 * Math.min(B[i], B[j]) && near[K[i]].includes(K[j])) { links[i]++; links[j]++; } }
  /* Ce qu'un morceau de plus dans cette clé débloquerait : beaucoup pour un morceau coincé, presque rien pour les autres. */
  const gain = new Array(24).fill(0), who = Array.from({ length: 24 }, () => []);
  for (let i = 0; i < n; i++) if (links[i] < ENOUGH) for (const k of near[K[i]]) { gain[k] += 1 / (1 + links[i]) ** 2; who[k].push(i); }
  const want = [], used = new Set(), g = [...gain];
  while (want.length < 3) { let best = -1; for (let k = 0; k < 24; k++) if (g[k] >= 0.9 && (best < 0 || g[k] > g[best] + 1e-9)) best = k; if (best < 0) break; const help = who[best].filter((i) => !used.has(i)); if (!help.length) { g[best] = 0; continue; } want.push({ key: KEYS[best], bpm: Math.round(median(help.map((i) => B[i]))), help: help.length }); help.forEach((i) => { used.add(i); for (const k of near[K[i]]) g[k] -= 1 / (1 + links[i]) ** 2; }); g[best] = 0; }
  const stuck = ts.filter((_, i) => links[i] < ENOUGH), E = all.filter((t) => t.energy > 0), part = (a, b) => (E.length ? E.filter((t) => t.energy >= a && t.energy <= b).length / E.length : 0);
  return { name, all, n, count, want, stuck, links: median([...links]), calm: part(1, 4), mid: part(5, 7), high: part(8, 10), bpm: [...B].sort((a, b) => a - b), energy: E.length };
}
/* Le plus grand saut de tempo entre deux morceaux voisins : impossible à franchir en douceur au-delà de 5 %. */
function jump(bs) { let best = null; const lo = Math.floor(bs.length * 0.03), hi = Math.ceil(bs.length * 0.97) - 1; for (let i = lo; i < hi; i++) { const r = bs[i + 1] / bs[i] - 1; if (r > 0.05 && (!best || r > best.r)) best = { r, a: bs[i], b: bs[i + 1], below: i + 1, above: bs.length - i - 1 }; } return best && Math.min(best.below, best.above) >= 5 ? best : null; }

export function manque(head, body) {
  const lib = library().filter((t) => !unsure(t)), by = new Map(); for (const t of lib) if (t.genre && t.genre !== S.settings.unknown_genre) (by.get(t.genre) || by.set(t.genre, []).get(t.genre)).push(t);
  const big = [...by].filter(([, ts]) => ts.length >= 6).sort((a, b) => b[1].length - a[1].length || cmpText(a[0], b[0])), R = big.slice(0, 40).map(([g, ts]) => study(g, ts)).filter((r) => r.n >= 5);
  const only = (uids, label) => bus.emit("goto", { page: "biblio", arg: { view: "morceaux", filters: { only: uids, onlyLabel: label } } });
  if (!R.length) { head("Ce qui te manque", "Les trous de ta collection : tonalités, tempos, énergie."); return fill(body, h("div.nothing.tall", icon("target"), h("p", "Il me faut au moins 6 morceaux d’un même style, avec leur tempo et leur tonalité, pour voir ce qui manque."))); }
  /* ---------------------------------------------------------------- les conseils, du plus utile au moins utile */
  const tips = [];
  for (const r of R) if (r.want.length) { const w = r.want, s = r.stuck.length; tips.push({ rank: s / Math.sqrt(r.n) + w[0].help, style: r.name, keys: w.slice(0, 2).map((x) => x.key), bpm: w[0].bpm, text: [`${plural(s, "morceau n’a", "morceaux n’ont")} presque rien pour s’enchaîner.`], uids: r.stuck.map((t) => t.uid) }); }
  const bs = lib.map((t) => t.bpm).filter(Boolean).sort((a, b) => a - b), gap = jump(bs);
  if (gap) { const side = (lo, hi) => { const m = new Map(); for (const t of lib) if (t.bpm >= lo && t.bpm <= hi && t.genre) m.set(t.genre, (m.get(t.genre) || 0) + 1); return [...m].sort((a, b) => b[1] - a[1])[0]?.[0]; }, a = side(gap.a * 0.93, gap.a), b = side(gap.b, gap.b * 1.07); tips.push({ rank: 4 + gap.r * 20, icon: "wave", title: `Rien entre ${Math.round(gap.a)} et ${Math.round(gap.b)} BPM`, text: [a && b && a !== b ? `Difficile de passer de ${a} à ${b} sans cassure : un ou deux morceaux vers ${Math.round((gap.a + gap.b) / 2)} BPM feraient le pont.` : `Un ou deux morceaux vers ${Math.round((gap.a + gap.b) / 2)} BPM feraient le pont.`], line: `Un pont vers ${Math.round((gap.a + gap.b) / 2)} BPM` }); }
  const E = lib.filter((t) => t.energy > 0), calm = E.filter((t) => t.energy <= 4).length, high = E.filter((t) => t.energy >= 8).length;
  if (E.length >= 25 && calm / E.length < 0.06) tips.push({ rank: 5, icon: "sun", title: calm ? `Seulement ${plural(calm, "morceau calme", "morceaux calmes")}` : "Aucun morceau calme", text: ["Pour ouvrir une soirée, cherche des morceaux d’énergie 1 à 4."], line: "Des morceaux calmes pour ouvrir (énergie 1 à 4)" });
  if (E.length >= 25 && high / E.length < 0.06) tips.push({ rank: 5, icon: "bolt", title: high ? `Seulement ${plural(high, "morceau très fort", "morceaux très forts")}` : "Aucun morceau très fort", text: ["Pour le sommet de la soirée, cherche des morceaux d’énergie 8 à 10."], line: "Des morceaux forts pour le sommet (énergie 8 à 10)" });
  const now = Date.now(); for (const r of R) { const last = r.all.reduce((a, t) => ((t.added || "") > a ? t.added : a), ""), days = last ? (now - new Date(last.slice(0, 10) + "T12:00:00")) / 864e5 : 0; if (days > 150 && r.all.length >= 10) tips.push({ rank: 2 + r.all.length / 80, icon: "clock", style: r.name, title: `Rien de neuf depuis ${Math.round(days / 30)} mois`, text: [`${plural(r.all.length, "morceau", "morceaux")}, le dernier ajouté il y a longtemps. Regarde les Nouveautés.`], line: `${r.name} : du neuf`, news: true }); }
  tips.sort((a, b) => b.rank - a.rank); const top = tips.slice(0, 6);
  const line = (t) => t.line || `${t.style} : ${t.keys.join(" ou ")}, vers ${t.bpm} BPM`;
  head("Ce qui te manque", top.length ? "Ce qu’il faudrait chercher pour toujours pouvoir enchaîner." : "Tes styles s’enchaînent bien : chaque morceau a de quoi continuer.", top.length > 0 && h("button.btn", { onclick: act(async () => { await navigator.clipboard.writeText(tips.map(line).join("\n")); toast("Liste copiée : pratique au moment d’acheter", "ok"); }) }, icon("list"), "Copier la liste"));
  const tip = (t, i) => h("article.mq-tip", { style: { "--c": t.style ? styleColor(t.style) : "var(--accent)", "--i": i } }, t.style ? styleTag(t.style) : h("span.mq-ic", icon(t.icon)), t.keys ? h("h3", "Cherche du ", t.keys.map((k, j) => [j > 0 && " ou du ", h("em", k)]), h("small", ` vers ${t.bpm} BPM`)) : h("h3", t.title), h("p", t.text), h("div.row", t.uids && h("button.link.small", { onclick: () => only(t.uids, `${t.style}, peu d’enchaînements`) }, "Voir ces morceaux"), t.style && !t.news && h("button.link.small", { onclick: (e) => shopMenu(e.currentTarget, t.style) }, "Chercher"), t.news && h("button.link.small", { onclick: () => bus.emit("goto", { page: "nouveautes" }) }, "Voir les nouveautés")));
  /* ---------------------------------------------------------------- style par style */
  const most = Math.max(...R.map((r) => Math.max(...r.count))), heat = (r) => h("div.mq-keys", { role: "img", "aria-label": `Tonalités : ${KEYS.map((k, i) => `${k} ${r.count[i]}`).join(", ")}` }, KEYS.map((k, i) => { const w = r.want.find((x) => x.key === k); return h("span" + (w ? ".want" : "") + (r.count[i] ? "" : ".zero"), { style: { "--v": Math.sqrt(r.count[i] / most) }, "data-tip": `${k} : ${plural(r.count[i], "morceau", "morceaux")}${!w ? "" : w.help > 1 ? `. À chercher : ${num(w.help)} morceaux coincés s’en serviraient` : ". À chercher : un morceau coincé s’en servirait"}` }, h("b.mono", String(r.count[i] || "")), h("small.mono", k)); }));
  const bar = (r) => { const P = [["calm", "calme (1 à 4)", r.calm], ["mid", "moyen (5 à 7)", r.mid], ["high", "fort (8 à 10)", r.high]]; return h("div.mq-nrj", P.map(([c, l, v]) => h("i." + c, { style: { flex: Math.max(v, 0.012) }, "data-tip": `Énergie ${l} : ${Math.round(v * 100)} %` }))); };
  const row = (r) => { const lo = r.bpm[Math.floor(r.n * 0.05)], hi = r.bpm[Math.ceil(r.n * 0.95) - 1]; return h("section.mq-r", { style: { "--c": styleColor(r.name) } }, h("div.mq-n", h("h3", styleTag(r.name)), h("p.dim", `${plural(r.all.length, "morceau", "morceaux")} · ${Math.round(lo)}${Math.round(hi) !== Math.round(lo) ? `–${Math.round(hi)}` : ""} BPM`), r.energy > 0 && bar(r)), heat(r), h("div.mq-s", h("b", num(r.links)), h("span.dim", r.links > 1 ? "enchaînements possibles en moyenne" : "enchaînement possible en moyenne"), r.stuck.length > 0 ? h("button.link.small.warnc", { onclick: () => only(r.stuck.map((t) => t.uid), `${r.name}, peu d’enchaînements`) }, `${plural(r.stuck.length, "morceau coincé", "morceaux coincés")}`) : h("small.okc", icon("check"), "aucun morceau coincé"))); };
  fill(body, h("div.mq", top.length > 0 && h("div.mq-tips", top.map(tip)), h("h3.sect", "Style par style"), h("p.hint", "Le nombre de morceaux par tonalité. Les cases entourées sont celles à chercher : elles débloquent des morceaux qui n’ont presque rien pour s’enchaîner. À gauche, l’énergie :", [["calm", "calme"], ["mid", "moyenne"], ["high", "forte"]].map(([c, l]) => h("span.mq-leg", h("i." + c), l))), R.map(row), big.length > 40 && h("p.hint", `et ${plural(big.length - 40, "autre style", "autres styles")}`)));
}
export { clamp };
