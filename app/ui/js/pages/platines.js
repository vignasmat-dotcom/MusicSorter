/* Page « Platines » : deux morceaux, deux ondes qui défilent ensemble, une console. Tout se commande aussi depuis un contrôleur (dj/gestes.js). */
import { $, h, fill, icon, api, act, bus, time, bpm, clamp, menu, popover, closePopover, confirm, plural, segmented, toggle, debounce, lively, toast, tr, DEC } from "../lib.js";
import { S, memo, track, library, all, matcher, keyColor } from "../store.js";
import { cover, keyPill, usable, platter, trackMenu } from "../parts.js";
import { Strip, drawWave, sharp, using } from "../wave.js";
import { colours, tint } from "../themes.js";
import { TrackList } from "../list.js";
import { cites, editNote } from "../notes.js";
import { knob, fader, press } from "../dj/boutons.js";
import * as T from "../dj/table.js";
import { splitDialog, COLOR as PART } from "../pistes.js";
import { done } from "./sets.js";

const { decks, desk, IDS } = T, V = {}, PARTS = { voix: "Voix", instrumental: "Instru", batterie: "Batterie", basse: "Basse", melodie: "Mélodie" };
const MODES = [["reperes", "Repères"], ["boucles", "Boucles"], ["sauts", "Sauts"], ["pistes", "Pistes"], ["effets", "FX 1"], ["effets2", "FX 2"], ["tons", "Tons"], ["sons", "Sons"]];
const LOOPS = [0.25, 0.5, 1, 2, 4, 8, 16, 32], JUMPS = [-1, 1, -2, 2, -4, 4, -8, 8], TONES = [4, 5, 6, 7, 0, 1, 2, 3];
let root, el = {}, list = null, id = 0, span = memo.get("djzoom", 8), active = "a", search = "", fits = "", good = null, until = 0, unplayed = false;
export const focus = (d) => { active = d; for (const k of IDS) V[k]?.box.classList.toggle("on", k === d); };
export const lister = () => list;
export const focusSearch = () => el.find?.focus();
export const chosen = () => list?.cursor || list?.flat?.[0]?.u || 0;
const pct = (x) => `${x >= 0 ? "+" : "−"}${Math.abs(x * 100).toFixed(Math.abs(x) < 0.0995 ? 2 : 1).replace(".", DEC)} %`;

/* ------------------------------------------------------------------ construction */
export function mount(e) {
  root = e; el.waves = h("div.dj-waves"); for (const k of IDS) V[k] = new Deck(k); fill(el.waves, V.a.lane, (el.phase = h("div.dj-phase", { "aria-hidden": "true" }, h("i.ph-a"), h("i.ph-b"), h("b"))), V.b.lane);
  el.waves.addEventListener("wheel", (ev) => { ev.preventDefault(); zoom(ev.deltaY > 0 ? 1.18 : 0.85); }, { passive: false });
  el.host = h("div.list-host.dj-list"); el.find = h("input", { type: "search", placeholder: "Chercher un morceau…", spellcheck: "false", oninput: debounce(() => { search = el.find.value; fillList(); }, 90), onkeydown: (ev) => { if (ev.key === "Enter") { const u = chosen(); if (u) into(u); } if (ev.key === "ArrowDown") { ev.preventDefault(); list.view.focus(); list.key({ key: "ArrowDown", preventDefault() {} }); } } }); el.fits = h("div.dj-fits");
  fill(root, (el.bar = h("header.dj-bar")), el.waves, h("div.dj-mid", V.a.box, (el.mixer = console_()), V.b.box), h("section.dj-bot", h("div.bar", h("label.field.search", icon("search"), el.find), el.fits, h("span.grow"), (el.count = h("small.dim"))), el.host)); bar();
  list = new TrackList(el.host, { cols: ["title", "wave", "bpm", "cam", "energy", "rating", "genre"], store: "platines", sort: null, tight: true, onplay: into, noted: (u) => { const n = track(u)?.nt; return !!n && IDS.some((k) => decks[k].uid && cites(n, decks[k].uid)); }, badge: (u) => (decks.a.uid === u ? "1" : "") + (decks.b.uid === u ? "2" : ""), been, drag: { on: () => true, roll() {}, drop: (ids, to) => T.load(to, ids[0]) }, menu: (ids) => [{ sep: 1 }, ...IDS.map((k) => ({ label: `Charger sur la platine ${T.no(k)}`, icon: "decks", onclick: () => T.load(k, ids[0]) }))], empty: () => (library().length || all().length ? h("p.dim", "Rien ne correspond.") : h("div.nothing", icon("crates"), h("p", "Range ou analyse de la musique : elle apparaîtra ici."))) });
  bus.on("dj", ({ id: k, what }) => { V[k].changed(what); if (what === "load" || what === "names") { list.refresh(); if (fits === k && what === "load") askFits(); drawFits(); } wake(); }); bus.on("djknob", ({ id: k, k: n }) => { if (k) V[k].knobs[n]?.sync(); else master(n); wake(); }); bus.on("djmode", (k) => V[k].pads()); bus.on("djpower", bar); bus.on("midi", bar); bus.on("djsound", () => sound($(".dj-sound", root))); bus.on("djtape", tape); bus.on("djplayed", () => { drawFits(); unplayed ? fillList(true) : list.refresh(); });
  bus.on("library", () => fillList()); bus.on("tracks", debounce(() => { if (S.page === "platines") fillList(true); for (const k of IDS) V[k].noted(); }, 300)); bus.on("palette", () => { for (const k of IDS) V[k].dye(); }); bus.on("split", () => IDS.forEach((k) => decks[k].mode === "pistes" && V[k].pads()));
  new ResizeObserver(() => { for (const k of IDS) V[k].size = 0; wake(); }).observe(root); root.addEventListener("pointerdown", () => { T.power().catch((x) => { console.error(x); toast("Le son n’a pas pu démarrer sur ce PC.", "error"); }); T.wake(); }, true); focus("a"); master();
}
export function show(arg) { fillList(); if (arg?.uid) T.load(arg.to || T.free() || "a", arg.uid, arg); for (const k of IDS) { V[k].size = 0; V[k].draw(); } wake(); requestAnimationFrame(() => list.measure()); if (arg?.sound) setTimeout(() => $(".dj-sound", root)?.click(), 350); }
/* Vers la platine libre ; si les deux jouent, on demande. */
export const into = (u) => { if (!usable(track(u))) return; const to = T.free(); if (to) return T.load(to, u); toast("Les deux platines jouent. Mets-en une en pause, ou glisse le morceau dessus.", "info"); };
export const browse = (n) => { if (!list) return; const ids = list.flat?.map((r) => r.u) || []; if (!ids.length) return; const i = ids.indexOf(list.cursor), u = ids[clamp((i < 0 ? (n > 0 ? -1 : 0) : i) + n, 0, ids.length - 1)]; list.select([u], u); list.reveal(u); root.classList.add("browsing"); clearTimeout(browse.t); browse.t = setTimeout(() => root.classList.remove("browsing"), 4000); };
export const zoom = (k) => { span = clamp(span * k, 2, 40); memo.set("djzoom", span); for (const d of IDS) V[d].size = 0; wake(); };
export const cycleFits = () => { setFits(fits === "" ? (decks.a.uid ? "a" : decks.b.uid ? "b" : "") : fits === "a" && decks.b.uid ? "b" : ""); };

