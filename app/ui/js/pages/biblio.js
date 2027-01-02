/* Page « Musique » : la bibliothèque rangée, comme dans des bacs à disques ; la fiche d'un artiste, et la frise des années. */
import { $, h, fill, add, icon, api, act, bus, num, plural, hours, fold, cmpText, segmented, transition, debounce, calmly, choices, dialog, confirm, menu, toast, toggle, clamp, bpm, tr } from "../lib.js";
import { S, memo, library, all, track, set, matcher, styleColor, keyColor, styleBox, boxOrder } from "../store.js";
import { cover, styleItems, labelItems, sortEditor, sortLabel, chip, usable, select, confirmStyle } from "../parts.js";
import { conditions } from "../regles.js";
import { moods, moodColor, voices, kicks, kickOf, kickColor } from "../sons.js";
import { TrackList, groupMenu } from "../list.js";
import { Shelf } from "../shelf.js";
import { Letters } from "../lettres.js";
import { play, P } from "../player.js";
import * as side from "../inspector.js";
import { notice } from "../travaux.js";
import { found } from "../attend.js";
import { Fiche, shown } from "../artiste.js";
import { par } from "../noms.js";
import { Frise, Rouleau, label, styles, trip, yearOf } from "../frise.js";

let root, view = "styles", open = null, list = null, q = "", filters = {}, els = {}, seg, web = null;          // (web : la fiche de l'artiste ouvert)
const saved = () => { view = memo.get("biblio", view); };
export function mount(el) {
  saved(); root = el;
  els.search = h("input", { type: "search", placeholder: "Chercher…", spellcheck: "false" });
  els.search.addEventListener("input", debounce(() => { q = els.search.value; if (q && !open && !["morceaux", "annees"].includes(view)) { view = "morceaux"; seg.set(view); render(); } else render(true); }, 100));
  seg = segmented([{ v: "styles", label: "Styles" }, { v: "artistes", label: "Artistes" }, { v: "annees", label: "Années" }, { v: "morceaux", label: "Morceaux" }, { v: "playlists", label: "Playlists" }], view, (v) => { view = v; open = null; back = 0; memo.set("biblio", v); transition(() => render(), "swap", () => els.body); });
  els.title = h("div.grow"); els.body = h("div.biblio-body");
  fill(root, h("header.b-head", els.title, h("label.field.search", icon("search"), els.search, h("button.s-mic", { "aria-label": "C’est quoi ce morceau ?", "data-tip": "C’est quoi ce morceau ? Fais-le écouter au micro", onclick: (e) => { e.preventDefault(); bus.emit("goto", { page: "outils", arg: { view: "quoi" } }); } }, icon("mic"))), seg), (els.note = h("div.notice")), els.body);
  const tell = () => notice(els.note, "biblio"); bus.on("work", tell); tell();
  const again = calmly(() => { if (S.page === "biblio") render(true); }, 80), slow = calmly(() => { if (S.page === "biblio") render(true); }, 600);
  for (const ev of ["library", "playlists", "settings"]) bus.on(ev, again);
  bus.on("tracks", (ids) => { if ([...ids].some((i) => i < 0)) { if (S.page === "biblio") { list?.update(ids); (S.jobs.size ? slow : again)(); } } }); bus.on("playing", follow);
}
export const show = (arg) => { if (arg?.artist) return toArtist(arg.artist, arg.from); if (arg?.year) { year = [arg.year, arg.to || arg.year]; frise?.pick(...year); } if (arg?.view) { view = arg.view; open = arg.open || null; if (arg.group) memo.set("list:biblio", { ...memo.get("list:biblio", {}), group: arg.group }); filters = arg.filters || {}; q = els.search.value = arg.q || ""; seg.set(view); } render(!arg && !!els.body.firstChild); };
export const lister = () => (open || view === "morceaux" || view === "annees" ? list : null);
export const focusSearch = () => (him() ? search("") : els.search?.focus());
/* Une recherche commencée depuis la barre du haut. */
export function search(v) { open = null; view = "morceaux"; seg.set(view); q = els.search.value = v; render(); els.search.focus(); }

