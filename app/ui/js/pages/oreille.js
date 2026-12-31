/* « Entraîne ton oreille » : caler deux morceaux sans SYNC ni ondes, retrouver un tempo, entendre un changement de ton.
   Tout passe par les vraies platines (dj/table.js) : la souris, le clavier et ton contrôleur jouent pareil. */
import { h, fill, icon, bus, toast, clamp, num, segmented, animated } from "../lib.js";
import { S, memo, track, library, all } from "../store.js";
import { cover, usable, platter } from "../parts.js";
import { Strip } from "../wave.js";
import { fader, press } from "../dj/boutons.js";
import * as T from "../dj/table.js";

const { decks } = T, BEATS = 32, KNOBS = ["vol", "trim", "hi", "mid", "low", "fx"], rnd = (a, b) => a + Math.random() * (b - a), any = (L) => L[Math.floor(Math.random() * L.length)], wait = (ms) => new Promise((r) => setTimeout(r, ms)), side = () => (Math.random() < 0.5 ? -1 : 1);
const GAMES = [
  { k: "temps", icon: "magnet", name: "Cale les temps", text: "Même tempo, mais la platine 2 part à côté. Pousse-la ou retiens-la jusqu’à ce que les kicks tombent ensemble.", lvl: "Pour commencer" },
  { k: "tempo", icon: "clock", name: "Trouve le tempo", text: "Les kicks partent ensemble, puis ils glissent. Règle le tempo de la platine 2.", lvl: "Moyen" },
  { k: "tout", icon: "ear", name: "Comme sur des vinyles", text: "Le tempo et le départ sont à caler. Sans chiffres et sans ondes.", lvl: "Difficile" },
  { k: "bpm", icon: "hand", name: "Quel tempo ?", text: "Un morceau joue. Tape le rythme avec Espace, puis donne son BPM.", lvl: "2 minutes" },
  { k: "ton", icon: "music", name: "Plus haut, plus bas ?", text: "Le même passage deux fois. A-t-il changé de ton ? Dix questions, de plus en plus fines.", lvl: "3 minutes" },
];
let head = () => {}, body = null, game = null, before = null, off = [], clock = 0, raf = 0, els = {};
const scores = () => memo.get("oreille", {}), of = (k) => scores()[k] || { best: 0, n: 0, last: [] };
function keep(k, x) { const s = of(k), was = s.best; memo.set("oreille", { ...scores(), [k]: { best: Math.max(s.best, x), n: s.n + 1, last: [...s.last, x].slice(-16) } }); return s.n > 0 && x > was; }
const alive = (g) => game === g && S.page === "outils";

/* ------------------------------------------------------------------ l'accueil */
export function oreille(hd, bd) {
  head = hd; body = bd; if (!off.length) { off = [bus.on("page", (p) => { if (p !== "outils") leave(); }), bus.on("dj", ({ id, what }) => { if (what === "state" && game?.step === "play" && id === "b" && decks.b.sync && !game.ok) { const w = game.was; T.sync("b", false); if (w) setTimeout(() => { if (game?.step !== "play") return; T.bpmTo("b", w.bpm); T.order("b", "slide", ((w.ms - gap()) / 1000) * decks.b.tempo); }, 90); toast("Pas de SYNC ici : c’est ton oreille qui travaille.", "info"); } })]; addEventListener("keydown", keys, true); addEventListener("keyup", keysUp, true); }
  home();
}
export function leave() { quit(); for (const f of off) f(); off = []; removeEventListener("keydown", keys, true); removeEventListener("keyup", keysUp, true); }
function home() {
  quit(); head("Entraîne ton oreille", "Sans SYNC et sans regarder les ondes. Cinq minutes par jour, et tu cales n’importe quoi."); const ok = pool().length;
  fill(body, h("div.oe-cards", GAMES.map((g) => { const s = of(g.k); return h("button.tool.oe-card", { disabled: ok < 2, onclick: () => start(g.k) }, h("span.tool-i", icon(g.icon)), h("span.grow", h("b", g.name), h("small", g.text)), h("span.oe-s", s.n ? [h("b.mono", String(s.best)), h("small", `record sur ${num(s.n)}`), h("span.oe-l", { "aria-hidden": "true" }, s.last.map((x) => h("i", { style: { height: `${Math.max(6, x)}%` } })))] : h("small", g.lvl))); })),
    ok < 2 ? h("p.note", icon("info"), h("span", "Il me faut au moins deux morceaux avec un tempo : analyse ou range d’abord un peu de musique.")) : h("p.hint", S.midi?.name ? `Ta ${S.midi.name} marche ici aussi : plateau, fader de tempo, casque.` : "Avec un contrôleur branché, le plateau et le fader de tempo marchent ici aussi."));
}