/* ------------------------------------------------------------------ une platine */
/* Les huit onglets tiennent toujours : les lettres se resserrent autant qu'il faut (dans toutes les langues). */
function squeeze(e) { if (!e.clientWidth) return; for (const k of [76, 70, 64, 58, 54, 50]) { e.style.setProperty("--serre", `${k}%`); if (e.scrollWidth <= e.clientWidth) return; } }
class Deck {
  constructor(k) {
    const d = (this.d = decks[k]); this.k = k; this.size = 0; this.said = ""; this.strip = new Strip(); this.flags = h("div.dk-flags"); this.strip.el.append(this.flags); this.wv = h("div.dj-wv", this.strip.el, h("i.dk-head")); this.lane = h("div.dj-lane", { "data-drop": k }, h("b.dj-n", String(T.no(k))), this.wv, (this.note = h("button.dj-note", { hidden: true, "aria-label": "Ta note", onpointerdown: (e) => e.stopPropagation(), onclick: (e) => editNote(e.currentTarget, d.uid) }, icon("note"), h("span")))); this.scrub();
    const b = (cls, ic, tip, on, label = "") => h(`button.dj-b.${cls}`, { "data-tip": tip, "aria-label": label || tip, onclick: on }, ic && icon(ic), label);
    this.art = h("span.dj-art"); this.title = h("b.dj-title"); this.artist = h("span.dj-artist"); this.key = h("span.dj-key"); this.bpm = h("b"); this.pct = h("span"); this.left = h("b"); this.at = h("span"); this.cv = h("canvas"); this.marks = h("div.dj-marks"); this.done = h("i.dj-done"); this.head = h("i.dj-head"); this.lp = h("i.dj-lp"); this.ov = h("div.dj-ov", { "data-tip": "Clique pour aller à un endroit", role: "slider", "aria-label": "Position" }, this.cv, this.done, this.lp, this.marks, this.head);
    this.ov.addEventListener("pointerdown", (e) => { if (e.button || !d.uid) return; const r = this.ov.getBoundingClientRect(), go = (ev) => T.seek(k, clamp((ev.clientX - r.left) / r.width, 0, 1) * d.dur, true); go(e); this.ov.setPointerCapture(e.pointerId); this.ov.addEventListener("pointermove", go); this.ov.addEventListener("pointerup", () => this.ov.removeEventListener("pointermove", go), { once: true }); });
    this.jog = h("div.dj-jog", { "data-tip": "Pose la main dessus pour scratcher. Par le bord : accélère ou ralentit un instant." }); this.turn();
    this.cue = press(h("button.rd.cue", { "aria-label": `Cue, platine ${T.no(k)}`, "data-tip": "En pause : pose le point de départ. En lecture : y retourne. Tenu : écoute." }, h("span", "CUE")), () => T.cueKey(k, true), () => T.cueKey(k, false)); this.play = h("button.rd.play", { "aria-label": `Lecture, platine ${T.no(k)}`, onclick: () => T.play(k) }, icon("play"), icon("pause"));
    this.sync = h("button.dj-sync", { "data-tip": "Même tempo que l’autre platine, et sur ses temps", onclick: () => T.sync(k), oncontextmenu: (e) => { e.preventDefault(); menu(this.sync, [{ label: "Cette platine donne le tempo", icon: "bolt", onclick: () => T.lead(k) }]); } }, "SYNC");
    this.lock = b("tog", "keylock", "Garder la tonalité quand le tempo change", () => T.lockKey(k)); this.q = b("tog", "magnet", "Tout caler sur les temps : repères, boucles et sauts", () => T.quant(k));
    this.half = b("", "", "Boucle deux fois plus courte", () => (d.loop ? T.loopX(k, 0.5) : this.sizeBy(-1)), "÷2"); this.loop = b("lp", "loop", "Boucle, à partir d’ici", () => T.auto(k, d.size || 4), "4"); this.twice = b("", "", "Boucle deux fois plus longue", () => (d.loop ? T.loopX(k, 2) : this.sizeBy(1)), "×2"); this.lin = b("", "", "Début de la boucle", () => T.loopIn(k), "IN"); this.lout = b("", "", "Fin de la boucle", () => T.loopOut(k), "OUT");
    this.tf = fader({ label: `Tempo, platine ${T.no(k)}`, axis: "x", reset: 0.5, step: 0.005, get: () => d.slider, set: (x) => T.tempo(k, x), say: () => pct(d.tempo - 1) }); this.rg = h("button.dj-rg", { "data-tip": "Course du tempo", onclick: () => T.range(k) });
    this.down = press(h("button.key", { "aria-label": "Ralentir un instant", "data-tip": "Ralentir tant qu’on appuie" }, icon("minus")), () => T.hold(k, -0.04), () => T.hold(k, 0)); this.up = press(h("button.key", { "aria-label": "Accélérer un instant", "data-tip": "Accélérer tant qu’on appuie" }, icon("plus")), () => T.hold(k, 0.04), () => T.hold(k, 0));
    this.tabs = h("div.dj-tabs", { role: "tablist" }, MODES.map(([m, l]) => h("button", { role: "tab", "data-m": m, onclick: () => mode(k, m) }, l))); new ResizeObserver(() => squeeze(this.tabs)).observe(this.tabs); this.grid = h("div.dj-pads");
    this.box = h("section.dj-deck", { "data-drop": k, "aria-label": `Platine ${T.no(k)}` },
      h("div.dj-top", h("b.dj-n", String(T.no(k))), this.art, h("div.dj-names", this.title, this.artist), this.key, h("button.dg.dj-bpm", { "data-tip": "Taper un BPM", onclick: (e) => this.ask(e.currentTarget) }, this.bpm, this.pct), h("div.dg.dj-time", this.left, this.at), h("button.ico.small.dj-more", { "aria-label": "Plus", onclick: (e) => this.menu(e.currentTarget) }, icon("dots"))),
      this.ov, h("div.dj-body", this.jog, h("div.dj-right", this.tabs, this.grid)), h("div.dj-low", this.cue, this.play, h("div.dj-c", h("div.dj-row", this.sync, this.lock, this.q, h("span.grow"), h("div.dj-loop", this.lin, this.lout, this.half, this.loop, this.twice)), h("div.dj-row", this.down, this.tf, this.up, this.rg))));
    this.box.addEventListener("pointerdown", () => focus(k)); this.lane.addEventListener("pointerdown", () => focus(k)); this.knobs = {}; this.changed("load");
  }
  /* Ta note sur ce morceau, posée sur son onde. Elle parle de l'autre platine ? Elle s'allume. */
  noted() { const d = this.d, t = track(d.uid), o = decks[T.other(this.k)].uid, n = t?.nt || ""; this.note.hidden = !n; if (!n) return; this.note.lastChild.textContent = n; this.note.dataset.tip = n; this.note.classList.toggle("hit", !!o && cites(n, o)); }
  /* La platine prend la couleur de son morceau. */
  async dye() { const u = this.d.uid, T = u ? await colours(track(u)) : null; if (u !== this.d.uid) return; this.T = this.strip.T = T; for (const e of [this.box, this.lane]) tint(e, T); this.strip.sig = ""; this.size = 0; this.draw(); wake(); }
  sizeBy(n) { T.setSize(this.k, LOOPS[clamp(LOOPS.indexOf(this.d.size || 4) + n, 0, LOOPS.length - 1)]); }
  menu(a) { const d = this.d, k = this.k, t = track(d.uid); menu(a, [{ label: "Le même morceau que l’autre platine", icon: "layers", onclick: () => T.double(k), disabled: !decks[T.other(k)].uid }, t && { label: "Montrer ce qui va avec", icon: "wheel", onclick: () => setFits(k) }, t && { label: "Début du morceau", icon: "prev", onclick: () => T.seek(k, 0) }, t && d.grid && { label: "Le premier temps est ici", icon: "magnet", onclick: act(() => T.regrid(k)) }, t && { sep: 1 }, t && { label: "Plus d’actions…", icon: "dots", onclick: () => setTimeout(() => trackMenu(a, [d.uid]), 160) }, t && { label: "Enlever de la platine", icon: "x", disabled: d.playing, onclick: () => T.eject(k) }]); }
  ask(a) { const d = this.d; if (!d.grid) return; const i = h("input.txt.mono", { value: bpm(d.live), inputmode: "decimal", autofocus: true, onkeydown: (e) => { if (e.key === "Enter") { const v = parseFloat(i.value.replace(",", ".")); if (v > 30 && v < 300) { T.bpmTo(this.k, v); $(".pop")?.remove(); } } } }); popover(a, h("div.dj-ask", h("span", "BPM"), i, h("button.btn.small", { onclick: () => { T.tempo(this.k, 0.5); } }, "Tempo d’origine")), { align: "center" }); setTimeout(() => i.select(), 40); }