let now = { ids: [], ts: [] };                          // ce que la liste montre
function head(title, sub, ...right) { els.hs = ""; fill(els.title, h("div.b-title", open && h("button.ico", { "aria-label": "Retour", onclick: leave }, icon("left")), web?.pic, h("div", title.nodeType ? title : h("h1", title), h("p.dim", sub)), h("span.grow"), web?.tabs, ...right)); }
/* Retour : au bac d'où l'on vient, à l'artiste d'avant, ou à la page qui nous a envoyés ici. */
function leave() { const o = open; open = o.prev || null; side.hide(); if (o.from) return bus.emit("goto", { page: o.from }); transition(() => render(), "out", () => els.body); if (o.y && list) list.view.scrollTop = o.y; }
function render(soft) {
  const ts = library(), fa = him(); if (web && web.name !== (fa && open.name)) { web.close(); web = null; }
  root.classList.toggle("empty", !ts.length && !fa); root.classList.toggle("fiche", fa);
  if (!ts.length && !fa) { head("Musique", "Ta musique rangée apparaîtra ici."); return fill(els.body, h("div.nothing.tall", icon("crates"), h("p", "Rien ici pour l’instant. Va dans « Trier », analyse un dossier, puis clique sur Ranger."), h("button.btn.primary", { onclick: () => bus.emit("goto", { page: "trier" }) }, "Aller trier"))); }
  if (open || !["styles", "artistes"].includes(view)) { shelf?.destroy(); shelf = null; }
  if (open || view === "morceaux") return tracks(soft); if (view === "annees") return years(ts, soft);
  list?.destroy(); list = null;
  if (view === "playlists") return playlists();
  crates(ts, soft);
}

/* ------------------------------------------------------------------ les bacs */
function crates(ts, soft) {
  const by = view === "styles" ? styleBox : (t) => t.main || "Artiste inconnu", G = new Map(), m = matcher(q);
  for (const t of ts) if (m(t)) { const k = by(t); (G.get(k) || G.set(k, []).get(k)).push(t); }
  const names = [...G.keys()].sort(view === "styles" ? boxOrder() : (a, b) => cmpText(a, b));
  head("Musique", `${plural(ts.length, "morceau", "morceaux")} · ${hours(ts.reduce((a, t) => a + t.dur, 0))} · ${plural(names.length, view === "styles" ? "style" : "artiste")}`, h("button.btn.small", { onclick: (e) => arrange(e.currentTarget) }, icon("folder"), `Dossiers par ${sortLabel()}`));
  /* Rien de neuf dans les bacs : on n'y touche pas (sinon les pochettes clignotent pendant une écoute). */
  const sig = JSON.stringify([view, q, names.map((n) => [n, G.get(n).length, styleColor(n), arts(G.get(n)).map((t) => t.uid + t.cv)])]); if (soft && sig === els.sig && $(".racks", els.body)) return; els.sig = sig; const top = soft ? els.body.firstElementChild?.scrollTop : back; back = 0;
  const small = view === "artistes", box = h("div.scroll"), items = []; let L = "";
  names.forEach((n) => { const l = fold(n).charAt(0).toUpperCase(), c = /[A-Z]/.test(l) ? l : "#"; if (small && names.length > 30 && c !== L) items.push({ letter: (L = c) }); items.push({ n, i: items.length }); });
  shelf?.destroy(); fill(els.body, box);
  shelf = new Shelf(box, { items, min: small ? 8.750 : 11.500, gap: small ? [1, 0.8125] : [1.250, 1], cls: small ? ".small" : "", fresh: !soft, make: ({ n, i }) => crate(n, G.get(n), small ? "var(--accent)" : styleColor(n), i, (e) => openCrate({ kind: small ? "main" : "genre", name: n }, e.currentTarget)) });
  const az = new Letters((c) => shelf.toLetter(c)), abc = items.filter((x) => x.letter).map((x) => x.letter); az.set(abc); if (abc.length > 5) { box.classList.add("has-az"); els.body.append(az.el); }
  shelf.size(); if (top) { box.scrollTop = top; shelf.draw(); }
}
let shelf = null, back = 0;                             // (`back` : où on était dans les bacs avant d'en ouvrir un)
/* Quatre pochettes différentes, les mieux notées d'abord. */
function arts(ts) {
  const seen = new Set(), best = []; for (const n of [5, 4, 3, 2, 1, 0]) for (const c of [true, false]) for (const t of ts) { if ((t.rating || 0) !== n || !!t.cv !== c) continue; const k = t.album || t.cv || t.uid; if (seen.has(k)) continue; seen.add(k); best.push(t); if (best.length === 4) return best; }
  return best;
}
function crate(name, ts, color, i, onclick, sub) {
  const A = arts(ts), bs = ts.map((t) => t.bpm).filter(Boolean).sort((a, b) => a - b), mid = bs[bs.length >> 1], few = A.length < 4 ? A.slice(0, 1) : A;
  return h("button.crate", { style: { "--c": color, "--i": Math.min(i, 18) }, onclick }, h("div.crate-art" + (few.length === 4 ? ".four" : ""), few.map((t) => cover(t, few.length === 4 ? 6 : 12))), h("b.crate-t", name), h("div.crate-sub", h("span", sub || plural(ts.length, "morceau", "morceaux")), mid && h("span.mono", `${Math.round(mid)} BPM`)));
}
function openCrate(o, at) { back = open ? back : els.body.firstElementChild?.scrollTop || 0; open = o; q = els.search.value = ""; filters = {}; side.hide(); transition(() => render(), at ? "zoom" : "swap", () => els.body, at); }