/* ------------------------------------------------------------------ préparer les platines */
const pool = () => { const seen = new Set(); return [...library(), ...all()].filter((t) => usable(t) && t.bpm > 84 && t.bpm < 195 && t.dur > 75 && !t.away && !seen.has(t.path) && seen.add(t.path)); };
/* Un passage où le kick est franc : le drop, sinon le milieu ; pile sur un début de mesure. */
function spot(d) { const L = d.beatLen, c = d.cues.find((x) => x.kind === "drop"), at = c ? c.pos : d.dur * 0.4, bar = 4 * L, p = d.grid.pos + Math.round((at - d.grid.pos) / bar) * bar; return p + BEATS * L < d.dur ? Math.max(0, p) : Math.max(0, p - BEATS * L); }
async function put(g, id, L) {
  for (let i = 0; i < 6; i++) { const t = any(L); if (!(await T.load(id, t.uid, { force: true }))) continue; const d = decks[id]; for (let k = 0; k < 160 && alive(g) && (!d.grid || d.loading === "son") && d.uid === t.uid; k++) { if (d.grid && d.got > spot(d) + BEATS * d.beatLen + 2) break; await wait(50); } if (!alive(g)) return null; if (d.grid && !d.grid.guess) return d; }
  return null;
}
const loop = (d, p) => T.order(d.id, "loop", p, p + BEATS * d.beatLen);
async function start(k) {
  if (!game && T.anyLive()) return toast("Tes platines jouent. Mets-les en pause d’abord.", "info"); if (!before) before = Object.fromEntries(T.IDS.map((id) => [id, { uid: decks[id].uid, at: decks[id].pos, range: decks[id].range, knobs: KNOBS.map((x) => [x, decks[id][x]]) }]));
  const g = (game = { k, step: "load", n: 0, good: 0 }); document.documentElement.classList.add("in-ear"); draw(); try { await T.power(); } catch { toast("Le son n’a pas pu démarrer sur ce PC.", "error"); return home(); } T.wake(); for (const id of T.IDS) { T.order(id, "pause"); for (const x of KNOBS) T.knob(id, x, x === "vol" ? 1 : 0.5); if (decks[id].sync) T.sync(id, false); T.shift(id, 0); }
  T.setSmart(false); T.fx({ on: false }); const P = pool(); if (k === "ton") return pitch(g, P); if (k === "bpm") return guess(g, P);
  const a = await put(g, "a", P); if (!a) return lost(g); const near = P.filter((t) => t.uid !== a.uid && Math.abs(t.bpm / a.grid.bpm - 1) < 0.035), b = await put(g, "b", near.length ? near : P.filter((t) => t.uid !== a.uid && Math.abs(t.bpm / a.grid.bpm - 1) < 0.09)); if (!b) return lost(g);
  /* d'abord calées par la machine, puis décalées en secret */
  T.cross(0); T.bpmTo("a", a.grid.bpm); const pa = spot(a), pb = spot(b); T.order("a", "seek", pa, false); loop(a, pa); T.play("a"); await wait(260); T.order("b", "seek", pb, false); loop(b, pb); g.ok = true; T.sync("b", true); await wait(30); T.play("b"); await wait(260); T.sync("b", false); await wait(60); g.ok = false; if (!alive(g)) return;
  const tilt = k === "temps" ? 0 : side() * rnd(0.006, k === "tempo" ? 0.022 : 0.028), slip = k === "tempo" ? 0 : side() * rnd(0.14, 0.44); T.bpmTo("b", a.live * (1 + tilt)); if (slip) T.order("b", "slide", slip * b.beatLen);
  Object.assign(g, { step: "play", t0: performance.now(), pb }); T.cross(0.5); draw(); clearInterval(clock); clock = setInterval(tick, 250);
}
const lost = (g) => { if (!alive(g)) return; toast("Pas assez de morceaux au tempo proche pour cet exercice.", "info"); home(); };
/* On remet tout comme c'était, morceaux des platines compris. */
function quit() {
  clearInterval(clock); cancelAnimationFrame(raf); raf = 0; if (!game) return; game = null; document.documentElement.classList.remove("in-ear"); for (const id of T.IDS) { T.order(id, "pause"); T.order(id, "loopon", false); T.shift(id, 0); T.hold(id, 0); } T.cross(0.5); const was = before; before = null;
  let tries = 0; const back = () => { if (game) return; if (T.anyLive() && ++tries < 25) return void setTimeout(back, 80); for (const id of T.IDS) { if (decks[id].grid) T.bpmTo(id, decks[id].grid.bpm); T.range(id, was?.[id].range || 0.06); for (const [x, v] of was?.[id].knobs || []) T.knob(id, x, v); was?.[id].uid && track(was[id].uid) ? T.load(id, was[id].uid, { at: was[id].at, force: true }) : T.eject(id); } }; setTimeout(back, 80);
}