  /* ---------------------------------------------------------------- ce qui change */
  changed(what) {
    const d = this.d, t = track(d.uid);
    if (what === "load" || what === "names") {
      const sig = [d.uid, d.title, d.artist, t?.cv, d.cam].join("|"); if (sig !== this.who) { this.who = sig; fill(this.art, d.uid ? cover(t, 3) : icon("disc")); this.title.textContent = tr(d.title || "Glisse un morceau ici"); this.artist.textContent = tr(d.uid ? d.artist : "ou double-clique dans la liste"); this.title.dataset.tip = d.title ? `${d.artist} – ${d.title}` : ""; const p = platter("", d.uid ? cover(t, 9) : null); this.disc = p; fill(this.jog, p); this.box.style.setProperty("--c", d.color); this.lane.style.setProperty("--c", d.color); this.dye(); }
      this.box.classList.toggle("empty", !d.uid); this.box.classList.toggle("loading", d.loading === "son"); this.size = 0; this.sig = ""; this.draw(); this.pads(); for (const x of IDS) V[x]?.noted();
    }
    if (what === "pads" || what === "parts") { this.sig = ""; this.draw(); this.pads(); } if (what === "tempo" || what === "load" || what === "state") this.tempo(); if (what === "take") this.tf.classList.add("take"); this.lights(); this.pads(true);
  }
  tempo() { const d = this.d; this.tf.classList.remove("take"); this.tf.classList.toggle("held", d.held); this.tf.sync(); this.rg.textContent = `±${Math.round(d.range * 100)}`; this.keyText(); }
  /* La tonalité qu'on entend : elle suit le tempo si elle n'est pas tenue, et les demi-tons demandés. */
  keyText() { const d = this.d, n = d.semis, cam = shiftKey(d.cam, n), k = `${cam}|${n}`; if (k === this.camSig) return; this.camSig = k; fill(this.key, cam ? keyPill(cam, n ? `${d.cam} ${n > 0 ? "+" : "−"}${Math.abs(n)} demi-ton${Math.abs(n) > 1 ? "s" : ""}` : track(d.uid)?.key || "") : null); }
  lights() {
    const d = this.d, on = d.playing && !d.peek, at = !d.playing && Math.abs(d.pos - d.cue) < 0.004; this.play.dataset.l = !d.uid ? "" : on ? "on" : "blink"; this.cue.dataset.l = !d.uid ? "" : d.peek || at ? "on" : on ? "" : "blink"; this.play.setAttribute("aria-label", tr(`${on ? "Pause" : "Lecture"}, platine ${T.no(this.k)}`));
    this.sync.setAttribute("aria-pressed", String(d.sync)); this.sync.classList.toggle("lead", d.lead && d.playing); this.lock.setAttribute("aria-pressed", String(d.lock)); this.q.setAttribute("aria-pressed", String(d.quant)); this.loop.setAttribute("aria-pressed", String(d.loop)); const n = d.loop && d.out > d.in ? (d.out - d.in) / d.beatLen : d.size || 4, s = T.beatName(Math.round(n * 32) / 32); if (this.loop.lastChild.textContent !== s) this.loop.lastChild.textContent = s; const L = V[this.k]?.knobs.pfl; if (L) L.setAttribute("aria-pressed", String(d.pfl)); this.box.classList.toggle("live", on); this.lin.classList.toggle("set", d.mark != null && !d.loop);
  }
  /* Les huit pads, selon le mode choisi. `soft` : seulement les voyants. */
  pads(soft) {
    const d = this.d, k = this.k, m = d.mode; if (!soft || this.mode !== m) for (const b of this.tabs.children) b.setAttribute("aria-selected", String(b.dataset.m === m));
    const now = d.loop && d.out > d.in ? Math.round(((d.out - d.in) / d.beatLen) * 64) / 64 : 0, sig = JSON.stringify([m, d.uid, m === "reperes" && T.pads(k).map((c) => c && [c.name, c.pos, c.color]), m === "boucles" && now, m === "sauts" && d.jump, m === "pistes" && [d.stems, d.cut, d.loading, S.split?.uid === d.uid && Math.round((S.split.pct || 0) * 50)], m === "tons" && [d.semis, d.cam]]); if (sig === this.padSig) return; this.padSig = sig; this.mode = m;
    const pad = (c, name, small, o = {}) => h("button.pad" + (o.off ? ".off" : "") + (o.on ? ".lit" : ""), { style: { "--c": c }, disabled: !d.uid, ...(o.p || {}) }, h("b", o.b ?? ""), h("span", name), small != null && h("small", small)), L = "ABCDEFGH"; let P;
    if (m === "reperes") P = Array.from({ length: 8 }, (_, i) => { const c = T.pads(k)[i]; return c ? pad(c.color, c.name, time(c.pos), { b: L[i], p: { onpointerdown: (e) => { if (!e.button) { e.shiftKey ? T.dropPad(k, i) : T.cuePad(k, i); } }, oncontextmenu: (e) => { e.preventDefault(); const c2 = T.pads(k)[i]; if (c2 && c2.kind !== "rb") menu(e.currentTarget, [{ title: `${c2.name} · ${time(c2.pos)}` }, { label: "Déplacer ici", icon: "drag", onclick: () => T.mark(k, "move", { pos: c2.pos, to: d.now() }) }, { label: "Supprimer", icon: "trash", danger: true, onclick: () => T.dropPad(k, i) }]); } } }) : pad("var(--bg4)", "", null, { b: L[i], off: true, p: { "data-tip": "Poser un repère ici", onpointerdown: (e) => { if (!e.button) T.cuePad(k, i); } } }); });
    else if (m === "boucles") P = LOOPS.map((n) => pad("#2fe270", n < 1 ? "" : "temps", null, { b: T.beatName(n), on: now === n, p: { onpointerdown: (e) => { if (!e.button) T.loopSize(k, n); } } }));
    else if (m === "sauts") P = JUMPS.map((n) => pad("#45c4e8", "temps", null, { b: (n < 0 ? "−" : "+") + T.num(Math.abs(n) * d.jump), p: { onpointerdown: (e) => { if (!e.button) T.jump(k, n * d.jump); }, "data-tip": "Clic droit : sauts de 16 à 128 temps", oncontextmenu: (e) => { e.preventDefault(); T.setJump(k, d.jump === 1 ? 16 : 1); } } }));
    else if (m === "pistes") { const run = S.split?.uid === d.uid && S.split.phase; P = d.stems?.length ? [...d.stems.map((x, i) => pad(PART[x.k], PARTS[x.k], d.cut.length && !d.cut[i] ? "coupée" : d.loading === "pistes" ? "arrive…" : "", { on: !d.cut.length || d.cut[i], off: d.cut.length && !d.cut[i], p: { onpointerdown: (e) => { if (!e.button) T.part(k, i, e.shiftKey); }, oncontextmenu: (e) => { e.preventDefault(); T.part(k, i, true); } } })), ...d.stems.map((x, i) => pad(PART[x.k], "seule", null, { b: h("i.dot", { style: { "--c": PART[x.k] } }), off: true, p: { onpointerdown: (e) => { if (!e.button) T.part(k, i, true); } } }))] : [h("div.dj-split", h("p", d.uid ? "Voix, batterie, basse et mélodie, chacune sur son pad." : "Charge d’abord un morceau."), d.uid && h("button.btn.small", { disabled: !!run, onclick: () => splitDialog([d.uid]) }, run ? h("i.spin") : icon("stems"), run ? `Séparation… ${Math.round((S.split.pct || 0) * 100)} %` : "Séparer ce morceau"))]; }
    else if (m === "tons") P = TONES.map((n) => { const c = shiftKey(d.cam, n); return pad(c ? keyColor(c) : "var(--accent)", c || "", null, { b: n > 0 ? `+${n}` : String(n), on: d.semis === n, p: { onpointerdown: (e) => { if (!e.button) T.shift(k, n); }, "data-tip": n ? `${n} demi-ton${n > 1 ? "s" : ""} plus haut. Clic droit : plus bas` : "Tonalité d’origine", oncontextmenu: (e) => { e.preventDefault(); T.shift(k, n ? -n : 0); } } }); });
    else if (m === "sons") P = T.SOUNDS.map(([n, c], i) => pad(c, n, null, { p: { disabled: false, onpointerdown: (e) => { if (!e.button) T.sound(i); } } }));
    else P = T.HOLDS[m].map(([n], i) => { const b = pad(m === "effets" ? "#ffa01a" : "#c084fc", n, null); press(b, () => T.press(k, m, i, true), () => T.press(k, m, i, false)); return b; });
    fill(this.grid, P); this.grid.classList.toggle("one", m === "pistes" && !d.stems?.length); this.grid.dataset.m = m;
  }
  /* L'onde d'ensemble et ses repères. */
  draw() {
    const d = this.d; if (!this.ov.clientWidth) return; const [x, W, H, r] = sharp(this.cv); if (d.wave) using(this.T, () => drawWave(x, d.wave, W, H, { bar: Math.max(1, Math.round(r)), b: d.dur / d.wave.hop })); const pc = (s) => `${(s / (d.dur || 1)) * 100}%`;
    fill(this.marks, d.wave && d.cues.map((c) => h("i", { style: { left: pc(c.pos), "--c": c.color } }))); this.ovW = this.ov.clientWidth;
  }