/* ------------------------------------------------------------------ morceaux et filtres */
function tracks(soft) {
  let ts = library(), title = "Morceaux", color = "";
  if (open?.kind === "playlist") { const p = S.playlists.find((x) => x.id === open.id); if (!p) { open = null; return render(); } ts = p.uids.map((u) => S.lib.get(u)).filter(Boolean); title = p.name; } else if (him()) { ts = own().filter(par(open.name)); title = open.name; web ||= new Fiche(open.name, ts.length, arts(ts)[0]); } else if (open) { ts = ts.filter((t) => (open.kind === "genre" ? styleBox(t) : t.main || "Artiste inconnu") === open.name); title = open.name; color = open.kind === "genre" ? styleColor(open.name) : ""; }
  const m = matcher(q), hits = ts.filter((t) => m(t) && passes(t));
  const ids = hits.map((t) => t.uid), sub = web ? facts(hits) : count(hits), hs = JSON.stringify([title, sub, open, hits.length]); now = { ids, ts };
  if (!soft || els.hs !== hs || open?.name === S.info.doubtsDir) head(title, sub,
    open?.kind === "playlist" && h("button.btn.small", { onclick: () => editPlaylist(S.playlists.find((x) => x.id === open.id)) }, icon("edit"), "Conditions"),
    web && hits.some(usable) && h("button.btn.small", { "data-tip": "Pars de lui : ta musique s’enchaîne sans s’arrêter", onclick: () => bus.emit("radio-ask", { uid: (arts(hits.filter(usable))[0] || hits[0]).uid }) }, icon("radio"), "Radio"), hits.length > 1 && open?.name !== S.info.doubtsDir && h("button.btn.small", { onclick: () => bus.emit("goto", { page: "mixer", arg: { uids: now.ids.slice(0, 40), order: open?.kind !== "playlist", name: open ? title : "" } }) }, icon("shuffle"), "Mixer"), hits.length > 0 && h("button.btn.small.primary", { onclick: () => play(now.ids[0], { queue: now.ids }) }, icon("play"), "Écouter")); els.hs = hs;
  root.style.setProperty("--c", color || "var(--accent)"); if (open?.kind === "genre" && open.name === S.info.doubtsDir) toCheck(hits); if (open?.kind === "genre" && [S.info.doubtsDir, S.settings.unknown_genre].includes(open.name) && hits.length) wider(hits);
  const few = !!web && ts.length < 7;                    // (peu de morceaux : ce qui te manque vient juste dessous)
  if (!soft || !list || !els.body.contains(list.el) || (web && els.fa.classList.contains("peu") !== few)) {
    const host = h("div.list-host"), bar = h("div.bar.b-filters");
    if (web) fill(els.body, (els.fa = h("div.fa" + (few ? ".peu" : ""), { "data-tab": shown() }, h("div.fa-l", bar, host, few && ts.length > 0 && web.parts.top), web.el))); else fill(els.body, bar, host); list?.destroy();
    list = new TrackList(host, { cols: ["title", "wave", "genre", "bpm", "cam", "energy", "mood", "rating", "q", "dur", "added"], store: "biblio", onselect: (x) => side.show(x), empty: () => h("div.nothing", icon("search"), h("p", "Aucun morceau ne correspond à ces filtres."), h("button.btn.small", { onclick: () => { filters = {}; q = els.search.value = ""; render(); } }, "Effacer les filtres")) });
    if (open?.kind === "genre" && list.group === "style") list.group = ""; if (open?.kind === "main" && list.group === "artist") list.group = "";
  }
  filterBar($(".b-filters", els.body), ts); if (web) { els.fa.classList.toggle("rien", !ts.length); $(".b-filters", els.body).hidden = ts.length < 15; }
  list.setItems(ids); if (few) list.fit();
}
const count = (ts) => `${plural(ts.length, "morceau", "morceaux")} · ${hours(ts.reduce((a, t) => a + t.dur, 0))}`;

