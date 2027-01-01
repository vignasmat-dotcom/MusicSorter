/* « C'est quoi ce morceau ? » : le micro, ou ce que joue le PC, comparé à ta musique. S'il n'y est pas, en ligne avec ta clé AudD. */
import { $, h, fill, icon, api, act, bus, num, plural, when, bpm, menu, segmented, toast, tr, animated, clamp } from "../lib.js";
import { S, memo, track } from "../store.js";
import { cover, remote, platter, keyPill, styleTag, shopMenu } from "../parts.js";
import { play, pause, P, preview, previewing } from "../player.js";
import { sharp, palette } from "../wave.js";

const LONG = 22, M = () => navigator.mediaDevices;       // secondes d'écoute au plus
let head = () => {}, body = null, el = {}, R = null, now = null, info = {}, past = [], off = [], turn = 0;
const source = () => (memo.get("ecoute", "micro") === "pc" && M()?.getDisplayMedia ? "pc" : "micro"), here = () => !!body?.isConnected && S.page === "outils" && !!$(".qm", body);

export async function quoi(hd, bd) {
  head = hd; body = bd; head("C’est quoi ce morceau ?", "Fais-le écouter : je le cherche dans ta musique, puis en ligne.", h("button.btn.small", { onclick: () => bus.emit("goto", { page: "outils", arg: { view: "tracklist" } }) }, icon("cues"), "Tracklist d’un mix"));
  if (!off.length) off = [bus.on("page", (p) => { if (p !== "outils") leave(); }), bus.on("heard", again), bus.on("settings", () => { if (here()) { ready(); ring.still(); } }), bus.on("library", () => here() && past.length && again())];
  now = null; el = { cv: h("canvas.qm-ring"), disc: h("button.qm-disc", { onclick: () => (R ? stop() : listen()) }), src: h("div.qm-src"), side: h("div.qm-side", { "aria-live": "polite" }), list: h("div.qm-list") };
  fill(body, h("div.qm", h("div.qm-top", h("div.qm-stage", h("div.qm-eye", el.cv, el.disc), el.src), el.side), learning(), el.list)); ring.use(el.cv); face(); sources(); side(); ready(); again();
}
const ready = async () => { const d = await api("hear.ready", {}, { quiet: true }).catch(() => null); if (d) { info = d; if (here() && !R && !now) side(); } };
/* On quitte la page : le micro se ferme tout de suite. */
export function leave() { shut(); now = null; for (const f of off) f(); off = []; }

/* ------------------------------------------------------------------ apprendre à reconnaître sa musique (une seule fois par morceau) */
const less = (j) => j?.state === "run" && j.total > 0;
export function learning() {
  const box = h("div.qm-learn", { hidden: true }), draw = (j) => { const on = less(j); box.hidden = !on; if (!on) return; if (!box.firstChild) fill(box, icon("ear"), h("div.grow", h("b"), h("i.m3-bar"))); box.firstChild.nextSibling.firstChild.textContent = `${tr(j.label)} · ${num(j.done || 0)} / ${num(j.total)}`; box.style.setProperty("--p", j.done / j.total); };
  draw(S.jobs.get("annuaire")); const un = bus.on("job", (j) => { if (j.id !== "annuaire") return; if (!box.isConnected) return un(); draw(j); }); return box;
}