/* ------------------------------------------------------------------ l'écart, mesuré dans le fil audio */
/* Positif : la platine 2 est en avance. En millièmes de seconde. */
function gap() { const f = (d) => (d.now() - d.grid.pos) / d.beatLen, { a, b } = decks; let e = f(b) - f(a); e -= Math.round(e); return ((e * a.beatLen) / a.tempo) * 1000; }
/* Ce que l'écart de tempo ferait glisser en huit mesures. */
const drift = () => ((decks.b.live - decks.a.live) / decks.a.live) * BEATS * (60 / decks.a.live) * 1000;
async function check() {
  const g = game; if (g?.step !== "play") return; g.step = "look"; const E = []; for (let i = 0; i < 9; i++) { E.push(gap()); await wait(35); } if (!alive(g)) return; const mid = E.slice().sort((x, y) => x - y)[4], sec = Math.round((performance.now() - g.t0) / 1000), dr = drift(), pts = (x, free, full) => clamp(1 - (Math.abs(x) - free) / full, 0, 1), s1 = pts(mid, 5, 75), s2 = pts(dr, 6, 170);
  const score = Math.round(100 * (g.k === "temps" ? s1 : g.k === "tempo" ? 0.35 * s1 + 0.65 * s2 : 0.5 * s1 + 0.5 * s2)); Object.assign(g, { step: "done", ms: mid, dr, sec, score, best: keep(g.k, score), mine: { at: mid, bpm: decks.b.live } }); clearInterval(clock); draw();
}
const words = (g) => { const m = Math.abs(g.ms), d = Math.abs(g.dr), w = m < 8 ? "Pile dessus : personne n’entendrait la différence." : m < 20 ? "Très propre : on sent à peine l’épaisseur du kick." : m < 45 ? "Ça tient, mais le kick est double. Encore un petit coup." : "Les kicks se battent. Écoute la caisse claire, elle trahit mieux l’écart."; return g.k === "temps" || d < 14 ? w : `${m < 45 ? "Le départ est bon, mais" : w + " Et"} le tempo glisse : ${decks.b.live > decks.a.live ? "la 2 va un peu trop vite" : "la 2 traîne un peu"}.`; };

