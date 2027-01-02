/* État de l'application, tenu à jour par le moteur (WebSocket). */
import { api, bus, fold, cmpText, debounce } from "./lib.js";
import { guard, hold, flat, lang } from "./langue.js";

export const S = {
  settings: {}, styles: [], families: {}, broad: new Set(), tracks: new Map(), order: [], lib: new Map(), libOrder: [],
  playlists: [], jobs: new Map(), source: "", total: 0, info: {}, logs: [], news: null, newsArtists: 0, newsLast: 0, ready: false, page: "trier", work: {},
};
/* Ce que la page retrouve au prochain lancement (volume, vues, tri, mix en cours). C'est le moteur qui
   s'en souvient : l'adresse change à chaque fois, le navigateur oublierait. */
let ui = {}, late = {}, timer = 0;
const flush = () => { clearTimeout(timer); if (!Object.keys(late).length) return; const values = late; late = {}; fetch("/api/remember", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ values }), keepalive: true }).catch(() => {}); };
addEventListener("pagehide", flush);
export const memo = { get: (k, d) => ui[k] ?? d, set(k, v) { ui[k] = late[k] = v; clearTimeout(timer); timer = setTimeout(flush, 500); } };
export const track = (uid) => S.tracks.get(uid) || S.lib.get(uid);
export const all = () => [...S.tracks.values()];
export const library = () => [...S.lib.values()];
/* Tous les morceaux connus, sans compter deux fois ceux qui viennent d'être rangés. */
export const everyone = () => [...S.lib.values(), ...[...S.tracks.values()].filter((t) => !S.lib.size || !["done", "dupdone", "same"].includes(t.st))];

/* En anglais ou en néerlandais : les titres, artistes et noms de fichiers restent tels quels. */
if (lang !== "fr") { let own = new Set(), at = -1e9, stale = true; for (const e of ["library", "tracks", "work", "playlists"]) bus.on(e, () => { stale = true; }); guard((s) => { if (stale && performance.now() - at > 1500) { own = new Set(); for (const m of [S.lib, S.tracks]) for (const t of m.values()) for (const k of [t.title, t.artist, t.album, t.file, t.label]) if (k) own.add(flat(k)); for (const p of S.playlists) own.add(flat(p.name || "")); at = performance.now(); stale = false; } return own.has(s); }); }

/* ------------------------------------------------------------------ couleurs des styles */
const HUES = {
  "Tech House": "#ff8a3d", House: "#ffb347", "Deep House": "#4f9ee0", "Afro House": "#d98a43", "Bass House": "#ff5168", "Melodic Techno": "#8e7cff", Techno: "#9fb0c3", "Peak Time Techno": "#c9d3df",
  "Hard Techno": "#ff3b3b", Trance: "#38bdf8", "Uplifting Trance": "#7ddcff", "Tech Trance": "#22a3c9", Psytrance: "#a3e635", "Hard Trance": "#5b8cff", "Big Room": "#ffd23d", "Progressive House": "#5fe0a0", "Future House": "#3fe0c5",
  "Electro House": "#ef5cff", Hardstyle: "#ff2e7a", Rawstyle: "#c9184a", Jumpstyle: "#ff7ab0", Hardcore: "#b3122e", Uptempo: "#ff5a00", Frenchcore: "#7a5cff", "Drum & Bass": "#3ddc5b", Dubstep: "#8b5cf6", "Dance Pop": "#ff8fc7",
  Eurodance: "#5ce1e6", "Nu Disco & Disco": "#f7c548", "Slap House": "#e0a3ff", "Melbourne Bounce": "#ffe45c", "Dutch House": "#ff9f1c", "Trap EDM": "#c084fc", "Future Bass": "#f0abfc", "Hands Up": "#67e8f9", "Rap FR": "#6ea8ff", Rap: "#c8a27a", Pop: "#ffa8d8",
};
const cache = new Map();
export function styleColor(name) {
  if (!name || name === S.settings.unknown_genre) return "var(--faint)"; if (name === S.info.doubtsDir) return "var(--warn)";
  if (HUES[name]) return HUES[name];
  let c = cache.get(name);
  if (!c) { let n = 7; for (const ch of name) n = (n * 31 + ch.charCodeAt(0)) >>> 0; c = `oklch(0.76 ${0.1 + (n % 5) * 0.012} ${n % 360})`; cache.set(name, c); }
  return c;
}
/* Couleur d'une tonalité : la roue des couleurs suit la roue Camelot (deux tonalités proches se mixent). */
export const keyColor = (cam) => { const m = /^(\d+)([AB])$/.exec(cam || ""); return m ? `oklch(${m[2] === "A" ? 0.72 : 0.84} 0.13 ${(m[1] - 1) * 30 + 12})` : "var(--faint)"; };

