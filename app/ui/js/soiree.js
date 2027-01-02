/* Mode soirée : plein écran, pochette géante, lumières et compte à rebours calés sur la musique. Il montre ce que joue la platine, sans rien changer au son. */
import { $, h, fill, icon, api, act, bus, time, bpm, clamp, menu, animated, lively, segmented, tr, LOC } from "./lib.js";
import { memo, track, styleColor, keyColor } from "./store.js";
import * as player from "./player.js";
import { P as own } from "./player.js";
import { air, waiting } from "./dj/antenne.js";
import * as decks from "./dj/table.js";
import { cover, platter, usable } from "./parts.js";
import { Strip } from "./wave.js";
import { beat, passage, partAt } from "./temps.js";
import { ofTrack, hex } from "./couleurs.js";
import { cutTitle } from "./dessin.js";
import { teinte } from "./teinte.js";
import { tint } from "./themes.js";
import { Lights } from "./lumieres.js";
import * as bulbs from "./ampoules.js";

let P = own;                                                     // le lecteur, ou la platine qu'on entend
let el = null, id = 0, fx = null, strip = null, off = [], wake = null, cols = [[31, 147, 255], [120, 80, 255], [40, 220, 210]], goal = cols, who = "", shownNext = "", idle = 0, was = {}, bars = null, sparks = [], native = false;
export const isOpen = () => !!el;
const LOOKS = [{ v: "pochette", label: "Pochette" }, { v: "vinyle", label: "Vinyle" }, { v: "spectre", label: "Spectre" }], look = () => memo.get("soiree", "pochette");
/* Le morceau qu'on entend : le tien, celui du mix, ou le résultat écouté. */
const heard = () => { const c = P.kind === "mix" ? partAt(P) : null, t = track(c ? c.uid : P.uid || P.twin); return { t, title: c?.title || P.title || "Rien en lecture", artist: c?.artist || P.artist || "", art: t?.cv ? `/cover/${t.uid}?s=1400&v=${t.cv}` : c ? "" : P.coverSrc || "", key: c ? `m${c.start}` : `${P.kind}${P.id}` }; };