/* ------------------------------------------------------------------ l'écran */
const top = (g, ...right) => h("div.oe-top", h("button.btn.small.ghost", { onclick: home }, icon("left"), "Exercices"), h("b", GAMES.find((x) => x.k === g.k).name), h("span.grow"), ...right);
const disc = (d, label, cls = "") => { const t = track(d.uid), p = platter("large", cover(t, 9)); return h("div.oe-d" + cls, h("div.oe-p", p), h("b.ell", d.title), h("small.dim", label)); };
function draw() {
  const g = game; if (!g || !body) return; cancelAnimationFrame(raf); raf = 0; if (g.step === "load") return fill(body, top(g), h("div.nothing.tall", h("i.scan.big"), h("p", "Je choisis des morceaux…")));
  if (g.k === "ton") return drawPitch(g); if (g.k === "bpm") return drawGuess(g); const { a, b } = decks, tempo = g.k !== "temps", done = g.step === "done"; els = {};
  els.time = h("b.mono"); els.fd = !tempo ? null : fader({ label: "Tempo de la platine 2", axis: "x", step: 0.004, get: () => b.slider, set: (x) => T.tempo("b", x) }); const hold = (dir, label, ic) => press(h("button.btn.oe-push", { "aria-label": label }, icon(ic), label), () => push(dir), () => push(0)), fine = (n) => h("button.dj-b", { "aria-label": n > 0 ? "Un peu plus vite" : "Un peu plus lent", onclick: () => T.tempo("b", b.slider + n * (0.0004 / b.range / 2)) }, n > 0 ? "+" : "−");
  const right = disc(b, "À caler : tourne le plateau", ".mine"); jog(right.querySelector(".oe-p"));
  fill(body, top(g, icon("clock"), els.time), h("div.oe", h("div.oe-two", disc(a, "Le modèle : elle ne bouge pas"), h("div.oe-mid", h("small.dim", "J’écoute"), segmented([{ v: 0, label: "1" }, { v: 0.5, label: "Les deux" }, { v: 1, label: "2" }], T.desk.cross, (x) => T.cross(+x))), right),
    !done && h("div.oe-ctl", h("div.row.center", hold(-1, "Retenir", "left"), hold(1, "Pousser", "right")), tempo && h("div.oe-t", h("span.dim", "Plus lent"), fine(-1), els.fd, fine(1), h("span.dim", "Plus vite"))), !done ? h("div.oe-go", h("button.btn.primary.big", { onclick: check }, icon("check"), "C’est calé"), h("p.hint", tempo ? "← → pousser ou retenir · ↑ ↓ tempo · Espace : c’est calé" : "← → retenir ou pousser · Espace : c’est calé")) : result(g)));
  tick(); spin(); if (done) reveal(g);
}
function result(g) {
  const ms = Math.round(Math.abs(g.ms)), col = g.score >= 85 ? "var(--green)" : g.score >= 55 ? "var(--amber)" : "var(--red)", n = h("b.mono", "0"); count(n, g.score);
  return [h("div.oe-waves", (els.w = ["a", "b"].map((id) => { const s = new Strip(); return { d: decks[id], s, box: h("div.oe-w", s.el) }; })).map((w) => w.box), h("i.oe-mark")),
    h("div.oe-r", { style: { "--c": col } }, h("div.oe-n", n, h("small", g.best ? "nouveau record !" : "sur 100")), h("div.grow", h("p", words(g)), h("p.dim", h("span", `${ms} millième${ms > 1 ? "s" : ""} ${g.ms > 0 ? "d’avance" : "de retard"}`), g.k !== "temps" && h("span", ` · ${decks.b.live.toFixed(2).replace(".", ",")} BPM pour ${decks.a.live.toFixed(2).replace(".", ",")}`), h("span", ` · en ${g.sec} s`)))),
    h("div.oe-end", segmented([{ v: "moi", label: "Mon calage" }, { v: "pile", label: "Calé pile" }], "moi", (v) => compare(g, v)), h("span.grow"), h("button.btn", { onclick: home }, "Exercices"), h("button.btn.primary", { onclick: () => start(g.k) }, icon("sync"), "Encore"))];
}
const count = (el, to) => { if (!animated()) { el.textContent = to; return; } const t0 = performance.now(), go = (t) => { const x = clamp((t - t0) / 700, 0, 1); el.textContent = Math.round(to * (1 - (1 - x) ** 3)); if (x < 1 && el.isConnected) requestAnimationFrame(go); }; requestAnimationFrame(go); };
/* Entendre la différence entre son calage et le bon. */
async function compare(g, v) { g.ok = true; if (v === "pile") T.sync("b", true); else { T.sync("b", true); await wait(120); T.sync("b", false); await wait(40); T.bpmTo("b", g.mine.bpm); T.order("b", "slide", (g.mine.at / 1000) * decks.b.tempo); } }
/* Les ondes, enfin : très près, pour voir l'écart. */
function reveal(g) { const span = 2.4, go = () => { if (!alive(g) || g.step !== "done") return; raf = requestAnimationFrame(go); const d = Math.min(2, devicePixelRatio || 1); for (const w of els.w) { const W = (w.W ||= w.box.clientWidth), H = (w.H ||= w.box.clientHeight), t = w.d; if (!W || !t.wave) continue; const pps = W / span / (t.tempo || 1), p = t.now(); w.s.use(t.wave, pps * d, Math.round(H * d), d, t.grid); w.s.show(p - span, p + span); w.s.el.style.transform = `translateX(${(-p * pps).toFixed(2)}px)`; } spinOnce(); }; go(); }
/* On note l'écart au passage : si on appuie sur SYNC, il revient. */
function tick() { const g = game; if (g?.step === "play" && g.pb != null && !decks.b.sync) g.was = { ms: gap(), bpm: decks.b.live }; if (els.time && game) els.time.textContent = game.step === "done" ? `${game.sec} s` : `${Math.floor((performance.now() - game.t0) / 1000)} s`; els.fd?.sync(); }
const spinOnce = () => { for (const e of body?.querySelectorAll(".oe-p") || []) { const d = e.closest(".mine") ? decks.b : decks.a, m = (e.m ||= e.querySelector(".pt-mark")?.parentNode); if (m) m.style.rotate = `${((d.now() / 1.8) * 360) % 360}deg`; } };
function spin() { if (game?.step !== "play") return; const g = game, go = () => { if (!alive(g) || g.step !== "play") return; raf = requestAnimationFrame(go); spinOnce(); }; go(); }
/* Un petit coup est fin ; en restant appuyé, ça va plus vite. */
let harder = 0; function push(dir) { clearTimeout(harder); T.hold("b", 0.028 * dir); if (dir) harder = setTimeout(() => T.hold("b", 0.085 * dir), 650); }
/* Le plateau : le tourner pousse ou retient, comme par le bord. */
function jog(el) { const at = (e) => { const r = el.getBoundingClientRect(); return Math.atan2(e.clientY - r.top - r.height / 2, e.clientX - r.left - r.width / 2); }; el.addEventListener("pointerdown", (e) => { if (e.button || game?.step !== "play") return; e.preventDefault(); el.setPointerCapture(e.pointerId); let was = at(e); const mv = (ev) => { const a = at(ev); let d = a - was; if (d > Math.PI) d -= 2 * Math.PI; if (d < -Math.PI) d += 2 * Math.PI; was = a; T.jog("b", d / (2 * Math.PI)); }; el.addEventListener("pointermove", mv); el.addEventListener("pointerup", () => el.removeEventListener("pointermove", mv), { once: true }); }); }

