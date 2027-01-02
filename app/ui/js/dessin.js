/* De quoi dessiner une vraie image à enregistrer : textes ajustés, pochettes, et envoi vers le dossier Images. */
import { api } from "./lib.js";

/* « Titre (X Remix) [Exclusive] » -> le titre, et la version : « X Remix · Exclusive ». */
export const cutTitle = (s) => { s = String(s || "").trim(); const m = /^([^([]+?)\s*[([](.+)[)\]]\s*$/.exec(s) || /^(.{2,}?)\s+[-–]\s+([^-–]*\b(?:mix|remix|edit|version|bootleg|vip|mashup)\b.*)$/i.exec(s); return m ? [m[1], m[2].replace(/[)\]]\s*[([]/g, " · ")] : [s, ""]; };
let ready = null;
/* Les polices doivent être là avant de dessiner, sinon l'image garde celle de secours. */
export const fonts = () => (ready ||= Promise.all(["400 40px Hanken", "650 40px Hanken", "900 40px Anybody"].map((f) => document.fonts.load(f, "Aé0")))).catch(() => {});
/* Règle la police : les gros titres en Anybody, le reste en Hanken. `stretch` : de 75 (étroite) à 110. */
export function font(x, px, weight = 600, stretch = 90) { x.font = weight >= 700 ? `900 ${px}px Anybody, Hanken, "Segoe UI", sans-serif` : `${weight} ${px}px Hanken, "Segoe UI", sans-serif`; try { x.fontStretch = stretch < 80 ? "condensed" : stretch < 95 ? "semi-condensed" : stretch > 104 ? "semi-expanded" : "normal"; } catch { /* police normale */ } }
/* La plus grande taille qui tient dans `w`. */
export function fitPx(x, text, w, px, weight, stretch) { font(x, px, weight, stretch); const m = x.measureText(text).width; return m > w ? Math.floor((px * w) / m) : px; }
/* Coupe un texte en lignes ; la dernière se termine par « … » s'il est trop long. */
export function wrap(x, text, w, max = 3) {
  const out = []; let cur = ""; for (const word of String(text).split(/\s+/).filter(Boolean)) { const t = cur ? `${cur} ${word}` : word; if (cur && x.measureText(t).width > w) { out.push(cur); cur = word; } else cur = t; } if (cur) out.push(cur);
  if (out.length > max) { let l = out.slice(max - 1).join(" "); while (l && x.measureText(l + "…").width > w) l = l.slice(0, -1); out.splice(max - 1, out.length, l.trimEnd() + "…"); } return out;
}
/* Écrit un texte sur plusieurs lignes, en réduisant la taille jusqu'à ce que ça tienne. Rend le bas du texte. */
export function block(x, text, X, Y, w, { px, min = px * 0.45, lines = 3, weight = 750, stretch = 78, lh = 1.02, color = "#fff", align = "left" }) {
  let s = px, L; for (;;) { font(x, s, weight, stretch); L = wrap(x, text, w, 99); if ((L.length <= lines && L.every((l) => x.measureText(l).width <= w)) || s <= min) break; s *= 0.94; } if (L.length > lines) L = wrap(x, text, w, lines);
  x.fillStyle = color; x.textAlign = align; x.textBaseline = "alphabetic"; const at = align === "center" ? X + w / 2 : X; L.forEach((l, i) => x.fillText(l, at, Y + s * 0.78 + i * s * lh, w)); return Y + L.length * s * lh;
}
export function round(x, X, Y, w, h, r) { x.beginPath(); x.roundRect(X, Y, w, h, r); }
const pics = new Map();
/* Une pochette, prête à dessiner (null si elle n'existe pas). */
export async function picture(t, s = 768) { if (!t?.cv) return null; const u = `/cover/${t.uid}?s=${s}&v=${t.cv}`; if (!pics.has(u)) { pics.set(u, fetch(u).then((r) => (r.ok ? r.blob() : null)).then((b) => (b ? createImageBitmap(b) : null)).catch(() => null)); if (pics.size > 60) pics.delete(pics.keys().next().value); } return pics.get(u); }
export function put(x, im, X, Y, s, r = 0) { x.save(); round(x, X, Y, s, s, r); x.clip(); if (im) x.drawImage(im, X, Y, s, s); x.restore(); }

/* Envoie des dessins au moteur : [chemins provisoires]. */
export async function send(canvas, name, type = "image/png", q = 0.94) {
  const b = canvas.convertToBlob ? await canvas.convertToBlob({ type, quality: q }) : await new Promise((ok) => canvas.toBlob(ok, type, q)), r = await fetch(`/upload?name=${encodeURIComponent(name)}`, { method: "POST", body: b }).then((x) => x.json()); if (!r.ok) throw new Error(r.error || "Image refusée"); return r.data.path;
}
export const keep = (files, names, folder) => api("images.keep", { files, names, folder });