export function toggle() { el ? close() : open(); }
export async function open() {
  if (el) return; const q = (s) => h(`div.${s}`);
  el = Object.assign(h("div.party", { role: "dialog", "aria-label": "Mode soirée", "data-look": look() }), { bg: [q("pa-bg"), q("pa-bg")], fx: h("canvas.pa-fx"), art: q("pa-art"), spec: h("canvas.pa-spec"), name: h("h1.pa-title"), artist: q("pa-artist"), meta: q("pa-meta"), count: q("pa-count"), wave: q("pa-wave"), next: h("button.pa-next", { onclick: () => !P.deck && player.step(1) }), clock: h("div.pa-clock.mono"), done: h("i.pa-done"), left: h("span.mono"), at: h("span.mono"), year: q("pa-year"), conf: h("canvas.pa-conf"), stage: q("pa-stage") });
  el.play = h("button.pa-b.big", { "aria-label": "Lecture ou pause", onclick: () => (P.deck ? decks.play(P.side) : player.toggle()) }, icon("play"), icon("pause")); el.bulb = h("button.pa-b", { "aria-label": "Ampoules", "data-tip": "Ampoules", onclick: () => (bulbs.lamps().lamps.length ? bulbs.live() : bulbs.settings()), oncontextmenu: (e) => { e.preventDefault(); bulbs.settings(); } }, icon("bulb"));
  fill(el, el.bg, el.fx, h("div.pa-shade"), el.conf,
    h("div.pa-top", el.clock, h("span.grow"), segmented(LOOKS, look(), (v) => { memo.set("soiree", v); el.dataset.look = v; who = ""; dress(); }, "pa-look"), el.bulb, h("button.pa-b", { "aria-label": "Réglages", "data-tip": "Réglages", onclick: (e) => options(e.currentTarget) }, icon("gear")), h("button.pa-b", { "aria-label": "Quitter le mode soirée", "data-tip": "Quitter (Échap)", onclick: close }, icon("x"))),
    h("div.pa-main", h("div.pa-left", (fill(el.stage, el.spec, el.art), el.stage)), h("div.pa-info", el.name, el.artist, el.meta, el.count)),
    h("div.pa-low", el.wave, h("div.pa-line", el.at, h("div.pa-bar", { onpointerdown: seek }, el.done), el.left), h("div.pa-ctl", h("button.pa-b.hop", { "aria-label": "Précédent", onclick: () => player.step(-1) }, icon("prev")), el.play, h("button.pa-b.hop", { "aria-label": "Suivant", onclick: () => player.step(1) }, icon("next")), h("span.grow"), el.next)), el.year);
  document.body.append(el); document.documentElement.classList.add("in-party"); bus.emit("casque"); if (animated()) el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 420, easing: "ease-out" });
  fx = lively() ? new Lights(el.fx) : null; el.classList.toggle("plain", !fx?.ok); strip = new Strip(); el.wave.append(strip.el, h("i.pa-head"));
  who = shownNext = ""; was = {}; off = [bus.on("playing", dress), bus.on("playstate", state), bus.on("tracks", (ids) => { if (ids.has(P.uid)) { who = ""; dress(); } }), bus.on("palette", () => { strip.sig = ""; }), bus.on("lamps", lampsOn)];
  el.addEventListener("pointermove", awake); el.addEventListener("pointerdown", awake); el.addEventListener("dblclick", (e) => { if (!e.target.closest("button, .pa-bar, .seg")) close(); }); addEventListener("keydown", keys, true); document.addEventListener("fullscreenchange", left);
  awake(); lampsOn(); tune(); state(); id = requestAnimationFrame(frame); if (!P.kind) player.toggle();
  native = !!(await api("window", { action: "full" }, { quiet: true }).catch(() => ({}))).native; if (!native) document.documentElement.requestFullscreen?.().catch(() => {});
  try { wake = await navigator.wakeLock?.request("screen"); } catch { /* l'écran se mettra en veille comme d'habitude */ }
}
export function close() {
  if (!el) return; const e = el; el = null; cancelAnimationFrame(id); for (const f of off) f(); off = []; removeEventListener("keydown", keys, true); document.removeEventListener("fullscreenchange", left); clearTimeout(idle); document.documentElement.classList.remove("in-party"); bus.emit("casque"); wake?.release?.().catch(() => {}); wake = null; sparks = [];
  if (native) api("window", { action: "normal" }, { quiet: true }).catch(() => {}); else if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  const end = () => { fx?.stop(); fx = null; e.remove(); }; animated() ? e.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 260 }).finished.finally(end) : end();
}
const left = () => { if (!document.fullscreenElement && !native) close(); };                      // (Échap quitte d'abord le plein écran du navigateur)
function keys(e) { if ($("dialog[open]") || e.target.closest?.("input, textarea")) return; if (e.key === "Escape" && !$(".pop")) { e.preventDefault(); e.stopPropagation(); close(); } else if (/^F([1-9]|1[0-2])$/.test(e.key)) { e.preventDefault(); e.stopPropagation(); if (e.key === "F11") close(); } }
/* Les commandes s'effacent quand la souris ne bouge plus. */
function awake() { if (!el) return; el.classList.add("awake"); clearTimeout(idle); idle = setTimeout(() => { if (el && !$(".pop") && !$("dialog[open]")) el.classList.remove("awake"); else awake(); }, 2800); }
const lampsOn = () => el?.bulb.setAttribute("aria-pressed", String(!!bulbs.lamps().live)), state = () => { if (el) el.play.dataset.on = P.playing ? "1" : ""; };
/* Qui passe en ce moment ? */
function tune() { const s = air(); if (s !== P || !who) { P = s; shownNext = ""; el.classList.toggle("on-decks", !!P.deck); } dress(); state(); }
function options(a) {
  menu(a, [{ label: "Ne jamais s’arrêter", checked: endless(), onclick: () => memo.set("sansfin", !endless()) }, { title: "À la fin de la liste, un morceau qui s’enchaîne bien" }, { sep: 1 }, { label: "Ampoules…", icon: "bulb", onclick: bulbs.settings }]);
}
const endless = () => memo.get("sansfin", true);
function seek(e) { const b = e.currentTarget, r = b.getBoundingClientRect(), at = (ev) => { const x = clamp((ev.clientX - r.left) / r.width, 0, 1) * P.dur; P.deck ? decks.seek(P.side, x) : player.seek(x); }; at(e); b.setPointerCapture(e.pointerId); b.addEventListener("pointermove", at); b.addEventListener("pointerup", () => b.removeEventListener("pointermove", at), { once: true }); }

