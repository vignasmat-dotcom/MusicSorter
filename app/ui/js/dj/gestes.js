/* Ce que fait chaque geste, d'où qu'il vienne. `x` : la valeur, de 0 à 1 (boutons : 0 ou 1 ; roues : un nombre de crans, positif vers l'avant). */
import { bus, clamp, toast } from "../lib.js";
import { S } from "../store.js";
import * as T from "./table.js";
import * as here from "../pages/platines.js";
import { away, chosenThere, pageDo } from "./lien.js";
import { pad } from "./dehors.js";

/* La liste et les ondes : ici, ou dans la fenêtre détachée. */
const page = new Proxy(here, { get: (o, k) => (!away() ? o[k] : k === "chosen" ? chosenThere : ["browse", "zoom", "cycleFits", "focusSearch"].includes(k) ? (...a) => pageDo(k, ...a) : o[k]) });
const { decks, desk } = T, down = { a: {}, b: {} }, shifted = { a: false, b: false }, adj = { a: "", b: "" };
export const anyShift = () => shifted.a || shifted.b;
const see = () => { if (S.page !== "platines" && !away()) bus.emit("goto", { page: "platines" }); };
let tour = 720; export const setTour = (n) => { tour = n || 720; };
/* Régler le début ou la fin de la boucle avec le plateau. */
const nudgeLoop = (d, n) => { const k = decks[d], s = (n / tour) * 0.9; T.order(d, "loop", adj[d] === "in" ? k.in + s : k.in, adj[d] === "out" ? k.out + s : k.out); };
const wheel = (d, n, fast) => { if (adj[d] && decks[d].loop) return nudgeLoop(d, n); adj[d] = ""; T.jog(d, n / tour, fast); };
let lastLoad = { d: "", t: 0 }, syncAt = { a: 0, b: 0 };

