/* Démarrage : navigation, thème, raccourcis, dépôt de fichiers. */
import { $, $$, h, add, fill, icon, api, act, bus, toast, transition, animated, closePopover, confirm, dialog, plural, lang, debounce } from "./lib.js";
import { S, memo, connect, refresh, set, all, track, main as mainJob } from "./store.js";
import * as hear from "./hear.js";
import { save, hello } from "./travaux.js";
import * as maj from "./maj.js";
import * as player from "./player.js";
import * as side from "./inspector.js";
import * as accueil from "./pages/accueil.js";
import * as trier from "./pages/trier.js";
import * as biblio from "./pages/biblio.js";
import * as mixer from "./pages/mixer.js";
import * as platines from "./pages/platines.js";
import * as dj from "./dj/dehors.js";
import * as midi from "./dj/midi.js";
import { detach, attach } from "./dj/lien.js";
import "./dj/bande.js";
import { applyTheme, flip, outfit } from "./themes.js";
import * as news from "./pages/nouveautes.js";
import * as outils from "./pages/outils.js";
import * as reglages from "./pages/reglages.js";
import { mountMini } from "./mini.js";
import * as party from "./soiree.js";
import "./entete.js";
import "./ecoutes.js";
import "./radio.js";
import "./annee.js";
import "./remixes.js";
import "./voisins.js";
import "./atelier.js";
import "./club.js";
import "./kicks.js";

const STEM_KEYS = ["KeyV", "KeyB", "KeyN", "KeyM"];                 // quatre touches voisines : V B N , sur un clavier AZERTY
const PAGES = {
  accueil: { label: "Accueil", icon: "home", mod: accueil }, trier: { label: "Trier", icon: "sort", mod: trier }, biblio: { label: "Musique", icon: "crates", mod: biblio }, platines: { label: "Platines", icon: "decks", mod: platines }, mixer: { label: "Mixer", icon: "wheel", mod: mixer },
  nouveautes: { label: "Nouveautés", icon: "spark", mod: news }, outils: { label: "Outils", icon: "tools", mod: outils }, reglages: { label: "Réglages", icon: "gear", mod: reglages, end: true },
};
const views = {}, kept = new Map();


export function go(page, arg) {
  if (!PAGES[page]) return;
  if (S.page === page && views[page]) { PAGES[page].mod.show?.(arg); return; }
  const order = Object.keys(PAGES), dir = order.indexOf(page) >= order.indexOf(S.page) ? "swap" : "back";
  closePopover();
  const tops = views[S.page] ? $$(".scroll, .t-view, .tr-l", views[S.page]).map((e) => [e, e.scrollTop]) : [];      // chaque page garde sa hauteur de défilement
  if (S.page) kept.set(S.page, tops);
  const swap = () => {
    S.page = page;
    if (!views[page]) { views[page] = h("div.page", { class: "page-" + page }); PAGES[page].mod.mount(views[page]); }
    if (page !== "trier" && page !== "biblio") side.hide(); document.documentElement.dataset.page = page; bus.emit("page", page);
    fill($("#main"), views[page]); PAGES[page].mod.show?.(arg); for (const [e, y] of kept.get(page) || []) if (y && e.isConnected) e.scrollTop = y;
    document.querySelectorAll("#nav button[data-page]").forEach((b) => b.setAttribute("aria-current", b.dataset.page === page ? "page" : "false")); line();
  };
  transition(swap, dir);
  try { sessionStorage.setItem("page", page); } catch { /* rien */ }
}

