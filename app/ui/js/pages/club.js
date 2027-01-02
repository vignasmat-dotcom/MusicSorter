/* Outils › Test club : toute ta musique, et ce qu'il faut regarder avant de la jouer fort. */
import { h, fill, icon, api, act, bus, num, plural, calmly, tr } from "../lib.js";
import { S, track } from "../store.js";
import { cover, shopMenu } from "../parts.js";
import { play, P, toggle } from "../player.js";
import { nameOf, tell, fixes, VERDICT } from "../club.js";

let head = () => {}, body = null, R = null, only = "";
const open = () => body?.isConnected && body.querySelector(".cb-page"), job = () => S.jobs.get("club");
export async function testClub(hd, bd) { head = hd; body = bd; R = null; only = ""; head("Test club", "Est-ce que ça sonnera sur un gros système ?"); fill(body, h("div.cb-page", h("div.skeleton", h("i"), h("i"), h("i")))); R = await api("clubs"); draw(); }
const again = calmly(async () => { if (!open()) return; const r = await api("clubs", {}, { quiet: true }).catch(() => null); if (r && open()) { R = r; draw(); } }, 1200);
export const live = () => { bus.on("clubs", again); bus.on("library", again); bus.on("clubbed", again); bus.on("job", (j) => { if (j.id !== "club" || !open()) return; if (j.state !== "run") again(); else { const e = body.querySelector(".cb-left"); if (e) e.textContent = tr(`${num(j.done || 0)} sur ${num(j.total || 0)}`); } }); const f = () => { if (open()) for (const e of body.querySelectorAll("[data-u]")) fill(e, icon(on(+e.dataset.u) ? "pause" : "play")); }; bus.on("playstate", f); bus.on("playing", f); };
const on = (u) => P.kind === "track" && P.uid === u && P.playing;
/* Le plus gênant d'abord ; un fichier de mauvaise qualité mène aux magasins, le reste à la réparation. */
function row(x) {
  const t = track(x.uid); if (!t) return null; const bad = [...x.bad].sort((a, b) => b.level - a.level), fix = fixes(bad), file = bad.find((c) => c.k === "fichier");
  return h("div.cb-r", h("button.res-art", { "aria-label": "Écouter", onclick: () => (on(t.uid) ? toggle() : play(t.uid, { at: (t.dur || 0) * 0.35, queue: R.items.map((y) => y.uid) })) }, cover(t, 3.25), h("span.pl", { "data-u": t.uid }, icon(on(t.uid) ? "pause" : "play"))),
    h("button.names.left", { onclick: () => bus.emit("club-ask", { uid: t.uid }) }, h("b", t.title || t.file), h("small", t.artist || "Artiste inconnu")), h("div.cb-why", bad.slice(0, 3).map((c) => h("span", { "data-l": c.level, "data-tip": tell(c).join(" ") }, nameOf(c.k)))),
    h("div.row.end", file && !Object.keys(fix).length ? h("button.btn.small", { onclick: (e) => shopMenu(e.currentTarget, t) }, icon("link"), "Où le trouver") : t.lib && Object.keys(fix).length > 0 && h("button.btn.small", { onclick: () => bus.emit("repair-ask", { uid: t.uid, want: fix }) }, icon("bolt"), "Réparer"), h("button.btn.small", { onclick: () => bus.emit("club-ask", { uid: t.uid }) }, "Voir")));
}
function draw() {
  if (!R || !body?.isConnected) return; const sc = body.scrollTop, run = job(), all = R.n.pret + R.n.attention + R.n.non, shown = R.items.filter((x) => !only || x.verdict === only);
  head("Test club", run ? "J’écoute ta musique comme un gros système…" : all ? `${plural(all, "morceau testé", "morceaux testés")}.` : "Basses, volume, saturation : est-ce que ça sonnera sur un gros système ?", run ? h("span.cb-run", h("i.spin"), h("span.mono.cb-left", `${num(run.done || 0)} sur ${num(run.total || R.left)}`), h("button.btn", { onclick: act(() => api("stop", { job: "club" })) }, icon("x"), "Arrêter")) : R.left > 0 && h("button.btn" + (all ? "" : ".primary"), { onclick: act(async () => { await api("clubs.check"); draw(); }) }, icon("ear"), `Tester ${plural(R.left, "morceau", "morceaux")}`));
  const big = (v) => h("button.cb-n", { "data-v": v, "aria-pressed": String(only === v), disabled: v === "pret" || !R.n[v], onclick: () => { only = only === v ? "" : v; draw(); } }, h("b", num(R.n[v])), h("span", icon(VERDICT[v][1]), { pret: R.n.pret > 1 ? "prêts" : "prêt", attention: "à surveiller", non: "à écarter ou à réparer" }[v]));
  fill(body, h("div.cb-page", all > 0 && h("div.cb-ns", ["pret", "attention", "non"].map(big)), !all ? h("div.nothing", icon("party"), h("p", run ? "Les premiers résultats arrivent." : "Je mesure chaque morceau : ses basses en mono, son volume, ses crêtes, son équilibre. Une seconde par morceau, et une seule fois.")) : shown.length ? h("div.cb-list", shown.slice(0, 400).map(row)) : h("div.nothing", icon("check"), h("p", run ? "Rien à signaler pour l’instant." : "Tout est prêt pour un gros système.")))); body.scrollTop = sc;
}