/* Ordre des styles choisi par l'utilisateur, puis alphabétique. */
export function styleRank() {
  const r = new Map((S.settings.style_order || []).map((s, i) => [s, i]));
  const of = (s) => { for (let f = s, i = 0; i < 4; i++) { if (r.has(f)) return r.get(f) + (i && 0.5); const up = S.families[f]; if (!up || up === f) break; f = up; } return 100000; };       // (un style jamais classé suit sa famille)
  return of;
}
export const byStyle = () => { const r = styleRank(); return (a, b) => r(a) - r(b) || cmpText(a, b); };

/* Rangé (ou prévu) dans « À vérifier » : le style ou l'artiste n'est pas assez sûr. */
export const unsure = (t) => !!t.doubt && ((t.dest || "").startsWith(S.info.doubtsDir + "/") || (S.settings.doubts_apart && (!t.genre || t.genre === S.settings.unknown_genre)));
/* Bac d'un morceau dans les vues par style. */
export const styleBox = (t) => (unsure(t) ? S.info.doubtsDir : t.genre || S.settings.unknown_genre);
export const boxOrder = () => { const f = byStyle(), d = S.info.doubtsDir; return (a, b) => (b === d) - (a === d) || f(a, b); };

/* ------------------------------------------------------------------ versions d'un même titre */
/* uid -> { key, title, artist, uids (ta préférée en premier), chosen }. Demandé au moteur quand la musique a changé. */
export const fam = new Map();
const readFam = (items) => { fam.clear(); for (const g of items) for (const u of g.uids) fam.set(u, g); bus.emit("families"); };
const askFam = debounce(() => { if (!S.lib.size && !S.tracks.size) return; api("versions", {}, { quiet: true }).then(({ items }) => { if (items.length || fam.size) readFam(items); }).catch(() => {}); }, 1200);
bus.on("library", askFam); bus.on("job", (j) => { if (j.state !== "run" && MAIN.includes(j.id)) askFam(); });
export const prefer = async (uid) => readFam((await api("prefer", { uid })).items);

/* ------------------------------------------------------------------ recherche */
export function matcher(q) {
  const words = fold(q).split(/\s+/).filter(Boolean);
  if (!words.length) return () => true;
  return (t) => { const hay = t._h || (t._h = fold(`${t.artist} ${t.title} ${t.album} ${t.genre} ${t.label} ${t.cam} ${t.file} ${(t.labels || []).join(" ")} ${t.year} ${t.nt || ""}`)); return words.every((w) => hay.includes(w)); };
}

