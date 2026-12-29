/* Écouter un résultat, une nouveauté ou une version longue : sur la même platine que tes morceaux (player.js). Ici, on
   choisit seulement quel son lui donner : le morceau entier (YouTube, dans son lecteur officiel : https://www.youtube-nocookie.com),
   ou l'extrait de 30 s du site. Quand le son est le même que ton fichier, la platine montre ton onde et tes repères. */
import { api, act, bus, clamp } from "./lib.js";
import { fetchWave, loadWave } from "./wave.js";
import { S, memo, track } from "./store.js";
import { P, toggle, close, seek as seekDeck, play, openResult, dress, dock } from "./player.js";
import { Ailleurs } from "./ailleurs.js";

const NAMES = { iTunes: "Apple Music" }, kindOf = (url) => (url.startsWith("yt:") ? "yt" : url.startsWith("sp:") ? "sp" : "son");
let X = null, turn = 0;                                                    // ce qu'on écoute : { item, list, more }
const mineNow = () => !!X && P.kind === "result" && P.item === X.item;

export const hearing = () => P.kind === "result";
export const previewing = () => (hearing() && (P.wait || P.playing) ? P.item.url : "");
export const previewPart = () => (hearing() && P.dur ? clamp(P.pos / P.dur, 0, 1) : 0);
export const stopPreview = () => { if (hearing()) close(); };
export const said = () => { const u = previewing(); X?.onstate?.(!!u); bus.emit("preview", u); };

/* En entier, ou par extraits : ton dernier choix est gardé. YouTube et Audius donnent toujours le morceau entier. */
export const whole = () => memo.get("entier", true), can = (it) => S.settings.use_youtube && !!it.title && !/^(yt:|\/extrait\/audius)/.test(it.url);
const found = new Map();                                                   // vidéos déjà trouvées, par résultat
async function video(it) {
  if (it.whole?.length) return { id: it.whole[0], more: it.whole.slice(1) }; if (found.has(it.url)) return found.get(it.url);
  const v = await api("video", { artist: it.artist || "", title: it.title, dur: it.dur || +new URLSearchParams(it.url.split("?")[1] || "").get("d") || 0, whole: true }, { quiet: true }).catch(() => ({})); if (v.id) found.set(it.url, v); return v;
}
/* `url` : « /extrait/deezer/123?… » (l'appli en demande un tout frais), « yt:… », « sp:… », ou une adresse Apple.
   `info` : { id, title, artist, dur, cover, source, link, list, uid, whole, mine, heard, at, speed, pick } ; `list` : les autres
   sons, pour précédent et suivant ; `uid` : ton fichier ; `heard` « oui » : c'est le même son que lui. */