/* ------------------------------------------------------------------ écouter */
const names = async () => { const L = (await M()?.enumerateDevices?.().catch(() => [])) || [], seen = new Set(); return L.filter((d) => d.kind === "audioinput" && d.label && !["default", "communications"].includes(d.deviceId) && !seen.has(d.label) && seen.add(d.label)); };
const RAWSOUND = { echoCancellation: false, noiseSuppression: false, autoGainControl: false };      // le son tel quel : ces filtres sont faits pour la voix, ils abîment la musique
async function open(src) {
  if (src === "pc") {
    const s = await M().getDisplayMedia({ video: { displaySurface: "monitor" }, audio: RAWSOUND, systemAudio: "include", selfBrowserSurface: "exclude", surfaceSwitching: "exclude", monitorTypeSurfaces: "include" }), deaf = !s.getAudioTracks().length;
    for (const t of deaf ? s.getTracks() : s.getVideoTracks()) t.stop(); if (deaf) throw Object.assign(new Error(), { name: "deaf" }); return s;
  }
  const d = memo.get("micro", "") && (await names()).find((x) => x.label === memo.get("micro", "")); return M().getUserMedia({ audio: { ...RAWSOUND, ...(d ? { deviceId: { ideal: d.deviceId } } : {}) } });
}
const WHY = { NotFoundError: "Aucun micro branché sur ce PC.", NotAllowedError: "Le micro est bloqué. Dans Windows : Paramètres, Confidentialité, Microphone.", NotReadableError: "Un autre logiciel garde le micro pour lui.", deaf: "Je n’ai reçu que l’image. Recommence, et coche la case « audio » en bas de la fenêtre." };
async function listen() {
  if (!M()?.getUserMedia) return toast("Cette fenêtre ne sait pas écouter de micro.", "error"); const src = source(), my = ++turn, r = (R = { src, sec: 0, quiet: false, q: [], wait: true }); now = null; if (P.playing) pause(); face(); side(); sources();
  try {
    r.stream = await open(src); if (R !== r) return close(r); r.ctx = new AudioContext({ sampleRate: 22050 }); await r.ctx.audioWorklet.addModule("/js/capte.js"); const { id } = await api("hear.start", { rate: r.ctx.sampleRate, src }); if (R !== r) return close(r); r.id = id;
    r.node = new AudioWorkletNode(r.ctx, "capte", { numberOfInputs: 1, numberOfOutputs: 1 }); r.node.port.onmessage = ({ data }) => { if (R !== r) return; if (typeof data === "number") ring.push(data); else feed(r, data); };
    r.ctx.createMediaStreamSource(r.stream).connect(r.node); r.node.connect(r.ctx.destination); await r.ctx.resume(); r.wait = false; for (const t of r.stream.getAudioTracks()) t.onended = () => R === r && stop(); face(); side(); sources(); ring.start();
  } catch (e) {
    close(r); if (my !== turn || R !== r) return; R = null; face(); side(); ring.still(); if (src === "pc" && e.name === "NotAllowedError") return; toast(WHY[e.name] || e.message || "Je n’arrive pas à écouter.", "error");
  }
}
function close(r) { r.stream?.getTracks().forEach((t) => t.stop()); r.node?.port.postMessage("fin"); if (r.ctx && r.ctx.state !== "closed") r.ctx.close().catch(() => {}); }
function shut() { const r = R; R = null; turn++; if (r) { close(r); ring.stop(); } return r; }
/* Un paquet après l'autre : si le PC tarde, ce qui attend part ensemble. */
async function feed(r, pcm) {
  r.q.push(pcm); r.sec += pcm.length / r.ctx.sampleRate; count(); if (r.busy) return; r.busy = true;
  while (r.q.length && R === r) {
    const xs = r.q.splice(0), all = new Int16Array(xs.reduce((a, x) => a + x.length, 0)); let i = 0; for (const x of xs) { all.set(x, i); i += x.length; }
    const d = await fetch(`/ecoute/${r.id}`, { method: "POST", body: all }).then((x) => x.json()).then((x) => x.data).catch(() => null); if (R !== r) return; if (d) got(r, d);
  }
  r.busy = false;
}
function got(r, d) { if (d.state === "listen") { r.quiet = d.quiet; return count(); } if (d.state !== "off") end(r, d); else { shut(); face(); side(); sources(); } }
/* Tu arrêtes toi-même : je réponds avec ce que j'ai déjà. */
async function stop() { const r = shut(); face(); sources(); if (!r?.id || r.sec < 3) return side(); const d = await api("hear.stop", { id: r.id }, { quiet: true }).catch(() => null); if (!R) end(r, d || { state: "none" }); }
function end(r, d) {
  if (R === r) shut(); now = { kind: d.state, id: r.id, src: r.src, quiet: d.quiet, ...(d.state === "none" ? {} : d.best) }; if (now.uid && !track(now.uid)) now.kind = "none"; face(); sources();
  if (now.kind === "none" && info.online && !now.quiet) return online(); side(true);
}
async function online() {
  const n = (now = { ...now, kind: "search" }); face(); side(); let d = null, why = ""; try { d = await api("hear.online", { id: n.id }, { quiet: true }); } catch (e) { why = e.message; } if (now !== n) return;
  now = { ...n, kind: why ? "fail" : d.found ? "online" : "nothing", why, x: d?.found || null }; face(); side(true); ready();
}