  /* ---------------------------------------------------------------- l'onde qui défile, soixante fois par seconde */
  frame(t, slow) {
    const d = this.d, p = d.now(t), W = this.size || (this.size = this.wv.clientWidth); if (!this.H || slow) this.H = this.wv.clientHeight; if (!W) return;
    const r = devicePixelRatio || 1, sp = d.tempo; if (!this.zt || Math.abs(sp / this.zt - 1) > 0.004) { if (this.last === sp || !this.zt) { if (++this.same > 12 || !this.zt) this.zt = sp; } else this.same = 0; this.last = sp; }
    const pps = W / span / (this.zt || 1), k = (this.zt || 1) / sp; if (d.wave) { this.strip.use(d.wave, pps * r, Math.round(this.H * r), r, d.grid); this.strip.show(p - (span * sp) / 2, p + (span * sp) / 2); } this.strip.el.hidden = !d.wave; let x = -p * pps * k; if (!d.v) x = Math.round(x * r) / r; this.strip.el.style.transform = `translate3d(${x.toFixed(2)}px,0,0)${Math.abs(k - 1) > 1e-4 ? ` scaleX(${k.toFixed(5)})` : ""}`;
    const sig = `${pps}|${d.uid}|${d.job}|${d.loop ? 1 : 0}|${d.in}|${d.out}|${d.cues.length}|${this.sig}`; if (sig !== this.flagSig) { this.flagSig = sig; const px = (s) => `${(s * pps).toFixed(1)}px`; fill(this.flags, d.out > d.in && h("i.dj-lr" + (d.loop ? ".on" : ""), { style: { left: px(d.in), width: px(d.out - d.in) } }), d.cues.map((c) => h("i.dk-cue", { style: { left: px(c.pos), "--c": c.color } }, h("span", c.name)))); this.lp.style.cssText = d.out > d.in ? `left:${(d.in / d.dur) * 100}%;width:${((d.out - d.in) / d.dur) * 100}%` : "display:none"; this.lp.classList.toggle("on", d.loop); }
    const w = this.ovW || 0, f = clamp(p / (d.dur || 1), 0, 1); this.head.style.transform = `translateX(${(f * w).toFixed(1)}px)`; this.done.style.transform = `scaleX(${f.toFixed(4)})`; if (this.disc) this.disc.mark.style.transform = `rotate(${((p / 1.8) * 360) % 360}deg)`;
    const s = d.uid ? `${time(Math.max(0, d.dur - p))}|${time(p)}|${d.live.toFixed(2)}|${d.tempo.toFixed(4)}|${this.camSig}` : ""; if (s !== this.said) { this.said = s; this.left.textContent = d.uid ? "−" + time(Math.max(0, d.dur - p)) : "–"; this.at.textContent = d.uid ? time(p) : ""; this.bpm.textContent = d.live ? d.live.toFixed(d.held || Math.abs(d.tempo - 1) > 1e-4 ? 2 : 1).replace(".", DEC) : "–"; this.pct.textContent = d.uid ? pct(d.tempo - 1) : ""; this.left.parentNode.classList.toggle("end", d.playing && d.dur - p < 30); this.tf.sync(); this.keyText(); }
    const m = T.meter(this.k), q = Math.round(m * 15); if (q !== this.vuq && this.vu) { this.vuq = q; this.vu.style.transform = `scaleY(${1 - Math.min(15, q) / 15})`; } return d.v !== 0 || q > 0;
  }
  /* L'onde se tire à la main : c'est le disque. */
  scrub() { this.wv.addEventListener("pointerdown", (e) => { const d = this.d, k = this.k; if (e.button || !d.uid) return; let x = e.clientX; T.touch(k, true); this.wv.setPointerCapture(e.pointerId); this.wv.classList.add("grab"); const mv = (ev) => { const s = (-(ev.clientX - x) / this.size) * span * d.tempo; x = ev.clientX; T.order(k, "jog", s, false); }; this.wv.addEventListener("pointermove", mv); const up = () => { this.wv.removeEventListener("pointermove", mv); this.wv.classList.remove("grab"); T.touch(k, false); }; this.wv.addEventListener("pointerup", up, { once: true }); this.wv.addEventListener("pointercancel", up, { once: true }); }); this.wv.addEventListener("contextmenu", (e) => { e.preventDefault(); if (!this.d.uid) return; const r = this.wv.getBoundingClientRect(), at = this.d.now() + ((e.clientX - r.left) / r.width - 0.5) * span * this.d.tempo; menu({ getBoundingClientRect: () => ({ left: e.clientX, right: e.clientX, top: e.clientY, bottom: e.clientY, width: 0, height: 0 }) }, [{ title: `Repère à ${time(at)}` }, ...S.info.cueKinds.map((q) => ({ label: q.label, swatch: q.color, onclick: () => T.mark(this.k, "add", { kind: q.id, pos: at }) }))]); }); }
  /* Le plateau : dessus, on scratche ; au bord, on pousse ou on retient. */
  turn() {
    this.jog.addEventListener("pointerdown", (e) => {
      const d = this.d, k = this.k; if (e.button || !d.uid) return; e.preventDefault(); const r = this.jog.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2, top = Math.hypot(e.clientX - cx, e.clientY - cy) < r.width * 0.4, ang = (ev) => Math.atan2(ev.clientY - cy, ev.clientX - cx); let a = ang(e); if (top) T.touch(k, true); this.jog.setPointerCapture(e.pointerId); this.jog.classList.add("grab");
      const mv = (ev) => { const b = ang(ev); let x = b - a; if (x > Math.PI) x -= 2 * Math.PI; if (x < -Math.PI) x += 2 * Math.PI; a = b; T.jog(k, x / (2 * Math.PI), ev.shiftKey); }, up = () => { this.jog.removeEventListener("pointermove", mv); this.jog.classList.remove("grab"); if (top) T.touch(k, false); }; this.jog.addEventListener("pointermove", mv); this.jog.addEventListener("pointerup", up, { once: true }); this.jog.addEventListener("pointercancel", up, { once: true });
    });
  }
}
/* Un demi-ton de plus : sept heures plus loin sur la roue. */
export function shiftKey(cam, n) { const m = /^(\d+)([AB])$/.exec(cam || ""); return m ? `${((((+m[1] - 1 + 7 * n) % 12) + 12) % 12) + 1}${m[2]}` : ""; }
export const mode = (k, m) => T.setMode(k, m);