/* ------------------------------------------------------------------ quel tempo ? */
async function guess(g, P) {
  const d = await put(g, "a", P); if (!d) return lost(g); T.cross(0); T.lockKey("a", true); T.bpmTo("a", d.grid.bpm * (1 + side() * rnd(0.005, 0.05))); const p = spot(d); T.order("a", "seek", p, false); loop(d, p); T.play("a"); await wait(80); if (!alive(g)) return; Object.assign(g, { step: "play", t0: performance.now(), taps: [], x: 0 }); draw(); clearInterval(clock); clock = setInterval(tick, 250);
}
function tap() { const g = game; if (g?.k !== "bpm" || g.step !== "play") return; const t = performance.now(); if (g.taps.length && t - g.taps[g.taps.length - 1] > 2000) g.taps = []; g.taps.push(t); if (g.taps.length > 24) g.taps.shift(); const n = g.taps.length; if (n > 3) { const m = (n - 1) / 2, my = g.taps.reduce((s, x) => s + x, 0) / n; let u = 0, v = 0; g.taps.forEach((x, i) => { u += (i - m) * (x - my); v += (i - m) ** 2; }); g.x = Math.round((60000 / (u / v)) * 10) / 10; } els.pad?.animate?.([{ transform: "scale(.985)", filter: "brightness(1.5)" }, { transform: "none", filter: "none" }], { duration: 160 }); say(); }
const say = () => { const g = game; if (els.x && document.activeElement !== els.x) els.x.value = g.x ? String(g.x).replace(".", ",") : ""; if (els.n) els.n.textContent = g.taps.length < 4 ? `Encore ${4 - g.taps.length}` : `${g.taps.length} coups`; };
function drawGuess(g) {
  const d = decks.a, done = g.step === "done"; els = {}; els.time = h("b.mono"); els.n = h("small", "Quatre coups au moins"); els.x = h("input.txt.mono.oe-x", { inputmode: "decimal", placeholder: "128", "aria-label": "Ton BPM", oninput: () => { g.x = parseFloat(els.x.value.replace(",", ".")) || 0; }, onkeydown: (e) => { e.stopPropagation(); if (e.key === "Enter") tell(); } });
  els.pad = h("button.oe-tap", { onpointerdown: (e) => { e.preventDefault(); tap(); } }, icon("hand"), h("b", "Tape ici, en rythme"), els.n);
  fill(body, top(g, icon("clock"), els.time), h("div.oe", h("div.oe-two", disc(d, "Écoute le kick"), !done && els.pad), !done ? h("div.oe-go", h("div.row.center", els.x, h("span.dim", "BPM")), h("button.btn.primary.big", { onclick: tell }, icon("check"), "C’est mon dernier mot"), h("p.hint", "Espace : taper · Entrée : répondre")) : [h("div.oe-r", { style: { "--c": g.score >= 85 ? "var(--green)" : g.score >= 55 ? "var(--amber)" : "var(--red)" } }, h("div.oe-n", (els.sc = h("b.mono", "0")), h("small", g.best ? "nouveau record !" : "sur 100")), h("div.grow", h("p", g.err < 0.15 ? "Une vraie horloge." : g.err < 0.6 ? "Excellent : à ce niveau, le fader fait le reste." : g.err < 1.5 ? "Pas mal. Tape plus longtemps, sans regarder." : "Écoute seulement la grosse caisse, et tape du pied avant de taper du doigt."), h("p.dim", `Il jouait à ${g.real.toFixed(1).replace(".", ",")} BPM, tu as dit ${String(g.x).replace(".", ",")}${g.half ? " (à la moitié ou au double, ça compte)" : ""}.`))), h("div.oe-end", h("span.grow"), h("button.btn", { onclick: home }, "Exercices"), h("button.btn.primary", { onclick: () => start("bpm") }, icon("sync"), "Encore"))]));
  tick(); if (!done) { say(); spin(); } else count(els.sc, g.score);
}
function tell() { const g = game; if (g?.step !== "play") return; if (!(g.x > 30 && g.x < 400)) return toast("Tape au moins quatre coups, ou écris un nombre.", "info"); const real = decks.a.live, [e, f] = [1, 2, 0.5].map((f) => [(Math.abs(g.x * f - real) / real) * 100, f]).sort((a, b) => a[0] - b[0])[0], score = Math.round(100 * clamp(1 - (e - 0.08) / 2.6, 0, 1)); Object.assign(g, { step: "done", real, err: e, half: f !== 1, sec: Math.round((performance.now() - g.t0) / 1000), score, best: keep("bpm", score) }); clearInterval(clock); draw(); }