/* ------------------------------------------------------------------ messages du moteur */
let fresh = new Set(), pending = false;
function changed(ids) {
  for (const i of ids) fresh.add(i);
  if (pending) return;
  pending = true;
  requestAnimationFrame(() => { pending = false; const f = fresh; fresh = new Set(); bus.emit("tracks", f); });
}
const H = {
  work({ work }) { S.work = work; bus.emit("work"); },
  tracks({ items, gone }) {
    const ids = []; let named = gone?.length > 0;                                        // un titre a changé : les versions sont à revoir
    for (const t of items) {
      const was = track(t.uid); if (!was || was.title !== t.title || was.artist !== t.artist || was.ver !== t.ver) named = true;
      if (t.lib) { const old = S.lib.get(t.uid); if (!old) S.libOrder.push(t.uid); S.lib.set(t.uid, t); } else {
        const old = S.tracks.get(t.uid);
        if (!old) S.order.push(t.uid);
        S.tracks.set(t.uid, t);
        if (old && old.st !== t.st && t.st === "done") bus.emit("sorted", t);
      }
      ids.push(t.uid);
    }
    for (const u of gone || []) { S.tracks.delete(u); ids.push(u); }
    if (gone?.length) S.order = S.order.filter((u) => S.tracks.has(u));
    if (named && !main()) askFam();
    changed(ids);
  },
  clear() { S.tracks.clear(); S.order = []; bus.emit("cleared"); changed([0]); },
  source({ source, total }) { S.source = source; S.total = total; bus.emit("source"); },
  library({ items }) { S.lib = new Map(items.map((t) => [t.uid, t])); S.libOrder = items.map((t) => t.uid); bus.emit("library"); },
  playlists({ items }) { S.playlists = items; bus.emit("playlists"); },
  settings({ settings }) { S.settings = settings; cache.clear(); bus.emit("settings"); },
  rules({ items }) { S.info.rules = items; bus.emit("rules"); }, packs({ items }) { bus.emit("packs", items); }, longs(e) { bus.emit("longs", e); }, edges(e) { bus.emit("edges", e); }, atelier(e) { bus.emit("atelier", e); }, clubs() { bus.emit("clubs"); },
  split({ now }) { S.split = now; bus.emit("split"); }, redist(d) { bus.emit("redist", d); },
  job(j) { if (j.state === "run") S.jobs.set(j.id, j); else S.jobs.delete(j.id); bus.emit("job", j); },
  log(e) { S.logs.push(e); if (S.logs.length > 1500) S.logs.splice(0, 300); bus.emit("log", e); },
  results(e) { bus.emit("results", e); }, redone(e) { bus.emit("redone", e); },
  news({ items, artists, last }) { S.news = items; S.newsArtists = artists; S.newsLast = last || S.newsLast; bus.emit("news"); },
  update({ update }) { S.info.update = update; bus.emit("update"); }, quit() { bus.emit("quit"); },
  toast(e) { bus.emit("toast", e); }, applied(e) { bus.emit("applied", e); }, dropped(e) { bus.emit("dropped", e); },
  mixprep(e) { bus.emit("mixprep", e); }, lamps({ lamps }) { S.lamps = lamps; bus.emit("lamps"); }, list({ list }) { bus.emit("list", list); }, backup() { bus.emit("backup"); }, sets() { bus.emit("sets"); }, hear(e) { bus.emit("annuaire", e); }, heard() { bus.emit("heard"); }, tl(e) { bus.emit("tl", e); }, voisins(e) { bus.emit("voisins", e); }, chart(e) { bus.emit("chart", e); }, follow() { bus.emit("follow"); }, converted(e) { bus.emit("converted", e); }, others(e) { bus.emit("others", e); }, concerts() { bus.emit("concerts"); }, relay({ msg }) { bus.emit("relay", msg); }, focus() { window.focus(); },
  kicks() { bus.emit("kicks"); }, artist(e) { bus.emit("artist", e); },
};
let ws = null, tries = 0; const FOUND = new Set(["results", "news", "packs", "longs", "list", "redist", "voisins", "chart", "artist"]);        // (des titres trouvés en ligne)
export function connect() {
  ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onmessage = (m) => { const e = JSON.parse(m.data); if (FOUND.has(e.ev)) hold(e); H[e.ev]?.(e); };
  ws.onopen = () => { if (tries) refresh(); tries = 0; document.documentElement.classList.remove("lost"); };
  addEventListener("pagehide", () => { try { ws.send("bye"); } catch { /* déjà coupé */ } }, { once: true });
  ws.onclose = () => { tries++; if (tries > 2) document.documentElement.classList.add("lost"); setTimeout(connect, Math.min(4000, 300 * tries)); };
}
export async function refresh() {
  const d = await api("state");
  Object.assign(S, { settings: d.settings, styles: d.styles, also: d.also || {}, families: d.families, broad: new Set(d.broad), source: d.source, playlists: d.playlists, info: d, logs: d.logs || [], work: d.work || {}, ready: true });
  ui = { ...d.ui, ...late };
  S.tracks = new Map(d.tracks.map((t) => [t.uid, t])); S.order = d.tracks.map((t) => t.uid);
  S.lib = new Map(d.library.map((t) => [t.uid, t])); S.libOrder = d.library.map((t) => t.uid);
  S.jobs = new Map(d.jobs.map((j) => [j.id, j]));
  S.split = d.split || {}; S.lamps = d.lamps || { lamps: [] };
  for (const ev of ["settings", "library", "playlists", "source", "work", "split", "lamps"]) bus.emit(ev);
  changed([0]);
}
export const set = (changes) => { Object.assign(S.settings, changes); bus.emit("settings"); return api("settings.set", { changes }); };
const MAIN = ["analyse", "ranger", "reorganiser", "annuler", "convertir", "renommer", "autres"];
export const main = () => { for (const n of MAIN) { const j = S.jobs.get(n); if (j) return j; } };