/* ------------------------------------------------------------------ un artiste */
const him = () => open?.kind === "main" && open.name !== "Artiste inconnu";
/* Chez toi : ta musique rangée, et ce qui attend d'être trié. */
const own = () => { const L = library(), seen = new Set(L.map((t) => t.path)); return [...L, ...all().filter((t) => usable(t) && !seen.has(t.path))]; };
function toArtist(name, from) {
  if (him() && fold(open.name) === fold(name)) return; const o = { kind: "main", name, from, prev: from ? null : open, y: !open && view === "morceaux" && list ? list.top : 0 };
  if (!from) return openCrate(o); open = o; back = 0; q = els.search.value = ""; filters = {}; render();
}
function facts(ts) {
  if (!ts.length) return "Tu n’as encore rien de lui."; const bs = ts.map((t) => Math.round(t.bpm)).filter(Boolean).sort((a, b) => a - b), lo = bs[Math.floor(bs.length * 0.06)], hi = bs[Math.ceil(bs.length * 0.94) - 1], ys = ts.map(yearOf).filter(Boolean).sort();
  return [count(ts), styles(ts).join(", "), bs.length && `${lo === hi ? lo : `${lo}–${hi}`} BPM`, ys.length && (ys[0] === ys.at(-1) ? ys[0] : `${ys[0]}–${ys.at(-1)}`)].filter(Boolean).join(" · ");
}

