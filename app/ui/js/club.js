/* « En club » : ce que ce morceau donnera sur un gros système, ce qu'il faut surveiller, et de quoi l'écouter comme là-bas. */
import { h, fill, icon, api, act, bus, dialog, segmented, num, clamp, tr, DEC, animated } from "./lib.js";
import { track } from "./store.js";
import { P, play, pause, room } from "./player.js";

const say = (x, n = 1) => x.toFixed(n).replace(".", DEC), dB = (x) => say(Math.abs(x), Math.abs(x) >= 9.95 ? 0 : 1);
export const VERDICT = { pret: ["Prêt", "check", "Rien ne devrait te surprendre sur un gros système."], attention: ["À surveiller", "eye", "Il passera, avec un œil sur ce qui suit."], non: ["Ça coince", "warn", "Tu l’entendras tout de suite sur un gros système."] };
/* Chaque mesure : son nom, ce que ça veut dire, et quoi faire. `w` : à quoi on compare. */
const CHECK = {
  mono: ["Basses en mono", (c) => (c.level ? [`En mono, ses basses perdent ${dB(c.v)} dB. Un club les joue sur un seul canal.`, "« Réparer » les remet au centre."] : ["Elles gardent toute leur force."])],
  basses: ["Basses", (c, w) => (!c.level ? [`Autant que ${w}.`] : c.v < 0 ? [`${dB(c.v)} dB de moins que ${w} : il paraîtra maigre.`, "Monte un peu les graves en l’amenant."] : ["Elles prennent presque toute la place.", "Baisse un peu les graves."])],
  volume: ["Volume", (c, w) => (!c.level ? [`Aussi fort que ${w}.`] : c.gain >= 4 ? [`${dB(c.gain)} dB moins fort que ${w}.`, "Monte son gain d’autant."] : ["Poussé à fond, sans respiration : il fatigue vite l’oreille.", "Baisse un peu son gain."])],
  pointes: ["Pointes", (c) => (c.level ? [`Ses pointes dépassent le maximum de ${dB(c.v)} dB.`, "Garde de la marge sur le volume général."] : ["Elles restent dans les clous."])],
  coupe: ["Saturation", (c) => (c.level ? [`Ses crêtes sont coupées, ${num(Math.round(c.v))} fois par seconde.`, "« Réparer » les redessine."] : ["Ses crêtes sont entières."])],
  aigus: ["Aigus", (c, w) => (!c.level ? [`Comme ${w}.`] : c.v > 0 ? [`${dB(c.v)} dB de plus que ${w} : ils peuvent piquer.`, "Baisse un peu les aigus."] : [`${dB(c.v)} dB de moins que ${w} : il paraîtra sourd.`, "Monte un peu les aigus."])],
  reste: ["Le reste en mono", (c) => (c.level ? [`En mono, ses mélodies perdent ${dB(c.v)} dB.`, "Beaucoup de clubs jouent tout en mono : tends l’oreille."] : ["Rien ne disparaît."])],
  cote: ["Équilibre", (c) => (c.level ? [c.v > 0 ? `La gauche est plus forte de ${dB(c.v)} dB.` : `La droite est plus forte de ${dB(c.v)} dB.`, "« Réparer » le recentre."] : ["Aussi fort à gauche qu’à droite."])],
  fichier: ["Fichier", (c) => (c.v === "abîmée" ? ["Ce fichier est abîmé.", "Cherche une autre copie."] : c.level ? [c.kbps ? `Il ne vaut qu’un MP3 de ${c.kbps} kbps : les aigus manquent, et ça s’entend fort.` : "Sa qualité est basse, et ça s’entend fort.", "Cherche une meilleure copie."] : ["Assez bon pour jouer fort."])],
};
export const nameOf = (k) => CHECK[k][0];
export const tell = (c, w = tr("ta musique")) => CHECK[c.k][1](c, w).map((x) => tr(x));
const FIX = { coupe: "coupe", mono: "mono", cote: "cote" };
export const fixes = (bad) => Object.fromEntries(bad.filter((c) => FIX[c.k]).map((c) => [FIX[c.k], true]));
export const chip = (v) => h("span.cb-v", { "data-v": v }, icon(VERDICT[v][1]), VERDICT[v][0]);

