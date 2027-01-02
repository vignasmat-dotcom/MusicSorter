/* La couleur de l'application : cinq teintes tirées de la pochette qui joue (sol, encre, vif, fond, et l'encre posée sur le vif).
   Tout est calculé en OKLCH : à clarté égale, un jaune et un bleu se lisent aussi bien l'un que l'autre. */

/* ------------------------------------------------------------------ sRGB <-> OKLCH */
const lin = (v) => ((v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4), gam = (v) => 255 * (v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055);
export function toLch([r, g, b]) {
  r = lin(r); g = lin(g); b = lin(b); const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b), m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b), s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s; return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, Math.hypot(A, B), ((Math.atan2(B, A) * 180) / Math.PI + 360) % 360];
}
const raw = (L, C, h) => {
  const a = C * Math.cos((h * Math.PI) / 180), b = C * Math.sin((h * Math.PI) / 180), l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s, -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
};
/* Si l'écran ne sait pas montrer une teinte aussi vive, elle s'adoucit sans changer de clarté. */
export function fromLch(L, C, h) { let a = 0, b = C, v = raw(L, C, h); const out = (x) => x.some((c) => c < -0.0005 || c > 1.0005); if (out(v)) { for (let i = 0; i < 14; i++) { const m = (a + b) / 2; out(raw(L, m, h)) ? (b = m) : (a = m); } v = raw(L, a, h); } return v.map((c) => gam(Math.min(1, Math.max(0, c)))); }
const lum = ([r, g, b]) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
export const contrast = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
export const hex = (c) => "#" + c.map((x) => Math.round(Math.min(255, Math.max(0, x))).toString(16).padStart(2, "0")).join("");
export const unhex = (s) => [1, 3, 5].map((i) => parseInt(s.slice(i, i + 2), 16));
const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t), away = (a, b) => { const d = Math.abs(a - b) % 360; return Math.min(d, 360 - d); }, within = (v, a, b) => Math.min(b, Math.max(a, v));

/* ------------------------------------------------------------------ d'une pochette à cinq teintes */
/* Pour chaque famille de teintes : clartés qui vont avec une encre blanche, clartés qui vont avec une encre noire, et le seuil
   entre les deux. Un orange ou un jaune foncé devient marron : ils restent toujours clairs. */
const ZONES = [[18, 0.5, 0.55, 0.7, 0.76, 0.62, 0.215], [42, 0.49, 0.54, 0.69, 0.74, 0.63, 0.21], [70, 0, 0, 0.72, 0.79, 0, 0.19], [115, 0, 0, 0.86, 0.92, 0, 0.18], [150, 0.37, 0.42, 0.83, 0.88, 0.45, 0.2], [200, 0.37, 0.44, 0.76, 0.82, 0.48, 0.15], [238, 0.4, 0.48, 0.8, 0.85, 0.6, 0.13], [278, 0.4, 0.49, 0.8, 0.85, 0.74, 0.29], [326, 0.42, 0.53, 0.78, 0.84, 0.74, 0.27], [361, 0.48, 0.54, 0.71, 0.78, 0.63, 0.22]];
const WHITE = [255, 255, 255], POPS = ["#ff8a66", "#ffe14a", "#ffa3e4", "#fff1b8", "#5cd3ff", "#d6ff3d", "#7dffc4", "#5b2cff", "#4313d6", "#0a4dff", "#12309e", "#e8261c", "#c2007a", "#00705c"].map(unhex);
export const SIGNATURE = [[34, 55, 255], [255, 138, 102]];