/* ------------------------------------------------------------------ la console */
function console_() {
  const ch = (k) => {
    const d = decks[k], v = V[k], kn = (key, label, tip, o = {}) => (v.knobs[key] = knob({ label, tip, get: () => d[key], set: (x) => T.knob(k, key, x), ...o })); v.vu = h("b"); v.knobs.vol = fader({ label: `Volume, platine ${T.no(k)}`, get: () => d.vol, set: (x) => T.knob(k, "vol", x) });
    v.knobs.pfl = h("button.dj-pfl", { "aria-label": `Casque, platine ${T.no(k)}`, "data-tip": "Écouter au casque", onclick: () => T.pfl(k) }, icon("phones"), String(T.no(k)));
    return h(`div.mx-ch.ch-${k}`, h("div.mx-kn", kn("trim", "Gain", "Gain"), kn("hi", "Aigu", "Aigus"), kn("mid", "Médium", "Médiums"), kn("low", "Grave", "Graves"), kn("fx", "Filtre", "Filtre : à gauche il coupe les aigus, à droite les graves", { cls: "col" })), h("div.mx-fd", v.knobs.pfl, h("div.mx-lv", v.knobs.vol, h("span.dj-vu", { "aria-hidden": "true" }, v.vu))));
  };
  el.cross = fader({ label: "Crossfader", axis: "x", reset: 0.5, get: () => desk.cross, set: (x) => T.cross(x) }); el.smart = h("button.dj-b.tog", { "data-tip": "Le crossfader échange aussi les basses, glisse d’un tempo à l’autre et finit en écho", onclick: () => T.setSmart(!desk.smart) }, "Smart");
  return h("section.dj-mx", { "aria-label": "Console" }, h("div.mx-two", ch("a"), h("div.mx-ma", { "aria-hidden": "true" }, (el.ml = h("span.dj-vu", h("b"))), (el.mr = h("span.dj-vu", h("b")))), ch("b")), h("div.mx-x", h("b", "1"), el.cross, h("b", "2"), el.smart));
}
/* La barre du haut : contrôleur, effet au temps, son. */
function bar() {
  if (!el.bar) return; const name = S.midi?.name || "";
  el.fx = { kind: h("button.dj-b.fxk", { "data-tip": "Choisir l’effet", onclick: (e) => menu(e.currentTarget, T.FX.map(([k, l]) => ({ label: l, checked: desk.fx.kind === k, onclick: () => T.fx({ kind: k }) }))) }), beats: h("b.mono"), level: knob({ label: "", tip: "Force de l’effet", mid: false, get: () => desk.fx.level, set: (x) => T.fx({ level: x }), cls: "tiny" }), a: h("button", { onclick: () => side("a") }, "1"), b: h("button", { onclick: () => side("b") }, "2"), on: h("button.dj-fxon", { "aria-label": "Effet", onclick: () => T.fx({ on: !desk.fx.on }) }, "FX") }; const side = (k) => { const o = k === "a" ? "b" : "a"; T.fx({ [k]: !desk.fx[k] || !desk.fx[o] }); };
  fill(el.bar, h("h1", "Platines"), h("button.dj-gear" + (name ? ".ok" : ""), { onclick: (e) => bus.emit("gear", e.currentTarget), "data-tip": name ? "Contrôleur branché" : "Brancher un contrôleur" }, h("i.led" + (name ? ".ok" : ".off")), icon("gearbox"), h("span", name || "Contrôleur")), h("span.grow"),
    h("div.dj-fx", el.fx.kind, h("button.key", { "aria-label": "Plus court", onclick: () => T.fxBeat(-1) }, icon("left")), el.fx.beats, h("button.key", { "aria-label": "Plus long", onclick: () => T.fxBeat(1) }, icon("right")), el.fx.level, h("div.dj-ab", el.fx.a, el.fx.b), el.fx.on), h("span.grow"),
    (el.rec = h("button.dj-rec", { "data-tip": "Enregistrer ce qui sort des platines, en MP3", onclick: (e) => (desk.tape ? reel(e.currentTarget) : act(() => T.record("start"))()) }, h("i"), h("span", "REC"))), h("button.ico", { "aria-label": "Mes sets", "data-tip": "Mes sets : ce que tu as joué, et tes mix enregistrés", onclick: () => bus.emit("goto", { page: "outils", arg: { view: "sets" } }) }, icon("clock")),
    h("button.btn.small.dj-sound", { onclick: (e) => sound(e.currentTarget) }, icon("phones"), h("span", "Son")), solo() ? h("button.ico", { "aria-label": "Ramener dans la fenêtre principale", "data-tip": "Ramener dans la fenêtre principale", onclick: () => bus.emit("attach") }, icon("dock")) : h("button.ico", { "aria-label": "Mettre dans une autre fenêtre", "data-tip": "Dans une autre fenêtre, pour un deuxième écran", onclick: () => bus.emit("detach") }, icon("undock")), h("button.ico", { "aria-label": "Réglages des platines", "data-tip": "Réglages des platines", onclick: (e) => settings(e.currentTarget) }, icon("gear"))); master("fx"); tape();
}
/* ------------------------------------------------------------------ enregistrer */
/* Le voyant REC et le temps qui passe. En attente : il clignote jusqu'au premier son. */
let tapeT = 0; const since = () => Math.max(0, (Date.now() - desk.tape.at) / 1000);
function tape() {
  clearTimeout(tapeT); const t = desk.tape, b = el.rec; if (!b) return; b.classList.toggle("on", !!t); b.classList.toggle("wait", !!t?.wait || !!t?.busy); b.setAttribute("aria-pressed", String(!!t)); b.lastChild.textContent = t && !t.wait ? time(since()) : "REC"; b.dataset.tip = tr(!t ? "Enregistrer ce qui sort des platines, en MP3" : t.wait ? "Prêt : ça commence au premier son" : "Enregistrement en cours");
  const r = $(".dj-reel"); if (r) { if (!t) $(".pop")?.remove(); else r.draw(); } if (t && !t.wait) tapeT = setTimeout(tape, 1000 - ((Date.now() - t.at) % 1000) + 15);
}
/* Le détail d'un enregistrement en cours : le temps, ce qui est déjà passé, et le bouton pour finir. */
function reel(a) {
  const big = h("b.mono"), sub = h("small"), rows = h("div.dj-reel-l"), box = h("div.dj-reel", h("div.dj-reel-t", h("i"), h("div.grow", big, sub)), rows, h("div.row", h("button.btn.small.ghost", { onclick: act(async () => { if (await confirm("Abandonner cet enregistrement ?", ["Le son enregistré est effacé. Les platines continuent."], "Abandonner", { danger: true })) await T.record("drop"); }) }, "Abandonner"), h("span.grow"), h("button.btn.primary", { onclick: act(async () => { closePopover(); const x = await T.record("stop"); if (x?.recs) done(x); }) }, icon("check"), "Terminer")));
  let n = -1; box.draw = () => { const t = desk.tape; if (!t) return; big.textContent = t.wait ? "0:00" : time(since()); sub.textContent = tr(t.wait ? "Prêt : ça commence au premier son" : `${Math.max(1, Math.round(since() * 0.0382))} Mo · MP3 320`); const L = desk.played.filter((p) => p.at && !t.wait && p.at + 20000 > t.at); if (L.length === n) return; n = L.length; fill(rows, n ? L.slice(-6).map((p) => { const k = track(p.uid); return h("div", h("span.mono.dim", time(Math.max(0, (p.at - t.at) / 1000))), h("span.ell", k ? `${k.artist} – ${k.title}` : "")); }) : h("p.dim", "La tracklist se remplit toute seule : un morceau y entre après 20 secondes.")); };
  box.draw(); popover(a, box, { align: "end", cls: "tr-pop" });
}
function master(k) {
  if (!k || k === "cross") el.cross?.sync(); if (!k || k === "smart") el.smart?.setAttribute("aria-pressed", String(desk.smart)); if ((!k || k === "fx") && el.fx) { const f = desk.fx; el.fx.kind.textContent = tr(T.FX.find(([x]) => x === f.kind)?.[1] || ""); el.fx.beats.textContent = T.beatName(f.beats); el.fx.level.sync(); el.fx.on.setAttribute("aria-pressed", String(f.on)); for (const s of IDS) el.fx[s].setAttribute("aria-pressed", String(f[s])); }
  if (!k || k === "colors") root?.classList.toggle("colors", desk.colors);
}
const slider = (label, hint, get, set, show) => { const out = h("b.mono", show(get())), i = h("input", { type: "range", min: 0, max: 1, step: 0.01, value: get(), "aria-label": label, oninput: () => { set(+i.value); out.textContent = show(+i.value); } }); return h("div.set-r", h("div.grow", h("b", label), hint && h("small", hint)), h("div.lp-sl", i, out)); };
/* Les sorties : où va le son, et où va le casque. */
const sound = act(async (a) => {
  await T.power(); T.wake(); const w = T.prefs().sortie || {}, box = h("div.dj-set");
  const draw = async () => {
    const list = await T.outputs(), pick = (cur, items, on) => h("button.input.select", { onclick: (e) => menu(e.currentTarget, items.map(([v, l]) => ({ label: l, checked: v === cur, onclick: async () => { await on(v); draw(); } })), { align: "end" }) }, items.find(([v]) => v === cur)?.[1] || items[0][1], icon("chev")), W = T.prefs().sortie || w;
    const cues = [["", desk.four ? "Prise casque du contrôleur" : "Pas de casque"], ...list.filter((d) => d.label !== desk.main).map((d) => [d.label, d.label]), ["split", "Câble en Y : enceintes à gauche, casque à droite"]];
    fill(box, h("div.set-r", h("div.grow", h("b", "Enceintes"), h("small", desk.gear ? `Branchées sur « ${desk.gear} »` : desk.main || "Sortie choisie dans Windows")), pick(W.main || "", [["", "Automatique"], ...list.map((d) => [d.label, d.label])], (v) => T.route({ main: v }))), h("div.set-r", h("div.grow", h("b", "Casque"), h("small", desk.four ? "Sorties 3 et 4 : la prise casque de ton contrôleur" : desk.cueOut === "split" ? "Avec un câble en Y" : desk.cueOut || "Pour préparer le morceau suivant sans que personne l’entende")), pick(W.cue || "", cues, (v) => T.route({ cue: v }))),
      !list.length && h("p.note", icon("info"), h("span", "Windows ne me donne pas encore le nom des sorties. ", h("button.link.small", { onclick: act(async () => { await T.names(); draw(); }) }, "Les afficher"))),
      S.midi?.four && !desk.four && !W.cue && h("p.note.warnc", icon("warn"), h("span", `Windows ne donne que deux sorties à ta « ${S.midi.name} », donc pas de son dans sa prise casque. Dans le panneau Son : clic droit dessus, « Configurer les haut-parleurs », choisis « Quadriphonique ».`, h("button.link.small", { onclick: act(() => api("window", { action: "sound" })) }, "Ouvrir le panneau Son"))),
      desk.cueOut && [slider("Mélange du casque", "À gauche, les platines écoutées. À droite, ce que tout le monde entend.", () => desk.mix, T.mix, (v) => (v < 0.02 ? "casque" : v > 0.98 ? "enceintes" : `${Math.round(v * 100)} %`)), slider("Volume du casque", "", () => desk.phones, T.phones, (v) => `${Math.round(v * 100)} %`), h("button.btn.small", { onclick: T.beep }, icon("phones"), "Trois bips dans le casque")], slider("Volume général", "", () => desk.master, T.master, (v) => `${Math.round(v * 100)} %`));
  };
  await draw(); popover(a || root, box, { align: "end", cls: "tr-pop" });
});
function settings(a) {
  const D = T.prefs, put = T.keep, row = (t, s, c) => h("div.set-r", h("div.grow", h("b", t), s && h("small", s)), c);
  popover(a, h("div.dj-set", row("Crossfader", { plein: "Les deux à fond au milieu", doux: "Fondu régulier", coupe: "Coupe net, pour scratcher" }[desk.curve], segmented([{ v: "plein", label: "Mix" }, { v: "doux", label: "Doux" }, { v: "coupe", label: "Coupe" }], desk.curve, T.curve, "small")), row("Même volume pour tous", "Le gain se règle tout seul au chargement", toggle(D().gain !== false, (v) => put({ gain: v }), "Même volume")), row("Sensibilité du bord des plateaux", "", segmented([{ v: 0.5, label: "Douce" }, { v: 1, label: "Normale" }, { v: 2, label: "Vive" }], D().jog || 1, (v) => put({ jog: +v }), "small")),
    row("Bouton Filtre enrichi", desk.colors ? T.PRESETS[desk.preset][0] : "Il ajoute un effet au filtre", h("div.row", toggle(desk.colors, (v) => T.colors(v), "Filtre enrichi"), h("button.btn.small", { onclick: (e) => menu(e.currentTarget, T.PRESETS.map(([n], i) => ({ label: n, checked: desk.preset === i, onclick: () => T.colors(true, i) })), { align: "end" }) }, "Choisir")))), { align: "end", cls: "tr-pop" });
}