/* ------------------------------------------------------------------ plus haut, plus bas ? */
const STEPS = [2, 2, 2, 1, 1, 1, 1, 1, 0.5, 0.5];
async function pitch(g, P) { g.P = P; T.cross(0); T.lockKey("a", true); await question(g); }
async function question(g) {
  g.step = "load"; g.said = null; g.n++; draw(); const d = await put(g, "a", g.P); if (!d) return lost(g); T.bpmTo("a", d.grid.bpm); const c = d.cues.find((x) => x.kind === "break") || d.cues.find((x) => x.kind === "build"), bar = 4 * d.beatLen; g.at = c ? d.grid.pos + Math.round((c.pos - d.grid.pos) / bar) * bar + bar : spot(d); if (g.at + 3 * bar > d.dur) g.at = spot(d); g.up = Math.random() < 0.28 ? 0 : side() * STEPS[g.n - 1]; g.step = "ask"; draw(); hear(g);
}
async function hear(g) {
  const run = (g.run = (g.run || 0) + 1), d = decks.a, len = 8 * d.beatLen * 1000, ok = () => alive(g) && g.run === run && g.step === "ask"; T.order("a", "pause"); await wait(120);
  for (const [i, n] of [[1, 0], [2, g.up]]) { if (!ok()) return; T.shift("a", n); T.order("a", "seek", g.at, false); await wait(60); if (!ok()) return; g.part = i; mark(); T.order("a", "play"); await wait(len); if (alive(g) && g.run === run) T.order("a", "pause"); g.part = 0; mark(); await wait(420); }
}
const mark = () => els.parts?.forEach((e, i) => e.classList.toggle("on", game?.part === i + 1));
async function answer(v) { const g = game; if (g?.k !== "ton" || g.step !== "ask") return; g.said = v; const right = Math.sign(g.up) === v; if (right) g.good++; g.step = "said"; g.right = right; T.order("a", "pause"); draw(); }
function drawPitch(g) {
  els = {}; const done = g.step === "done", names = { "-1": "Plus bas", 0: "Pareil", 1: "Plus haut" }; if (done) { const s = g.good * 10; return fill(body, top(g), h("div.oe", h("div.oe-r", { style: { "--c": s >= 80 ? "var(--green)" : s >= 50 ? "var(--amber)" : "var(--red)" } }, h("div.oe-n", h("b.mono", String(g.good)), h("small", g.best ? "nouveau record !" : "sur 10")), h("p.grow", s >= 90 ? "Oreille en or. Un demi-ton ne t’échappe pas." : s >= 60 ? "Bien joué. Les demi-tons viennent avec l’habitude." : "Chante la note dans ta tête avant la deuxième écoute, ça change tout.")), h("div.oe-end", h("span.grow"), h("button.btn", { onclick: home }, "Exercices"), h("button.btn.primary", { onclick: () => start("ton") }, icon("sync"), "Encore")))); }
  els.parts = [h("div.oe-q", h("b", "1"), h("span", "L’original")), h("div.oe-q", h("b", "2"), h("span", g.step === "said" ? names[Math.sign(g.up)] : "Et là ?"))];
  fill(body, top(g, h("b.mono", `${g.n} / 10`), h("span.dim", `${g.good} juste${g.good > 1 ? "s" : ""}`)), h("div.oe", h("div.oe-two.q", els.parts), g.step === "ask" ? h("div.oe-go", h("div.row.center.oe-3", [-1, 0, 1].map((v) => h("button.btn.big", { onclick: () => answer(v) }, icon(v < 0 ? "chev" : v ? "up" : "minus"), names[v]))), h("button.link", { onclick: () => hear(g) }, icon("sync"), "Réécouter"), h("p.hint", "← plus bas · ↓ pareil · → plus haut · Espace : réécouter"))
    : h("div.oe-go", h("p.oe-v", { class: g.right ? "okc" : "bad" }, icon(g.right ? "check" : "x"), g.right ? "Exact." : `Raté : c’était ${{ "-1": "plus bas", 0: "pareil", 1: "plus haut" }[Math.sign(g.up)]}${g.up ? ` de ${Math.abs(g.up) === 2 ? "deux demi-tons" : Math.abs(g.up) === 1 ? "un demi-ton" : "un quart de ton"}` : ""}.`), h("div.row.center", h("button.btn", { onclick: () => { g.step = "ask"; hear(g).finally(() => { if (alive(g) && g.said != null) g.step = "said"; }); } }, icon("sync"), "Réécouter"), h("button.btn.primary", { onclick: next }, g.n < 10 ? "Suivant" : "Mon score", icon("right"))), h("p.hint", "Espace : suivant"))));
}
function next() { const g = game; if (g?.k !== "ton") return; g.run++; T.order("a", "pause"); if (g.n >= 10) { g.step = "done"; g.best = keep("ton", g.good * 10); return draw(); } question(g); }

