/* Couleurs : lire n'importe quelle couleur de la feuille de style, et tirer celles d'une pochette. */
const C = new OffscreenCanvas(1, 1).getContext("2d", { willReadFrequently: true }), seen = new Map();
/* « oklch(…) », « var(--accent) », « #1f93ff » -> [r, g, b] de 0 à 255. */
export function rgb(c) {
  if (seen.has(c)) return seen.get(c); let v = c || "#1f93ff"; const m = /^var\((--[\w-]+)\)$/.exec(v); if (m) v = getComputedStyle(document.documentElement).getPropertyValue(m[1]).trim() || "#1f93ff";
  C.fillStyle = "#1f93ff"; C.fillStyle = v; C.fillRect(0, 0, 1, 1); const d = C.getImageData(0, 0, 1, 1).data, out = [d[0], d[1], d[2]]; if (!m) { if (seen.size > 500) seen.clear(); seen.set(c, out); } return out;
}
export const hex = (c) => "#" + (Array.isArray(c) ? c : rgb(c)).map((x) => Math.round(Math.min(255, Math.max(0, x))).toString(16).padStart(2, "0")).join("");
export function hsl([r, g, b]) { r /= 255; g /= 255; b /= 255; const M = Math.max(r, g, b), m = Math.min(r, g, b), l = (M + m) / 2, d = M - m; if (!d) return [0, 0, l]; const s = d / (1 - Math.abs(2 * l - 1)), h = M === r ? ((g - b) / d + 6) % 6 : M === g ? (b - r) / d + 2 : (r - g) / d + 4; return [h * 60, s, l]; }
export function fromHsl(h, s, l) { h = ((h % 360) + 360) % 360; const c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs(((h / 60) % 2) - 1)), m = l - c / 2, [r, g, b] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x]; return [r + m, g + m, b + m].map((v) => v * 255); }
/* La même teinte, assez vive et claire pour éclairer une pièce ou un titre. */
export function vivid(c) { const [h, s, l] = hsl(Array.isArray(c) ? c : rgb(c)); return s < 0.08 ? [210, 220, 235] : fromHsl(h, Math.max(0.78, s), Math.min(0.66, Math.max(0.52, l))); }
export const shift = (c, d) => { const [h, s, l] = hsl(c); return fromHsl(h + d, s, l); };

/* Trois ou quatre couleurs franches d'une image, la plus présente d'abord ; [] si elle est grise. */
const arts = new Map();
export async function ofImage(url) {
  if (!url) return []; if (arts.has(url)) return arts.get(url);
  try {
    const r = await fetch(url); if (!r.ok) return []; const im = await createImageBitmap(await r.blob()), N = 40, x = new OffscreenCanvas(N, N).getContext("2d", { willReadFrequently: true }); x.drawImage(im, 0, 0, N, N); im.close?.();
    const d = x.getImageData(0, 0, N, N).data, bins = Array.from({ length: 24 }, () => [0, 0, 0, 0]);
    for (let i = 0; i < d.length; i += 4) { const c = [d[i], d[i + 1], d[i + 2]], [h, s, l] = hsl(c), w = s * s * (1 - Math.abs(2 * l - 1)) * (l > 0.12 ? 1 : 0.2); if (w < 0.02) continue; const b = bins[Math.floor(h / 15) % 24]; b[0] += w; for (let k = 0; k < 3; k++) b[k + 1] += c[k] * w; }
    const out = []; for (const b of [...bins].sort((a, c) => c[0] - a[0])) { if (b[0] < 2 || out.length > 3) break; const c = [b[1] / b[0], b[2] / b[0], b[3] / b[0]], h = hsl(c)[0]; if (out.every((o) => { const q = Math.abs(hsl(o)[0] - h); return Math.min(q, 360 - q) > 26; })) out.push(c); }
    arts.set(url, out); if (arts.size > 80) arts.delete(arts.keys().next().value); return out;
  } catch { return []; }
}
/* Les couleurs de ce qui joue : celles de la pochette, sinon celle du style et ses voisines. */
export async function ofTrack(t, url = t?.cv ? `/cover/${t.uid}?s=128&v=${t.cv}` : "", style = "var(--accent)") {
  const own = (await ofImage(url)).map(vivid), s = vivid(style); if (own.length > 2) return own; const a = own[0] || s; return [a, own[1] || shift(a, 38), own[0] ? s : shift(a, -42)];
}
