/* Le contrôleur : le trouver, comprendre ce qu'on y touche, allumer ses voyants. Un modèle inconnu s'apprend : on clique sur un geste, on bouge le bouton, c'est retenu. */
import { $, h, fill, icon, bus, dialog, popover, toast, debounce, confirm, tr } from "../lib.js";
import { S, memo } from "../store.js";
import * as T from "./table.js";
import { ACTIONS, run, setTour, adjusting } from "./gestes.js";
import { known, hx } from "./controleurs.js";

const { decks, desk, IDS } = T; let access = null, sysex = false, gear = null, inp = null, out = null, map = {}, turn = "", alive = 0, state = "off", port = "", learnt = {}, asking = null;
S.midi = { name: "" }; const tell = () => { S.midi = { name: state === "on" ? gear?.name || port : "", port, state, four: !!gear?.four, full: gear?.full, known: !!gear }; T.setGear(state === "on" && gear?.four ? gear.name || port.replace(/ MIDI.*$/i, "") : ""); bus.emit("midi"); };
const saved = (n) => memo.get("midimap", {})[n] || null;

/* ------------------------------------------------------------------ le trouver */
export async function connect() {
  if (access) return scan(); if (!navigator.requestMIDIAccess) { state = "none"; return tell(); }
  try { access = await navigator.requestMIDIAccess({ sysex: true }); sysex = true; } catch { try { access = await navigator.requestMIDIAccess(); sysex = false; } catch (e) { state = "no"; console.warn("MIDI", e.message); return tell(); } }
  access.onstatechange = debounce(scan, 250); return scan();
}
async function scan() {
  const L = [...access.inputs.values()].filter((p) => p.state !== "disconnected" && !/through|gs wavetable|rtpmidi/i.test(p.name)), pick = L.find((p) => known(p.name)?.full) || L.find((p) => known(p.name)) || L.find((p) => saved(p.name)) || L[0]; if (pick && inp?.id === pick.id && state === "on") return;
  if (!pick) { if (state === "on") toast(`« ${gear?.name || port} » débranché. Les platines restent à la souris et au clavier.`, "info"); release(); state = "off"; return tell(); }
  release(); inp = pick; port = pick.name; gear = known(port) || null; learnt = saved(port) || {}; map = { ...(gear?.map || {}), ...(learnt.map || {}) }; for (const k of Object.keys(map)) if (!map[k]) delete map[k]; turn = learnt.turn ?? gear?.turn ?? ""; setTour(learnt.tour || gear?.tour);
  try { await pick.open(); } catch { state = "busy"; tell(); return; } pick.onmidimessage = (e) => got(e.data); out = [...access.outputs.values()].find((p) => p.name === port) || [...access.outputs.values()].find((p) => gear?.test.test(p.name)) || null; await out?.open().catch(() => { out = null; });
  state = "on"; if (!memo.get("midi")) memo.set("midi", true); born = performance.now(); lit.clear(); if (gear?.hello && sysex && out) { say(gear.hello); if (gear.alive) alive = setInterval(() => say(gear.hello), gear.alive); } tell(); lights(true); T.power().catch(() => {}); if (S.page !== "platines") toast(`« ${gear?.name || port} » est prêt`, "ok", { action: () => bus.emit("goto", { page: "platines" }), label: "Ouvrir les platines" });
}
function release() { clearInterval(alive); alive = 0; if (out) dark(); if (inp) { inp.onmidimessage = null; inp.close?.().catch(() => {}); } inp = out = gear = null; map = {}; hold.clear(); }
const say = (m) => { try { out?.send(m); } catch { /* débranché à l'instant */ } };