export function preview(url, onstate = () => {}, info = {}) {
  if (hearing() && P.item.url === url) { dock(); return toggle(); }
  return start({ ...info, url }, info.list || [], onstate);
}
async function start(item, list = [], onstate = () => {}, at = 0) {
  const my = ++turn, all = whole() && can(item); X?.onstate?.(false); X = { item, list, onstate, at };
  if (!all) return begin(item.url);
  if (item.whole?.length || found.has(item.url)) { const v = await video(item); if (my === turn) begin("yt:" + v.id, v.more); return; }
  openResult(item, { note: "Je cherche la version entière…" }); said();     // la platine répond tout de suite, le son suit
  const v = await video(item); if (my !== turn || !mineNow()) return;
  if (v.id) begin("yt:" + v.id, v.more || []); else begin(item.url, [], "Pas de version entière : voici l’extrait.");
}
/* Lance vraiment le son : `url` peut être celui du résultat, ou la vidéo du morceau entier. */
function begin(url, more = [], why = "") {
  const it = X.item, kind = kindOf(url), my = turn, at = X.at; X.at = 0; X.url = url;
  if (kind === "son") {
    const src = url.startsWith("https:") ? `/extrait/apple/x?u=${encodeURIComponent(url)}` : url;       // (servi par l'appli : la platine peut mesurer le son)
    openResult(it, { src, dur: /audius/.test(url) ? it.dur : 30, at, clip: !/audius/.test(url), note: why, site: siteOf("son") });
    onde(src.replace("/extrait/", "/onde/"), my);
  } else {
    const far = new Ailleurs(kind, [url.slice(3), ...more], { dur: it.dur || 0, volume: +memo.get("vol", 0.85), at });
    far.addEventListener("blocked", () => mineNow() && dress({ note: kind === "yt" ? "Clique sur lecture dans la vidéo." : "Clique sur lecture dans le cadre Spotify." }));
    far.addEventListener("lost", (e) => { if (my !== turn || !mineNow()) return; if (url !== it.url && kindOf(it.url) === "son") begin(it.url, [], "La vidéo ne se lit pas ici : voici l’extrait."); else dress({ note: e.why, dead: true }); });
    openResult(it, { far, dur: it.dur || 0, note: why, site: siteOf(kind) }); mine(my);
  }
  said();
}
const siteOf = (kind) => { const it = X.item, src = NAMES[it.source] || it.source || ""; return kind === "yt" ? (it.source === "YouTube" ? src : `${src} · en entier sur YouTube`) : kind === "sp" ? "Spotify" : it.source === "Audius" ? "Audius · morceau entier" : `${src} · extrait`; };
/* La vraie forme d'onde de l'extrait, calculée par l'appli dans les couleurs de tes morceaux. */
async function onde(url, my) { const w = await fetchWave(url); if (my === turn && mineNow() && w) dress({ wave: w }); same(my, true); }
/* La version entière, à la même durée que TON fichier et au même son : ton onde est la sienne. */
async function mine(my) {
  const it = X.item, t = track(it.uid); if (!t || !(it.mine || it.heard === "oui")) return;
  const fits = () => P.dur && Math.abs(t.dur - P.dur) <= 2.5; for (let k = 0; k < 40 && !fits(); k++) { await new Promise((ok) => setTimeout(ok, 200)); if (my !== turn || !mineNow()) return; }
  if (!fits()) return; const w = await loadWave(t.uid, t.cv); if (my === turn && mineNow() && w) dress({ wave: w }); same(my, false);
}
/* Même son que ton fichier : tempo, tonalité, temps de la mesure et repères sont donc les mêmes, décalés si c'est un extrait. */
async function same(my, clip) {
  const it = X.item, t = track(it.uid); if (!t || !(it.heard === "oui" || !clip && it.mine)) return;
  const d = await api("detail", { uid: t.uid }, { quiet: true }).catch(() => null); if (my !== turn || !mineNow() || !d) return;
  const at = clip ? it.at || 0 : 0, k = clip ? it.speed || 1 : 1, end = P.dur || 30;
  dress({ twin: t.uid, cues: (d.cues || []).map((c) => ({ ...c, pos: (c.pos - at) / k, ...(c.bpm ? { bpm: c.bpm * k } : {}) })).filter((c) => c.kind === "grid" || (c.pos >= 0 && c.pos < end)) });
}
/* L'extrait n'arrive pas : la vidéo, si elle existe. */
export async function noSound() {
  const my = turn, it = X?.item; if (!mineNow()) return; if (!it.title || X.tried) return dress({ note: "Rien à écouter pour celui-là.", dead: true });
  X.tried = true; dress({ note: "Pas d’extrait. Je cherche la vidéo…", wait: true }); const v = await api("video", { artist: it.artist || "", title: it.title, dur: it.dur || 0 }, { quiet: true }).catch(() => ({})); if (my !== turn || !mineNow()) return;
  if (v.id) begin("yt:" + v.id, [], v.approx ? "Seulement une version proche, sur YouTube." : "Pas d’extrait : voici la vidéo."); else { dress({ note: "Rien à écouter pour celui-là, même sur YouTube.", dead: true, wait: false }); said(); }
}
export const retry = () => X && start(X.item, X.list, X.onstate);
export const seekBy = (d) => seekDeck(P.pos + d);
export const place = () => (X ? X.list.findIndex((x) => (x.id ? x.id === X.item.id : x.url === X.item.url)) : -1);
export const many = () => X?.list.length || 0;
export const step = act(async (d) => {
  if (!X) return; if (d < 0 && P.pos > 3) return seekDeck(0); const my = turn, L = X.list, i = place();
  for (let k = i + d; i >= 0 && k >= 0 && k < L.length; k += d) {
    let it = L[k]; if (!it.url && it.get) { dress({ wait: true }); try { it = { ...it, ...(await it.get()) }; } catch { /* celui-là ne répond pas : au suivant */ } if (my !== turn || !mineNow()) return; }
    if (it.url) return start(it, L, X.onstate);
  }
  if (d < 0) seekDeck(0);
});
/* Entier ou extrait : le même morceau repart, sans rien perdre d'autre. */
export function setWhole(v) { if (whole() === v) return; memo.set("entier", v); if (mineNow() && can(X.item)) start(X.item, X.list, X.onstate); }
export const isWhole = () => !!X?.url && X.url !== X.item.url || kindOf(X?.item.url || "") !== "son";
export const page = () => (!X ? "" : X.url?.startsWith("yt:") ? `https://www.youtube.com/watch?v=${X.url.slice(3)}` : X.item.link || (X.url?.startsWith("sp:") ? `https://open.spotify.com/track/${X.url.slice(3)}` : ""));

/* A/B : saute de ce résultat à ton fichier, au même endroit du morceau, et retour. */
let other = null;
export function compare() {
  if (hearing()) {
    const it = P.item, t = track(it.uid); if (!t) return; const clip = P.clip, k = clip ? it.speed || 1 : 1, known = it.heard === "oui";
    other = { item: it, list: X.list, onstate: X.onstate, uid: t.uid, off: clip && known ? it.at || 0 : 0, k };
    return play(t.uid, { at: known || !clip ? Math.min(other.off + P.pos * k, Math.max(0, t.dur - 5)) : t.dur * 0.35 });
  }
  if (other && P.uid === other.uid) { const o = other; start(o.item, o.list, o.onstate, Math.max(0, (P.pos - o.off) / o.k)); }
}
export const comparing = () => (hearing() ? !!track(P.item.uid) : !!other && P.kind === "track" && P.uid === other.uid);
export const forgetCompare = () => { other = null; };
