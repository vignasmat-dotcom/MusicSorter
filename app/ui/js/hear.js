/* Le lecteur des résultats, des nouveautés et des versions longues. Une barre prend la place du lecteur : pause,
   avancer, reculer, morceau suivant ou précédent, volume, et « C'est lui ». Le morceau s'écoute en entier dans le
   lecteur officiel de YouTube, posé dans un coin et piloté par messages (Deezer et Apple ne donnent que 30 s).
   Pas de version entière, ou « Extrait » choisi : l'extrait de 30 s, ou le cadre Spotify. */
import { $, h, add, fill, icon, api, act, bus, time, clamp, raf } from "./lib.js";
import { drawWave, fetchWave, loadWave, sharp } from "./wave.js";
import { S, memo, track } from "./store.js";
import { pause, volume, setVolume } from "./player.js";
import { announce } from "./encours.js";

const son = new Audio(); son.preload = "auto";
const TUBE = "https://www.youtube-nocookie.com", SPOT = "https://open.spotify.com";
const NAMES = { iTunes: "Apple Music" }, kindOf = (url) => (url.startsWith("yt:") ? "yt" : url.startsWith("sp:") ? "sp" : "son");
let X = null, el = null, frame = null, tick = 0, turn = 0;
const said = () => { bus.emit("preview", previewing()); outside(); };
/* Annoncé à Windows, comme les morceaux de la platine. */
const orders = { play: () => X && !X.playing && toggle(), pause: () => X?.playing && toggle(), step: (d) => step(d), jump: (d) => seekBy(d), seek: (s) => seekTo(s) };
const outside = () => announce("son", X && { title: X.item.title || "Extrait", artist: X.item.artist || "", album: "", cover: X.item.cover || "", color: "", playing: X.playing, cmd: orders });

export const hearing = () => !!X;                                          // la barre est là, en lecture ou en pause
export const previewing = () => (X?.playing ? X.item.url : "");
export const previewPart = () => (X?.dur ? clamp(pos() / X.dur, 0, 1) : 0);
const pos = () => (!X ? 0 : X.kind === "son" ? son.currentTime || 0 : X.pos + (X.playing && !X.wait ? (performance.now() - X.at) / 1000 : 0));

/* En entier, ou par extraits : ton dernier choix est gardé. YouTube et Audius donnent toujours le morceau entier. */
const whole = () => memo.get("entier", true), can = (it) => S.settings.use_youtube && !!it.title && !/^(yt:|\/extrait\/audius)/.test(it.url);
const found = new Map();                                                   // vidéos déjà trouvées, par résultat
async function seek(it) {
  if (it.whole?.length) return { id: it.whole[0], more: it.whole.slice(1) }; if (found.has(it.url)) return found.get(it.url);
  const v = await api("video", { artist: it.artist || "", title: it.title, dur: it.dur || +new URLSearchParams(it.url.split("?")[1] || "").get("d") || 0, whole: true }, { quiet: true }).catch(() => ({})); if (v.id) found.set(it.url, v); return v;
}
/* `url` : « /extrait/deezer/123?… » (l'appli en demande un tout frais), « yt:… », « sp:… », ou une adresse Apple.
   `info` : { title, artist, dur, cover, source, link, list, uid, whole, mine } ; `list` : les autres sons, pour précédent
   et suivant ; `whole` : vidéos du morceau entier déjà connues ; `mine` : c'est exactement ton fichier. */