/* Un geste : { n : nom pour l'apprentissage, t : « b » bouton, « k » potentiomètre, « r » roue, f(platine, valeur, …précision) }. */
export const ACTIONS = {
  play: { n: "Lecture", t: "b", f: (d, x) => x && T.play(d) }, cue: { n: "CUE", t: "b", f: (d, x) => T.cueKey(d, !!x) }, sync: { n: "SYNC", t: "b", f: (d, x) => { if (x) { syncAt[d] = performance.now(); T.sync(d); } } },
  touch: { n: "Plateau : le toucher", t: "b", f: (d, x) => { down[d].touch = !!x; if (adj[d]) return; T.touch(d, !!x); } }, jogtop: { n: "Plateau : le tourner", t: "r", f: (d, n) => wheel(d, n) }, jog: { n: "Plateau : le bord", t: "r", f: (d, n) => wheel(d, n) }, jogfast: { n: "Plateau : chercher vite", t: "r", f: (d, n) => wheel(d, n, true) }, touchfast: { t: "b", f: () => {} },
  tempo: { n: "Tempo", t: "k", f: (d, x) => T.tempo(d, x, true) }, range: { n: "Course du tempo", t: "b", f: (d, x) => x && T.range(d) }, lead: { n: "Donner le tempo", t: "b", f: (d, x) => { if (!x) return; if (performance.now() - syncAt[d] < 1500 && decks[d].sync) T.sync(d, false); T.lead(d); } }, keylock: { n: "Garder la tonalité", t: "b", f: (d, x) => x && T.lockKey(d) }, quant: { n: "Caler sur les temps", t: "b", f: (d, x) => x && T.quant(d) },
  vol: { n: "Fader", t: "k", f: (d, x) => T.knob(d, "vol", x, true) }, trim: { n: "Gain", t: "k", f: (d, x) => T.knob(d, "trim", x, true) }, hi: { n: "Aigus", t: "k", f: (d, x) => T.knob(d, "hi", x, true) }, mid: { n: "Médiums", t: "k", f: (d, x) => T.knob(d, "mid", x, true) }, low: { n: "Graves", t: "k", f: (d, x) => T.knob(d, "low", x, true) }, fx: { n: "Filtre", t: "k", f: (d, x) => T.knob(d, "fx", x, true) }, pfl: { n: "Casque", t: "b", f: (d, x) => x && T.pfl(d) },
  loopin: { n: "Boucle : début", t: "b", f: (d, x) => { if (!x) return; if (decks[d].loop) adj[d] = adj[d] === "in" ? "" : "in"; else T.loopIn(d); } }, loopout: { n: "Boucle : fin", t: "b", f: (d, x) => { if (!x) return; if (decks[d].loop) adj[d] = adj[d] === "out" ? "" : "out"; else T.loopOut(d); } }, adjin: { t: "b", f: (d, x) => { if (x) adj[d] = adj[d] === "in" ? "" : "in"; } }, adjout: { t: "b", f: (d, x) => { if (x) adj[d] = adj[d] === "out" ? "" : "out"; } },
  loop4: { n: "Boucle de 4 temps", t: "b", f: (d, x) => { if (x) { adj[d] = ""; T.auto(d, 4); } } }, reloop: { n: "Reprendre la boucle", t: "b", f: (d, x) => x && T.reloop(d) }, "call-": { n: "Boucle ÷2, ou repère d’avant", t: "b", f: (d, x) => x && (decks[d].loop ? T.loopX(d, 0.5) : T.step(d, -1)) }, "call+": { n: "Boucle ×2, ou repère d’après", t: "b", f: (d, x) => x && (decks[d].loop ? T.loopX(d, 2) : T.step(d, 1)) },
  memadd: { n: "Poser un repère", t: "b", f: (d, x) => { if (!x || !decks[d].uid) return; const i = T.pads(d).findIndex((c) => !c); T.mark(d, "add", { kind: "cue", pos: decks[d].now(), slot: i }).catch(() => {}); } }, memdel: { n: "Effacer le repère", t: "b", f: (d, x) => { if (!x) return; const k = decks[d], c = [...k.cues].sort((a, b) => Math.abs(a.pos - k.now()) - Math.abs(b.pos - k.now()))[0]; if (c && c.kind !== "rb" && Math.abs(c.pos - k.now()) < 4) T.mark(d, "delete", { pos: c.pos }).catch(() => {}); } },
  debut: { n: "Retour au début", t: "b", f: (d, x) => x && T.seek(d, 0) }, envers: { n: "À l’envers (tenu)", t: "b", f: (d, x) => T.order(d, "reverse", !!x) }, slip: { n: "Slip", t: "b", f: (d, x) => { if (x) { decks[d].slip = !decks[d].slip; T.order(d, "slip", decks[d].slip); } } }, shift: { n: "SHIFT", t: "b", f: (d, x) => { shifted[d] = !!x; } },
  mode: { t: "b", f: (d, x, m) => x && page.mode(d, m) }, pad: { t: "b", f: (d, x, m, i) => { if (x && decks[d].mode !== m) page.mode(d, m); pad(d, i, !!x, false, m); } }, padalt: { t: "b", f: (d, x, m, i) => { if (x && decks[d].mode !== m) page.mode(d, m); pad(d, i, !!x, true, m); } },
  /* Charger ; deux fois de suite : le même morceau que l'autre platine, au même endroit. */
  load: { n: "Charger", t: "b", f: (d, x) => { if (!x) return; see(); const now = performance.now(); if (lastLoad.d === d && now - lastLoad.t < 450) { lastLoad.t = 0; return void T.double(d); } lastLoad = { d, t: now }; const u = page.chosen(); if (u) T.load(d, u); } },
  cross: { n: "Crossfader", t: "k", g: 1, f: (_, x) => T.cross(x, true) }, mix: { n: "Casque : mélange", t: "k", g: 1, f: (_, x) => T.mix(x) }, browse: { n: "Parcourir la liste", t: "r", g: 1, f: (_, n) => { see(); page.browse(clamp(n, -12, 12)); } }, zoom: { n: "Zoom des ondes", t: "r", g: 1, f: (_, n) => page.zoom(n > 0 ? 0.85 : 1.18) }, enter: { n: "Va avec la platine…", t: "b", g: 1, f: (_, x) => { if (x) { see(); page.cycleFits(); } } }, back: { t: "b", f: (_, x) => { if (x) { see(); page.focusSearch(); } } },
  fxsel: { n: "Effet suivant", t: "b", g: 1, f: (_, x, s = 1) => x && T.fxStep(s) }, fxbeat: { n: "Effet : plus long", t: "b", g: 1, f: (_, x, s = 1) => x && T.fxBeat(s) }, fxon: { n: "Effet : marche", t: "b", g: 1, f: (_, x) => x && T.fx({ on: !desk.fx.on }) }, fxrel: { t: "b", f: (_, x) => x && T.fxRelease() }, fxlevel: { n: "Effet : force", t: "k", g: 1, f: (_, x) => T.fx({ level: x }) },
  /* Le petit sélecteur 1 / 2 / 1&2 : chaque position annonce sa voie. */
  fxch: { t: "b", f: (d, x) => { const f = { ...desk.fx, [d]: !!x }; T.fx(f.a || f.b ? { a: f.a, b: f.b } : { a: true, b: true }); } }, smartfx: { n: "Filtre enrichi", t: "b", g: 1, f: (_, x) => { if (x) { T.colors(!desk.colors); toast(desk.colors ? `Filtre enrichi : ${T.PRESETS[desk.preset][0]}` : "Filtre simple", "info", { ms: 1600 }); } } }, smartfxnext: { t: "b", f: (_, x) => { if (x) { T.colors(true, desk.preset + 1); toast(`Filtre enrichi : ${T.PRESETS[desk.preset][0]}`, "info", { ms: 1600 }); } } }, smartfader: { n: "Crossfader malin", t: "b", g: 1, f: (_, x) => { if (x) { T.setSmart(!desk.smart); toast(desk.smart ? "Crossfader malin : basses, tempo et écho se règlent tout seuls" : "Crossfader simple", "info", { ms: 1800 }); } } },
  master: { n: "Volume général", t: "k", g: 1, f: (_, x) => T.master(x) }, phones: { n: "Volume du casque", t: "k", g: 1, f: (_, x) => T.phones(x) },
};
export const adjusting = (d) => (decks[d].loop ? adj[d] : (adj[d] = ""));
export function run(name, d, x, ...more) { const a = ACTIONS[name]; if (!a) return; if (a.t === "b" && x) T.wake(); a.f(d, x, ...more); }