/* Le trait glisse sous la page choisie. */
let navLine = null;
function line() { const b = $(`#nav .nav-b[data-page="${S.page}"]`); if (!navLine) return; if (!b) return navLine.classList.remove("on"); navLine.style.transform = `translateX(${b.offsetLeft}px)`; navLine.style.width = `${b.querySelector("span").offsetWidth}px`; navLine.classList.add("on"); }
function nav() {
  const btn = ([k, p]) => h("button.nav-b", { "data-page": k, onclick: () => go(k) }, h("span", p.label), h("i.badge")), E = Object.entries(PAGES);
  /* Chercher d'ici : la bibliothèque s'ouvre dès les premières lettres. */
  const q = h("input", { type: "search", placeholder: "Chercher…", "aria-label": "Chercher dans ta musique", spellcheck: "false", oninput: debounce(() => { const v = q.value; if (v.trim().length < 2) return; q.value = ""; go("biblio"); biblio.search(v); }, 260) });
  fill($("#nav"), (navLine = h("i.nav-line", { "aria-hidden": "true" })), h("div.logo", { "aria-hidden": "true" }, h("i"), h("i"), h("i")), E.filter(([, p]) => !p.end).map(btn), h("span.grow"), h("label.nav-q", icon("search"), q),
    h("div.nav-r", maj.mark(), h("button.btn.themer", { "aria-label": "Jour ou nuit", onclick: flip }, icon("sun"), icon("moon"), h("span.day", "Plein jour"), h("span.night", "Nuit")), E.filter(([, p]) => p.end).map(([k, p]) => h("button.ico", { "data-page": k, "aria-label": p.label, "data-tip": p.label, onclick: () => go(k) }, icon(p.icon)))));
  document.fonts?.ready.then(line);
}
function badges() {
  const n = (S.news || []).filter((x) => !x.vu && !x.avenir).length, b = $('[data-page="nouveautes"] .badge'), j = $('[data-page="trier"] .badge');
  if (b) { b.textContent = n > 99 ? "99+" : n || ""; b.classList.toggle("on", n > 0); }
  if (j) j.classList.toggle("busy", !!mainJob());
}

/* ------------------------------------------------------------------ PC un peu juste */
/* Pendant qu'on s'en sert, je regarde si les images suivent. Si ce n'est pas le cas plusieurs fois de suite
   (hors analyse), les animations s'allègent toutes seules. Rien n'est mesuré au repos. */
let late = 0, looking = false;
function feel() {
  if (looking || S.settings.anim_mode !== "auto" || memo.get("lite") || mainJob() || document.hidden) return; looking = true;
  const t0 = performance.now(); let last = 0, slow = 0, n = 0;
  const go = (t) => { if (last) { n++; if (t - last > 55) slow += t - last; } last = t; if (performance.now() - t0 < 900) return requestAnimationFrame(go); looking = false; late = slow > 300 || n < 20 ? late + 1 : Math.max(0, late - 0.5); if (late >= 3) { memo.set("lite", true); applyTheme(); toast("J’ai allégé les animations pour que tout reste rapide sur ce PC.", "info", { action: () => set({ anim_mode: "full" }), label: "Remettre" }); } };
  requestAnimationFrame(go);
}
for (const ev of ["wheel", "click"]) addEventListener(ev, feel, { passive: true });

/* ------------------------------------------------------------------ dépôt de fichiers */
let depth = 0;
function drops() {
  const z = $("#dropzone"), files = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  addEventListener("dragenter", (e) => { if (files(e)) { depth++; z.hidden = false; } });
  addEventListener("dragleave", (e) => { if (files(e) && --depth <= 0) { depth = 0; z.hidden = true; } });
  addEventListener("dragover", (e) => { if (files(e)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; } });
  addEventListener("drop", async (e) => {
    if (!files(e)) return;
    e.preventDefault(); depth = 0; z.hidden = true;
    if (S.info.native) return;                       // le chemin complet arrive par la fenêtre
    const items = [...e.dataTransfer.items].map((i) => i.webkitGetAsEntry?.()).filter(Boolean), fs = [...e.dataTransfer.files];
    const { paths } = await api("find_dropped", { items: fs.map((f, i) => ({ name: f.name, size: items[i]?.isDirectory ? 0 : f.size, dir: !!items[i]?.isDirectory })) }).catch(() => ({ paths: [] }));
    paths.length ? dropped(paths) : toast("Je n’ai pas retrouvé ces fichiers. Choisis plutôt leur dossier en haut, dans « À trier ».", "error");
  });
  bus.on("dropped", ({ paths }) => { depth = 0; z.hidden = true; dropped(paths); });
}
const dropped = act(async (paths) => {
  const up = paths.find((p) => /\.msmaj$/i.test(p)); if (up) return void (await api("update.peek", { path: up }));
  if (S.page === "outils" && outils.dropped?.(paths)) return;
  const append = all().some((t) => ["ready", "dup"].includes(t.st)) && (await confirm("Ajouter à la liste ?", "Il y a déjà des morceaux prêts à être rangés.", "Ajouter"));
  go("trier"); await api("analyze", { paths, append });
});

