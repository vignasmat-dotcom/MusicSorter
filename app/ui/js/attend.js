/* Ce qui t'attend : une courte liste, la plus urgente d'abord. Affichée à l'accueil ; chaque ligne mène droit au bon endroit. */
import { h, api, bus, num, plural, base, debounce, time, when } from "./lib.js";
import { S, memo, library, all, track, main, unsure } from "./store.js";
import { cover, remote } from "./parts.js";
import { resume } from "./travaux.js";
import * as maj from "./maj.js";

/* Ce que le moteur a remarqué dans la bibliothèque : titres inversés, style plus juste, meilleure écoute possible. Demandé quand elle change, et seulement si la page le montre. */
export const found = { flips: [], better: [], stale: 0 };
let due = true; const shows = () => ["accueil", "biblio"].includes(S.page);
const look = debounce(async () => {
  if (!library().length || !shows()) return; due = false; const ask = (n) => api(n, {}, { quiet: true }).catch(() => ({})); const [a, b, c] = await Promise.all([ask("inverted"), ask("restyle"), memo.get("ecoute71") ? {} : ask("stale")]);
  Object.assign(found, { flips: a.items || [], better: b.items || [], stale: c.n || 0 }); bus.emit("waiting");
}, 700);
bus.on("library", () => { due = true; look(); }); bus.on("page", () => { if (due && shows()) look(); }); for (const ev of ["work", "news", "update", "tracks", "concerts"]) bus.on(ev, debounce(() => bus.emit("waiting"), 250));
const go = (page, arg) => () => bus.emit("goto", { page, arg });
/* Fin décembre et en janvier : ton année est prête, une seule fois. */
const year = () => { const d = new Date(), y = d.getFullYear() - (d.getMonth() ? 0 : 1); return (d.getMonth() === 0 || (d.getMonth() === 11 && d.getDate() > 9)) && library().length > 7 && !memo.get("annee" + y) ? y : 0; };

export function waiting(home = {}) {
  const w = S.work || {}, L = [], add = (k, ic, t, d, f, more) => L.push({ k, ic, t, d, go: f, ...more }), job = main(), T = all(), ready = T.filter((t) => ["ready", "dup"].includes(t.st) && !t.excl && !t.part), check = ready.filter(unsure).length, u = S.info.update || {};
  if (w.lib) add("lib", "warn", "Ta bibliothèque n’est pas accessible", w.libDrive ? `Rebranche le disque ${w.libDrive}.` : "Rebranche son disque : rien n’est effacé.", go("biblio"));
  if (job) add("job", "ear", job.label || "Je travaille…", job.total ? `${num(job.done || 0)} sur ${num(job.total)}` : "", go("trier"));
  else if (w.left) add("left", "clock", "L’analyse n’est pas finie", `Il reste ${plural(w.left, "morceau", "morceaux")}.`, () => { go("trier")(); return resume(); });
  if (!job && ready.length) add("ranger", "sort", `${plural(ready.length, "morceau prêt", "morceaux prêts")} à ranger`, check ? `dont ${num(check)} à vérifier` : w.name ? `« ${w.name} »` : "", go("trier"), { covers: ready.filter((t) => t.cv).slice(0, 3).map((t) => cover(t, 3)) });
  if (!job && w.fresh) add("fresh", "spark", `${plural(w.fresh, "nouveau morceau", "nouveaux morceaux")} dans « ${base(S.source)} »`, "Je les ajoute à la liste ?", () => { go("trier")(); return api("fresh.add"); });
  const doubts = library().filter(unsure).length; if (doubts) add("doutes", "eye", `${plural(doubts, "morceau", "morceaux")} à vérifier`, "Le style n’est pas sûr : écoute et confirme.", go("biblio", { view: "styles", open: { kind: "genre", name: S.info.doubtsDir } }));
  if (["prete", "dispo"].includes(u.state) && u.installed) add("maj", "dl", `MusicSorter ${(u.version || "").replace(/\.0$/, "")} est ${u.state === "prete" ? "prêt" : "disponible"}`, maj.told(u.news).titre || "", () => maj.open());
  const news = (S.news || []).filter((x) => !x.vu && !x.avenir); if (news.length) add("sorties", "spark", `${plural(news.length, "nouvelle sortie", "nouvelles sorties")} de tes artistes`, [...new Set(news.map((x) => x.artist))].slice(0, 3).join(", "), go("nouveautes"), { covers: news.filter((x) => x.cover).slice(0, 3).map((x) => h("img", { src: remote(x.cover), alt: "" })) });
  const m = home.mix, rec = m?.recs?.find((r) => r.size); if (m) add("mix", "disc", rec ? "Ton dernier mix" : "Ton dernier set", [rec ? time(rec.d) : "", plural(m.n, "morceau", "morceaux"), when(m.t)].filter(Boolean).join(" · "), go("outils", { view: "sets", id: m.id }), { covers: (m.covers || []).map(track).filter((t) => t?.cv).slice(0, 3).map((t) => cover(t, 3)) });
  const y = year(); if (y) add("annee", "year", `Ton année ${y} est prête`, "Tes styles, tes artistes et ton morceau de l’année.", () => { memo.set("annee" + y, true); bus.emit("waiting"); bus.emit("year"); });
  if (found.flips.length) add("inverses", "swap", `${plural(found.flips.length, "morceau a", "morceaux ont")} le titre et l’artiste inversés`, `${found.flips[0].was[0]} – ${found.flips[0].was[1]}`, go("outils", { view: "inverses" }));
  if (found.better.length) add("styles", "tag", `${plural(found.better.length, "morceau irait", "morceaux iraient")} mieux dans un autre style`, [...new Set(found.better.map((x) => x.to))].slice(0, 3).join(", "), go("outils", { view: "restyle" }));
  if (found.stale) add("ecoute", "ear", "J’écoute mieux qu’avant", `${plural(found.stale, "morceau peut", "morceaux peuvent")} en profiter, sans toucher aux fichiers.`, async () => { memo.set("ecoute71", true); found.stale = 0; bus.emit("waiting"); await api("library.relisten"); });
  if (home.never > 4) add("oublies", "sleep", `${num(home.never)} morceaux jamais écoutés`, "Redécouvre ce que tu as oublié.", go("outils", { view: "oublies" }));
  return L;
}