export function preview(url, onstate = () => {}, info = {}) {
  if (X && X.item.url === url) return toggle();
  start({ ...info, url }, info.list || [], onstate);
}
async function start(item, list = [], onstate = () => {}) {
  hush(); pause(); X?.onstate(false); const my = ++turn, all = whole() && can(item);
  X = { item, list, onstate, url: item.url, kind: "attente", playing: true, wait: true, pos: 0, at: performance.now(), dur: 0 };
  mount(); names(); lit(); onstate(true); said(); clearInterval(tick); tick = setInterval(draw, 90); if (!all) return begin(item.url);
  if (!item.whole?.length && !found.has(item.url)) note("Je cherche la version entière…"); const v = await seek(item); if (my !== turn || !X) return;
  if (v.id) begin("yt:" + v.id, v.more || []); else begin(item.url, [], "Pas de version entière : voici l’extrait.");
}
/* Lance vraiment le son : `url` peut être celui du résultat, ou la vidéo du morceau entier. */
function begin(url, more = [], why = "") {
  hush(); Object.assign(X, { url, more, kind: kindOf(url), playing: true, wait: true, pos: 0, dur: 0, wave: undefined, st: undefined, heard: false, dead: false });
  names(); X.kind === "son" ? sound(turn) : embed(turn); lit(); if (why) note(why);
}
/* ------------------------------------------------------------------ extrait de 30 s */
function sound(my) {
  son.src = X.url; son.volume = volume();
  son.play().catch(async (e) => {
    if (my !== turn || !X || X.kind !== "son" || e.name === "AbortError") return;      // on a déjà cliqué ailleurs : ce n'est pas une panne
    if (e.name === "NotAllowedError") { X.playing = X.wait = false; lit(); return said(); }
    const it = X.item; note("Pas d’extrait. Je cherche la vidéo…"); const v = it.title ? await api("video", { artist: it.artist || "", title: it.title, dur: it.dur || 0 }, { quiet: true }).catch(() => ({})) : {};
    if (my !== turn || !X) return;
    if (v.id) return begin("yt:" + v.id, [], v.approx ? "Seulement une version proche, sur YouTube." : "Pas d’extrait : voici la vidéo.");
    X.playing = X.wait = false; X.dead = true; note("Rien à écouter pour celui-là, même sur YouTube."); lit(); X.onstate(false); said();
  });
}
for (const ev of ["playing", "pause", "waiting", "ended", "loadedmetadata", "volumechange"]) son.addEventListener(ev, () => {
  if (!X || X.kind !== "son" || !son.src) return;
  if (ev === "loadedmetadata") { X.dur = Number.isFinite(son.duration) ? son.duration : 0; return draw(); }
  if (ev === "volumechange") return;
  if (ev === "waiting") { X.wait = true; return lit(); }
  if (ev === "pause" && !son.paused) return;                               // (celle du son d'avant, déjà remplacé)
  if (ev === "ended") son.currentTime = 0;
  state(ev === "playing"); if (ev === "playing") wave();
});
/* La vraie forme d'onde de l'extrait, calculée par l'appli dans les couleurs de tes morceaux. */
async function wave() {
  const x = X, u = x.url; if (x.wave !== undefined || /^\/extrait\/audius/.test(u)) return; x.wave = null;
  const w = await fetchWave(u.startsWith("/extrait/") ? u.replace("/extrait/", "/onde/") : `/onde/apple/x?u=${encodeURIComponent(u)}`); if (X === x && w) { x.wave = w; paint(); }
}
/* La version entière de TON fichier, à la même durée : son onde est déjà connue. */
async function mine() {
  const x = X, t = x.item.mine && track(x.item.uid); if (!t || x.wave !== undefined || Math.abs(t.dur - x.dur) > 1.6) return; x.wave = null;
  const w = await loadWave(t.uid, t.cv); if (X === x && x.kind === "yt" && w) { x.wave = w; paint(); }
}
/* ------------------------------------------------------------------ YouTube et Spotify */
function embed(my) {
  const id = X.url.slice(3), yt = X.kind === "yt";
  frame = h("iframe", { title: yt ? "YouTube" : "Spotify", allow: "autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture", referrerpolicy: "strict-origin-when-cross-origin",
    src: yt ? `${TUBE}/embed/${encodeURIComponent(id)}?enablejsapi=1&autoplay=1&playsinline=1&rel=0&origin=${encodeURIComponent(location.origin)}` : `${SPOT}/embed/track/${encodeURIComponent(id)}?theme=0&utm_source=iframe-api` });
  const box = h("div", { id: "tube", class: X.kind }, frame), at = el.box.parentNode; at === document.body ? at.append(box) : at.insertBefore(box, el.box);
  if (yt) { let n = 0; const knock = () => { if (my !== turn || X?.url !== "yt:" + id || X.heard || n++ > 40) return; say({ event: "listening" }); setTimeout(knock, 250); }; frame.addEventListener("load", knock, { once: true }); setTimeout(() => { if (my === turn && X?.url === "yt:" + id && !X.dead && X.st !== 1 && X.st !== 3 && X.playing) { state(false); note("Clique sur lecture dans la vidéo."); } }, 7000); }
}
const say = (o) => frame?.contentWindow?.postMessage(X.kind === "yt" ? JSON.stringify({ ...o, id: 1, channel: "widget" }) : o, X.kind === "yt" ? TUBE : SPOT);
const cmd = (func, ...args) => say({ event: "command", func, args });
const sync = (p, on, wait) => { X.pos = p; X.at = performance.now(); X.wait = wait; if (on !== X.playing) state(on); else lit(); draw(); };
addEventListener("message", (e) => {
  if (!frame || !X || e.source !== frame.contentWindow || e.origin !== (X.kind === "yt" ? TUBE : SPOT)) return;
  let d = e.data; if (X.kind === "yt") { try { d = JSON.parse(d); } catch { return; } } if (!d || typeof d !== "object") return;
  if (X.kind === "yt") {
    if (!X.heard) { X.heard = true; cmd("setVolume", Math.round(volume() * 100)); }
    if (d.event === "onError" && X.more?.length) return begin("yt:" + X.more[0], X.more.slice(1));       // refusée ici : une autre
    if (d.event === "onError" && X.url !== X.item.url) return begin(X.item.url, [], "La vidéo ne se lit pas ici : voici l’extrait.");
    if (d.event === "onError") { X.playing = X.wait = false; X.dead = true; note(d.info === 100 ? "Cette vidéo n’existe plus." : "Cette vidéo ne se lit que sur YouTube."); lit(); X.onstate(false); return said(); }
    const i = d.info; if (!i || typeof i !== "object") return; if (i.duration) { X.dur = i.duration; if (X.item.mine) mine(); }
    if (i.playerState !== undefined) X.st = i.playerState;                 // 1 : lecture, 2 : pause, 3 : chargement, 0 : fin
    if (i.playerState !== undefined || i.currentTime !== undefined) { const st = X.st ?? -1; sync(st === 0 ? 0 : i.currentTime ?? pos(), st === 1 || st === 3 || (st === -1 && X.playing), st !== 1); }
  } else if (d.type === "ready") { say({ command: "load_complete_ack" }); say({ command: "play" }); setTimeout(() => { if (X?.kind === "sp" && !X.heard) { X.playing = X.wait = false; lit(); said(); note("Clique sur lecture dans le cadre Spotify."); } }, 5000); }
  else if (d.type === "playback_update" && d.payload) { X.heard = true; note(""); X.dur = (d.payload.duration || 0) / 1000; sync((d.payload.position || 0) / 1000, !d.payload.isPaused, !!d.payload.isBuffering); }
  else if (d.type === "error") { X.playing = X.wait = false; X.dead = true; note("Spotify ne peut pas lire ce morceau ici."); lit(); X.onstate(false); said(); }
});
/* ------------------------------------------------------------------ commandes */
function state(on) { if (!X) return; const was = X.playing; X.playing = on; if (X.kind === "son") X.wait = false; else { X.at = performance.now(); } lit(); draw(); if (was !== on) { X.onstate(on); said(); } }
export function toggle() {
  if (!X || X.kind === "attente") return; const on = !X.playing; if (on) pause(); if (X.dead) return start(X.item, X.list, X.onstate);
  if (X.kind === "son") { if (on) { son.play().catch(() => {}); X.playing = true; lit(); X.onstate(true); said(); } else son.pause(); return; }
  if (X.kind === "yt") cmd(on ? "playVideo" : "pauseVideo"); else say({ command: on ? "resume" : "pause" });
  if (!on) X.pos = pos(); state(on);
}
export function seekTo(s) {
  if (!X?.dur) return; s = clamp(s, 0, X.dur - 0.25); X.pos = s; X.at = performance.now();
  if (X.kind === "son") son.currentTime = s; else if (X.kind === "yt") cmd("seekTo", s, true); else say({ command: "seek", timestamp: Math.round(s) }); draw();
}
export const seekBy = (d) => seekTo(pos() + d);
const place = () => X.list.findIndex((x) => (x.id ? x.id === X.item.id : x.url === X.item.url));
export const step = act(async (d) => {
  if (!X) return; if (d < 0 && pos() > 3) return seekTo(0); const my = turn, L = X.list, i = place();
  for (let k = i + d; i >= 0 && k >= 0 && k < L.length; k += d) {
    let it = L[k]; if (!it.url && it.get) { el.box.classList.add("busy"); try { it = { ...it, ...(await it.get()) }; } catch { /* celui-là ne répond pas : au suivant */ } finally { el.box.classList.remove("busy"); } if (my !== turn || !X) return; }
    if (it.url) return start(it, L, X.onstate);
  }
  if (d < 0) seekTo(0);
});
/* Arrête le son sans retirer la barre. */
function hush() { frame?.parentNode.remove(); frame = null; if (!son.paused) son.pause(); if (son.src) { son.removeAttribute("src"); son.load(); } }
export function stopPreview() { if (!X) return; const f = X.onstate; turn++; hush(); X = null; clearInterval(tick); el?.box.remove(); document.documentElement.classList.remove("has-hear"); f(false); said(); }