/* ------------------------------------------------------------------ le plateau, et le son autour */
const ring = {
  N: 132, h: new Float32Array(67), c: new Float32Array(67), cv: null, id: 0, top: 0,
  use(cv) { this.cv = cv; this.h.fill(0); this.c.fill(0); requestAnimationFrame(() => this.still()); this.ro?.disconnect(); this.ro = new ResizeObserver(() => !this.id && this.still()); this.ro.observe(cv); },
  /* Le son part du haut et descend des deux côtés. Par rapport au plus fort entendu : on voit le rythme, que la pièce soit calme ou pas. */
  push(v) { const dB = (x) => 20 * Math.log10(x + 1e-6); this.top = Math.max(this.top * 0.99, v, 1e-4); this.h.copyWithin(1, 0); this.h[0] = clamp((dB(v) + 72) / 30, 0, 1) * (0.12 + 0.88 * clamp(1 + (dB(v) - dB(this.top)) / 14, 0, 1) ** 1.6); },
  start() { this.h.fill(0); this.top = 0; cancelAnimationFrame(this.id); const go = () => { this.id = requestAnimationFrame(go); const k = animated() ? 0.3 : 1; for (let i = 0; i < this.c.length; i++) this.c[i] += (this.h[i] - this.c[i]) * k; this.paint(); }; go(); },
  stop() { cancelAnimationFrame(this.id); this.id = 0; this.h.fill(0); this.c.fill(0); this.still(); }, still() { if (this.cv?.isConnected && !this.id) this.paint(); },
  paint() {
    if (!this.cv.clientWidth) return; const [x, W, , d] = sharp(this.cv), p = palette(), R0 = W * 0.345, LEN = W * 0.145, good = ["found", "online"].includes(now?.kind), green = getComputedStyle(this.cv).getPropertyValue("--green").trim(); x.lineWidth = Math.max(1.5, W * 0.0062); x.lineCap = "round";
    for (let i = 0; i < this.N; i++) { const j = Math.min(i, this.N - i), v = this.c[j], a = (i / this.N) * 2 * Math.PI - Math.PI / 2, r1 = R0 + Math.max(d, LEN * (this.id ? 0.035 + v * 0.96 : 0.035)); x.strokeStyle = good && !this.id ? green : v > 0.06 ? p.accent : p.rest; x.globalAlpha = good && !this.id ? 0.9 : v > 0.06 ? 0.45 + 0.55 * v : 0.5; x.beginPath(); x.moveTo(W / 2 + Math.cos(a) * R0, W / 2 + Math.sin(a) * R0); x.lineTo(W / 2 + Math.cos(a) * r1, W / 2 + Math.sin(a) * r1); x.stroke(); }
    x.globalAlpha = 1;
  },
};
function face() {
  if (!el.disc) return; const t = now?.uid ? track(now.uid) : null, x = now?.x, pic = (src) => h("img", { src, alt: "", onerror: (e) => e.target.replaceWith(h("span.pt-in", icon("music"))) }), on = R && !R.wait;
  fill(el.disc, platter("", ["found", "maybe"].includes(now?.kind) && t ? cover(t, 8) : x?.cover ? pic(remote(x.cover)) : h("span.pt-in", icon(now?.kind === "search" ? "search" : "mic"))));
  el.disc.classList.toggle("on", !!on || now?.kind === "search"); el.disc.setAttribute("aria-label", R ? "Arrêter d’écouter" : "Écouter"); el.disc.dataset.tip = tr(R ? "Arrêter" : "Appuie pour écouter"); el.cv.classList.toggle("good", ["found", "online"].includes(now?.kind)); ring.still();
}
const sources = async () => {
  if (!el.src) return; const src = source(), pc = !!M()?.getDisplayMedia, L = src === "micro" ? await names() : [], mine = L.find((d) => d.label === memo.get("micro", "")) || L[0]; const file = act(async () => { const { paths } = await api("pick", { kind: "mix", title: "Quel enregistrement ?" }); if (paths[0]) bus.emit("goto", { page: "outils", arg: { view: "tracklist", path: paths[0] } }); });
  fill(el.src, pc && segmented([{ v: "micro", label: "Le micro", icon: "mic" }, { v: "pc", label: "Le son du PC", icon: "vol" }], src, (v) => { memo.set("ecoute", v); if (R) stop(); sources(); if (!now) side(); }, "small"),
    L.length > 1 && h("button.link.small.qm-mic", { "data-tip": "Choisir le micro", onclick: (e) => menu(e.currentTarget, L.map((d) => ({ label: d.label, checked: d === mine, onclick: () => { memo.set("micro", d.label); if (R) stop(); sources(); } }))) }, h("span.ell", mine.label), icon("chev")), h("button.link.small", { onclick: file }, "Une vidéo ou un enregistrement…"));
};