/* ------------------------------------------------------------------ la liste */
/* Déjà passé dans ce set : la ligne s'efface un peu, pour ne pas le rejouer sans le vouloir. */
const been = (u) => desk.played.some((p) => p.uid === u);
function fillList(soft) {
  if (!list || (S.page !== "platines" && soft)) return; const seen = new Set(), f = matcher(search), ts = [...library(), ...all()].filter((t) => usable(t) && !seen.has(t.path) && seen.add(t.path) && f(t)); let ids = ts.map((t) => t.uid); if (good) { const has = new Set(ids); ids = good.filter((u) => has.has(u)); } if (unplayed) ids = ids.filter((u) => !been(u) || decks.a.uid === u || decks.b.uid === u);
  list.setItems(ids); el.count.textContent = tr(plural(ids.length, "morceau", "morceaux")); drawFits();
}
function drawFits() { fill(el.fits, IDS.map((k) => h("button.filter", { "aria-pressed": String(fits === k), disabled: !decks[k].uid, "data-tip": "Même famille de tonalités, tempo proche", onclick: () => setFits(fits === k ? "" : k) }, icon("wheel"), `Va avec la ${T.no(k)}`)), desk.played.length > 0 && h("button.filter", { "aria-pressed": String(unplayed), "data-tip": "Cache ce que tu as déjà joué dans ce set", onclick: () => { unplayed = !unplayed; fillList(); } }, icon("clock"), "Pas encore joués")); }
const setFits = act(async (k) => { fits = k; drawFits(); await askFits(); });
async function askFits() { if (!fits || !decks[fits].uid) { fits = ""; good = null; return fillList(); } const k = fits, r = await api("compatible", { uid: decks[k].uid, limit: 200 }, { quiet: true }).catch((e) => { toast(e.message, "info"); return null; }); if (fits !== k) return; const said = library().filter((t) => t.nt && t.uid !== decks[k].uid && cites(t.nt, decks[k].uid)).map((t) => t.uid); good = r ? [...new Set([...said, ...r.items.map((x) => x.uid)])] : null;          // (ceux que tu as notés passent devant)
  if (!r) fits = ""; list.sort = null; list.header(); fillList(); }