/* ------------------------------------------------------------------ changement de morceau */
let turn = 0;
async function dress() {
  if (!el) return; const x = heard(), k = [x.key, x.title, x.artist, x.art, el.dataset.look].join("|"); if (k === who) return; const first = !who; who = k; const my = ++turn, t = x.t, go = animated();
  const old = el.art.lastElementChild, img = x.art ? h("img", { src: x.art.replace("s=256", "s=1000"), alt: "" }) : cover(t, 30), box = h("div.pa-card", el.dataset.look === "vinyle" ? (el.disc = platter("large", img)) : img); if (el.dataset.look !== "vinyle") el.disc = null; el.art.append(box);
  if (go && !first) { box.animate([{ opacity: 0, transform: "scale(.86) rotate(-2deg)" }, { opacity: 1, transform: "none" }], { duration: 620, easing: "cubic-bezier(.2,.9,.2,1)" }); old?.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "scale(1.12)" }], { duration: 420, easing: "ease-in", fill: "forwards" }).finished.finally(() => old.remove()); } else old?.remove();
  const say = (e, s) => { e.textContent = s; if (go) e.animate([{ opacity: 0, transform: "translateY(.6em)" }, { opacity: 1, transform: "none" }], { duration: 480, easing: "cubic-bezier(.2,.8,.2,1)" }); }; const [name, ver] = cutTitle(x.title); say(el.name, name); if (ver) el.name.append(h("small", ver)); say(el.artist, x.artist); fit();
  fill(el.meta, t?.genre && h("span.pa-tag", { style: { "--c": styleColor(t.genre) } }, t.genre), t?.bpm > 0 && h("span.pa-tag", `${bpm(t.bpm)} BPM`), t?.cam && h("span.pa-tag", { style: { "--c": keyColor(t.cam) } }, t.cam));
  goal = (await ofTrack(t, x.art ? x.art.replace(/s=\d+/, "s=128") : "", t ? styleColor(t.genre) : "var(--accent)")).slice(0, 3); if (my !== turn || !el) return; for (let i = 0; i < 3; i++) el.style.setProperty(`--p${i}`, hex(goal[i])); const T = teinte(goal, true); tint(el, T); strip.T = T; strip.sig = "";          // (toujours de nuit, même quand le logiciel est en plein jour)
  const [a, b] = el.bg; b.style.backgroundImage = await haze(x.art, goal); if (my !== turn || !el) return; b.style.opacity = 1; a.style.opacity = 0; el.bg.reverse();
}
/* Le fond : la pochette, très floue. Calculée une fois en tout petit, puis agrandie. */
async function haze(url, c) {
  const W = 96, H = 54, k = document.createElement("canvas"), x = k.getContext("2d"); k.width = W; k.height = H; const g = x.createLinearGradient(0, 0, W, H); c.forEach((v, i) => g.addColorStop(i / 2, hex(v.map((q) => q * 0.55)))); x.fillStyle = g; x.fillRect(0, 0, W, H);
  if (url) try { const r = await fetch(url.replace(/s=\d+/, "s=128")); if (r.ok) { const im = await createImageBitmap(await r.blob()); x.filter = "blur(7px) saturate(1.7) brightness(.52) contrast(1.15)"; x.drawImage(im, -14, -34, W + 28, W + 28); im.close?.(); } } catch { /* les couleurs suffisent */ }
  return `url(${k.toDataURL("image/jpeg", 0.8)})`;
}
/* Un titre long se réduit pour tenir en trois lignes. */
function fit() { const e = el.name, wide = () => e.scrollWidth > e.clientWidth + 2; let k = 1; e.style.overflowWrap = "normal"; e.style.setProperty("--k", k); const px = () => parseFloat(getComputedStyle(e).fontSize); while (k > 0.4 && (wide() || e.offsetHeight > (e.querySelector("small") ? 3.75 : 3.2) * px())) e.style.setProperty("--k", (k -= 0.06)); if (wide()) e.style.overflowWrap = ""; }          // (un mot trop long rapetisse ; on ne le coupe qu'en dernier recours)

