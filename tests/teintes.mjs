/* Les couleurs de l'application hors du navigateur : deux mille pochettes inventées, de jour et de nuit, et chaque ambiance. Tout doit se lire. Lancé par test_v80.py quand Node est là. */
import { readFileSync } from "fs"; import { fileURLToPath } from "url"; import { dirname, join } from "path";
const JS = join(dirname(fileURLToPath(import.meta.url)), "..", "app", "ui", "js"), { teinte, dress, contrast, hex, unhex, toLch, fromLch } = await import(join(JS, "teinte.js"));
let bad = 0; const ok = (c, t) => { console.log((c ? "ok  " : "KO  ") + t); if (!c) bad++; };
let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647, any = () => [0, 0, 0].map(() => Math.floor(rnd() * 256));
/* Les plus petits contrastes rencontrés. */
const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t), low = {}, note = (k, v, who) => { if (!low[k] || v < low[k][0]) low[k] = [v, who]; };
function read(T, tag, who) {
  const c = (k) => unhex(T[k]), P = mix(c("--t-sol"), c("--t-encre"), 0.11), I = c("--i-sol"); for (const v of Object.values(T)) if (!/^#[0-9a-f]{6}$/.test(v)) throw new Error("couleur illisible " + v);
  note(tag + " encre sur sol", contrast(c("--t-encre"), c("--t-sol")), who); note(tag + " encre sur panneau", contrast(c("--t-encre"), P), who); note(tag + " doux sur panneau", contrast(c("--t-doux"), P), who); note(tag + " vif sur sol", contrast(c("--t-vif"), c("--t-sol")), who); note(tag + " sur vif", contrast(c("--t-sur"), c("--t-vif")), who); note(tag + " fort sur panneau", contrast(c("--t-fort"), P), who);
  note(tag + " menu : encre", contrast(c("--i-encre"), I), who); note(tag + " menu : doux", contrast(c("--i-doux"), I), who); note(tag + " menu : sur vif", contrast(c("--i-sur"), c("--i-vif")), who); for (const k of ["bon", "alerte", "mauvais"]) { note(tag + " états", contrast(c("--t-" + k), P), who + k); note(tag + " menu : états", contrast(c("--i-" + k), I), who + k); }
}
for (const night of [false, true]) { const tag = night ? "nuit :" : "jour :"; for (let i = 0; i < 2000; i++) { const cols = Array.from({ length: 1 + Math.floor(rnd() * 4) }, any); read(teinte(cols, night), tag, cols.map(hex).join(" ")); } for (let h = 0; h < 360; h += 2) for (const [L, C] of [[0.3, 0.1], [0.5, 0.2], [0.7, 0.2], [0.9, 0.12], [0.6, 0.02]]) read(teinte([fromLch(L, C, h)], night), tag, `teinte ${h}`); }
const least = { "encre sur sol": 5.7, "encre sur panneau": 4.5, "doux sur panneau": 4.5, "vif sur sol": 3, "sur vif": 4.3, "fort sur panneau": 4.4, "menu : encre": 5.7, "menu : doux": 4.5, "menu : sur vif": 4.3, "états": 4.4, "menu : états": 4.4 };
for (const [k, [v, who]] of Object.entries(low)) { const m = least[k.replace(/^\w+ : ?/, "")] ?? least[k.slice(7)]; ok(v >= m, `${k} ${v.toFixed(2)} (au moins ${m}) ${v < m ? who : ""}`); }
/* Chaque ambiance fixe. */
const src = readFileSync(join(JS, "themes.js"), "utf8"), skins = [...src.matchAll(/id: "(\w+)", name: "[^"]+", accent: "(#\w+)", sol: "(#\w+)", encre: "(#\w+)", fond: "(#\w+)"/g)]; ok(skins.length === 8, `${skins.length} ambiances`);
for (const [, id, ac, sol, encre, fond] of skins) { const T = dress(unhex(sol), unhex(encre), unhex(ac), unhex(fond)), c = (k) => unhex(T[k]), P = mix(c("--t-sol"), c("--t-encre"), 0.11); const a = contrast(c("--t-encre"), P), b = contrast(c("--t-doux"), P), d = contrast(c("--t-sur"), c("--t-vif")); ok(a >= 4.5 && b >= 4.4 && d >= 4.3, `${id} : ${a.toFixed(1)} ${b.toFixed(1)} ${d.toFixed(1)}`); }
/* Aller et retour entre les deux écritures d'une couleur. */
let gap = 0; for (let i = 0; i < 400; i++) { const c = any(), [L, C, h] = toLch(c), d = fromLch(L, C, h); gap = Math.max(gap, ...c.map((v, j) => Math.abs(v - d[j]))); } ok(gap < 1.5, `aller-retour : ${gap.toFixed(2)}`);
console.log(bad ? `${bad} problème(s)` : "0 problème"); process.exit(bad ? 1 : 0);
