/* L'accueil : le morceau qui joue en affiche, ce qui t'attend, et les derniers arrivés. */
import { h, fill, icon, api, act, bus, plural, bpm, lively, raf, debounce, clamp, tr } from "../lib.js";
import { S, memo, library, all, track, styleColor } from "../store.js";
import { cover, platter, usable } from "../parts.js";
import { Titre } from "../titre.js";
import { cutTitle } from "../dessin.js";
import { P, play, toggle, step } from "../player.js";
import { beat } from "../temps.js";
import { waiting } from "../attend.js";
import { showing } from "../themes.js";

let root, els = {}, home = { fresh: [] }, shown = null, loop = 0, pulse = null;
export function mount(el) {
  root = el; const room = (r) => (els.stage?.clientHeight || 720) / r; els.ti = new Titre({ tall: (r) => clamp(room(r) * 0.42, 8, 40), big: (r) => clamp(room(r) * 0.3, 7, 26), most: 3 });          // l'affiche prend la place qu'il y a
  els.ver = h("p.af-ver"); els.who = h("button.af-who", { onclick: (e) => shown?.artist && !P.kind.startsWith("r") && bus.emit("artist-ask", { anchor: e.currentTarget, uid: shown.uid }) }); els.art = h("button.af-art", { "aria-label": "Lecture", onclick: go }); els.bpm = h("b"); els.key = h("b"); els.nrj = h("b");
  els.play = h("button.af-play", { onclick: go }, icon("play"), icon("pause")); els.next = h("button.btn.af-b.af-nx", { "aria-label": "Suivant", "data-tip": "Suivant", onclick: () => step(1) }, icon("next"), h("span", "Suivant")); els.radio = h("button.btn.af-b.af-rd", { "aria-label": "Radio", "data-tip": "Radio : ta musique s’enchaîne par ressemblance, sans s’arrêter", onclick: () => shown && bus.emit("radio-ask", { uid: shown.uid }) }, icon("radio"), h("span", "Radio")); els.deck = h("button.btn.af-b.af-dk", { "aria-label": "Platine 1", "data-tip": "Le mettre sur la platine 1", onclick: () => shown && bus.emit("goto", { page: "platines", arg: { uid: shown.uid, to: "a" } }) }, icon("decks"), h("span", "Platine 1")); els.start = h("button.btn.primary.af-b", { onclick: begin }, icon("folder"), "Commencer"); els.near = h("div.af-near");
  const fact = (b, t) => h("div", b, h("span", t));
  els.stage = h("section.af-l", { "aria-label": "Morceau en cours" }, els.ti.el, h("div.af-sub", els.who, els.ver), h("div.af-low", els.art, h("div.af-r", h("div.af-facts", (els.fb = fact(els.bpm, "BPM")), (els.fk = fact(els.key, "Tonalité")), (els.fn = fact(els.nrj, "Énergie"))), h("div.af-go", els.play, els.next, els.radio, els.deck, els.start), els.near)));
  els.wait = h("section.af-p"); els.list = h("section.af-p"); fill(root, h("div.af", els.stage, h("aside.af-side", els.wait, els.list)));
  let tall = 0; new ResizeObserver(() => { const y = els.stage.clientHeight; if (y && Math.abs(y - tall) > 6) { tall = y; els.ti.fit(); } }).observe(els.stage);
  for (const ev of ["playing", "library", "settings"]) bus.on(ev, soon); bus.on("tracks", (ids) => { if (shown && ids.has(shown.uid)) { shown = null; soon(); } lineup(); }); bus.on("playstate", state); bus.on("waiting", () => S.page === "accueil" && queue());
  const later = debounce(() => S.page === "accueil" && load(), 500); bus.on("library", later); bus.on("sets", later); bus.on("page", (p) => { if (p !== "accueil") halt(); });
}
const load = () => api("home", {}, { quiet: true }).then((d) => { home = d; memo.set("maison", { last: d.last, fresh: d.fresh }); soon(); lineup(); queue(); }).catch(() => {});
export function show() { home = { fresh: [], ...memo.get("maison", {}), ...home }; draw(); lineup(); queue(); load(); state(); }
export const lister = () => null;
const soon = raf(() => S.page === "accueil" && draw());

