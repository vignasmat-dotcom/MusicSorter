/* Ce qui joue, dit à Windows : titre, artiste et pochette arrivent dans les commandes multimédias (réglage du son,
   écran de verrouillage, touches du clavier) et dans tout ce qui les lit, comme les fonds d'écran Wallpaper Engine.
   Deux lecteurs se partagent l'annonce : les extraits (« son ») passent devant la platine (« deck »). */
import { h } from "./lib.js";

const M = "mediaSession" in navigator && window.MediaMetadata ? navigator.mediaSession : null, SIDE = 512;
const slots = { son: null, deck: null }, arts = new Map();                 // dernières pochettes préparées
const front = () => slots.son || slots.deck;
let shown = "", turn = 0;

/* `x` : { title, artist, album, cover, color, playing, cmd }, ou null quand le lecteur se ferme. */
export function announce(slot, x) {
  if (!M) return; slots[slot] = x; const f = front(); M.playbackState = f ? (f.playing ? "playing" : "paused") : "none";
  const sig = f ? JSON.stringify([f.title, f.artist, f.album, f.cover, f.color]) : ""; if (sig === shown) return; shown = sig; tell(f);
}
async function tell(f) {
  const my = ++turn; if (!f) { M.metadata = null; return; }
  const say = (art) => { M.metadata = new MediaMetadata({ title: f.title || "Sans titre", artist: f.artist || "", album: f.album || "", artwork: art ? [{ src: art, sizes: `${SIDE}x${SIDE}`, type: "image/jpeg" }] : [] }); };
  /* Tout part ensemble, pour que le fond d'écran ne change pas en deux fois ; pochette lente : le texte part avant. */
  let done = false; const wait = setTimeout(() => { if (my === turn && !done) say(""); }, 700), art = await picture(f).catch(() => ""); done = true; clearTimeout(wait); if (my === turn) say(art);
}
/* Une image carrée de taille fixe : la pochette, sinon l'initiale dans la couleur du style (le fond d'écran en tire ses couleurs). */
async function picture(f) {
  if (/^https?:/.test(f.cover) && !f.cover.startsWith(location.origin)) return f.cover;     // image d'un autre site (Spotify) : telle quelle
  const k = `${f.cover}|${f.cover ? "" : f.color + (f.artist || f.title)}`; if (arts.has(k)) return arts.get(k);
  const c = new OffscreenCanvas(SIDE, SIDE), x = c.getContext("2d"); let ok = false;
  if (f.cover) try {
    const r = await fetch(f.cover); if (r.ok) { const im = await createImageBitmap(await r.blob()), s = Math.min(im.width, im.height); x.imageSmoothingQuality = "high"; x.drawImage(im, (im.width - s) / 2, (im.height - s) / 2, s, s, 0, 0, SIDE, SIDE); im.close(); ok = true; }
  } catch { /* pochette absente ou site muet : l'initiale */ }
  if (!ok) letter(x, f);
  const b = await c.convertToBlob({ type: "image/jpeg", quality: 0.9 }), url = await new Promise((yes, no) => { const r = new FileReader(); r.onload = () => yes(r.result); r.onerror = no; r.readAsDataURL(b); });
  if (ok || !f.cover) { arts.set(k, url); if (arts.size > 12) arts.delete(arts.keys().next().value); } return url;
}
function letter(x, f) {
  const c = plain(f.color), g = x.createLinearGradient(0, 0, SIDE, SIDE); x.fillStyle = "#101418"; x.fillRect(0, 0, SIDE, SIDE); g.addColorStop(0, c); g.addColorStop(1, "#101418"); x.globalAlpha = 0.8; x.fillStyle = g; x.fillRect(0, 0, SIDE, SIDE);
  x.globalAlpha = 1; x.fillStyle = "#fff"; x.font = `650 ${SIDE * 0.46}px Saira, sans-serif`; x.textAlign = "center"; x.textBaseline = "middle"; x.fillText((f.artist || f.title || "?").trim().charAt(0).toUpperCase(), SIDE / 2, SIDE * 0.53);
}
/* Le dessin ne connaît pas les variables de la feuille de style. */
function plain(c) { const p = h("i", { style: { color: c || "var(--accent)", display: "none" } }); document.body.append(p); const v = getComputedStyle(p).color; p.remove(); return v || "#2f9dff"; }

/* Touches du clavier et boutons de Windows : toujours pour le lecteur annoncé. */
if (M) for (const [name, run] of Object.entries({
  play: (c) => c.play(), pause: (c) => c.pause(), stop: (c) => c.pause(), previoustrack: (c) => c.step(-1), nexttrack: (c) => c.step(1),
  seekbackward: (c, d) => c.jump(-(d.seekOffset || 10)), seekforward: (c, d) => c.jump(d.seekOffset || 10), seekto: (c, d) => c.seek(d.seekTime),
})) try { M.setActionHandler(name, (d) => { const c = front()?.cmd; if (c) run(c, d || {}); }); } catch { /* pas connu de ce navigateur */ }