/* ------------------------------------------------------------------ la barre */
function make() {
  el = { art: h("div.hr-art"), name: h("b"), by: h("span"), src: h("small"), play: h("button.rd.play", { "aria-label": "Pause", onclick: toggle }, icon("play"), icon("pause")), cv: h("canvas"), done: h("i.p-done"), head: h("i.p-head"), hover: h("i.p-hover", h("span")), now: h("b"), left: h("span") };
  el.wave = h("div.p-wave", { tabindex: "0", role: "slider", "aria-label": "Position dans l’extrait" }, el.cv, el.done, el.hover, el.head); el.vol = h("div.vol", { "data-tip": "Volume", role: "slider", "aria-label": "Volume" }, h("i"));
  el.mode = h("div.hr-mode", { role: "group", "aria-label": "Écouter" }, [["Entier", true, "Le morceau complet, sur YouTube"], ["Extrait", false, "30 secondes, plus rapide"]].map(([l, v, tip]) => h("button", { "data-v": v ? "1" : "0", "data-tip": tip, onclick: () => { memo.set("entier", v); if (X && (X.kind === "yt") !== v) start(X.item, X.list, X.onstate); } }, l)));
  el.prev = h("button.key", { "aria-label": "Précédent", "data-tip": "Résultat précédent", onclick: () => step(-1) }, icon("prev")); el.next = h("button.key", { "aria-label": "Suivant", "data-tip": "Résultat suivant", onclick: () => step(1) }, icon("next"));
  el.link = h("button.ico", { onclick: act(() => { const u = page(); if (X.playing) toggle(); return api("web", { url: u }); }) }, icon("link")); el.pick = h("button.btn.small.primary", { onclick: () => bus.emit("pick", { uid: X.item.uid, url: X.item.pick }) }, icon("check"), "C’est lui");
  el.box = h("section", { id: "hear", "aria-label": "Lecteur d’extraits" }, el.art, el.prev, el.play, el.next, h("div.hr-names", el.name, el.by, el.src), el.wave, h("div.p-time.dg", el.now, el.left), el.mode, el.vol, el.pick, el.link, h("button.ico", { "aria-label": "Fermer le lecteur", "data-tip": "Fermer", onclick: stopPreview }, icon("x")));
  const drag = (box, f) => box.addEventListener("pointerdown", (e) => { const r = box.getBoundingClientRect(), mv = (ev) => f(clamp((ev.clientX - r.left) / r.width, 0, 1)); mv(e); box.setPointerCapture(e.pointerId); box.addEventListener("pointermove", mv); box.addEventListener("pointerup", () => box.removeEventListener("pointermove", mv), { once: true }); });
  drag(el.wave, (p) => X && seekTo(p * X.dur)); drag(el.vol, (v) => { setVolume(v); son.volume = v; if (X?.kind === "yt") cmd("setVolume", Math.round(v * 100)); el.vol.style.setProperty("--v", v); });
  el.wave.addEventListener("pointermove", (e) => { if (!X?.dur) return; const r = el.wave.getBoundingClientRect(), p = clamp((e.clientX - r.left) / r.width, 0, 1); el.hover.style.left = p * 100 + "%"; el.hover.firstChild.textContent = time(p * X.dur); });
  new ResizeObserver(raf(paint)).observe(el.wave);
}
/* Dans une fenêtre ouverte par-dessus, la barre va dans la fenêtre : le reste n'est plus cliquable. */
function mount() {
  if (!el) make(); const at = [...document.querySelectorAll("dialog[open]:not(.out)")].pop() || document.body;
  if (el.box.parentNode !== at) at.append(el.box); el.box.classList.toggle("in-dlg", at !== document.body); document.documentElement.classList.toggle("has-hear", at === document.body);
}
const page = () => (X.kind === "yt" ? `https://www.youtube.com/watch?v=${X.url.slice(3)}` : X.item.link || (X.kind === "sp" ? `${SPOT}/track/${X.url.slice(3)}` : ""));
function names() {
  const it = X.item, src = NAMES[it.source] || it.source || ""; X.note = "";
  fill(el.art, icon("music"), it.cover && h("img", { src: it.cover, alt: "", onerror: (e) => e.target.remove() })); el.name.textContent = it.title || "Extrait"; el.by.textContent = it.artist || "";
  const all = X.kind === "yt" && it.source !== "YouTube", site = X.kind === "yt" ? "YouTube" : src; el.src.textContent = X.src = src + (all ? " · en entier sur YouTube" : X.kind === "son" ? (it.source === "Audius" ? " · morceau entier" : " · extrait") : "");
  el.mode.hidden = !can(it); for (const b of el.mode.children) b.setAttribute("aria-pressed", String((b.dataset.v === "1") === (X.kind === "attente" ? whole() : X.kind === "yt"))); el.box.classList.remove("warn"); el.box.dataset.k = X.kind;
  const u = page(); el.link.hidden = !u; el.link.setAttribute("aria-label", `Ouvrir dans ${site}`); el.link.dataset.tip = `Ouvrir dans ${site}`; el.pick.hidden = !it.pick;
  el.prev.disabled = !X.list.length; { const i = place(); el.next.disabled = i < 0 || i >= X.list.length - 1; } el.vol.style.setProperty("--v", volume()); el.vol.hidden = X.kind === "sp"; paint(); draw();
}
function note(t) { if (!X || X.note === t) return; X.note = t; el.src.textContent = t || X.src; el.box.classList.toggle("warn", !!t); }
function lit() { if (!X) return; el.play.dataset.l = X.playing ? "on" : "blink"; el.play.setAttribute("aria-label", X.playing ? "Pause" : "Lecture"); el.box.classList.toggle("wait", !!(X.playing && X.wait)); }
function paint() { if (!X || !el.cv.clientWidth) return; const [x, W, H] = sharp(el.cv); el.box.classList.toggle("flat", !X.wave); if (X.wave) drawWave(x, X.wave, W, H, {}); }
function draw() {
  if (!X) return; if (!el.box.isConnected) return stopPreview();           // la fenêtre qui la portait s'est fermée
  const p = pos(), part = X.dur ? clamp(p / X.dur, 0, 1) : 0, a = time(Math.min(p, X.dur || p)), b = X.dur ? "−" + time(Math.max(0, X.dur - p)) : ""; el.done.style.transform = `scaleX(${part})`; el.head.style.left = part * 100 + "%";
  if (el.now.textContent !== a) { el.now.textContent = a; el.wave.setAttribute("aria-valuetext", a); } if (el.left.textContent !== b) el.left.textContent = b;
}