/* ------------------------------------------------------------------ sa courbe, et celle de ta musique */
const LO = -38, HI = -4, NS = "http://www.w3.org/2000/svg", MARKS = { 30: "30", 63: "60", 125: "125", 250: "250", 500: "500", 1000: "1 k", 2000: "2 k", 4000: "4 k", 8000: "8 k", 16000: "16 k" };
function curve(r, other) {
  const n = r.bands.length, y = (v) => clamp((v - LO) / (HI - LO), 0.015, 1), svg = (t, a, ...kids) => { const e = document.createElementNS(NS, t); for (const [k, v] of Object.entries(a)) e.setAttribute(k, v); e.append(...kids); return e; }, low = r.checks.find((c) => c.k === "basses")?.level, air = r.checks.find((c) => c.k === "aigus")?.level;
  const pts = r.ref.map((v, i) => [(i + 0.5) * 10, 100 - 100 * y(v)]), path = pts.map(([a, b], i) => { if (!i) return `M${a} ${b}`; const [x0, y0] = pts[i - 1], m = (x0 + a) / 2; return `C${m} ${y0} ${m} ${b} ${a} ${b}`; }).join("");
  const line = () => svg("path", { d: path, fill: "none", "vector-effect": "non-scaling-stroke" }), back = line(), top = line(); back.setAttribute("class", "cb-l0"); top.setAttribute("class", "cb-l");
  const bars = r.bands.map((v, i) => { const d = v - r.ref[i]; return h("i.cb-b", { style: { "--y": y(v), "--i": i }, "data-hot": (r.hz[i] < 120 && low) || (r.hz[i] > 6000 && air) ? "1" : undefined, "data-tip": `${r.hz[i] < 1000 ? r.hz[i] + " Hz" : say(r.hz[i] / 1000) + " kHz"} · ${Math.abs(d) < 0.5 ? tr("comme d’habitude") : `${d > 0 ? "+" : "−"}${say(Math.abs(d))} dB`}` }, h("b")); });
  const near = (f) => r.hz.reduce((b, v, i) => (Math.abs(Math.log(v / f)) < Math.abs(Math.log(r.hz[b] / f)) ? i : b), 0);
  return h("figure.cb-f", h("div.cb-legend", h("span", h("i.cb-k"), "Ce morceau"), h("span", h("i.cb-k.line"), other)), h("div.cb-plot" + (animated() ? ".in" : ""), bars, svg("svg", { viewBox: `0 0 ${n * 10} 100`, preserveAspectRatio: "none", "aria-hidden": "true" }, back, top)), h("div.cb-x", Object.entries(MARKS).map(([f, l]) => h("span", { style: { left: `${((near(+f) + 0.5) / n) * 100}%` } }, l)), h("em", "Hz")));
}

/* ------------------------------------------------------------------ la fenêtre */
const ROOMS = [{ v: "", label: "Ici" }, { v: "club", label: "Comme en club" }, { v: "mono", label: "En mono" }, { v: "basses", label: "Les basses seules" }];
export const club = act(async (uid) => {
  const t = track(uid); if (!t) return; let r = null, here = ""; const box = h("div.cb"), d = dialog({ title: "En club", sub: `${t.artist || tr("Artiste inconnu")} – ${t.title || t.file}`, cls: "cb-dlg", body: box }); fill(box, h("div.at-wait", h("i.scan.big"), h("p", "Je l’écoute comme un gros système…")));
  const mine = () => P.kind === "track" && P.uid === uid, on = () => mine() && P.playing, drop = () => (mine() ? P.cues.find((c) => c.kind === "drop")?.pos : 0) || (t.dur || 0) * 0.35; let go = null, seg = null;
  const listen = act(async () => { if (on()) return pause(); await play(uid, mine() ? {} : { at: (await api("detail", { uid }, { quiet: true }).catch(() => null))?.cues?.find((c) => c.kind === "drop")?.pos || drop() }); });
  const face = () => go && fill(go, icon(on() ? "pause" : "play"), on() ? "Pause" : "Écouter son drop"), off = [bus.on("playstate", face), bus.on("playing", face)]; d.el.addEventListener("close", () => { for (const f of off) f(); room(""); }, { once: true });
  try { r = await api("club", { uid }); } catch (e) { d.close(); throw e; } if (!d.el.isConnected) return; bus.emit("clubbed", { uid, verdict: r.verdict });
  const w = r.n ? tr(`tes ${num(r.n)} autres morceaux du même style`) : tr("un morceau d’électro du commerce"), bad = r.checks.filter((c) => c.level).sort((a, b) => b.level - a.level), fine = r.checks.filter((c) => !c.level), V = VERDICT[r.verdict];
  const line = (c) => { const [what, todo] = tell(c, w); return h("div.set-r.at-r", { "data-on": c.level, "data-l": c.level }, icon(c.level > 1 ? "warn" : "eye"), h("div.grow", h("b", CHECK[c.k][0]), h("small", what, todo && " ", todo))); };
  fill(box, h("div.cb-top", { "data-v": r.verdict }, h("b", V[0]), h("p", V[2])), curve(r, r.n ? `Ta musique du même style (${num(r.n)})` : "Morceaux d’électro du commerce"),
    h("div.at-row", (seg = segmented(ROOMS, here, (v) => { here = v; room(v); if (!on()) listen(); }, "small")), h("span.grow"), (go = h("button.btn.at-go", { onclick: listen }))),
    bad.length > 0 && h("div.set-box", bad.map(line)), fine.length > 0 && h("div.cb-fine", fine.map((c) => h("span", { "data-tip": tell(c, w).join(" ") }, icon("check"), CHECK[c.k][0])))); void seg; face();
  const fix = fixes(bad), can = r.fix && Object.keys(fix).length > 0; d.setActions([{ label: "Fermer", primary: !can }, can && { label: "Réparer", icon: "bolt", primary: true, onclick: () => setTimeout(() => bus.emit("repair-ask", { uid, want: fix }), 200) }].filter(Boolean));
});
bus.on("club-ask", ({ uid }) => club(uid));