/* ------------------------------------------------------------------ clavier */
const hearing = hear.hearing;
addEventListener("keydown", (e) => {
  const typing = e.target.closest?.("input, textarea, [contenteditable]"), mod = e.ctrlKey || e.metaKey;
  if (mod && e.key.toLowerCase() === "f") { e.preventDefault(); (PAGES[S.page].mod.focusSearch || (() => { go("biblio"); biblio.focusSearch(); }))(); return; }
  if (mod && e.key.toLowerCase() === "s") { e.preventDefault(); if (!e.repeat) save(); return; }
  if (e.key === "F11") { e.preventDefault(); return party.toggle(); }
  if (typing || $("dialog[open]")) return;
  if (S.page === "platines" && dj.key(e)) return;
  if (e.key === " ") { e.preventDefault(); if (e.target.closest("button")) e.target.blur(); player.toggle(); return; }
  if (mod && e.key.toLowerCase() === "z") { e.preventDefault(); undo(); return; }
  if (mod || e.altKey) return;
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") { if (hearing()) { e.preventDefault(); return hear.seekBy((e.key === "ArrowRight" ? 1 : -1) * 5); } if (player.P.kind) { e.preventDefault(); player.seek(player.P.pos + (e.key === "ArrowRight" ? 1 : -1) * (e.shiftKey ? 30 : 5)); } return; }
  if (/^Digit[1-8]$/.test(e.code) && !e.shiftKey) return player.jumpCue(+e.code.slice(5) - 1);
  const cut = STEM_KEYS.indexOf(e.code); if (cut >= 0 && player.P.stems?.live?.[cut]) { if (!e.repeat) player.stem(cut, e.shiftKey); return; }
  if (e.key.toLowerCase() === "c" && player.P.kind) { if (!e.repeat) player.cueDown(); return; }
  if (e.key === "Escape") { if (hearing()) return hear.stopPreview(); if (player.P.big) player.big(false); else bus.emit("unselect"); return; }
  const n = { F1: "trier", F3: "mixer", F4: "nouveautes", F5: "outils", F6: "reglages", F7: "platines", F8: "biblio", F9: "accueil" }[e.key]; if (n) { e.preventDefault(); go(n); }
});
addEventListener("keyup", (e) => { dj.keyUp(e); if (e.key.toLowerCase() === "c") player.cueUp(); });
const undo = act(async () => { const { items } = await api("history"), last = items.find((x) => x.undoable); if (!last) return toast("Rien à annuler."); if (await confirm("Annuler la dernière action ?", [last.text, last.effect], "Annuler l’action")) await api("undo", { id: last.id }); });

/* ------------------------------------------------------------------ */
async function start() {
  if (new URLSearchParams(location.search).has("mini")) return mountMini();
  await refresh(); applyTheme(); nav(); connect(); drops(); side.mount($("#side"));
  bus.on("settings", applyTheme); new ResizeObserver(line).observe($("#nav")); bus.on("update", () => requestAnimationFrame(line)); bus.on("palette", line);
  bus.on("toast", (t) => toast(t.msg, t.kind, t.path ? { action: () => api("open", { path: t.path }), label: "Montrer" } : t.goto ? { action: () => bus.emit("goto", t.goto), label: "Voir" } : {}));
  bus.on("job", (j) => { badges(); if (j.id === "ranger" || j.id === "reorganiser") { if (j.state === "run" && !j.done) player.release(); } if (j.state === "end" && j.msg && !["analyse", "ranger", "affiner", "surveiller"].includes(j.id) && !j.silent) toast(j.msg, "ok"); });
  bus.on("news", badges);
  bus.on("play", ({ uid }) => player.play(uid)); bus.on("unselect", () => { trier.lister()?.select([]); biblio.lister()?.select([]); side.hide(); });
  bus.on("inspect", ({ uid, tab }) => side.show([uid], tab)); bus.on("exclude", act((uids) => api("exclude", { uids: uids.filter((u) => u > 0), value: !uids.every((u) => track(u)?.excl) })));
  bus.on("convert", act((uids) => api("videos", { uids }))); bus.on("mixwith", ({ uids }) => go("mixer", { uids, now: true })); bus.on("mixadd", ({ uids }) => { mixer.addTracks(uids); toast(`${plural(uids.length, "morceau ajouté", "morceaux ajoutés")} au mix`, "ok", { action: () => go("mixer", { tab: "set" }), label: "Voir" }); });
  bus.on("goto", ({ page, arg }) => go(page, arg)); bus.on("mini", mini); bus.on("detach", act(detach)); bus.on("attach", attach); bus.on("party", party.toggle); bus.on("release", (uids) => { if (uids.includes(player.P.uid)) player.release(); }); bus.on("relay", relay); for (const ev of ["playing", "playstate"]) bus.on(ev, tellMini);
  player.onEmptyPlay(() => { const l = S.page === "biblio" ? biblio.lister() : trier.lister(); if (l?.flat?.length) l.play(l.cursor || l.flat[0].u); });
  let p = "accueil"; try { p = sessionStorage.getItem("page") || p; } catch { /* rien */ }
  document.documentElement.classList.add("boot"); setTimeout(() => document.documentElement.classList.remove("boot"), 1400);
  S.page = ""; go(PAGES[p] ? p : "accueil"); trier.back(); setTimeout(hello, 500); setTimeout(whatsNew, 900); maj.start(); if (S.info.native || memo.get("midi")) setTimeout(() => midi.connect(), 1500);
  api("news", {}, { quiet: true }).then((d) => { S.news = d.items; S.newsArtists = d.artists; S.newsLast = d.last; bus.emit("news"); }).catch(() => {});
}