/* ------------------------------------------------------------------ chaque image */
function wake() { until = performance.now() + 900; if (!id && S.page === "platines") id = requestAnimationFrame(frame); }
let slowT = 0, last = 0, gone = false;
function frame(ts) {
  id = 0; if (S.page !== "platines" || !root.isConnected || gone) return; if (!lively() && ts - last < 30) { id = requestAnimationFrame(frame); return; } last = ts; const slow = ts - slowT > 700; if (slow) slowT = ts; let go = false; for (const k of IDS) if (V[k].frame(undefined, slow)) go = true; phase();
  desk.vu.forEach((v, i) => { const q = Math.round(T.scale(v) * 15), e = i ? el.mr : el.ml; if (e.q !== q) { e.q = q; e.firstChild.style.transform = `scaleY(${1 - q / 15})`; } }); el.ml.parentNode.classList.toggle("hot", desk.limit < 0.94);
  if (go || ts < until) id = requestAnimationFrame(frame);
}
/* Les platines sont parties dans leur fenêtre : ici, on garde la place. */
const solo = () => document.documentElement.classList.contains("solo");
bus.on("detached", (on) => { gone = on; if (!root) return; root.classList.toggle("gone", on); el.gone?.remove(); if (on) root.append((el.gone = h("div.dj-gone", icon("decks"), h("b", "Tes platines sont dans leur fenêtre"), h("p.dim", "Le contrôleur, le son et la bibliothèque restent reliés."), h("button.btn", { onclick: () => bus.emit("attach") }, icon("dock"), "Les ramener ici")))); else { for (const k of IDS) { V[k].size = 0; V[k].changed("load"); } fillList(); wake(); } });
/* Entre les deux ondes : les temps de l'une sont-ils sur ceux de l'autre ? */
function phase() {
  const { a, b } = decks, ok = a.grid && b.grid && a.uid && b.uid; el.phase.classList.toggle("off", !ok); if (!ok) return; const f = (d) => (d.now() - d.grid.pos) / d.beatLen + d.grid.beat - 1, r = Math.log2(a.live / b.live); let e = r > 0.5 ? f(b) - f(a) / 2 : f(b) - f(a) * (r < -0.5 ? 2 : 1); if (r > 0.5) e = 2 * e - Math.round(2 * e); else e -= Math.round(e); const ms = e * a.beatLen / a.tempo * 1000, k = Math.abs(ms) < 6 ? "good" : Math.abs(ms) < 25 ? "near" : "far"; el.phase.style.setProperty("--e", clamp(e * 2, -1, 1).toFixed(3)); if (el.phase.dataset.k !== k) el.phase.dataset.k = k;
}
bus.on("playing", () => { if (S.page === "platines") wake(); });
export { V, wake, sound, active as current };