/* ------------------------------------------------------------------ le clavier */
function keys(e) {
  const g = game; if (!g || S.page !== "outils" || e.target.closest?.("input, textarea, dialog") || e.ctrlKey || e.metaKey || e.altKey) return; const eat = () => { e.preventDefault(); e.stopPropagation(); }, k = e.key;
  if (k === "Escape") { eat(); return home(); } if (k === " ") { eat(); if (e.repeat) return; if (g.k === "bpm") return tap(); if (g.k === "ton") return g.step === "ask" ? hear(g) : g.step === "said" ? next() : undefined; return g.step === "play" ? check() : undefined; } if (k === "Enter" && g.k === "bpm" && g.step === "play") { eat(); return tell(); } if (e.target.closest?.('[role="slider"]')) return;
  if (g.k === "ton" && g.step === "ask") { const v = { ArrowLeft: -1, ArrowDown: 0, ArrowRight: 1, ArrowUp: 1 }[k]; if (v != null) { eat(); return answer(v); } }
  if (g.step === "play" && g.k !== "bpm") { if (k === "ArrowLeft" || k === "ArrowRight") { eat(); if (!e.repeat) push(k === "ArrowRight" ? 1 : -1); } else if ((k === "ArrowUp" || k === "ArrowDown") && g.k !== "temps") { eat(); T.tempo("b", decks.b.slider + ((k === "ArrowUp" ? 1 : -1) * 0.0004) / decks.b.range / 2); } }
}
function keysUp(e) { if (game && (e.key === "ArrowLeft" || e.key === "ArrowRight")) push(0); }