/* ------------------------------------------------------------------ chaque image */
let last = 0, energy = 0.3, drop = 0, build = 0, level = 0, waveW = 0;
function frame(ts) {
  id = requestAnimationFrame(frame); if (!el || (!lively() && ts - last < 32)) return; const ms = ts - last, dt = Math.min(0.1, ms / 1000); last = ts; if (ts - (was.q || 0) > 200) { was.q = ts; tune(); } const pos = P.pos, on = P.playing && !P.wait, b = beat(P, pos), pa = passage(P, pos), t = heard().t;
  /* le mix est passé au morceau suivant */ if (P.kind === "mix" && partAt(P)?.start !== was.part) { was.part = partAt(P)?.start; dress(); }
  const ph = b && on ? ((b.n % 1) + 1) % 1 : 1, slow = (a, z, s) => a + (z - a) * Math.min(1, dt * s), kind = pa?.kind || ""; const E = !on ? 0.12 : { intro: 0.4, break: 0.3, build: 0.45 + 0.45 * (pa?.into || 0), drop: 0.95, outro: 0.4 }[kind] ?? clamp((t?.energy || 6) / 10, 0.35, 0.85);
  energy = slow(energy, E, 2.4); drop = slow(drop, on && kind === "drop" ? 1 : 0, kind === "drop" ? 9 : 1.6); build = slow(build, on && kind === "build" ? pa.into : 0, 5); level = slow(level, loud(on), 14); cols = cols.map((c, i) => c.map((v, j) => slow(v, goal[i]?.[j] ?? v, 1.6)));
  if (fx?.ok) { fx.draw({ t: ts / 1000, beat: ph, energy, drop, build, level, colors: cols }); fx.feel(ms); }
  const k = on ? Math.exp(-5 * ph) * (0.35 + 0.65 * energy) : 0; el.stage.style.transform = `scale(${(1 + 0.035 * k + 0.02 * level).toFixed(4)})`; if (el.disc) el.disc.mark.parentNode.style.rotate = `${((pos / 1.8) * 360) % 360}deg`;
  if (on && kind === "drop" && was.kind && was.kind !== "drop" && lively()) burst(70); if (on || !was.kind) was.kind = kind; spectrum(on); confetti(dt); below(pos, b, pa, ts);
}
/* L'onde qui défile, le temps, le compte à rebours et la suite. */
function below(pos, b, pa, ts) {
  if (!waveW || ts - (was.w || 0) > 900) { was.w = ts; waveW = el.wave.clientWidth; was.h = el.wave.clientHeight; }
  const d = Math.min(2, devicePixelRatio || 1), span = 14, pps = waveW / span, D = P.dur || 1; el.wave.classList.toggle("flat", !P.wave && !P.paintWith);
  if (P.wave) { strip.use(P.wave, pps * d, Math.round(was.h * d), d, P.cues.find((c) => c.kind === "grid")); strip.show(pos - span / 2, pos + span / 2); strip.el.style.transform = `translateX(${(-pos * pps).toFixed(2)}px)`; strip.el.hidden = false; } else strip.el.hidden = true;
  el.done.style.transform = `scaleX(${clamp(pos / D, 0, 1)})`; const s = Math.floor(pos); if (s !== was.s) { was.s = s; el.at.textContent = time(pos); el.left.textContent = "−" + time(Math.max(0, D - pos)); clock(); next(); }
  /* « Drop dans 4 » : en mesures, dans les seize dernières */ const n = pa?.next === "drop" && b ? Math.ceil((pa.left * b.bpm) / 240 - 0.02) : 0, now = pa?.kind === "drop" && P.playing && pos - pa.at < 1.4, c = now ? "DROP" : n > 0 && n <= 16 ? String(n) : "";
  if (c !== was.c) { was.c = c; fill(el.count, c && (now ? h("b.now", "DROP") : [h("span", "Drop dans"), h("b", c), h("span", n > 1 ? "mesures" : "mesure")])); el.count.classList.toggle("on", !!c); if (c && animated()) el.count.querySelector("b").animate([{ transform: `scale(${now ? 1.7 : 1.35})`, opacity: 0.3 }, { transform: "none", opacity: 1 }], { duration: now ? 420 : 260, easing: "cubic-bezier(.2,.9,.2,1)" }); }
}
function next() {
  let t = null, label = "Ensuite"; if (P.deck) t = track(waiting(P)); else if (P.kind === "mix") { const i = P.parts.indexOf(partAt(P)), n = P.parts[i + 1]; t = n && track(n.uid); } else if (P.kind === "track") { const u = player.upNext(); t = track(u); if (!t && endless()) label = ""; }
  const k = t ? `${t.uid}${t.cv}` : label; if (k === shownNext) return; shownNext = k; fill(el.next, t ? [h("small", label), h("span.pa-na", cover(t, 4)), h("span.pa-nt", h("b", t.title), h("span", t.artist))] : null); el.next.hidden = !t;
}
/* Niveau sonore du moment, de 0 à 1 (si le son passe par nous). */
let bins = null;
function loud(on) { const a = on && (P.deck ? decks.tap() : player.tap()); if (!a) return on ? 0.4 : 0; if (!bins || bins.length !== a.frequencyBinCount) bins = new Uint8Array(a.frequencyBinCount); a.getByteFrequencyData(bins); let s = 0; for (let i = 1; i < 9; i++) s += bins[i]; return clamp((s / 8 - 110) / 130, 0, 1); }
/* « Spectre » : le son en rayons autour de la pochette, graves en bas. */
function spectrum(on) {
  if (el.dataset.look !== "spectre") return; const c = el.spec, d = Math.min(2, devicePixelRatio || 1), W = Math.round(c.clientWidth * d); if (!W) return; if (c.width !== W) c.width = c.height = W; const x = c.getContext("2d"), N = 84, r = W * 0.335; x.clearRect(0, 0, W, W); bars ||= new Float32Array(N); const a = P.deck ? decks.tap() : player.tap(), n = bins?.length || 0;
  for (let i = 0; i < N; i++) { let v = 0; if (on && a && n) { const p = Math.floor(2 * (n * 0.3) ** (i / N)), q = Math.max(p + 1, Math.floor(2 * (n * 0.3) ** ((i + 1) / N))); for (let j = p; j < q && j < n; j++) v = Math.max(v, bins[j]); v = clamp((v / 255 - 0.28) * 1.45, 0, 1) ** 1.4; } else if (on) v = 0.18 + 0.12 * Math.sin(i * 0.6 + last / 400); bars[i] = v > bars[i] ? v : bars[i] * 0.86 + v * 0.14; }
  x.lineCap = "round"; x.lineWidth = Math.max(1.5, W * 0.0082); for (const side of [1, -1]) for (let i = 0; i < N; i++) { const g = Math.PI / 2 + side * ((i + 0.5) / N) * Math.PI, l = W * (0.006 + 0.125 * bars[i]), cs = Math.cos(g), sn = Math.sin(g), f = i / N, C = cols[0].map((v, j) => v + (cols[2][j] - v) * f); x.strokeStyle = `rgb(${C.map(Math.round).join(" ")} / ${0.55 + 0.45 * bars[i]})`; x.beginPath(); x.moveTo(W / 2 + cs * r, W / 2 + sn * r); x.lineTo(W / 2 + cs * (r + l), W / 2 + sn * (r + l)); x.stroke(); }
}
/* Des éclats au drop, et des confettis à minuit. */
function burst(n, party) { const W = innerWidth, H = innerHeight, r = el.stage.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2; for (let i = 0; i < n; i++) { const a = Math.random() * 6.283, v = (party ? 0.25 : 0.5) + Math.random() * 0.9, side = Math.random() < 0.5; sparks.push(party ? { x: side ? 0 : W, y: H * (0.55 + Math.random() * 0.4), vx: (side ? 1 : -1) * W * (0.15 + Math.random() * 0.5), vy: -H * (0.5 + Math.random() * 0.75), s: 5 + Math.random() * 8, c: cols[i % 3], l: 4.5, m: 4.5, a, w: (Math.random() - 0.5) * 9, p: 1 } : { x: cx + Math.cos(a) * r.width * 0.42, y: cy + Math.sin(a) * r.width * 0.42, vx: Math.cos(a) * v * H * 0.8, vy: Math.sin(a) * v * H * 0.8, s: 1.5 + Math.random() * 3.5, c: cols[i % 3], l: 1.1, m: 1.1 }); } }
function confetti(dt) {
  const c = el.conf; if (!sparks.length) { if (c.width > 1) c.width = c.height = 1; return; } if (c.width !== innerWidth || c.height !== innerHeight) { c.width = innerWidth; c.height = innerHeight; } const x = c.getContext("2d"); x.clearRect(0, 0, c.width, c.height);
  for (const q of sparks) { q.l -= dt; q.x += q.vx * dt; q.y += q.vy * dt; if (q.p) { q.vy += innerHeight * 0.75 * dt; q.vx *= 1 - 0.6 * dt; q.a += q.w * dt; } else { q.vx *= 1 - 2.2 * dt; q.vy *= 1 - 2.2 * dt; } x.globalAlpha = clamp(q.l / (q.m * 0.5), 0, 1); x.fillStyle = `rgb(${q.c.map(Math.round).join()})`; if (q.p) { x.save(); x.translate(q.x, q.y); x.rotate(q.a); x.fillRect(-q.s / 2, -q.s / 4, q.s, q.s / 2); x.restore(); } else { x.beginPath(); x.arc(q.x, q.y, q.s, 0, 6.283); x.fill(); } } sparks = sparks.filter((q) => q.l > 0 && q.y < innerHeight + 40); if (sparks.length > 900) sparks.splice(0, sparks.length - 900);
}

