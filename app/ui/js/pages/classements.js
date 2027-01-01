/* « Classements » : ce qui tourne en ce moment dans un style, d'après les playlists publiques de Deezer. */
import { $, $$, h, fill, icon, api, act, bus, num, plural, time, when, segmented, choices, tr } from "../lib.js";
import { S, memo, track, styleColor } from "../store.js";
import { cover, remote, shopMenu } from "../parts.js";
import { play, preview, previewing } from "../player.js";

let head = null, body = null, cur = null, mine = [], style = "", only = "all", busy = false, why = "";
export async function open(hd, bd, want) {
  head = hd; body = bd; const d = await api("charts", {}, { quiet: true }).catch(() => ({ mine: [], seen: [] })); mine = [...new Set([...d.mine.map((x) => x.style), ...d.seen])].slice(0, 9); if (!mine.length) mine = ["Hardstyle", "Big Room", "Tech House", "Trance", "Techno", "Drum & Bass"];
  load(want || style || (mine.includes(memo.get("classement", "")) ? memo.get("classement") : mine[0]));
}
const load = act(async (s, again = false) => {
  style = s; memo.set("classement", s); if (!mine.includes(s)) mine = [s, ...mine].slice(0, 9); if (cur?.style !== s) cur = null; why = ""; busy = true; draw();
  try { const d = await api("chart", { style: s, again }, { quiet: true }); if (style !== s) return; busy = !!d.busy; if (d.items.length || !busy) cur = d; } catch (e) { busy = false; why = e.message; } draw(!again);
});
/* Ta musique a changé : ce que tu as déjà se recoche, sans rien bouger à l'écran. */
export const again = async () => { const s = style; if (!cur || busy) return; const d = await api("chart", { style: s }, { quiet: true }).catch(() => null); if (!d || s !== style || busy) return; busy = !!d.busy; if (d.items.length) cur = d; draw(); };
export const live = (here) => {
  bus.on("chart", (e) => { if (e.style !== style) return; busy = false; why = e.why || ""; if (e.chart) cur = e.chart; if (here()) draw(true); });
  bus.on("preview", () => { if (here()) $$(".cl-r .pl", body).forEach((e) => { if (e.dataset.p) fill(e, icon(previewing() === e.dataset.p ? "pause" : "play")); }); });
};
const son = (x) => ({ url: x.preview, title: x.title, artist: x.artist, cover: remote(x.cover), source: "Deezer", dur: x.dur, link: x.link });
function draw(top) {
  if (!body?.isConnected) return; const L = cur?.items || [], miss = L.filter((x) => x.st === "non"), show = only === "miss" ? miss : L, y = top ? 0 : body.scrollTop;
  fill(head, h("div.b-title", h("div", h("h1", "Nouveautés"), h("p.dim", busy ? "Je lis les playlists de ce style sur Deezer…" : cur?.t ? `Ce qui tourne en ${style}, d’après les playlists publiques de Deezer · ${when(cur.t)}` : "Ce qui tourne en ce moment, style par style.")), h("span.grow"), cur && h("button.btn.small", { disabled: busy, onclick: () => load(style, true) }, busy ? h("i.spin") : icon("sync"), "Actualiser")));
  const all = S.styles.map((s) => ({ v: s, label: s, swatch: styleColor(s), also: S.also[s] })), bar = h("div.cl-top", h("div.chips", mine.map((s) => h("button.chip.pick.cl-s", { "aria-pressed": String(s === style), style: { "--c": styleColor(s) }, onclick: () => s !== style && load(s) }, h("i.dot"), s)), h("button.chip.pick", { onclick: (e) => choices(e.currentTarget, all, (v) => load(v), { value: style }) }, icon("search"), "Un autre style")), h("span.grow"),
    L.length > 0 && segmented([{ v: "all", label: `Tout (${L.length})` }, { v: "miss", label: `Il me manque (${miss.length})` }], only, (v) => { only = v; draw(true); }, "small"));
  const wait = busy && !L.length; fill(body, bar, wait ? h("div.skeleton.cl-w", Array.from({ length: 9 }, () => h("i"))) : show.length ? h("div.cl" + (L.some((x) => x.move || x.new) ? "" : ".plain"), show.map((x) => row(x, L.indexOf(x), show))) : h("div.nothing.tall", icon(why ? "warn" : "chart"), h("p", why || (L.length ? "Tu as tout ce classement. Chapeau." : "Aucune playlist publique assez fournie pour ce style. Essaie son style parent.")), why && h("button.btn.small", { onclick: () => load(style) }, "Réessayer"))); body.scrollTop = y;
}
function row(x, i, show) {
  const t = track(x.uids[0]), have = x.st === "ok" && t, hear = () => (have ? play(t.uid) : preview(x.preview, undefined, { ...son(x), list: show.filter((z) => z.preview && z.st !== "ok").map(son) })), up = x.move;
  return h("div.cl-r" + (i < 3 ? ".best" : ""), h("b.mono.cl-n", String(i + 1)), x.new ? h("span.cl-m.new", { "data-tip": "Vient d’entrer", role: "img", "aria-label": "Vient d’entrer" }, icon("spark")) : up ? h("span.cl-m" + (up > 0 ? ".up" : ".down"), { "data-tip": up > 0 ? `${plural(up, "place gagnée", "places gagnées")}` : `${plural(-up, "place perdue", "places perdues")}` }, icon("up"), String(Math.abs(up))) : h("span.cl-m"),
    h("button.res-art", { "aria-label": "Écouter", onclick: hear }, have ? cover(t, 2.75) : x.cover ? h("img", { src: remote(x.cover), alt: "", loading: "lazy", onerror: (e) => e.target.remove() }) : icon("music"), h("span.pl", { "data-p": have ? "" : x.preview }, icon(!have && previewing() === x.preview ? "pause" : "play"))), h("div.names", h("b", x.title), h("small", x.artist)),
    h("span.dim.small.cl-l", { "data-tip": "Dans combien de playlists de ce style il revient" }, x.n > 1 ? plural(x.n, "playlist") : ""), h("span.mono.dim", time(x.dur)), have ? h("span.small.okc.qm-own", icon("check"), "dans ta musique") : h("div.row.end", x.st === "autre" && h("span.dim.small", { "data-tip": t ? `${t.artist} – ${t.title}` : "" }, "autre version chez toi"), h("button.btn.small", { onclick: (e) => shopMenu(e.currentTarget, `${x.artist} ${x.title}`, x.link) }, "Où le trouver")));
}
