/* Pochettes maison : une vraie image carrée pour un mashup ou un bootleg qui n'en a pas, dessinée à partir de son onde et de la couleur de son style. */
import { h, api, act, bus, dialog, toast, plural, num, animated, tr } from "./lib.js";
import { track, styleColor, library } from "./store.js";
import { loadWave } from "./wave.js";
import { rgb, vivid, shift, hsl, fromHsl } from "./couleurs.js";
import { fonts, block, font, send, cutTitle } from "./dessin.js";

export const MODELS = { onde: "Onde", barres: "Barres", halo: "Halo", disque: "Disque" };
const css = (c, a = 1) => `rgb(${c.map(Math.round).join(" ")} / ${a})`, dark = (c, l) => { const [a, s] = hsl(c); return fromHsl(a, Math.min(0.7, s), l); };
/* « Titre (X Remix) » -> le titre, et la version en plus petit. */
const cut = (t) => cutTitle(t.title || t.file || "");
/* L'onde en `n` valeurs de 0 à 1 (graves, médiums, aigus) ; sans onde, un motif tiré du titre, toujours le même. */
function levels(w, n, seed) {
  if (w) return Array.from({ length: n }, (_, i) => { const a = Math.floor((i / n) * w.n), b = Math.max(a + 1, Math.floor(((i + 1) / n) * w.n)); let l = 0, m = 0, k = 0; for (let j = a; j < b; j++) { l += w.lo[j]; m += w.mid[j]; k += w.hi[j]; } return [l, m, k].map((v) => Math.min(1, v / (b - a) / 200)); });
  let s = 7; for (const c of seed) s = (s * 31 + c.charCodeAt(0)) >>> 0; const r = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); let v = 0.5; return Array.from({ length: n }, () => { v = Math.min(1, Math.max(0.12, v + (r() - 0.5) * 0.5)); return [v, v * 0.7, v * 0.35]; });
}
export function draw(cv, t, wave, model = "onde", S = 1000) {
  cv.width = cv.height = S; const x = cv.getContext("2d"), k = S / 1000, c = vivid(rgb(styleColor(t.genre))), c2 = shift(c, 42), c3 = shift(c, -48), [name, ver] = cut(t), who = t.artist || "", P = 72 * k; x.fillStyle = css(dark(c, 0.055)); x.fillRect(0, 0, S, S);
  const glow = (X, Y, r, col, a) => { const g = x.createRadialGradient(X, Y, 0, X, Y, r); g.addColorStop(0, css(col, a)); g.addColorStop(1, css(col, 0)); x.fillStyle = g; x.fillRect(0, 0, S, S); };
  const words = (Y, { px = 150, align = "left", w = S - 2 * P, X = P, lines = 2 } = {}) => { let y = block(x, name, X, Y, w, { px: px * k, lines, align }); if (ver) y = block(x, ver, X, y + 6 * k, w, { px: 46 * k, weight: 600, lines: 1, stretch: 90, color: css(c), align }); return block(x, who, X, y + 12 * k, w, { px: 52 * k, weight: 520, lines: 1, stretch: 95, color: "rgb(255 255 255 / .78)", align }); };
  if (model === "onde") {
    glow(S / 2, S * 0.4, S * 0.6, c, 0.34); const n = 300, L = levels(wave, n, name + who), cx = S / 2, cy = S * 0.385, r0 = S * 0.155; x.lineCap = "round"; x.lineWidth = 3.4 * k;
    L.forEach(([l, m, u], i) => { const a = (i / n) * 6.2832 - 1.5708, cs = Math.cos(a), sn = Math.sin(a); for (const [v, col, z] of [[l, c, 0.17], [m, c2, 0.115], [u, [255, 255, 255], 0.06]]) { x.strokeStyle = css(col, 0.92); x.beginPath(); x.moveTo(cx + cs * r0, cy + sn * r0); x.lineTo(cx + cs * (r0 + S * z * v + 2 * k), cy + sn * (r0 + S * z * v + 2 * k)); x.stroke(); } });
    x.fillStyle = css(dark(c, 0.04)); x.beginPath(); x.arc(cx, cy, r0 - 9 * k, 0, 7); x.fill(); x.fillStyle = css(c); x.beginPath(); x.arc(cx, cy, 13 * k, 0, 7); x.fill(); words(S * 0.735, { px: 118, align: "center", lines: 1 });
  } else if (model === "barres") {
    const n = 34, L = levels(wave, n, name + who), w = (S - 2 * P) / n, g = x.createLinearGradient(P, 0, S - P, 0); g.addColorStop(0, css(c3)); g.addColorStop(0.5, css(c)); g.addColorStop(1, css(c2)); glow(S * 0.75, S * 0.2, S * 0.8, c, 0.22); x.fillStyle = g; L.forEach(([l, m], i) => { const hh = Math.max(10 * k, (l * 0.75 + m * 0.35) * S * 0.46); x.beginPath(); x.roundRect(P + i * w + w * 0.14, S * 0.575 - hh, w * 0.72, hh, 5 * k); x.fill(); }); words(S * 0.63);
  } else if (model === "halo") {
    glow(S * 0.22, S * 0.24, S * 0.72, c, 0.95); glow(S * 0.86, S * 0.34, S * 0.62, c2, 0.8); glow(S * 0.55, S * 0.02, S * 0.5, c3, 0.75); const g = x.createLinearGradient(0, S * 0.35, 0, S); g.addColorStop(0, "rgb(0 0 0 / 0)"); g.addColorStop(1, "rgb(0 0 0 / .78)"); x.fillStyle = g; x.fillRect(0, 0, S, S);
    let s = 2463534242; const d = x.getImageData(0, 0, S, S), D = d.data; for (let i = 0; i < D.length; i += 4) { s ^= s << 13; s ^= s >>> 17; s ^= s << 5; const v = ((s >>> 9) & 15) - 7; D[i] += v; D[i + 1] += v; D[i + 2] += v; } x.putImageData(d, 0, 0); words(S * 0.5, { px: 176, lines: 3 });
  } else {
    glow(S / 2, S / 2, S * 0.75, c, 0.3); const cx = S / 2, cy = S / 2, L = levels(wave, 720, name + who); x.fillStyle = "#08090b"; x.beginPath(); x.arc(cx, cy, S * 0.455, 0, 7); x.fill(); x.lineWidth = 1.6 * k; for (let r = 0.235; r < 0.44; r += 0.0068) { x.strokeStyle = "rgb(255 255 255 / .055)"; x.beginPath(); x.arc(cx, cy, S * r, 0, 7); x.stroke(); }
    x.lineWidth = 2.6 * k; L.forEach(([l, m], i) => { const a = (i / L.length) * 6.2832 - 1.5708, r = S * 0.337, v = S * 0.088 * (l * 0.8 + m * 0.3); x.strokeStyle = css(i % 2 ? c : c2, 0.85); x.beginPath(); x.moveTo(cx + Math.cos(a) * (r - v), cy + Math.sin(a) * (r - v)); x.lineTo(cx + Math.cos(a) * (r + v), cy + Math.sin(a) * (r + v)); x.stroke(); });
    const g = x.createLinearGradient(cx - S * 0.2, cy - S * 0.2, cx + S * 0.2, cy + S * 0.2); g.addColorStop(0, css(c)); g.addColorStop(1, css(c3)); x.fillStyle = g; x.beginPath(); x.arc(cx, cy, S * 0.215, 0, 7); x.fill(); const w = S * 0.35, col = hsl(c)[2] > 0.5 ? "#0a0c10" : "#fff"; let y = block(x, name, cx - w / 2, cy - S * 0.13, w, { px: 74 * k, min: 26 * k, lines: 2, align: "center", color: col }); y = Math.max(y, cy + S * 0.05); block(x, who, cx - w * 0.44, y, w * 0.88, { px: 36 * k, lines: 1, weight: 600, stretch: 90, align: "center", color: col }); x.fillStyle = "#08090b"; x.beginPath(); x.arc(cx, cy + S * 0.022, 11 * k, 0, 7); x.fill();
  }
  if (model !== "disque") { x.fillStyle = "rgb(255 255 255 / .6)"; font(x, 26 * k, 600, 95); x.textAlign = "left"; x.fillText([t.genre, t.bpm && `${Math.round(t.bpm)} BPM`, t.cam].filter(Boolean).join("  ·  ").toUpperCase(), P, P + 8 * k); }
}
export const without = (ts = library()) => ts.filter((t) => !t.cv && !t.video && t.title);

