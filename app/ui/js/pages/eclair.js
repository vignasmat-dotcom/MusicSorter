/* « Tri éclair » : un drop, une touche. Tu gardes, tu mets de côté ou tu changes de style ; aucun fichier n'est archivé avant la fin. */
import { $, h, fill, icon, api, act, bus, num, plural, time, hours, clamp, animated, toast, choices, cmpText, EASE, tr, lang } from "../lib.js";
import { S, all, library, track, styleColor, unsure, byStyle } from "../store.js";
import { cover, keyPill, energy, stars, styleTag, styleItems, pickStyle, usable } from "../parts.js";
import { loadWave, drawWave, sharp } from "../wave.js";
import { P, play, resume, toggle, seek, close } from "../player.js";

let head = () => {}, body = null, run = null, off = [], el = {}, turn = 0, flying = 0, said = Promise.resolve(); const Q = new Map();
const MONTH = 30 * 86400000, CODES = ["KeyQ", "KeyW", "KeyE", "KeyR", "KeyT", "KeyY", "KeyU", "KeyI", "KeyO", "KeyP"]; let letters = lang === "en" ? "QWERTYUIOP" : "AZERTYUIOP";
navigator.keyboard?.getLayoutMap?.().then((m) => { const s = CODES.map((c) => (m.get(c) || "").toUpperCase()).join(""); if (s.length === 10) letters = s; }).catch(() => {});
const SRC = [
  ["todo", "sort", "À trier", "Ce qui attend dans « Trier ».", () => all().filter((t) => usable(t) && ["ready", "dup", "same"].includes(t.st) && !t.excl && !t.away)],
  ["new", "spark", "Les derniers arrivés", "Rangés ces trente derniers jours.", () => library().filter((t) => t.added && Date.now() - Date.parse(t.added) < MONTH)],
  ["sleep", "sleep", "Jamais écoutés", "Ce qui dort dans ta bibliothèque.", () => library().filter((t) => !t.pl && !t.lp)],
  ["doubt", "eye", "Styles pas sûrs", "Une touche, et c’est réglé.", () => library().filter(unsure)],
  ["all", "crates", "Toute ta bibliothèque", "Style par style, du plus lent au plus rapide.", library],
];
const left = (L) => L.filter((t) => !Q.has(t.uid)), aside = () => library().filter((t) => Q.get(t.uid) === "x");

