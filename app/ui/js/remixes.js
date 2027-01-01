/* « Tous les remixes » d'un titre : ce que tu as, ce qui existe et que tu n'as pas. Tout s'écoute sur la platine. */
import { h, fill, icon, api, act, bus, dialog, time, plural, segmented, tr } from "./lib.js";
import { track } from "./store.js";
import { cover, remote, shopMenu } from "./parts.js";
import { preview, previewing, play } from "./player.js";

export const remixes = act(async (uid) => {
  const t = track(uid); if (!t) return; let L = null, only = "all", title = "", artist = ""; const box = h("div.rx"), bar = h("div.rx-bar");
  const d = dialog({ title: "Tous les remixes", sub: `${t.artist} – ${t.title}`, cls: "rx-dlg", body: h("div", bar, box) }); fill(box, h("div.wk", h("i.scan.big"), h("p", "Je cherche sur Deezer et Apple Music…")));
  const son = (x) => ({ url: x.preview, title: x.title, artist: x.artist, cover: remote(x.cover), source: x.source, dur: x.dur, link: x.link, uid: x.uid || 0 });
  const row = (x, all) => { const mine = track(x.uid), near = track(x.near), on = () => (mine ? play(mine.uid) : preview(x.preview, undefined, { ...son(x), list: all.filter((y) => y.preview && !y.uid).map(son) }));
    return h("div.lg-r.rx-r", h("button.res-art", { "aria-label": "Écouter", disabled: !mine && !x.preview, onclick: on }, mine ? cover(mine, 3.75) : x.cover ? h("img", { src: remote(x.cover), alt: "", loading: "lazy", onerror: (e) => e.target.remove() }) : icon("music"), (mine || x.preview) && h("span.pl", { "data-p": x.preview }, icon(!mine && previewing() === x.preview ? "pause" : "play"))),
      h("div.names", h("b", x.title), h("small", [x.artist, x.year].filter(Boolean).join(" · "))), h("div.rx-k", h("span.chip", x.kind === "Remix" && x.who ? x.who : x.kind), h("span.mono.dim", time(x.dur))),
      h("div.row.end", mine ? h("span.okc.rx-ok", icon("check"), "Tu l’as") : [near && h("span.dim.small", `tu l’as en ${time(near.dur)}`), h("button.btn.small", { onclick: (e) => shopMenu(e.currentTarget, `${x.artist} ${x.title}`, x.link) }, icon("link"), "Où le trouver")])); };
  const draw = () => { const miss = L.filter((x) => !x.uid), show = only === "miss" ? miss : only === "mine" ? L.filter((x) => x.uid) : L; d.el.querySelector("header p").textContent = tr(`${artist} – ${title} · ${plural(L.length, "version")}, dont ${plural(miss.length, "que tu n’as pas", "que tu n’as pas")}`); fill(bar, L.length > 0 && segmented([{ v: "all", label: `Toutes (${L.length})` }, { v: "miss", label: `Il me manque (${miss.length})` }, { v: "mine", label: `J’ai (${L.length - miss.length})` }], only, (v) => { only = v; draw(); }));
    fill(box, show.length ? show.map((x) => row(x, show)) : h("div.nothing", icon("layers"), h("p", L.length ? "Rien dans cette liste." : "Aucune autre version trouvée sur Deezer ni Apple Music. Les bootlegs sont souvent sur YouTube : regarde dans l’onglet Résultats."), !L.length && h("button.btn.small", { onclick: () => { d.close(); bus.emit("inspect", { uid, tab: "resultats" }); } }, "Voir les résultats"))); };
  const off = bus.on("preview", () => box.querySelectorAll(".pl").forEach((e) => { if (e.dataset.p) fill(e, icon(previewing() === e.dataset.p ? "pause" : "play")); })); d.el.addEventListener("close", off, { once: true });
  try { const r = await api("remixes", { uid }); if (!d.el.isConnected) return; L = r.items; title = r.title; artist = r.artist; draw(); } catch (e) { d.close(); throw e; }
});
bus.on("remixes", ({ uid }) => remixes(uid));