/* Le vif : une autre couleur de la pochette si elle tranche assez, sinon celle qui va le mieux avec le sol. */
function spark(sol, cols, pale) {
  const [, , h] = toLch(sol), own = cols.map(toLch).filter((c) => c[1] > 0.06 && away(c[2], h) > 42).map(([l, c, k]) => fromLch(pale ? within(l, 0.8, 0.9) : within(l, 0.4, 0.52), within(c * 1.25, pale ? 0.11 : 0.17, 0.24), k)).find((c) => contrast(c, sol) >= 3.1);
  if (own) return own; let best = null, top = -1;
  for (const c of POPS) { const q = contrast(c, sol), [, , k] = toLch(c); if (q < 3.1) continue; const v = Math.min(q, 6) / 6 + away(k, h) / 150; if (v > top) { top = v; best = c; } } return best || (pale ? unhex("#ffe14a") : unhex("#5b2cff"));
}
/* Une couleur d'état (bon, à voir, mauvais) qui se lit sur `on`. */
function state(h, C, on) { const light = lum(on) < 0.2; let L = light ? 0.86 : 0.44, c; for (let i = 0; i < 24; i++) { c = fromLch(L, C, h); if (contrast(c, on) >= 4.6) break; L += light ? 0.006 : -0.012; } return c; }
/* L'encre la plus douce qui se lit encore bien sur `on`. */
function soft(ink, on, min = 4.6) { for (let t = 0.34; t > 0; t -= 0.04) { const c = mix(ink, on, t); if (contrast(c, on) >= min) return c; } return ink; }

/* `cols` : les couleurs de la pochette, la plus présente d'abord. Rend toutes les variables de la feuille de style. */
export function teinte(cols, night = false) {
  const src = cols?.length ? cols : SIGNATURE; let [l, c, h] = toLch(src[0]); const Z = ZONES.find((z) => h < z[0]), pale = Z[1] && l < Z[5];            // pale : encre blanche
  const pastel = c < 0.075, C = pastel ? within(c, 0.03, 0.09) : within(c * 1.25, 0.12, Z[6]); let L = pale ? within(l, Z[1], Z[2]) : within(l, Z[3], Z[4]), sol = fromLch(L, C, h), encre = pale ? WHITE : fromLch(0.19, 0.045, h);
  for (let i = 0; i < 20 && contrast(sol, encre) < (pale ? 5.8 : 7); i++) sol = fromLch((L += pale ? -0.008 : 0.008), C, h);
  let vif = spark(sol, src.slice(1), pale), fond = fromLch(L - (pale ? 0.085 : 0.055), C * 1.02, h);
  if (night) {
    const [vl, vc, vh] = toLch(vif); sol = fromLch(0.172, Math.min(0.034, 0.008 + C * 0.13), h); encre = fromLch(0.93, Math.min(0.055, C * 0.3), h); fond = fromLch(0.225, Math.min(0.07, C * 0.36), h);
    vif = pale ? fromLch(Math.max(vl, 0.8), vc, vh) : fromLch(within(L, 0.76, 0.9), Math.min(C, 0.2), h);
  }
  return dress(sol, encre, vif, fond);
}
/* Les mêmes variables, pour une ambiance fixe. */
export function dress(sol, encre, vif, fond, night = lum(sol) < 0.03) {
  const sur = [WHITE, [12, 10, 16]].sort((a, b) => contrast(b, vif) - contrast(a, vif))[0], panel = mix(sol, encre, 0.11), up = night ? mix(sol, encre, 0.13) : encre, ink = night ? encre : sol, hi = contrast(vif, panel) >= 4.5 ? vif : encre;
  const V = { sol, encre, vif, fond, sur, doux: soft(encre, panel), pale: soft(encre, panel, 3.4), fort: hi, bon: state(152, 0.16, panel), alerte: state(78, 0.15, panel), mauvais: state(25, 0.17, panel) };
  const on = night ? mix(up, ink, 0.1) : mix(up, ink, 0.07), I = { sol: up, encre: ink, doux: soft(ink, on), pale: soft(ink, on, 3.4), fort: contrast(vif, on) >= 4.5 ? vif : ink, vif: night ? vif : ink, sur: night ? sur : up, bon: state(152, 0.16, on), alerte: state(78, 0.15, on), mauvais: state(25, 0.17, on) };
  return { ...Object.fromEntries(Object.entries(V).map(([k, v]) => ["--t-" + k, hex(v)])), ...Object.fromEntries(Object.entries(I).map(([k, v]) => ["--i-" + k, hex(v)])) };
}
