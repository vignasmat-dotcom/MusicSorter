/* L'atelier : réparer un morceau, ou lui fabriquer une intro et une outro pour le mixer. Le calcul se fait dans le moteur ; ici on écoute, on
   compare, et on garde ou pas. Le morceau d'origine ne change jamais avant « Garder ». */
import { h, fill, icon, api, act, bus, dialog, segmented, toggle, toast, time, num, clamp, raf, rem, animated, tr, DEC } from "./lib.js";
import { memo, track } from "./store.js";
import { fetchWave, drawBars, sharp, inverted, palette } from "./wave.js";
import { P, trial, listen, pause, resume, seek, close } from "./player.js";

const say = (x, n = 1) => x.toFixed(n).replace(".", DEC);
const mine = () => P.kind === "essai";
const art = (t) => (t?.cv ? `/cover/${t.uid}?s=256&v=${t.cv}` : "");

/* ------------------------------------------------------------------ une onde où l'on clique pour écouter */
export class Onde {
  constructor(go) {
    this.cv = h("canvas"); this.head = h("i.at-head"); this.tags = h("div.at-tags"); this.el = h("div.at-w", { role: "slider", tabindex: "0", "aria-label": "Position", onpointerdown: (e) => { if (e.button || !this.w) return; const r = this.el.getBoundingClientRect(); go(clamp((e.clientX - r.left) / r.width, 0, 1) * this.dur); },
      onkeydown: (e) => { if (["ArrowLeft", "ArrowRight"].includes(e.key) && mine()) { e.preventDefault(); seek(P.pos + (e.key === "ArrowRight" ? 5 : -5)); } } }, this.cv, this.tags, this.head);
    this.zones = []; this.dur = 1; new ResizeObserver(raf(() => this.paint())).observe(this.el); const off = bus.on("palette", () => (this.el.isConnected || !this.seen ? this.paint() : off())), run = () => { if (!this.el.isConnected && this.seen) return; this.seen ||= this.el.isConnected; this.tick(); requestAnimationFrame(run); }; requestAnimationFrame(run);
  }
  set(w, dur, zones = []) { const first = !this.w; Object.assign(this, { w, dur, zones }); this.paint(); fill(this.tags, zones.filter((z) => z.name).map((z) => h("span", { style: { "--n": ((z.to - z.from) / dur).toFixed(4) }, "data-hot": z.hot ? "1" : undefined }, z.name))); if (first && animated()) this.cv.animate([{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0 0 0)" }], { duration: 620, easing: "cubic-bezier(.2,.8,.2,1)" }); }
  paint() {
    if (!this.w || !this.cv.clientWidth) return; const [x, W, H, d] = sharp(this.cv);
    inverted(() => { const p = palette(); drawBars(x, this.w, W, H, d, { b: Math.min(this.w.n, this.dur / this.w.hop), step: (rem() * 6) / 16 }); x.globalCompositeOperation = "source-atop"; x.fillStyle = p.accent; for (const z of this.zones) if (z.hot) x.fillRect((z.from / this.dur) * W, 0, ((z.to - z.from) / this.dur) * W, H); x.globalCompositeOperation = "source-over"; });
  }
  tick() { const on = mine() && this.w; this.head.hidden = !on; if (on) this.head.style.transform = `translateX(${(clamp(P.pos / this.dur, 0, 1) * this.el.clientWidth).toFixed(1)}px)`; }
}
/* Un bouton qui lance l'essai à un endroit, et le met en pause si c'est lui qui joue. */
const listenBtn = (label, at, go) => h("button.btn.at-go", { onclick: () => go(at) }, icon("play"), label);
/* Ce que le moteur raconte sur ce morceau, tant que la fenêtre est ouverte. */
function follow(d, uid, tool, on) {
  const off = [bus.on("atelier", (e) => { if (e.uid === uid && e.tool === tool) on(e); }), bus.on("playstate", () => on({ play: true })), bus.on("playing", () => on({ play: true }))];
  d.el.addEventListener("close", () => { for (const f of off) f(); if (mine()) close(); api("bench.close", {}, { quiet: true }).catch(() => {}); }, { once: true });
}
/* Fini : la fenêtre est peut-être déjà fermée, on le dit en bas de l'écran. */
bus.on("atelier", (e) => { if (e.kept) toast(e.tool === "repair" ? "La version réparée a pris sa place" : "Ta version longue est prête", "ok", { action: () => bus.emit("inspect", { uid: e.kept }), label: "Voir", ms: 9000 }); else if (e.wrong && !document.querySelector(".at-dlg")) toast(e.wrong, "error"); });
const waiting = (text, p) => h("div.at-wait", h("i.scan.big"), h("p", text), p != null && h("i.at-bar", { style: { "--p": p } }));

/* ------------------------------------------------------------------ extended maison */
const BEATS = [{ v: 0, label: "Aucune" }, { v: 16, label: "16" }, { v: 32, label: "32" }, { v: 64, label: "64" }];
export const extended = act(async (uid) => {
  const t = track(uid); if (!t) return; let plan = null, cur = null, work = "J’écoute ses mesures une par une…", wrong = "", saving = false, play = null, step = null; const keep = memo.get("extended", {}), ask = { intro: 32, outro: 32, loop: 0, swell: keep.swell ?? true };
  const wave = new Onde((s) => hear(s)), box = h("div.at-x"), ctl = h("div.stack"), d = dialog({ title: "Extended maison", sub: `${t.artist || tr("Artiste inconnu")} – ${t.title || t.file}`, cls: "at-dlg", body: h("div.stack.gapy", box, ctl) });
  const info = await api("extended", { uid }).catch((e) => { d.close(); throw e; }); const name = h("input", { value: info.title, maxlength: "200", spellcheck: "false", "aria-label": "Son nom" });
  const src = () => ({ id: cur.id, src: `/essai/${cur.id}.wav`, wave: `/onde/essai/${cur.id}`, dur: cur.dur, title: name.value, artist: t.artist, cover: art(t), cues: [cur.start > 0.1 && { kind: "rb", pos: cur.start, name: "Départ", color: "#8b8bff" }, cur.outro && { kind: "rb", pos: cur.outro, name: "Outro", color: "#8b8bff" }].filter(Boolean) });
  const hear = (at) => { if (cur) trial({ ...src(), at }); }, beat = () => 60 / plan.bpm;
  const again = (at) => { if (mine() && P.id === cur?.id && P.playing && Math.abs(P.pos - at) < 20) return pause(); hear(at); };
  const make = act(async () => { if (!ask.intro && !ask.outro) return; work = "Je fabrique la nouvelle version…"; step = null; draw(); await api("extended.make", { uid, intro: ask.intro, outro: ask.outro, loop: ask.loop, swell: ask.swell }); });
  const change = (k) => (v) => { ask[k] = k === "swell" ? v : +v; if (k === "swell") memo.set("extended", { swell: v }); if (!ask.intro && !ask.outro) { ask[k === "intro" ? "outro" : "intro"] = 32; rows(); } make(); };
  const row = (label, hint, c) => h("div.set-r", h("div.grow", h("b", label), hint && h("small", hint)), c);
  function rows() {
    if (!plan || wrong) return void fill(ctl); const has = (n, end) => (n >= 32 ? `Il en a déjà une de ${n} temps.` : n >= 16 ? `Il en a déjà une petite, de ${n} temps.` : end ? "Des temps de batterie pour en sortir." : "Des temps de batterie pour le caler.");
    fill(ctl, h("div.set-box", row("Intro", has(plan.intro), segmented(BEATS, ask.intro, change("intro"), "small")), row("Outro", has(plan.outro, true), segmented(BEATS, ask.outro, change("outro"), "small")),
      row("Sa batterie", cur ? `${tr(`Prise aux mesures ${cur.from} à ${cur.to}.`)} ${tr(cur.true ? "C’est sa vraie piste, séparée du reste." : "Isolée au mieux : tends l’oreille.")}` : "", h("div.row", cur && !cur.true && !info.stems && !info.ready && info.split && h("button.btn.small", { "data-tip": "Sépare d’abord sa batterie du reste : je m’en servirai ici.", onclick: () => { d.close(); bus.emit("split-ask", { uids: [uid] }); } }, icon("stems"), "Plus net encore"), plan.n > 1 && h("button.btn.small", { onclick: () => { ask.loop = ((cur?.loop ?? ask.loop) + 1) % plan.n; make(); } }, icon("loop"), "Un autre passage"))),
      row("Montée avant le départ", "Son début à l’envers, pendant la dernière mesure de l’intro.", toggle(ask.swell, change("swell"), "Montée avant le départ")), row("Son nom", "", h("label.field.at-name", name))));
  }
  function draw() {
    const on = mine() && P.id === cur?.id && P.playing;
    if (wrong) fill(box, h("div.nothing", icon("warn"), h("p", wrong))); else if (!cur) fill(box, waiting(step?.text || work, step?.p));
    else fill(box, wave.el, h("div.at-row", h("b.mono", `${time(plan.dur)} → ${time(cur.dur)}`), h("span.grow"), work && h("span.dim.at-busy", h("i.spin"), step?.p != null ? `${tr(step.text || work)} ${Math.round(step.p * 100)} %` : step?.text || work), on ? h("button.btn.at-go", { onclick: () => pause() }, icon("pause"), "Pause") : [cur.start > 0.1 && listenBtn("L’arrivée du morceau", cur.start - 16 * beat(), again), cur.outro > 0 && listenBtn("La sortie", cur.outro - 16 * beat(), again)]));
    d.setActions(wrong ? [{ label: "Fermer" }] : [{ label: "Annuler", disabled: saving }, { label: saving ? "J’enregistre…" : t.lib ? "Ajouter à ma bibliothèque" : "Ajouter à la liste", icon: "check", primary: true, disabled: !cur || !!work || saving, stay: true, onclick: act(async () => { if (mine()) pause(); saving = true; draw(); try { await api("extended.keep", { uid, title: name.value }); } catch (e) { saving = false; draw(); throw e; } }) }]);
  }
  follow(d, uid, "extended", async (e) => {
    if (e.play) return cur && draw(); if (e.wrong) { if (cur) { saving = false; work = ""; toast(e.wrong, "error"); return draw(); } wrong = e.wrong; work = ""; draw(); return rows(); }
    if (e.plan) { plan = e.plan; for (const k of ["intro", "outro"]) if (plan[k] >= 32) ask[k] = 0; if (!ask.intro && !ask.outro) ask.outro = ask.intro = 32; rows(); return make(); }
    if (e.step || e.p != null) { step = { text: e.step || step?.text, p: e.p ?? step?.p }; return draw(); }
    if (e.kept) return d.close(); if (!e.trial) return; const was = cur, w = await fetchWave(`/onde/essai/${e.trial.id}`); cur = e.trial; work = ""; step = null; ask.loop = cur.loop;
    if (w) wave.set(w, cur.dur, [cur.start > 0.1 && { from: 0, to: cur.start, name: `Intro ${cur.intro}`, hot: true }, { from: cur.start, to: cur.outro || cur.dur, name: "Ton morceau" }, cur.outro && { from: cur.outro, to: cur.dur, name: `Outro ${cur.end}`, hot: true }].filter(Boolean));
    if (was && mine() && P.id === was.id) { const at = clamp(P.pos - was.start + cur.start, 0, cur.dur - 1), on = P.playing; trial({ ...src(), at }); if (!on) pause(); } draw(); rows();
  });
  draw(); rows();
});

/* ------------------------------------------------------------------ réparer */
const MIX = { avant: [1, 0], apres: [0, 1], ote: [1.7, -1.7] };
export const repair = act(async (uid, want = {}) => {
  const t = track(uid); if (!t) return; let found = null, peak = 0, flip = false, cur = null, work = "J’écoute tout le morceau, point par point…", p = null, wrong = "", saving = false, ear = "apres"; const ask = { clics: null, coupe: false, cote: false, mono: false, decalage: false };
  const wave = new Onde((s) => hear(s)), box = h("div.at-x"), list = h("div.stack"), d = dialog({ title: "Réparer", sub: `${t.artist || tr("Artiste inconnu")} – ${t.title || t.file}`, cls: "at-dlg", body: h("div.stack.gapy", box, list) });
  const info = await api("repair", { uid }).catch((e) => { d.close(); throw e; }), of = (k) => found.find((x) => x.k === k) || {}, any = () => ask.clics != null || ask.coupe || ask.cote || ask.mono || ask.decalage;
  const hear = (at = 0) => { if (cur) trial({ id: cur.id, src: `/essai/${cur.id}.wav`, wave: `/onde/essai/${cur.id}`, dur: cur.dur, title: t.title || t.file, artist: t.artist, cover: art(t), at }, MIX[ear]); };
  const make = act(async () => { work = "Je répare une copie…"; p = 0; if (mine()) pause(); draw(); await api("repair.make", { uid, what: ask }); });
  const SAY = {
    coupe: ["Crêtes coupées", (v, on) => (on ? `${num(v)} par seconde : le son a été poussé trop fort, et il sature. Je redessine ce qui manque.` : "Aucune : il ne sature pas.")],
    clics: ["Craquements", (v, on) => (on ? `Environ ${num(v)} par minute, comme sur un vieux vinyle.` : v > 0 ? "Presque rien. Tu peux essayer quand même." : "Je n’en entends pas. Tu peux essayer quand même.")],
    mono: ["Basses en mono", (v, on) => (on ? `${tr(flip ? "Un côté est à l’envers." : "Elles sont trop larges.")} ${tr(`Sur un gros système, elles perdraient ${say(v)} dB.`)}` : "Elles gardent leur force sur un gros système.")],
    cote: ["Équilibre", (v, on) => (on ? `${tr(v > 0 ? "La gauche est plus forte" : "La droite est plus forte")} ${tr(`de ${say(Math.abs(v))} dB.`)}` : "Bien centré.")],
    decalage: ["Onde décalée", (v, on) => (on ? "Elle n’est pas centrée sur zéro : on perd un peu de volume pour rien." : "Bien centrée.")],
  };
  function rows() {
    if (!found || wrong) return void fill(list); const shown = ["coupe", "clics", "mono", "cote", "decalage"].filter((k) => of(k).on || k === "clics"), fine = ["coupe", "mono", "cote"].filter((k) => !of(k).on);
    const line = (k) => { const x = of(k), on = k === "clics" ? ask.clics != null : ask[k]; return h("div.set-r.at-r", { "data-on": x.on ? "1" : undefined }, icon(x.on ? "warn" : "check"), h("div.grow", h("b", SAY[k][0]), h("small", SAY[k][1](x.v, x.on))), k === "clics" && on && segmented([{ v: 0, label: "Doux" }, { v: 1, label: "Normal" }, { v: 2, label: "Fort" }], ask.clics, (v) => { ask.clics = +v; redo(); }, "small"), toggle(on, (v) => { if (k === "clics") ask.clics = v ? 1 : null; else ask[k] = v; redo(); }, SAY[k][0])); };
    fill(list, h("div.set-box", shown.map(line)), fine.length > 0 && h("p.at-fine", icon("check"), h("span", `${tr("Le reste va bien :")} ${fine.map((k) => tr({ coupe: "pas de saturation", mono: "basses en mono", cote: "équilibre" }[k])).join(", ")}.`)), !info.keep && h("p.hint", "Range d’abord ce morceau dans ta bibliothèque pour garder sa version réparée."));
  }
  const redo = () => { cur = cur && { ...cur, old: true }; rows(); draw(); };
  function draw() {
    const on = mine() && P.playing, good = found && !found.some((x) => x.on);
    if (wrong) fill(box, h("div.nothing", icon("warn"), h("p", wrong))); else if (work && (!cur || p != null)) fill(box, waiting(work, p));
    else if (!cur) fill(box, h("div.at-say", h("b", good ? "Il va bien." : "Voilà ce que j’ai trouvé."), h("p", good ? "Je n’entends rien à réparer." : "Choisis ce que je dois réparer. Je travaille sur une copie, et tu compares avant de garder.")));
    else fill(box, h("div.at-row", segmented([{ v: "avant", label: "Avant" }, { v: "apres", label: "Après" }, { v: "ote", label: "Ce qui a changé" }], ear, (v) => { ear = v; if (mine()) listen(MIX[v]); if (!P.playing || !mine()) hear(mine() ? P.pos : 0); }), h("span.grow"), h("button.btn.at-go", { onclick: () => (on ? pause() : mine() ? resume() : hear(cur.dur * 0.3)) }, icon(on ? "pause" : "play"), on ? "Pause" : "Écouter")), wave.el,
      h("p.hint", [cur.coupe > 0 && `${num(cur.coupe)} crêtes redessinées.`, cur.clics > 0 && `${num(cur.clics)} craquements enlevés.`, "Les deux sont au même volume, pour comparer juste.", cur.gain < -0.5 && `La copie est ${say(-cur.gain)} dB moins forte : ses crêtes ont besoin de place.`].filter(Boolean).map(tr).join(" ")));
    const fixing = !cur || cur.old; d.setActions(wrong ? [{ label: "Fermer" }] : [{ label: "Fermer", disabled: saving }, fixing ? { label: cur ? "Réparer à nouveau" : "Réparer", icon: "bolt", primary: true, stay: true, disabled: !found || !!work || !any(), onclick: make } : { label: saving ? "J’enregistre…" : "Garder la version réparée", icon: "check", primary: true, stay: true, disabled: !info.keep || saving || !!work, onclick: act(async () => { if (mine()) pause(); saving = true; draw(); try { await api("repair.keep", { uid }); } catch (e) { saving = false; draw(); throw e; } }) }]);
  }
  follow(d, uid, "repair", async (e) => {
    if (e.play) return cur && !work && draw(); if (e.wrong) { saving = false; work = ""; p = null; if (found) toast(e.wrong, "error"); else wrong = e.wrong; return draw(); }
    if (e.found) { found = e.found; ({ peak, flip } = e); work = ""; for (const x of found) if (x.on || want[x.k]) ask[x.k] = x.k === "clics" ? 1 : true; rows(); return draw(); }
    if (e.p != null) { p = e.p; const b = box.querySelector(".at-bar"); return b ? b.style.setProperty("--p", p) : draw(); } if (e.kept) return d.close(); if (!e.trial) return;
    const w = await fetchWave(`/onde/essai/${e.trial.id}`); cur = e.trial; work = ""; p = null; ear = "apres"; draw(); if (w) wave.set(w, cur.dur); hear(Math.min(cur.dur * 0.3, 60));
  });
  void peak; draw(); rows();
});
bus.on("extended-ask", ({ uid }) => extended(uid)); bus.on("repair-ask", ({ uid, want }) => repair(uid, want));
