/* « Même kick » : pars d'un kick que tu aimes, voici ceux de ta musique qui tapent pareil. Chacun part sur son drop, pour comparer. */
import { h, fill, icon, api, act, bus, dialog, num, plural, tr } from "./lib.js";
import { S, track } from "./store.js";
import { cover, keyPill } from "./parts.js";
import { play, toggle, P } from "./player.js";

const SAY = ["", "Un air de famille", "Ça y ressemble", "Proche", "Très proche", "Le même, ou presque"];
const nearness = (n) => h("span.vo-b", { "data-n": n, "data-tip": SAY[n], role: "img", "aria-label": tr(SAY[n] || "") }, [1, 2, 3, 4, 5].map((i) => h("i" + (i <= n ? ".on" : ""))));
/* La silhouette du coup : le grave en hauteur, l'attaque et le grain par-dessus. `s` : sept instants du grave, puis dix du reste. */
export const shape = (s, cls = "") => h("span.kk" + cls, { "aria-hidden": "true" }, s?.length === 17 ? Array.from({ length: 10 }, (_, i) => { const x = (i * 6) / 9, a = Math.floor(x), lo = s[a] + (s[Math.min(6, a + 1)] - s[a]) * (x - a); return h("i", { style: { "--a": `${Math.max(7, lo)}%`, "--b": `${Math.max(3, s[7 + i])}%` } }); }) : null);

export const kicks = act(async (uid) => {
  const t = track(uid); if (!t) return; let r = null, seen = 0, say = null; const top = h("div.kk-top"), box = h("div.rx");
  const d = dialog({ title: "Même kick", sub: `${t.artist || tr("Artiste inconnu")} – ${t.title || t.file}`, cls: "vo-dlg", body: h("div", top, box) }); fill(box, h("div.wk", h("i.scan.big"), h("p", "J’écoute sa grosse caisse…")));
  const on = (u) => P.kind === "track" && P.uid === u, hit = (x) => () => { if (on(x.uid) && P.playing) return toggle(); play(x.uid, { at: x.at, queue: [uid, ...r.items.map((y) => y.uid)] }); };
  const go = (x) => h("button.res-art", { "aria-label": "Écouter son drop", onclick: hit(x) }, cover(track(x.uid), 2.75), h("span.pl", { "data-u": x.uid }, icon(on(x.uid) && P.playing ? "pause" : "play")));
  const line = (x) => { const y = track(x.uid); return y && h("div.vo-r.kk-r", { "aria-current": String(on(x.uid)) }, go(x), h("div.names", h("b", y.title || y.file), h("small", y.artist || "Artiste inconnu")), nearness(x.near), shape(x.shape), h("span.mono.dim.vo-t", y.bpm > 0 ? `${num(Math.round(y.bpm))} BPM` : ""), keyPill(y.cam, y.key, y), h("div.row.end", h("button.btn.small", { onclick: () => { d.close(); bus.emit("inspect", { uid: y.uid }); } }, "Voir ses infos"))); };
  const left = () => { const j = S.jobs.get("kicks"); return tr(`J’écoute tes autres kicks : ${num(j?.done || 0)} sur ${num(j?.total || r.less)}`); };
  const draw = () => {
    if (!d.el.isConnected || !r) return; const sc = box.closest(".dlg-body"), y = sc.scrollTop, work = S.jobs.has("kicks");
    fill(top, r.heard && h("button.kk-big", { "aria-label": "Écouter son drop", onclick: hit({ uid, at: r.at }) }, shape(r.shape, ".xl"), h("span.kk-go", { "data-u": uid }, icon(on(uid) && P.playing ? "pause" : "play")), h("span", "Le sien")), r.less > 0 && h("span.dim.small.vo-p", work && h("i.spin"), (say = h("span", work ? left() : plural(r.less, "morceau pas encore écouté", "morceaux pas encore écoutés")))));
    const X = r.items.map(line).filter(Boolean); fill(box, X.length ? X : h("div.nothing", icon("kick"), h("p", !r.heard ? "Je n’entends pas de grosse caisse régulière dans ce morceau : rien à comparer." : work ? "Les plus proches s’affichent ici au fur et à mesure." : "Aucun autre kick de ta musique ne lui ressemble vraiment."))); sc.scrollTop = y;
  };
  const again = async () => { seen = performance.now(); const x = await api("kicks", { uid, listen: false }, { quiet: true }).catch(() => null); if (x) { r = x; draw(); } };
  const play_ = () => { for (const e of d.el.querySelectorAll("[data-u]")) fill(e, icon(on(+e.dataset.u) && P.playing ? "pause" : "play")); for (const e of box.querySelectorAll(".kk-r")) e.setAttribute("aria-current", String(on(+e.querySelector("[data-u]").dataset.u))); };
  const off = [bus.on("kicks", () => performance.now() - seen > 1500 && again()), bus.on("job", (j) => { if (j.id !== "kicks") return; if (j.state !== "run") again(); else if (say?.isConnected) say.textContent = left(); }), bus.on("playstate", play_), bus.on("playing", play_)];
  d.el.addEventListener("close", () => { for (const f of off) f(); }, { once: true });
  try { r = await api("kicks", { uid }); draw(); } catch (e) { d.close(); throw e; }
});
bus.on("kicks-ask", ({ uid }) => kicks(uid));
