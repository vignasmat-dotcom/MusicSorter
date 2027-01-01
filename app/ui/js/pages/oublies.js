/* « Jamais écoutés » : ce qui dort dans ta bibliothèque. Tu écoutes les drops à la suite, tu gardes ou tu archives. */
import { h, fill, icon, api, act, bus, num, plural, segmented, confirm, toast } from "../lib.js";
import { memo, library, track } from "../store.js";
import { TrackList } from "../list.js";
import { P, play, release } from "../player.js";
import * as side from "../inspector.js";

let list = null, span = 0, tour = null;
const cut = () => (span ? Date.now() / 1000 - span * 30.4 * 86400 : 0), asleep = (t) => (span ? (t.lp || 0) < cut() : !t.pl && !t.lp);
const stop = () => { if (!tour) return; clearTimeout(tour.id); tour = null; paint(); };
let paint = () => {};
export function oublies(head, body, soft) {
  if (soft && list && body.contains(list.el)) return paint(); span = memo.get("oublies", 0); list?.destroy?.(); const bar = h("div.ob-bar"), host = h("div.list-host"), act_ = h("div.row"); let sel = [];
  const ts = () => library().filter(asleep).sort((a, b) => String(a.added || "").localeCompare(String(b.added || "")));
  const pick = () => (sel.length ? sel : list.flat.map((r) => r.u)).filter((u) => track(u));
  /* Douze secondes du drop de chacun, l'un après l'autre. */
  const next = async () => { if (!tour) return; const u = tour.L[tour.i]; if (!u || !track(u)) { if (++tour.i >= tour.L.length) return stop(); return next(); } const my = tour, d = await api("detail", { uid: u }, { quiet: true }).catch(() => null); if (tour !== my) return; const t = track(u), c = d?.cues?.find((x) => x.kind === "drop")?.pos, at = Math.max(0, c != null ? c - 2 : t.dur * 0.35); tour.uid = u; play(u, { at, queue: tour.L }); list.select([u], u); list.reveal(u, true); paint(); clearTimeout(my.id); my.id = setTimeout(() => { if (tour === my && P.playing) { my.i++; next(); } else if (tour === my) stop(); }, 12000); };
  const seen = act(async (u) => { const all = list.flat.map((r) => r.u), i = Math.max(0, all.indexOf(u[0])); await api("play.seen", { uids: u }); if (tour) { tour.i++; next(); } else if (all[i + 1]) list.select([all[i + 1]], all[i + 1]); });
  const away = act(async (u) => { if (u.length > 3 && !(await confirm(`Archiver ${plural(u.length, "morceau", "morceaux")} ?`, ["Ils partent dans le dossier « _Archives » de ta bibliothèque. Rien n’est effacé.", "Tu peux annuler dans Outils › Historique."], "Archiver"))) return; if (u.includes(P.uid)) release(); const on = tour; if (on) { on.L = on.L.filter((x) => !u.includes(x)); } const r = await api("archive", { uids: u }); toast(`${plural(r.n, "morceau archivé", "morceaux archivés")}`, "ok", { action: act(async () => { const { items } = await api("history"), l = items.find((x) => x.undoable && x.kind === "archiver"); if (l) await api("undo", { id: l.id }); }), label: "Annuler" }); if (on && tour === on) next(); });
  paint = () => {
    const L = ts(), n = L.length, all = library().length, k = sel.length; head("Jamais écoutés", all ? `${plural(n, "morceau dort", "morceaux dorment")} dans ta bibliothèque${n ? `, soit ${Math.round((100 * n) / all)} %` : ""}. Je compte tes écoutes ici depuis la version 7.2, plus celles de rekordbox si tu as lié ta collection.` : "Range d’abord de la musique.");
    fill(bar, segmented([{ v: 0, label: "Jamais" }, { v: 6, label: "Pas depuis 6 mois" }, { v: 12, label: "Pas depuis 1 an" }], span, (v) => { span = +v; memo.set("oublies", span); sel = []; stop(); paint(); }), h("span.grow"), n > 1 && h("button.btn.small", { "data-tip": "Un drop, une touche : garder, mettre de côté ou changer de style", onclick: () => bus.emit("goto", { page: "outils", arg: { view: "eclair", uids: pick() } }) }, icon("bolt"), "Tri éclair"), act_);
    fill(act_, n > 0 && (tour ? h("button.btn.small", { onclick: stop }, icon("pause"), `Arrêter (${num(tour.i + 1)} sur ${num(tour.L.length)})`) : h("button.btn.small.primary", { "data-tip": "Douze secondes du drop de chacun", onclick: () => { tour = { L: pick(), i: 0, id: 0 }; next(); } }, icon("play"), k > 1 ? `Écouter ces ${num(k)} drops` : "Écouter les drops à la suite")), (k > 0 || tour) && h("button.btn.small", { onclick: () => seen(tour ? [tour.uid] : sel) }, icon("check"), k > 1 && !tour ? "Je les garde" : "Je le garde"), (k > 0 || tour) && h("button.btn.small", { onclick: () => away(tour ? [tour.uid] : sel) }, icon("archive"), "Archiver"));
    list.setItems(L.map((t) => t.uid));
  };
  fill(body, bar, host); body.classList.add("flush");
  list = new TrackList(host, { cols: ["title", "wave", "genre", "bpm", "cam", "energy", "rating", "added"], sort: null, onselect: (x) => { sel = x; if (tour && x[0] !== tour.uid) stop(); else paint_(); side.show(x); }, empty: () => h("div.nothing.tall", icon("check"), h("p", span ? "Tout a été écouté récemment. Belle collection vivante !" : "Tu as tout écouté au moins une fois.")) });
  const paint_ = () => { const s = list.view.scrollTop; paint(); list.view.scrollTop = s; }; paint();
}
export function leave(body) { stop(); body.classList.remove("flush"); side.hide(); list = null; paint = () => {}; }