/* ------------------------------------------------------------------ l'affiche */
const pick = () => track(P.uid || P.twin) || (P.kind ? null : track(home.last) || track(home.fresh[0]) || all().find(usable) || library()[0] || null);
/* Première fois : rien à écouter, on commence par trier. */
const begin = () => bus.emit("goto", { page: "trier" });
function go() { if (!shown && !P.kind) return begin(); if (P.kind && (!shown || P.uid === shown.uid)) return toggle(); if (shown) play(shown.uid, { queue: line().map((t) => t.uid) }); }
function draw() {
  const t = pick(), none = !t && !P.kind, title = P.kind ? P.title : t ? t.title || t.file : "MusicSorter", [big, ver] = cutTitle(title), sig = `${t?.uid || P.id}|${title}|${t?.cv}|${t?.bpm}|${t?.cam}|${t?.energy}`; root.classList.toggle("vide", none); els.play.hidden = none; els.start.hidden = !none; if (sig === els.sig) return state(); els.sig = sig; const was = shown; shown = t;
  els.ti.set(big, !!was); els.ver.textContent = ver; els.who.textContent = P.kind ? P.artist : t ? t.artist || tr("Artiste inconnu") : tr("Ta musique, triée, rangée et mixée."); els.ver.hidden = !ver;
  fill(els.art, none ? platter("big", h("div.pt-in", icon("dl"))) : P.coverSrc && !t ? h("img", { src: P.coverSrc, alt: "" }) : cover(t, 25)); els.art.style.setProperty("--c", styleColor(t?.genre)); if (was !== t) fly(t);
  els.bpm.textContent = t?.bpm ? bpm(t.bpm) : "–"; els.key.textContent = t?.cam || "–"; els.nrj.textContent = t?.energy || "–"; els.fb.hidden = els.fk.hidden = els.fn.hidden = !t; els.next.hidden = els.deck.hidden = els.radio.hidden = !t; near(t); state(); lineup(); if (!P.kind && t) showing(t);
}
/* La pochette s'envole de la liste jusqu'à sa place ; sinon elle se pose. */
function fly(t) {
  if (!lively() || !t) return; const a = els.list.querySelector(`.ro[data-uid="${t.uid}"] .ro-art`)?.getBoundingClientRect(), b = els.art.getBoundingClientRect(), o = { duration: a?.width ? 760 : 620, easing: "cubic-bezier(.2,.9,.25,1)" }; if (!b.width) return; els.art.style.transformOrigin = "0 0";
  els.art.animate(a?.width ? [{ transform: `translate(${a.left - b.left}px, ${a.top - b.top}px) scale(${a.width / b.width})`, borderRadius: "5rem" }, { transform: "none" }] : [{ transform: "scale(.86) rotate(-4deg)" }, { transform: "none" }], o);
}
let turn = 0;
function near(t) {
  const my = ++turn; fill(els.near); if (!t?.bpm || !t.cam) return;
  api("compatible", { uid: t.uid, limit: 12 }, { quiet: true }).then(({ items }) => { if (my !== turn) return; const name = (x) => cutTitle(x.title || x.file)[0], had = new Set([name(t)]), L = items.map((x) => track(x.uid)).filter((x) => x && usable(x) && !had.has(name(x)) && had.add(name(x))).slice(0, 3); if (L.length) fill(els.near, h("p", "Se mixe bien avec"), h("div.chips", L.map((x) => h("button.btn.small", { "data-tip": x.artist ? `${x.artist} – ${x.title}` : x.title, onclick: () => play(x.uid, { queue: line().map((y) => y.uid) }) }, h("span.ell", name(x)))))); }).catch(() => {});
}