/* ------------------------------------------------------------------ à côté : où on en est, puis la réponse */
const say = (title, ...kids) => [h("h2", title), ...kids], retry = (main) => h("button.btn" + (main ? ".primary" : ""), { onclick: listen }, icon("mic"), main ? "Recommencer" : "Un autre morceau"), toKey = () => bus.emit("goto", { page: "reglages", arg: { tab: "internet" } });
const count = () => { const b = $(".qm-sec", el.side); if (!b || !R) return; b.textContent = tr(`${Math.round(R.sec)} s`); el.side.style.setProperty("--p", clamp(R.sec / LONG, 0, 1)); const w = $(".qm-hint", el.side), m = R.quiet && R.sec > 2 ? (R.src === "pc" ? "Je n’entends rien : lance le morceau sur ton PC." : "Je n’entends presque rien : rapproche le micro, ou monte le son.") : R.sec > 9 ? "Encore un peu. Un passage avec la mélodie ou la voix aide." : "Laisse jouer, quatre secondes suffisent souvent."; if (w.dataset.m !== m) { w.dataset.m = m; w.textContent = tr(m); w.classList.toggle("warnc", R.quiet); } };
function side(fresh) {
  if (!el.side) return; const k = now?.kind, t = now?.uid ? track(now.uid) : null; el.side.style.setProperty("--p", 0);
  const out = R ? (R.wait ? say("Un instant…", h("p.dim", R.src === "pc" ? "Choisis ton écran entier, et coche la case « audio » en bas." : "J’ouvre le micro.")) : say("J’écoute", h("div.qm-run", h("b.mono.qm-sec", "0 s"), h("i.m3-bar")), h("p.dim.qm-hint"))) : !k ? hello() : k === "search" ? say("Je cherche en ligne", h("p.dim", "Il n’est pas dans ta musique. J’envoie 12 secondes à AudD."), h("i.scan.big")) : k === "found" || k === "maybe" ? owned(t, k === "maybe") : k === "online" ? found(now.x) : lost(k);
  fill(el.side, h("div.qm-box" + (fresh ? ".fresh" : ""), out)); if (R) count();
}
function hello() {
  const line = (ic, b, s, go) => h("li", icon(ic), h("div.grow", h("b", b), h("small", s)), go), n = info.n || 0;
  return say("Appuie sur le disque, et laisse jouer", h("ul.qm-how", line("crates", n ? `D’abord dans ta musique : ${plural(n, "morceau", "morceaux")}` : "D’abord dans ta musique", "Tout se passe sur ton PC, rien n’est envoyé."),
    info.online ? line("search", "Puis en ligne, avec ta clé AudD", "Seulement s’il te manque : 12 secondes, un essai de ta clé.") : line("search", "Puis en ligne, avec une clé AudD", info.key ? info.why || "AudD ne répond pas pour l’instant." : "300 essais gratuits, puis payant. Sans clé, je ne cherche que dans ta musique.", !info.key && h("button.btn.small", { onclick: toKey }, "Ajouter ma clé")),
    line("video", "Un set filmé, une vidéo ?", "Donne-moi le fichier : je retrouve chaque morceau et sa minute.", h("button.btn.small", { onclick: () => bus.emit("goto", { page: "outils", arg: { view: "tracklist" } }) }, "Tracklist"))));
}
const tag = (cls, ic, text) => h("span.qm-tag" + cls, icon(ic), text), song = (art, title, artist, ...facts) => h("div.qm-song", art, h("div.names", h("h2", title), h("p", artist), h("div.row.wrap", facts)));
function owned(t, maybe) {
  const s = Math.round((now.speed - 1) * 1000) / 10, on = () => play(t.uid, { at: now.at });
  return [maybe ? tag(".warnc", "ear", "Peut-être celui-ci") : tag(".okc", "check", t.lib ? "Tu l’as déjà" : "Il attend dans « Trier »"), song(h("button.res-art.qm-art", { "aria-label": "Écouter", onclick: on }, cover(t, 6.5), h("span.pl", icon("play"))), t.title || t.file, t.artist, t.genre && styleTag(t.genre), t.bpm > 0 && h("span.mono.dim", `${bpm(t.bpm)} BPM`), keyPill(t.cam, t.key, t)),
    Math.abs(s) >= 0.4 && h("p.dim", s > 0 ? `Il passe ${num(s)} % plus vite que ton fichier.` : `Il passe ${num(-s)} % moins vite que ton fichier.`),
    h("div.row.wrap", h("button.btn.primary", { onclick: on }, icon("play"), "Écouter d’ici"), h("button.btn", { onclick: () => bus.emit("inspect", { uid: t.uid }) }, icon("info"), "Voir ses infos"), maybe && info.online && h("button.btn", { onclick: online }, icon("search"), "Ce n’est pas lui : chercher en ligne"), retry())];
}
function found(x) {
  const t = x.st === "ok" && track(x.uids[0]), hear = () => preview(x.preview, undefined, { title: x.title, artist: x.artist, cover: x.cover, dur: x.dur, source: "Deezer", link: x.link }); if (t) return owned(Object.assign(t), false) && [tag(".okc", "check", "Tu l’as déjà"), ...owned2(t)];
  return [tag(".accent", "spark", "Il te manque"), song(h("button.res-art.qm-art", { "aria-label": "Écouter", disabled: !x.preview, onclick: hear }, x.cover ? h("img", { src: remote(x.cover), alt: "", onerror: (e) => e.target.remove() }) : icon("music"), x.preview && h("span.pl", { "data-p": x.preview }, icon("play"))), x.title, x.artist, x.label && h("span.dim", x.label), x.year && h("span.mono.dim", String(x.year))),
    h("div.row.wrap", h("button.btn.primary", { onclick: (e) => shopMenu(e.currentTarget, `${x.artist} ${x.title}`, x.link) }, icon("dl"), "Où le trouver"), x.preview && h("button.btn", { onclick: hear }, icon("play"), "Écouter"), retry())];
}
const owned2 = (t) => { now = { ...now, uid: t.uid, at: 0, speed: 1 }; return owned(t, false).slice(1); };
function lost(k) {
  if (k === "none" && now.quiet) return [tag(".warnc", "mute", "Je n’ai presque rien entendu"), h("p", now.src === "pc" ? "Lance le morceau sur ton PC, puis recommence." : "Rapproche le micro de l’enceinte. Si rien ne bouge autour du disque, choisis un autre micro, ou vérifie-le dans Windows."), h("div.row.wrap", retry(true))];
  if (k === "fail") return [tag(".warnc", "warn", "Pas dans ta musique"), h("p", now.why), h("div.row.wrap", h("button.btn.primary", { onclick: online }, icon("search"), "Réessayer en ligne"), h("button.btn", { onclick: listen }, icon("mic"), "Recommencer"))];
  if (k === "nothing") return [tag("", "search", "Introuvable"), h("p", "Ni dans ta musique, ni en ligne. Essaie un passage avec la voix ou la mélodie : un edit maison ou une promo ne sont connus de personne."), h("div.row.wrap", retry(true))];
  return [tag("", "search", "Pas dans ta musique"), h("p", info.key ? info.why || "AudD ne répond pas pour l’instant." : "Pour le chercher aussi en ligne, il faut une clé AudD : 300 essais gratuits, puis payant."), h("div.row.wrap", !info.key && h("button.btn.primary", { onclick: toKey }, icon("search"), "Ajouter ma clé"), h("button.btn" + (info.key ? ".primary" : ""), { onclick: listen }, icon("mic"), "Recommencer"))];
}