/* ------------------------------------------------------------------ l'accueil */
export async function eclair(hd, bd, arg) {
  head = hd; body = bd; if (!off.length) { off = [bus.on("page", (p) => { if (p !== "outils") leave(); }), bus.on("time", tick), bus.on("playstate", lights), bus.on("tracks", (ids) => { const u = run?.L[run.i]; if (u && ids.has(u)) dress(track(u)); })]; addEventListener("keydown", keys, true); }
  const { seen } = await api("flash", {}, { quiet: true }).catch(() => ({ seen: {} })); Q.clear(); for (const [u, v] of Object.entries(seen)) Q.set(+u, v); if (!body?.isConnected) return; const uids = Array.isArray(arg?.uids) ? arg.uids : null; uids?.length ? start(uids.map(track).filter(usable), "Ta sélection", true) : arg?.src ? begin(arg.src) : home();
}
export function leave() { stop(); for (const f of off) f(); off = []; removeEventListener("keydown", keys, true); }
const begin = (k) => { const s = SRC.find(([x]) => x === k); if (s) start(s[4](), s[2]); };
function home() {
  stop(); head("Tri éclair", "Un drop, une touche : tu gardes, tu mets de côté ou tu changes de style."); const X = aside(), card = ([k, ic, name, text, list]) => { const L = list(), n = left(L).length; return h("button.tool", { disabled: !L.length, "data-k": k, onclick: () => start(L, name) }, h("span.tool-i", icon(ic)), h("span.grow", h("b", name), h("small", text)), h("span.qs-n", h("b.mono", num(n)), h("small", !L.length ? "rien ici" : n ? "à voir" : "tout est vu"))); };
  fill(body, X.length > 0 && waiting(X), h("div.tools.qs-src", SRC.map(card), h("button.tool", { disabled: !library().length, onclick: (e) => choices(e.currentTarget, styleItems().filter((s) => s.hint), (g) => start(library().filter((t) => t.genre === g), g), { placeholder: "Quel style ?" }) }, h("span.tool-i", icon("tag")), h("span.grow", h("b", "Un style"), h("small", "Choisis lequel.")), icon("right", "go-i"))),
    h("div.qs-help", [["→", "garder"], ["←", "mettre de côté"], ["↑", "coup de cœur (cinq étoiles)"], ["↓", "plus tard"], [`${letters[0]} ${letters[1]} ${letters[2]}…`, "changer le style"], ["⌫", "revenir en arrière"]].map(([k, t]) => h("span", h("kbd", k), t))));
}
/* Ce que tu as mis de côté attend ici : rien ne part dans « _Archives » sans ce bouton. */
function waiting(X, end) {
  const keep = (t) => { Q.set(t.uid, "g"); api("flash.say", { uid: t.uid, v: "g" }).catch(() => {}); end ? finish(end) : home(); };
  return h("section.qs-wait", h("div.qs-wh", icon("archive"), h("div.grow", h("b", `${plural(X.length, "morceau mis", "morceaux mis")} de côté`), h("small", X.length > 1 ? "Ils vont dans le dossier « _Archives » de ta bibliothèque. Rien n’est effacé, et ça s’annule." : "Il va dans le dossier « _Archives » de ta bibliothèque. Rien n’est effacé, et ça s’annule.")), h("button.btn.primary", { onclick: act(async () => { close(); await said; const r = await api("flash.apply", { uids: X.map((t) => t.uid) }); for (const t of X) Q.delete(t.uid); toast(plural(r.n, "morceau archivé", "morceaux archivés"), "ok", { action: act(async () => { const { items } = await api("history"), l = items.find((x) => x.undoable && x.kind === "archiver"); if (l) await api("undo", { id: l.id }); }), label: "Annuler" }); home(); }) }, icon("archive"), X.length > 1 ? "Les archiver" : "L’archiver")),
    h("div.qs-wl", X.slice(0, 60).map((t) => h("div.qs-w", h("button.res-art", { "aria-label": "Écouter", onclick: () => play(t.uid, { at: t.dur * 0.35, queue: X.map((x) => x.uid) }) }, cover(t, 2.5), h("span.pl", icon("play"))), h("div.names", h("b", t.title || t.file), h("small", t.artist)), h("button.btn.small.ghost", { onclick: () => keep(t) }, "Garder finalement")))));
}

/* ------------------------------------------------------------------ c'est parti */
function start(L, name, every = false) {
  const f = byStyle(), pool = every ? L : left(L).length ? left(L) : L; if (!pool.length) return toast("Rien à trier ici.", "info"); const sorted = name === "Les derniers arrivés" ? [...pool].sort((a, b) => cmpText(b.added, a.added)) : [...pool].sort((a, b) => f(a.genre || "~", b.genre || "~") || a.bpm - b.bpm);
  const mine = new Set(styleItems().filter((x) => x.hint && x.v !== S.settings.unknown_genre).slice(0, 10).map((x) => x.v)); run = { L: sorted.map((t) => t.uid), i: 0, name, t0: Date.now(), done: [], cues: [], styles: [...mine].slice(0, 10) };
  el = { bar: h("i"), n: h("b.mono"), pace: h("small.dim"), stage: h("div.qs-stage"), back: h("button.btn.small.ghost", { onclick: back }, icon("undo"), "Revenir"), keys: h("div.qs-keys", run.styles.map((g, i) => h("button.qs-k", { style: { "--c": styleColor(g) }, "data-g": g, onclick: () => decide("g", g) }, h("kbd", letters[i]), h("span.ell", g))), h("button.qs-k.other", { onclick: (e) => { const t = track(run.L[run.i]); pickStyle(e.currentTarget, t?.genre, (g) => decide("g", g), t?.heard); } }, icon("dots"), h("span", "Autre style"))) };
  head(tr("Tri éclair"), name, h("button.btn.small", { onclick: () => finish() }, icon("check"), "Terminer"));
  fill(body, h("div.qs", h("div.qs-top", h("div.qs-bar", el.bar), el.n, el.pace, h("span.grow"), el.back), el.stage, h("div.qs-do", btn("x", "archive", "Mettre de côté", "←"), btn("skip", "clock", "Plus tard", "↓"), btn("play", "pause", "Pause", "Espace", () => toggle()), btn("love", "heart", "Coup de cœur", "↑"), btn("g", "check", "Garder", "→")), el.keys)); deal(1);
}
const btn = (k, ic, label, key, f) => (el["b_" + k] = h(`button.qs-b.${k}`, { onclick: f || (() => decide(k)) }, h("i", icon(ic)), h("span", label), h("kbd", key)));
const stop = () => { if (!run) return; run = null; turn++; if (P.kind === "track") close(); };