/* Tout premier lancement : la langue de Windows, si on la parle. */
function tongue() { const l = (navigator.language || "").slice(0, 2); if (l !== lang && ["en", "nl"].includes(l)) set({ lang: l }).then(() => location.reload()); }
/* Après une mise à jour : ce qui a changé, une seule fois. */
function whatsNew() {
  const v = S.info.version, seen = memo.get("vu"); if (seen === v) return; memo.set("vu", v);
  if (!seen && !Object.keys(S.info.ui || {}).length && !S.info.upgraded) return tongue();                 // première fois : rien n'est « nouveau »
  const n = maj.told(S.info.news); if (!n.points?.length) return;
  if (seen && seen.localeCompare(v, undefined, { numeric: true }) > 0) return;                    // retour en arrière : tu la connais déjà
  dialog({ title: `MusicSorter ${v.replace(/\.0$/, "")}`, sub: n.titre, body: maj.list(n.points), actions: [{ label: "C’est parti", primary: true }] });
}

/* ------------------------------------------------------------------ mini-lecteur */
let pip = null;
async function mini() {
  const r = await api("window", { action: "mini" }, { quiet: true }).catch(() => ({}));
  if (r.native) return;
  if (pip) { pip.close(); pip = null; return; }
  if (!window.documentPictureInPicture) return toast("Le mini-lecteur a besoin d’une version plus récente d’Edge ou de Chrome.", "error");
  try { pip = await documentPictureInPicture.requestWindow({ width: 460, height: 132 }); } catch { return; }      // (deux clics de suite)
  document.querySelectorAll('link[rel="stylesheet"]').forEach((l) => pip.document.head.append(l.cloneNode()));
  mountMini(pip, relay); pip.addEventListener("pagehide", () => { pip = null; }); tellMini();
}
const cmds = { toggle: () => player.toggle(), next: () => player.step(1), prev: () => player.step(-1), seek: (v) => player.seek(v), hello: () => tellMini(), show: () => window.focus() };
function relay(m) { if (m?.to === "main") cmds[m.cmd]?.(m.v); }
let told = 0;
function tellMini() {
  const P = player.P, t = track(P.uid), msg = { to: "mini", uid: P.uid, cv: t?.cv || "", title: P.title, artist: P.artist, dur: P.dur, pos: P.pos, playing: P.playing, bpm: t?.bpm || 0, cam: t?.cam || "", kind: P.kind, habit: outfit() };
  if (pip) pip.dispatchEvent(new CustomEvent("mini", { detail: msg }));
  if (S.info.native) api("relay", { msg }, { quiet: true }).catch(() => {});
}
bus.on("palette", () => setTimeout(() => { if (pip || S.info.native) tellMini(); }, 60));
bus.on("time", () => { if ((pip || S.info.native) && Date.now() - told > 900) { told = Date.now(); if (pip) tellMini(); } });
start().catch((e) => { console.error(e); add(document.body, [h("p.fatal", "MusicSorter n’a pas pu démarrer : " + e.message)]); });
export { animated };