/* ------------------------------------------------------------------ comprendre */
const hold = new Map();
function got(m) {
  let [st, n, v] = m; if (st >= 0xf0 || n == null) return; if ((st & 0xf0) === 0x80) { st |= 0x10; v = 0; } const key = `${hx(st)} ${hx(n)}`; if (asking) return learn(key, st, n, v); const g = map[key]; if (!g) return show(null, key); const [name, d, ...more] = g, a = ACTIONS[name]; if (!a) return;
  if (a.t === "b") { const x = (st & 0xf0) === 0x90 ? (v > 0 ? 1 : 0) : v >= 64 ? 1 : 0; run(name, d || "a", x, ...more); if (x) show(g); }
  else if (a.t === "r") { const k = ["browse", "zoom"].includes(name) || turn === "signed" ? (v < 64 ? v : v - 128) : v - 64; if (k) { run(name, d || "a", k); show(g); } }
  else { const p = more[more.length - 1]; if (p !== "hi" && p !== "lo") { run(name, d || "a", v <= 64 ? v / 128 : 0.5 + (v - 64) / 126); return show(g, "", v / 127); }
    /* sur 14 bits, en deux messages : on attend le second, deux millièmes au plus */ const id = name + (d || ""), q = hold.get(id) || hold.set(id, { hi: 64, lo: 0, t: 0 }).get(id); q[p] = v; const go = () => { clearTimeout(q.t); q.t = 0; const x = (q.hi * 128 + q.lo) / 16383; run(name, d || "a", x); show(g, "", x); }; if (p === "lo" && q.t) go(); else { clearTimeout(q.t); q.t = setTimeout(go, 3); } }
}

/* ------------------------------------------------------------------ les voyants */
const lit = new Map(); let blink = false;
function put(st, n, v) { const k = (st << 8) | n; if (lit.get(k) === v) return; lit.set(k, v); say([st, n, v]); }
const each = (L, v) => { for (const [st, n] of L || []) put(st, n, v); }, ON = 127, DIM = 32;
const later = debounce(() => lights(), 12); for (const ev of ["dj", "djknob", "djmode", "djsample", "split"]) bus.on(ev, later);
function lights(all) {
  if (!out || !gear) return; if (all) lit.clear(); const B = blink ? ON : 0;
  for (const d of IDS) {
    const L = gear.leds[d], k = decks[d], has = !!k.uid, at = !k.playing && Math.abs(k.pos - k.cue) < 0.004, live = k.playing && !k.peek; each(L.play, live ? ON : has ? B : 0); each(L.cue, !has ? 0 : live || k.peek || at ? ON : B); each(L.sync, k.sync ? ON : 0); each(L.pfl, k.pfl ? ON : 0); const a = adjusting(d); each(L.loopin, !has ? 0 : k.loop ? (a === "out" ? 0 : B) : ON); each(L.loopout, !has ? 0 : k.loop ? (a === "in" ? 0 : B) : ON); each(L.loop4, k.loop ? ON : 0);
    if (L.mode) for (const [m, [st, n]] of Object.entries(L.mode)) put(st, n, m === k.mode ? ON : 0);
    if (L.pad) for (const [m, base] of Object.entries(L.pad)) for (let i = 0; i < 8; i++) { const v = padLight(k, m, i); for (const st of L.pads) put(st, base + i, v); }
  }
  each(gear.global.fx, desk.fx.on ? B : 0); each(gear.global.smartfx, desk.colors ? ON : 0); each(gear.global.smartfader, desk.smart ? ON : 0);
}
const LOOPS = [0.25, 0.5, 1, 2, 4, 8, 16, 32], TONES = [4, 5, 6, 7, 0, 1, 2, 3];
function padLight(k, m, i) {
  if (m === "sons") return T.sounding(i) ? ON : DIM; if (!k.uid) return 0; if (m === "reperes") return T.pads(k.id)[i] ? ON : 0; if (m === "boucles") return k.loop && Math.abs((k.out - k.in) / k.beatLen - LOOPS[i]) < 0.01 ? ON : DIM; if (m === "tons") return k.semis === TONES[i] ? ON : DIM;
  if (m === "pistes") return i < 4 ? (i < (k.stems?.length || 0) && (!k.cut.length || k.cut[i]) ? ON : 0) : i - 4 < (k.stems?.length || 0) ? DIM : 0; return DIM;
}
/* Tout éteindre en partant. */
function dark() { for (const k of [...lit.keys()]) say([k >> 8, k & 255, 0]); lit.clear(); }
addEventListener("pagehide", () => out && dark());
setInterval(() => { if (!out) return; blink = !blink; lights(); }, 320);
let vuAt = 0; const vu = () => { if (out && gear?.leds.a.vu) for (const d of IDS) { const v = Math.round(T.meter(d) * 127); for (const [st, n] of gear.leds[d].vu) put(st, n, v); } clearTimeout(vuAt); vuAt = T.anyLive() || IDS.some((d) => decks[d].meter > 0.01) ? setTimeout(vu, 45) : 0; }; bus.on("dj", ({ id, what }) => { if (!vuAt) vu(); if (what === "load" && decks[id].uid && decks[id].loading === "son" && gear) each(gear.leds[id].loaded, 0), each(gear.leds[id].loaded, ON); });