/* ------------------------------------------------------------------ au fil du temps */
let frise = null, roll = null, year = null, trek = null;
function years(all_, soft) {
  const m = matcher(q), ts = q ? all_.filter((t) => m(t)) : all_; roll ||= new Rouleau(); frise ||= new Frise((a, b, dir) => { memo.set("annee", (year = [a, b])); yearHead(dir); yearList(); }, () => { filters = { only: els.none, onlyLabel: "Sans année" }; view = "morceaux"; seg.set(view); q = els.search.value = ""; transition(() => render(), "swap", () => els.body); }); frise.set(ts);
  els.none = ts.filter((t) => !yearOf(t)).map((t) => t.uid);
  if (!frise.by.size) { list?.destroy(); list = null; head("Années", q ? "Rien dans cette recherche." : "Ta musique, année par année."); return fill(els.body, h("div.nothing.tall", icon("clock"), h("p", q ? "Aucun morceau avec une année ne correspond." : "Tes morceaux n’ont pas encore d’année. « Chercher plus loin en ligne » peut la trouver : clic droit sur un morceau."))); }
  year ||= memo.get("annee", null); const [a, b] = year || []; if (!a || !frise.list().length) { const y = frise.near(a || 9999); a && a !== b && frise.by.size && [...frise.by.keys()].some((x) => x >= a && x <= b) ? frise.pick(a, b) : frise.pick(y); }
  if (!soft || !list || !els.body.contains(frise.box)) {
    const host = h("div.list-host"); fill(els.body, frise.box, host); list?.destroy();
    list = new TrackList(host, { cols: ["title", "wave", "genre", "bpm", "cam", "energy", "mood", "rating", "q", "dur", "added"], store: "annees", onselect: (x) => side.show(x), empty: () => h("div.nothing", h("p", "Rien cette année-là.")) });
  }
  yearHead(); list.setItems(frise.list().map((t) => t.uid)); follow();
}
const yearList = debounce(() => { if (view === "annees" && !open && list) list.setItems(frise.list().map((t) => t.uid)); }, 60);
function yearHead(dir) {
  const ts = frise.list(), ids = ts.map((t) => t.uid), top = styles(ts), hs = JSON.stringify([frise.a, frise.b, ids.length, top]); if (els.hs === hs && els.title.contains(roll.el)) return; now = { ids, ts };
  head(roll.el, [count(ts), top.length > 0 && `${tr("surtout")} ${top.join(", ")}`].filter(Boolean).join(" · "),
    h("button.btn.small", { "data-tip": "Du plus ancien au plus récent, à partir d’ici", onclick: travel }, icon("clock"), "Voyager dans le temps"), ids.length > 0 && h("button.btn.small.primary", { onclick: () => { const L = list.flat.map((r) => r.u).filter((u) => usable(track(u))); if (L.length) play(L[0], { queue: L }); } }, icon("play"), "Écouter")); els.hs = hs; roll.set(label(frise.a, frise.b), dir);
}
/* Le voyage part de l'année choisie ; de la dernière, il repart du début. */
function travel() {
  const last = [...frise.by.keys()].at(-1), ok = new Map([...frise.by].map(([y, ts]) => [y, ts.filter((t) => usable(t) && !(t.dur > 1200))]).filter(([, ts]) => ts.length)), T = trip(ok, frise.a >= last ? 0 : frise.a); if (!T.length) return toast("Rien à écouter par ici.", "info");
  trek = T.map((t) => t.uid); play(trek[0], { queue: trek }); toast(`Départ en ${yearOf(T[0])} : ${plural(T.length, "morceau", "morceaux")}, du plus ancien au plus récent.`, "ok");
}
/* La frise suit ce qui joue ; pendant un voyage, elle avance toute seule. */
function follow() { if (!frise) return; const t = P.kind === "track" ? track(P.uid) : null, y = t ? yearOf(t) : 0; frise.mark(y); if (y && trek && P.queue === trek && S.page === "biblio" && view === "annees" && !open) frise.pick(y); }
/* Le bac « À vérifier » : l'oreille propose, tu confirmes, le morceau part dans son dossier. */
let listened = new Set();
function toCheck(ts) {
  const ask = ts.filter((t) => !t.heard && !listened.has(t.uid)).map((t) => t.uid), ready = ts.filter((t) => (t.genre && t.genre !== S.settings.unknown_genre) || t.heard?.length).map((t) => t.uid);
  $(".b-title p", els.title).textContent = tr(`${plural(ts.length, "morceau", "morceaux")} · confirme ou choisis, il part dans son dossier`);
  if (ready.length > 1) $(".b-title", els.title).append(h("button.btn.small", { onclick: act(async () => { if (await confirm("Tout confirmer ?", [`Les ${num(ready.length)} styles proposés sont gardés, et les morceaux partent dans leur dossier.`, "Tu peux annuler ensuite dans Outils › Historique."], "Tout confirmer")) confirmStyle(ready); }) }, icon("check"), "Tout confirmer"));
  if (ask.length) { ask.forEach((u) => listened.add(u)); api("heard", { uids: ask }, { quiet: true }).then(({ items }) => { const ids = new Set(); for (const [u, x] of Object.entries(items)) { const t = track(+u); if (t) { t.heard = x; ids.add(+u); } } if (ids.size && S.page === "biblio") render(true), list?.update(ids); }).catch(() => {}); }
}
/* Styles inconnus ou pas sûrs : YouTube et les autres sites en savent peut-être plus. */
function wider(ts) {
  if ($(".wider", els.title)) return; const go = act(async () => { await api("deep", { uids: ts.map((t) => t.uid) }); });
  $(".b-title", els.title).append(h("button.btn.small.wider", { title: "Cherche ces morceaux sur Deezer, YouTube, Apple Music, Audius…", onclick: go }, icon("spark"), "Chercher plus loin"));
}
const passes = (t) => { const f = filters; return (!f.only || f.only.includes(t.uid)) && (!f.genre?.length || f.genre.includes(t.genre)) && (!f.labels?.length || f.labels.some((l) => (t.labels || []).includes(l))) && (!f.cam?.length || f.cam.includes(t.cam)) && (!f.rating || t.rating >= f.rating) && (!f.bpm || (t.bpm >= f.bpm[0] && t.bpm <= f.bpm[1])) && (!f.energy || (t.energy >= f.energy[0] && t.energy <= f.energy[1])) && (!f.q || ["gonflée", "abîmée", "faible"].includes(t.q)) && (!f.mood?.length || f.mood.includes(t.mood)) && (!f.voice?.length || f.voice.includes(t.vk)) && (!f.kick?.length || f.kick.includes(kickOf(t))) && (!f.kh || t.kh) && (!f.note || t.nt); };
export function compat(cam) { const m = /^(\d+)([AB])$/.exec(cam || ""); if (!m) return []; const n = +m[1]; return [cam, `${((n + 10) % 12) + 1}${m[2]}`, `${(n % 12) + 1}${m[2]}`, `${n}${m[2] === "A" ? "B" : "A"}`]; }
function filterBar(bar, ts) {
  const f = filters, up = (k) => { Object.assign(filters, k); render(true); }, any = Object.values(f).some((v) => (Array.isArray(v) ? v.length : v));
  const b = (label, on, onclick) => h("button.filter", { "aria-pressed": String(!!on), onclick: (e) => onclick(e.currentTarget) }, label);
  const range = (k, label, lo, hi, step, unit = "") => b(f[k] ? `${f[k][0]}–${f[k][1]}${unit}` : label, f[k], (a) => rangePop(a, { lo, hi, step, value: f[k], label, onchange: (v) => up({ [k]: v }) }));
  const bs = ts.map((t) => t.bpm).filter(Boolean), lo = bs.length ? Math.floor(Math.min(...bs)) : 80, hi = bs.length ? Math.ceil(Math.max(...bs)) : 180;
  const sig = JSON.stringify([f, open, lo, hi, list.group, ts.some((t) => ["gonflée", "abîmée", "faible"].includes(t.q)), ts.some((t) => t.kick), ts.some((t) => t.nt)]); if (bar.dataset.sig === sig) return; bar.dataset.sig = sig;
  fill(bar, h("div.chips-row", f.only && b(f.onlyLabel || "Sélection", true, () => up({ only: null, onlyLabel: "" })), open?.kind !== "genre" && b(f.genre?.length ? f.genre.join(", ") : "Style", f.genre?.length, (a) => choices(a, styleItems().filter((x) => x.hint), (v) => up({ genre: v }), { multi: true, value: f.genre || [] })), range("bpm", "BPM", lo, Math.max(lo + 1, hi), 1, " BPM"),
    b(f.cam?.length ? (f.camOf ? `Se mixe avec ${f.camOf}` : f.cam.join(", ")) : "Tonalité", f.cam?.length, (a) => { const ks = Array.from({ length: 24 }, (_, i) => `${(i >> 1) + 1}${i % 2 ? "B" : "A"}`); choices(a, ks.map((k) => ({ v: k, label: k, hint: "et ce qui se mixe avec", swatch: keyColor(k) })), (k) => up({ cam: compat(k), camOf: k }), { width: "17rem" }); }), range("energy", "Énergie", 1, 10, 1),
    b(f.mood?.length ? f.mood.join(", ") : "Ambiance", f.mood?.length, (a) => choices(a, moods().map((m) => ({ v: m, label: m, swatch: moodColor(m), hint: num(now.ts.reduce((n, t) => n + (t.mood === m), 0)) })), (v) => up({ mood: v }), { multi: true, value: f.mood || [], width: "14rem" })), S.info.voice && b(f.voice?.length ? f.voice.join(", ") : "Voix", f.voice?.length, voiceMenu), (f.kick?.length || ts.some((t) => t.kick)) && b(f.kick?.length ? "Kick " + f.kick.join(", ").toLowerCase() : "Kick", f.kick?.length, (a) => choices(a, kicks().map((k) => ({ v: k, label: k, swatch: kickColor(k), hint: num(now.ts.reduce((n, t) => n + (kickOf(t) === k), 0)) })), (v) => up({ kick: v }), { multi: true, value: f.kick || [], width: "13rem" })),
    b(f.rating ? "★".repeat(f.rating) + " et plus" : "Étoiles", f.rating, (a) => menu(a, [5, 4, 3, 2, 1].map((n) => ({ label: "★".repeat(n) + (n < 5 ? " et plus" : ""), checked: f.rating === n, onclick: () => up({ rating: f.rating === n ? 0 : n }) })))),
    b(f.labels?.length ? f.labels.join(", ") : "Étiquette", f.labels?.length, (a) => choices(a, labelItems(), (v) => up({ labels: v }), { multi: true, value: f.labels || [], width: "16rem" })), ts.some((t) => ["gonflée", "abîmée", "faible"].includes(t.q)) && b("Fausse qualité", f.q, () => up({ q: !f.q })), (f.note || ts.some((t) => t.nt)) && b("Avec une note", f.note, () => up({ note: !f.note })),
    any && h("button.link.small", { onclick: () => { filters = {}; render(true); } }, icon("x"), "Effacer")), h("span.grow"), any && open?.kind !== "playlist" && h("button.btn.small", { onclick: () => editPlaylist({ name: "", rules: toRules() }) }, icon("save"), "En faire une playlist"), groupMenu(list, [{ v: "none", label: "Simple liste", icon: "list" }, { v: "style", label: "Par style", icon: "tag" }, { v: "artist", label: "Par artiste", icon: "disc" }, { v: "key", label: "Par tonalité", icon: "wheel" }, { v: "mood", label: "Par ambiance", icon: "cloud" }, { v: "version", label: "Par version", icon: "layers" }]));
}
/* « Voix » : et, si des morceaux n'ont pas encore été écoutés, de quoi le faire. */
function voiceMenu(a) {
  const left = library().filter((t) => t.vk == null).length, cur = filters.voice || [], flip = (v) => { Object.assign(filters, { voice: cur.includes(v) ? cur.filter((x) => x !== v) : [...cur, v] }); render(true); };
  menu(a, [...[...voices()].reverse().map((v) => ({ label: v, checked: cur.includes(v), key: num(library().reduce((n, t) => n + (t.vk === v), 0)), onclick: () => flip(v) })), left > 0 && { sep: 1 }, left > 0 && { label: S.jobs.has("voix") ? "J’écoute où ça chante…" : `Écouter ${left > 1 ? `les ${num(left)} restants` : "le dernier"}`, icon: "mic", disabled: S.jobs.has("voix"), onclick: act(() => api("voices.listen")) }]);
}
const toRules = () => { const f = filters, r = []; if (open?.kind === "genre") r.push({ f: "genre", op: "in", v: [open.name] }); if (open?.kind === "main") r.push({ f: "main_artist", op: "in", v: [open.name] }); if (f.genre?.length) r.push({ f: "genre", op: "in", v: f.genre }); if (f.bpm) r.push({ f: "bpm", op: "between", v: f.bpm }); if (f.camOf) r.push({ f: "camelot", op: "mix", v: f.camOf }); if (f.energy) r.push({ f: "energy", op: "between", v: f.energy }); if (f.mood?.length) r.push({ f: "mood", op: "in", v: f.mood }); if (f.voice?.length) r.push({ f: "voice", op: "in", v: f.voice }); if (f.kick?.length) r.push({ f: "kick", op: "in", v: f.kick }); if (f.rating) r.push({ f: "rating", op: "between", v: [f.rating, 5] }); if (f.labels?.length) r.push({ f: "labels", op: "in", v: f.labels }); if (f.q) r.push({ f: "quality", op: "in", v: ["gonflée", "faible", "abîmée"] }); if (q) r.push({ f: "text", op: "has", v: q }); return r; };
/* Double curseur. */
export function rangePop(anchor, { lo, hi, step = 1, value, label, onchange }) {
  let [a, b] = value || [lo, hi]; const span = hi - lo || 1, out = h("b.mono"), track_ = h("div.range", h("i.r-fill"), h("i.r-a"), h("i.r-b"));
  const draw = () => { track_.style.setProperty("--a", (a - lo) / span); track_.style.setProperty("--b", (b - lo) / span); out.textContent = `${a} – ${b}`; }, send = debounce(() => onchange(a <= lo && b >= hi ? null : [a, b]), 40);
  track_.addEventListener("pointerdown", (e) => { const r = track_.getBoundingClientRect(), at = (ev) => clamp(Math.round((lo + ((ev.clientX - r.left) / r.width) * span) / step) * step, lo, hi), left = Math.abs(at(e) - a) < Math.abs(at(e) - b) || (a === b && at(e) < a); const mv = (ev) => { const v = at(ev); left ? (a = Math.min(v, b)) : (b = Math.max(v, a)); draw(); send(); }; mv(e); track_.setPointerCapture(e.pointerId); track_.addEventListener("pointermove", mv); track_.addEventListener("pointerup", () => track_.removeEventListener("pointermove", mv), { once: true }); });
  draw();
  import("../lib.js").then(({ popover }) => popover(anchor, h("div.range-pop", h("div.line", h("span", label), out), track_, h("button.link.small", { onclick: () => { a = lo; b = hi; draw(); send(); } }, "Tout"))));
}