/* La carte d'un morceau. */
function card(t) {
  const c = h("article.qs-card", { "data-u": t.uid }), cv = h("canvas"), hd = h("i.qs-hd"), wv = h("div.qs-wv", { onpointerdown: (e) => { if (e.button) return; e.stopPropagation(); const r = wv.getBoundingClientRect(), go = (ev) => { seek(clamp((ev.clientX - r.left) / r.width, 0, 1) * (P.dur || t.dur)); resume(); }; go(e); } }, cv, h("div.qs-cu"), hd); c.wv = wv; c.cv = cv; c.hd = hd; c.style.setProperty("--c", styleColor(t.genre));
  c.meta = h("div.qs-m"); c.append(h("div.qs-art", cover(t, 15)), h("div.qs-t", h("h2", t.title || t.file), h("p", t.artist || ""), c.meta), wv, h("b.qs-stamp.yes", { "aria-hidden": "true" }, "Gardé"), h("b.qs-stamp.no", { "aria-hidden": "true" }, "De côté")); facts(c, t); drag(c); return c;
}
const facts = (c, t) => fill(c.meta, styleTag(t.genre), h("span.mono", t.bpm ? `${Math.round(t.bpm)} BPM` : ""), keyPill(t.cam, t.key, t), energy(t.energy), h("span.mono.dim", time(t.dur)), stars(t.rating, (n) => api("mark", { uids: [t.uid], rating: n }).catch(() => {})), ["gonflée", "abîmée"].includes(t.q) && h("span.warnc.small", icon("warn"), t.q === "gonflée" ? "fausse qualité" : "fichier abîmé"), t.heard?.[0]?.[0] && t.heard[0][0] !== t.genre && h("button.link.small", { onclick: () => decide("g", t.heard[0][0]) }, `plutôt ${t.heard[0][0]} ?`));
function dress(t) { const c = el.card; if (c && t && +c.dataset.u === t.uid) { facts(c, t); c.style.setProperty("--c", styleColor(t.genre)); lit(t); } }
const lit = (t) => { for (const b of el.keys.children) b.classList.toggle("on", b.dataset.g === t.genre); };
/* Le morceau suivant : sa carte arrive, son drop part. */
async function deal(from, before) {
  const r = run; if (!r) return; while (r.i < r.L.length && !track(r.L[r.i])) r.i++; const u = r.L[r.i], t = track(u); if (!t) return finish(); const my = ++turn, c = (el.card = card(t)); el.stage.prepend(c); paint(c, t); lit(t);
  if (animated()) c.animate(from < 0 ? [{ transform: "translateX(-70%) rotate(-8deg)", opacity: 0 }, { transform: "none", opacity: 1 }] : [{ transform: "scale(.94) translateY(1.25rem)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 240, easing: EASE });
  const n = r.done.filter((d) => d.v !== "skip").length, s = n ? (Date.now() - r.t0) / 1000 / n : 0; el.bar.style.transform = `scaleX(${r.i / r.L.length})`; el.n.textContent = `${num(r.i + 1)} / ${num(r.L.length)}`; el.pace.textContent = n > 2 ? tr(`${Math.round(s)} s par morceau · encore ${hours(Math.max(60, s * (r.L.length - r.i)))}`) : ""; el.back.disabled = !r.done.length;
  await before; const d = await (r.soon?.u === u ? r.soon.p : api("detail", { uid: u }, { quiet: true }).catch(() => null)); if (my !== turn) return; r.cues = (d?.cues || []).filter((x) => x.kind !== "grid"); const at = r.cues.find((x) => x.kind === "drop")?.pos; play(u, { at: Math.max(0, at != null ? at - 2 : t.dur * 0.35), queue: [u] }); cues(c, t);
  const v = r.L[r.i + 1]; if (v && track(v)) { r.soon = { u: v, p: api("detail", { uid: v }, { quiet: true }).catch(() => null) }; loadWave(v, track(v).cv).catch(() => {}); }
}
async function paint(c, t) { const w = await loadWave(t.uid, t.cv).catch(() => null); if (!w || !c.isConnected) return; const [x, W, H, d] = sharp(c.cv); drawWave(x, w, W, H, { bar: Math.max(1, Math.round(d * 1.5)), b: t.dur / w.hop }); }
const cues = (c, t) => fill($(".qs-cu", c), run.cues.map((q) => h("button", { style: { left: `${(q.pos / (t.dur || 1)) * 100}%`, "--c": q.color }, "data-tip": `${q.name} · ${time(q.pos)}`, "aria-label": q.name, onpointerdown: (e) => { e.stopPropagation(); seek(q.pos); resume(); } })));
const tick = (pos) => { const c = el.card; if (run && c && P.uid === +c.dataset.u) c.hd.style.left = `${clamp(pos / (P.dur || 1), 0, 1) * 100}%`; };
const lights = () => { if (run && el.b_play) { const on = P.playing; fill(el.b_play.firstChild, icon(on ? "pause" : "play")); el.b_play.children[1].textContent = tr(on ? "Pause" : "Lecture"); } };

/* ------------------------------------------------------------------ décider */
function decide(k, genre) {
  const r = run, u = r?.L[r.i], t = track(u); if (!t || !el.card) return; const v = k === "love" ? "g" : k, was = { uid: u, v: k, genre: t.genre, rating: t.rating, to: genre && genre !== t.genre ? genre : "" }; r.done.push(was);
  if (v !== "skip") Q.set(u, v); away(el.card, k, was.to); r.i++;
  /* d'abord le son du suivant : un changement de style déplace le fichier, et personne ne doit être en train de le lire */
  const went = deal(1); if (v !== "skip") said = said.then(() => went).then(() => api("flash.say", { uid: u, v, ...(was.to ? { genre: was.to } : {}), ...(k === "love" ? { rating: 5 } : {}) }, { quiet: true })).catch((e) => { toast(e.message, "error"); Q.delete(u); });
}
/* La carte s'envole du côté de la réponse. */
function away(c, k, style) {
  c.style.pointerEvents = "none"; c.classList.add(k === "x" ? "no" : k === "skip" ? "later" : "yes"); if (style) { $(".qs-stamp.yes", c).textContent = style; c.style.setProperty("--c", styleColor(style)); } if (!animated()) return c.remove(); flying++;
  const x = parseFloat(c.dataset.dx || 0), to = k === "x" ? "translateX(-115%) rotate(-14deg)" : k === "skip" ? "translateY(60%) scale(.86)" : k === "love" ? "translateY(-90%) rotate(4deg)" : "translateX(115%) rotate(14deg)", a = c.animate([{ transform: `translateX(${x}px) rotate(${x / 34}deg)`, opacity: 1 }, { transform: to, opacity: 0 }], { duration: 330, easing: "cubic-bezier(.4,0,.75,.4)", fill: "forwards" }); a.onfinish = a.oncancel = () => { flying--; c.remove(); };
}
/* Revenir sur la dernière décision : le morceau reprend son style, ses étoiles et sa place. */
function back() {
  const r = run, w = r?.done.pop(); if (!w) return; el.card?.remove(); r.i = Math.max(0, r.L.indexOf(w.uid)); if (w.v === "skip") return void deal(-1); Q.delete(w.uid); const t = track(w.uid);
  said = said.then(() => api("flash.say", { uid: w.uid, v: "", ...(w.to ? { genre: w.genre } : {}), ...(w.v === "love" ? { rating: w.rating || 0 } : {}), ...(t && !t.lib && w.v === "x" ? { excl: false } : {}) }, { quiet: true })).catch((e) => toast(e.message, "error")); deal(-1, said);
}
/* La carte se pousse à la main, ou au doigt. */
function drag(c) {
  c.addEventListener("pointerdown", (e) => {
    if (e.button || e.target.closest("button, .stars")) return; const x0 = e.clientX, t0 = performance.now(); let dx = 0; c.setPointerCapture(e.pointerId); c.classList.add("grab");
    const mv = (ev) => { dx = ev.clientX - x0; c.dataset.dx = dx; c.style.transform = `translateX(${dx}px) rotate(${dx / 34}deg)`; c.style.setProperty("--y", clamp(dx / 130, 0, 1)); c.style.setProperty("--n", clamp(-dx / 130, 0, 1)); };
    const up = () => { c.removeEventListener("pointermove", mv); c.classList.remove("grab"); const fast = Math.abs(dx) > 40 && Math.abs(dx) / (performance.now() - t0) > 0.7; if (Math.abs(dx) > 130 || fast) return decide(dx > 0 ? "g" : "x"); c.animate([{ transform: c.style.transform }, { transform: "none" }], { duration: 220, easing: EASE }); c.style.transform = ""; c.style.removeProperty("--y"); c.style.removeProperty("--n"); c.dataset.dx = 0; };
    c.addEventListener("pointermove", mv); c.addEventListener("pointerup", up, { once: true }); c.addEventListener("pointercancel", up, { once: true });
  });
}
function keys(e) {
  if (!run || S.page !== "outils" || $("dialog[open], .pop") || e.target.closest?.("input, textarea") || e.altKey) return; const mod = e.ctrlKey || e.metaKey, eat = () => { e.preventDefault(); e.stopImmediatePropagation(); return !e.repeat; };
  if (e.key === "Backspace" || (mod && e.key.toLowerCase() === "z")) { if (eat()) back(); return; } if (mod) return; const k = { ArrowRight: "g", ArrowLeft: "x", ArrowUp: "love", ArrowDown: "skip" }[e.key]; if (k) { if (eat() && flying < 3) { press(k); decide(k); } return; }
  const i = CODES.indexOf(e.code); if (i >= 0 && run.styles[i]) { if (eat() && flying < 3) { const b = el.keys.children[i]; if (animated()) b.animate([{ filter: "brightness(1.8)" }, { filter: "none" }], 260); decide("g", run.styles[i]); } return; } if (e.key === "Escape") { eat(); finish(); }
}
const press = (k) => { const b = el["b_" + k]; if (b && animated()) b.animate([{ transform: "scale(.94)" }, { transform: "none" }], 180); };

/* ------------------------------------------------------------------ c'est fini */
function finish(again) {
  const r = again || run; if (!r) return home(); if (!again) { r.end = Date.now(); if (r.done.every((d) => d.v === "skip")) return home(); stop(); } const D = r.done, n = (f) => D.filter(f).length, X = aside(), kept = n((d) => ["g", "love"].includes(d.v)), cut = n((d) => d.v === "x"), styled = n((d) => d.to), love = n((d) => d.v === "love"), later = n((d) => d.v === "skip"), rest = r.L.length - D.length;
  head("Tri éclair", r.name, h("button.btn.small", { onclick: home }, icon("left"), "Trier autre chose"), rest + later > 0 && h("button.btn.small.primary", { onclick: () => start(r.L.map(track).filter((t) => t && !Q.has(t.uid)), r.name, true) }, icon("play"), `Continuer (${num(rest + later)})`));
  const box = (v, label, c) => v > 0 && h("div.qs-r", { style: { "--c": c } }, h("b.mono", num(v)), h("small", label)); fill(body, h("div.qs-end", h("p.qs-big", `${plural(kept + cut, "morceau trié", "morceaux triés")} · ${hours(Math.max(60, (r.end - r.t0) / 1000))}`), h("div.qs-rs", box(kept, kept > 1 ? "gardés" : "gardé", "var(--green)"), box(cut, "mis de côté", "var(--amber)"), box(styled, styled > 1 ? "changés de style" : "changé de style", "var(--accent)"), box(love, love > 1 ? "coups de cœur" : "coup de cœur", "var(--red)"), box(later, "pour plus tard", "var(--dim)"))), X.length > 0 && waiting(X, r));
}