/* ------------------------------------------------------------------ ce que tu as entendu */
const again = async () => { const d = await api("hear.list", {}, { quiet: true }).catch(() => null); if (!d || !here()) return; past = d.items; list(); };
function list() {
  const n = past.length, top = body.scrollTop; fill(el.list, n > 0 && h("h3.sect", "Ce que tu as entendu"), past.map((x) => {
    const t = x.st === "ok" ? track(x.uids[0]) : null, hear = () => (t ? play(t.uid) : preview(x.preview, undefined, { title: x.title, artist: x.artist, cover: x.cover, dur: x.dur, source: "Deezer", link: x.link }));
    return h("div.li-r.qm-r", { "data-st": t ? "ok" : "non2" }, h("button.res-art", { "aria-label": "Écouter", disabled: !t && !x.preview, onclick: hear }, t ? cover(t, 2.75) : x.cover ? h("img", { src: remote(x.cover), alt: "", loading: "lazy", onerror: (e) => e.target.remove() }) : icon("music"), (t || x.preview) && h("span.pl", { "data-p": t ? "" : x.preview }, icon(!t && previewing() === x.preview ? "pause" : "play"))), h("div.names", h("b", x.title), h("small", x.artist)),
      h("span.dim.small.qm-when", when(x.t)), t ? h("span.small.okc.qm-own", icon("check"), "dans ta musique") : h("button.btn.small", { onclick: (e) => shopMenu(e.currentTarget, `${x.artist} ${x.title}`, x.link) }, "Où le trouver"), h("button.ico.small", { "aria-label": "Oublier", "data-tip": "Oublier", onclick: act(async () => { past = (await api("hear.drop", { id: x.id })).items; list(); }) }, icon("x")));
  })); body.scrollTop = top;
}