/* ------------------------------------------------------------------ réorganiser les dossiers */
export function arrange(anchor) {
  const info = h("p.hint"), btnBox = [];
  const d = dialog({ title: "Comment ranger ta bibliothèque ?", sub: "Le changement vaut aussi pour les prochains rangements.", body: () => h("div.stack", sortEditor({ onchange: async (k) => { await set(k); look(); } }), info), actions: [] });
  const look = act(async () => {
    fill(info, h("i.spin"), " calcul…"); const r = await api("reorg.preview", {}, { quiet: true }).catch((e) => ({ error: e.message }));
    if (r.error) { info.textContent = tr(r.error); return d.setActions([{ label: "Fermer" }]); }
    info.textContent = tr(r.n ? `${plural(r.n, "morceau changera", "morceaux changeront")} de dossier (sur ${num(r.total)}). C’est immédiat et annulable. Si tu utilises rekordbox, réimporte ensuite « rekordbox.xml » ou relocalise les fichiers.` : "Tout est déjà rangé de cette façon.");
    if (found.flips.length && r.n && [S.settings.sort_by, S.settings.sort_then].includes("artist")) info.append(h("span.block.warn-line", icon("swap"), h("span", `${found.flips.length > 1 ? `${num(found.flips.length)} morceaux ont` : "Un morceau a"} le titre et l’artiste inversés : corrige-les d’abord, sinon ils auront un dossier à leur titre. `, h("button.link", { onclick: () => { d.close(); bus.emit("goto", { page: "outils", arg: { view: "inverses" } }); } }, "Corriger"))));
    d.setActions([{ label: "Fermer" }, r.n > 0 && { label: `Déplacer ${num(r.n)} fichiers`, primary: true, onclick: () => api("reorg.apply") }].filter(Boolean));
  });
  look(); return btnBox;
}