/* ------------------------------------------------------------------ l'heure, et le passage à la nouvelle année */
export function midnight(d = new Date()) { const y = d.getFullYear() + 1, s = (new Date(y, 0, 1) - d) / 1000; return s <= 3 * 3600 ? { y, s } : d.getMonth() === 0 && d.getDate() === 1 && d.getHours() === 0 && d.getMinutes() < 20 ? { y: y - 1, s: 0, since: d.getMinutes() * 60 + d.getSeconds() } : null; }
let beep = 0;
function clock() {
  const d = new Date(), n = midnight(d), s = n ? Math.ceil(n.s) : 0; el.clock.textContent = tr(d.toLocaleTimeString(LOC, { hour: "2-digit", minute: "2-digit" })); const k = !n ? "" : n.s > 10 ? `t${s}` : n.s > 0 ? `c${s}` : n.since < 40 ? "now" : "after"; if (k === was.y) return; was.y = k;
  el.year.dataset.k = k[0] || ""; if (!n) return fill(el.year); if (n.s > 10) return fill(el.year, h("small", `${n.y} dans`), h("b.mono", time(s)));
  if (n.s > 0) { fill(el.year, h("b.mono", String(s))); clearTimeout(beep); beep = setTimeout(clock, 1000 - (Date.now() % 1000)); if (animated()) el.year.firstChild.animate([{ transform: "scale(1.6)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 380, easing: "cubic-bezier(.2,.9,.2,1)" }); return; }
  if (n.since < 40) { fill(el.year, h("small", "Bonne année"), h("b.mono", String(n.y))); for (let i = 0; i < 8; i++) setTimeout(() => el && lively() && burst(90, true), i * 1500); } else fill(el.year);
}

/* À la fin de la liste : un morceau qui s'enchaîne bien, pas encore passé ce soir. */
const played = new Set(); bus.on("playing", () => { if (P.uid) played.add(P.uid); });
player.onLast(act(async (uid) => { if (!el || !endless()) return; const r = await api("compatible", { uid, limit: 60 }, { quiet: true }), n = r.items.find((x) => !played.has(x.uid) && usable(track(x.uid))) || r.items.find((x) => x.uid !== uid && usable(track(x.uid))); if (n) player.play(n.uid, { queue: [...P.queue, n.uid] }); }));