/* ------------------------------------------------------------------ la fenêtre du contrôleur */
let monitor = null, born = 0; const label = (g) => { const a = ACTIONS[g[0]]; return [g[0] === "pad" || g[0] === "padalt" ? `Pad ${g[3] + 1}${g[0] === "padalt" ? " + SHIFT" : ""}` : g[0] === "mode" ? "Mode des pads" : a?.n || g[0], !a?.g && g[1] ? `platine ${T.no(g[1])}` : ""].filter(Boolean).join(", "); };
function show(g, key, x) { if (!monitor?.isConnected || performance.now() - born < 900) return;                 // au salut, il annonce la place de tous ses boutons : ce n'est pas toi
  monitor.textContent = tr(g ? label(g) + (x != null ? ` : ${Math.round(x * 100)} %` : "") : `Bouton inconnu (${key})`); monitor.classList.toggle("warnc", !g); }
bus.on("gear", (a) => {
  const box = h("div.dj-set.mi"); const draw = () => {
    if (!box.isConnected && box.dataset.on) return off(); box.dataset.on = "1"; const st = state, name = gear?.name || port;
    if (st !== "on") return fill(box, h("div.nothing", icon("gearbox"), h("p", st === "busy" ? `« ${port} » est occupé par un autre logiciel. Ferme rekordbox (ou Serato, VirtualDJ…), puis réessaie : un contrôleur ne parle qu’à un logiciel à la fois.` : st === "none" ? "Cette fenêtre ne sait pas parler aux contrôleurs MIDI. Mets Windows à jour (WebView2), puis relance MusicSorter." : st === "no" ? "L’accès au contrôleur a été refusé. Réessaie, et dis oui à la question." : "Branche ton contrôleur en USB et allume-le. Ferme rekordbox avant : un contrôleur ne parle qu’à un logiciel à la fois."), h("button.btn.primary", { onclick: async () => { if (st === "busy") { inp = null; } await connect(); draw(); } }, icon("search"), "Chercher"), h("p.hint", "La DDJ-FLX4 et ses cousines sont reconnues toutes seules. Un autre modèle MIDI s’apprend en deux minutes.")));
    monitor = h("b.mi-m", "Touche un bouton : je te dis lequel."); const n = Object.values(learnt.map || {}).filter(Boolean).length;
    fill(box, h("div.set-r", h("i.led.ok"), h("div.grow", h("b", name), h("small", gear?.full ? "Reconnu : tout est prêt, voyants compris." : gear ? "De la même famille que ceux que je connais : l’essentiel est prêt. Apprends-moi ce qui manque." : n ? `${n} boutons appris.` : "Je ne le connais pas encore : apprends-moi ses boutons."))), h("div.mi-box", monitor), h("div.row", h("button.btn.small" + (gear?.full || n ? "" : ".primary"), { onclick: teach }, icon("edit"), "Apprendre les boutons"), h("button.btn.small", { onclick: () => bus.emit("djsound") }, icon("phones"), "Sorties du son")),
      !sysex && gear?.hello && h("p.hint", "Bouge une fois chaque fader : sans l’autorisation « messages système », je ne peux pas lire leur position au départ."), gear?.id === "flx4" && h("details.mi-d", h("summary", "Ce que fait chaque bouton de la DDJ-FLX4"), h("ul", GUIDE.map(([b, t]) => h("li", h("b", b), " ", t)))));
  }; const off = bus.on("midi", draw); popover(a && a.isConnected !== undefined ? a : $(".dj-gear") || document.body, box, { cls: "tr-pop", onclose: off }); draw(); if (!access) connect().then(draw);
});
const GUIDE = [["LOAD", "charge le morceau choisi. Deux fois vite : le même que l’autre platine, au même endroit."], ["Molette", "parcourt la liste. Appuyée : ce qui va avec la 1, puis avec la 2. Avec SHIFT : zoom des ondes."], ["Plateau", "dessus, scratch ; au bord, pousse ou retient. Avec SHIFT : recherche rapide."], ["SYNC", "se cale sur l’autre. Tenu : cette platine mène. Avec SHIFT : course du tempo."], ["IN, OUT", "posent la boucle. Boucle en marche : le plateau règle son début ou sa fin."], ["4 BEAT/EXIT", "boucle de 4 temps, ou sortie. Avec SHIFT : la reprend."], ["◁ ▷", "boucle ÷2 et ×2 ; sans boucle, repère d’avant et d’après. Avec SHIFT : effacer, poser un repère."], ["HOT CUE", "tes repères. Avec SHIFT + pad : l’efface. Mode avec SHIFT : les pistes séparées."], ["PAD FX", "effets tant qu’on appuie. Avec SHIFT : la deuxième série."], ["BEAT JUMP", "sauts. Avec SHIFT : les boucles."], ["SAMPLER", "huit sons de DJ. Avec SHIFT : la tonalité."], ["CUE du casque", "écoute la voie. Avec SHIFT : cale ou non sur les temps."], ["CFX", "le filtre. SMART CFX : filtre enrichi ; avec SHIFT, le suivant."], ["SMART FADER", "le crossfader échange aussi les basses, glisse d’un tempo à l’autre et finit en écho."], ["BEAT FX", "effet, durée, force et voie, comme écrit dessus. ON avec SHIFT : coupe en laissant un écho."], ["MASTER, casque : niveau, MASTER CUE", "réglés dans la table elle-même."]];