/* ------------------------------------------------------------------ ce qui bouge : les lettres et la pochette, au tempo */
function state() {
  if (!els.play) return; const on = P.playing && (!shown || P.uid === shown.uid || P.twin === shown.uid || !!P.parts); els.play.dataset.l = on ? "on" : ""; els.play.setAttribute("aria-label", tr(on ? "Pause" : "Lecture")); els.art.setAttribute("aria-label", tr(on ? "Pause" : "Lecture")); beats(on); if (on && S.page === "accueil" && lively() && !loop) loop = requestAnimationFrame(tick);
}
let last = 0;
function tick(now) {
  loop = 0; if (S.page !== "accueil" || document.hidden) return; if (now - last > 30) { last = now; const b = beat(P), on = P.playing; if (!els.ti.stretch(b ? b.n : P.pos * 2, on) && !on) return; if (pulse && b) { const at = ((((b.n % 1) + 1) % 1) * 60000) / b.bpm, d = Math.abs(pulse.currentTime - at); if (d > 45 && d < 60000 / b.bpm - 45) pulse.currentTime = at; } } loop = requestAnimationFrame(tick);
}
document.addEventListener("visibilitychange", () => !document.hidden && state());
function beats(on) {
  const b = on && lively() ? beat(P) : null, e = els.art.firstElementChild; if (!b || !e) { pulse?.cancel(); pulse = null; return; } const D = 60000 / b.bpm; if (pulse && pulse.effect.target === e && Math.abs(pulse.effect.getTiming().duration - D) < 1) return; pulse?.cancel();
  pulse = e.animate([{ transform: "scale(1.04)", easing: "cubic-bezier(.2,.8,.3,1)" }, { transform: "scale(1)", offset: 0.5 }, { transform: "scale(1)" }], { duration: D, iterations: Infinity });
}
function halt() { cancelAnimationFrame(loop); loop = 0; pulse?.cancel(); pulse = null; }

/* ------------------------------------------------------------------ les derniers arrivés */
const line = () => { const L = (home.fresh || []).map(track).filter((t) => t && usable(t)); return L.length ? L : all().filter(usable).slice(0, 12); };
let order = "";
const lineup = raf(() => {
  if (S.page !== "accueil") return; const L = line().slice(0, 9), sig = L.map((t) => [t.uid, t.title, t.artist, t.cv, t.bpm, t.cam].join()).join("|"); els.list.hidden = !L.length; if (!L.length) return;
  if (sig !== order) {
    order = sig; fill(els.list, h("header", h("h2", "Derniers arrivés"), h("button.link", { onclick: () => bus.emit("goto", { page: "biblio", arg: { view: "morceaux" } }) }, plural(library().length || all().length, "morceau", "morceaux"))),
      (els.rows = h("div.ros", (els.pill = h("i.ro-pill", { "aria-hidden": "true" })), L.map((t) => h("button.ro", { "data-uid": t.uid, onclick: () => (P.uid === t.uid ? toggle() : play(t.uid, { queue: L.map((x) => x.uid) })) }, h("span.ro-art", cover(t, 3)), h("span.ro-n", h("b", t.title || t.file), h("small", t.artist || "Artiste inconnu")), h("span.mono", t.bpm ? bpm(t.bpm) : "–"), h("span", t.cam || "–"))))));
    els.at = null;
  }
  const i = L.findIndex((t) => t.uid === P.uid); [...els.rows.children].slice(1).forEach((r, j) => r.setAttribute("aria-pressed", String(j === i))); els.pill.classList.toggle("on", i >= 0); if (i < 0 || i === els.at) { if (i < 0) els.at = null; return; }
  const y = `translateY(${els.rows.children[i + 1].offsetTop}px)`; if (els.at != null && lively()) els.pill.animate([{ transform: els.pill.style.transform }, { transform: y }], { duration: 480, easing: "cubic-bezier(.34,1.35,.5,1)" }); els.pill.style.transform = y; els.at = i;
});

/* ------------------------------------------------------------------ ce qui t'attend */
let asked = "";
function queue() {
  const L = waiting(home).slice(0, 4), sig = JSON.stringify(L.map((x) => [x.k, x.t, x.d])); els.wait.hidden = !L.length; if (sig === asked) return; asked = sig;
  fill(els.wait, h("header", h("h2", "Ce qui t’attend")), L.map((x, i) => h("button.wa", { "data-k": x.k, style: { "--i": i }, onclick: act(x.go) }, h("span.wa-i", x.covers?.length ? x.covers.slice(0, 3).map((c, j) => h("i", { style: { "--j": j } }, c)) : icon(x.ic)), h("span.wa-t", h("b", x.t), x.d && h("small", x.d)), icon("right"))));
}