/* ------------------------------------------------------------------ playlists intelligentes */
function playlists() {
  head("Playlists", "Donne des conditions : elles se remplissent et se mettent à jour toutes seules, aussi dans rekordbox.", h("button.btn.small.primary", { onclick: () => editPlaylist({ name: "", rules: [] }) }, icon("plus"), "Nouvelle playlist"));
  const have = new Set(S.playlists.map((p) => p.name)), sug = S.info.smart.presets.filter((p) => !have.has(p.name));
  const box = h("div.scroll");
  if (S.playlists.length) box.append(h("div.crates", S.playlists.map((p, i) => { const ts = p.uids.map((u) => S.lib.get(u)).filter(Boolean); const c = crate(p.name, ts, ts[0] ? styleColor(ts[0].genre) : "var(--faint)", i, () => openCrate({ kind: "playlist", id: p.id, name: p.name }), p.desc); c.addEventListener("contextmenu", (e) => { e.preventDefault(); menu(c, [{ label: "Modifier", icon: "edit", onclick: () => editPlaylist(p) }, { label: "Supprimer", icon: "trash", danger: true, onclick: act(() => api("playlist.delete", { id: p.id })) }]); }); c.lastChild.prepend(h("b.mono.crate-n", num(ts.length))); return c; })));
  box.append(h("h3.sect", S.playlists.length ? "Encore des idées" : "Commence par une idée, ou crée la tienne"), h("div.ideas", sug.map((p) => h("button.idea", { onclick: () => editPlaylist({ ...p }) }, h("b", p.name), h("small", describe(p.rules)), icon("plus")))));
  fill(els.body, box);
}
const describe = (rules) => (rules || []).map((r) => { const F = S.info.smart.fields[r.f], v = r.v; if (r.f === "plays" && v?.[1] === 0) return "jamais écoutés"; if (r.op === "between") return `${tr(F.label).toLowerCase()} ${v[0] === v[1] ? v[0] : `${v[0]} à ${v[1]}`}`; if (r.op === "days") return `ajoutés depuis ${v} jours`; if (r.op === "mix") return `se mixe avec ${v}`; return (r.op === "not" ? "sauf " : "") + [v].flat().join(", "); }).join(" · ");
export function editPlaylist(p) {
  const pl = { match: "all", sort: "artist", limit: 0, ...structuredClone({ id: p.id, name: p.name, rules: p.rules || [], match: p.match || "all", sort: p.sort || "artist", limit: p.limit || 0, unique: !!p.unique }) }, prev = h("div.pl-prev"), name = h("input.txt.big", { value: pl.name, placeholder: "Nom de la playlist", oninput: () => { pl.name = name.value; } });
  const look = debounce(act(async () => { const r = await api("playlist.preview", { playlist: pl }, { quiet: true }); const ts = r.uids.map((u) => S.lib.get(u)).filter(Boolean); fill(prev, h("div.pl-count", h("b", num(ts.length)), h("span.dim", ts.length > 1 ? "morceaux" : "morceau")), h("div.pl-covers", ts.slice(0, 14).map((t) => h("span", { "data-tip": `${t.artist} – ${t.title}` }, cover(t, 3))))); if (!name.value && !p.id) name.placeholder = tr(r.desc || "Nom de la playlist"); pl._d = r.desc; }), 120);
  dialog({ title: p.id ? "Modifier la playlist" : "Nouvelle playlist intelligente", body: h("div.stack.gapy", name, h("div.line", h("span", "Garder les morceaux qui respectent"), select([["all", "toutes les conditions"], ["any", "au moins une condition"]], pl.match, (v) => { pl.match = v; look(); })), conditions(pl.rules, S.info.smart.fields, () => look()).el, h("div.f2", h("label.f", h("span", "Triée par"), select(Object.entries(S.info.smart.sorts), pl.sort, (v) => { pl.sort = v; look(); })), h("label.f", h("span", "Limite (0 = tout)"), h("input", { type: "number", min: 0, value: pl.limit, oninput: (e) => { pl.limit = +e.target.value; look(); } }))), h("div.line", h("span", "Une seule version par titre (ta préférée)"), toggle(pl.unique, (v) => { pl.unique = v; look(); }, "Une seule version par titre")), prev),
    actions: [p.id && { label: "Supprimer", icon: "trash", onclick: act(async () => { await api("playlist.delete", { id: p.id }); open = null; render(); }) }, { label: "Annuler" }, { label: "Enregistrer", primary: true, onclick: act(async () => { const n = name.value.trim() || pl._d || "Playlist"; const r = await api("playlist.save", { playlist: { ...pl, name: n } }); toast(`Playlist « ${n} » enregistrée`, "ok"); if (S.page === "biblio") { view = "playlists"; seg.set(view); openCrate({ kind: "playlist", id: r.id, name: n }); } }) }].filter(Boolean) });
  look();
}
export { chip, usable, track, bpm, add };