/* Choisir un modèle, puis l'appliquer à un ou plusieurs morceaux. */
export const make = act(async (uids) => {
  const ts = uids.map(track).filter((t) => t && !t.video); if (!ts.length) return; await fonts(); const one = ts[0], wave = await loadWave(one.uid); let model = "onde"; const big = h("canvas"), more = h("p.hint");
  const small = h("div.pm-list", Object.entries(MODELS).map(([k, n]) => { const cv = h("canvas"); draw(cv, one, wave, k, 280); return h("button.pm", { "data-k": k, onclick: () => pick(k) }, cv, h("span", n)); }));
  const pick = (k) => { model = k; for (const b of small.children) b.setAttribute("aria-pressed", String(b.dataset.k === k)); draw(big, one, wave, k, 900); if (animated()) big.animate([{ opacity: 0.2, transform: "scale(.98)" }, { opacity: 1, transform: "none" }], { duration: 220 }); };
  const d = dialog({ title: ts.length > 1 ? `Fabriquer ${plural(ts.length, "pochette", "pochettes")}` : "Fabriquer une pochette", sub: ts.length > 1 ? "Chacune est unique : elle suit l’onde, le titre et le style du morceau." : `${one.artist ? one.artist + " – " : ""}${one.title}`, cls: "pm-dlg", body: h("div.pm-box", h("div.pm-big", big), h("div.pm-side", small, more)),
    actions: [{ label: "Annuler" }, { label: ts.length > 1 ? `Les mettre sur les ${num(ts.length)} morceaux` : "Mettre cette pochette", primary: true, stay: true, onclick: act(async () => {
      let n = 0; d.setActions([{ label: "Arrêter", onclick: () => { n = -1e9; } }]); const cv = document.createElement("canvas"); for (const t of ts) { if (n < 0 || !d.el.isConnected) break; more.textContent = tr(`${num(n + 1)} sur ${num(ts.length)} : ${t.title}`); draw(cv, t, await loadWave(t.uid), model, 1000); await api("cover", { uids: [t.uid], path: await send(cv, `pochette-${Math.abs(t.uid)}.jpg`, "image/jpeg", 0.93) }); n++; }
      if (n > 0) toast(`${plural(n, "pochette posée", "pochettes posées")}`, "ok"); d.close(); }) }] }); pick("onde");
});
bus.on("make-cover", ({ uids }) => make(uids));