/* ------------------------------------------------------------------ apprendre */
const GROUPS = [["Transport", ["play", "cue", "sync", "load", "pfl", "shift"]], ["Plateau et tempo", ["touch", "jogtop", "jog", "tempo", "range", "keylock"]], ["Voie", ["vol", "trim", "hi", "mid", "low", "fx"]], ["Boucles et repères", ["loop4", "loopin", "loopout", "call-", "call+", "memadd", "quant"]]], GLOBAL = ["cross", "browse", "enter", "mix", "fxon", "fxsel", "fxbeat", "fxlevel", "smartfx", "smartfader", "master", "phones"];
function teach() {
  let side = "a", wait = null, chain = []; const box = h("div.mi-t");
  const has = (name, d, extra) => Object.entries(map).filter(([, g]) => g && g[0] === name && (!d || g[1] === d) && (extra == null || g[3] === extra)).map(([k]) => k), text = (L) => (L.length ? L.filter((k) => map[k][map[k].length - 1] !== "lo").map((k) => k.toUpperCase()).join(", ") : "–");
  const row = (name, d, extra) => { const L = has(name, d, extra), id = `${name}|${d || ""}|${extra ?? ""}`, on = wait === id; return h("div.mi-r" + (on ? ".on" : ""), h("span.grow", extra != null ? `Pad ${extra + 1}` : ACTIONS[name].n), h("span.mono.dim", on ? "bouge-le…" : text(L)), L.some((k) => learnt.map?.[k]) && h("button.ico.small", { "aria-label": "Oublier", "data-tip": "Oublier ce que j’ai appris", onclick: () => { for (const k of L) if (learnt.map?.[k]) delete learnt.map[k]; keep(); draw(); } }, icon("undo")), h("button.btn.small", { onclick: () => (on ? stop() : ask(name, d, extra)) }, on ? "Annuler" : "Apprendre")); };
  const draw = () => fill(box, h("div.mi-h", h("div.seg-host", h("button.filter", { "aria-pressed": String(side === "a"), onclick: () => { side = "a"; draw(); } }, "Platine 1"), h("button.filter", { "aria-pressed": String(side === "b"), onclick: () => { side = "b"; draw(); } }, "Platine 2"), h("button.filter", { "aria-pressed": String(side === "0"), onclick: () => { side = "0"; draw(); } }, "Console")), h("span.grow"), h("button.btn.small.primary", { onclick: all }, icon("spark"), chain.length ? "Arrêter" : "Tout à la suite")), side === "0" ? h("div.mi-g", GLOBAL.map((n) => row(n, null))) : [GROUPS.map(([t, L]) => [h("h3", t), h("div.mi-g", L.map((n) => row(n, side)))]), h("h3", "Pads (repères)"), h("div.mi-g", Array.from({ length: 8 }, (_, i) => row("pad", side, i)))]);
  const keep = () => { const M = memo.get("midimap", {}); M[port] = learnt; memo.set("midimap", { ...M }); map = { ...(gear?.map || {}), ...(learnt.map || {}) }; for (const k of Object.keys(map)) if (!map[k]) delete map[k]; turn = learnt.turn ?? gear?.turn ?? ""; tell(); }, stop = () => { wait = null; asking = null; chain = []; draw(); };
  const ask = (name, d, extra) => { wait = `${name}|${d || ""}|${extra ?? ""}`; asking = { type: ACTIONS[name].t, seen: new Map(), done: (keys, t2) => { learnt.map ||= {}; for (const k of keys) learnt.map[k.key] = extra != null ? ["pad", d, "reperes", extra] : [name, d || 0, ...(k.p ? [k.p] : [])]; if (t2 != null) learnt.turn = t2; keep(); wait = null; asking = null; const n = chain.shift(); n ? setTimeout(() => ask(...n), 350) : draw(); } }; draw(); $(".mi-r.on", box)?.scrollIntoView({ block: "center" }); };
  const all = () => { if (chain.length) return stop(); chain = side === "0" ? GLOBAL.map((n) => [n, null]) : [...GROUPS.flatMap(([, L]) => L.map((n) => [n, side])), ...Array.from({ length: 8 }, (_, i) => ["pad", side, i])]; ask(...chain.shift()); };
  dialog({ title: "Apprendre les boutons", sub: port, cls: "mi-dlg", body: box, onclose: () => { asking = null; }, actions: [learnt.map && { label: "Tout oublier", danger: true, stay: true, onclick: async () => { if (await confirm("Oublier ce que tu m’as appris ?", "Les réglages d’origine de ce contrôleur reviennent.", "Oublier", { danger: true })) { learnt = {}; const M = memo.get("midimap", {}); delete M[port]; memo.set("midimap", { ...M }); keep(); draw(); } } }, { label: "Terminé", primary: true }].filter(Boolean) }); draw();
}
/* Un message est arrivé pendant qu'on apprend : est-ce le bon genre de bouton ? */
function learn(key, st, n, v) {
  const a = asking, cc = (st & 0xf0) === 0xb0, s = a.seen.get(key) || a.seen.set(key, { v: [], st, n }).get(key); s.v.push(v);
  if (a.type === "b") { if (v > 0 && (!cc || v >= 64)) a.done([{ key }]); return; } if (!cc) return;
  if (a.type === "r") { const L = s.v, mid = L.filter((x) => Math.abs(x - 64) <= 24 && x !== 64).length, edge = L.filter((x) => (x >= 1 && x <= 12) || x >= 116).length; if (L.length >= 5) a.done([{ key }], edge > mid ? "signed" : ""); return; }
  /* potentiomètre : celui qui a le plus bougé, avec son compagnon de détail s'il en a un */
  const span = (x) => (x ? Math.max(...x.v) - Math.min(...x.v) : 0); if (s.v.length < 6 || span(s) < 24) return; const hi = n >= 32 && a.seen.has(`${hx(st)} ${hx(n - 32)}`) ? n - 32 : n, two = a.seen.has(`${hx(st)} ${hx(hi + 32)}`) && a.seen.has(`${hx(st)} ${hx(hi)}`); if (two && span(a.seen.get(`${hx(st)} ${hx(hi)}`)) < 6) return;
  a.done(two ? [{ key: `${hx(st)} ${hx(hi)}`, p: "hi" }, { key: `${hx(st)} ${hx(hi + 32)}`, p: "lo" }] : [{ key }]);
}
