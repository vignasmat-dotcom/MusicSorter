/* « Serato, Traktor, VirtualDJ » : la bibliothèque, ses repères et ses playlists dans les autres logiciels DJ. */
import { $, h, fill, icon, api, act, bus, num, plural, base, toast, confirm, toggle, tr } from "../lib.js";
import { S, set } from "../store.js";

let head = () => {}, body = null, d = null; const done = {};                     // le dernier envoi de chacun, le temps de la séance
const KEYS = ["serato", "traktor", "virtualdj"], NAME = { serato: "Serato", traktor: "Traktor", virtualdj: "VirtualDJ" }, busy = () => S.jobs.get("autres");
const WHAT = {
  serato: "Une caisse par style, par playlist et par set. Les repères vont dans les fichiers, là où Serato les lit.",
  traktor: "Un dossier « _Traktor » dans ta musique : toute la collection avec ses repères, et un fichier par playlist.",
  virtualdj: "Une liste par style, par playlist et par set, dans « My Lists ». Les repères, VirtualDJ les lit dans tes fichiers.",
};
const NEXT = {
  serato: ["Ouvre Serato : la caisse « MusicSorter » est dans la liste, à gauche.", "Laisse-le analyser les morceaux une première fois : il dessine ses ondes, tes repères restent."],
  traktor: ["Dans Traktor, clic droit sur « Track Collection », puis « Import another Collection ».", "Choisis « MusicSorter.nml », et garde les infos de la collection plutôt que celles des fichiers.", "Clic droit sur « Playlists », puis « Import Playlist » : un fichier par liste, dans « _Traktor », « Playlists »."],
  virtualdj: ["Ouvre VirtualDJ : « My Lists », puis « MusicSorter ».", "Il connaît déjà ces morceaux ? Mets son réglage « getCuesFromTags » sur « always », sélectionne-les, puis « Reload tags »."],
};
export async function autres(hd, bd) { head = hd; body = bd; head("Serato, Traktor, VirtualDJ", "Ta bibliothèque, tes repères et tes playlists dans un autre logiciel DJ."); await load(); }
const load = async () => { try { d = await api("others", {}, { quiet: true }); } catch { d = null; } draw(); };
export const live = () => {
  bus.on("job", (j) => { if (j.id !== "autres" || !body?.isConnected || !$(".ot", body)) return; const b = $(".m3-bar", body); if (j.state === "run" && b) return bar(j); draw(); });
  bus.on("others", (r) => { if (r.to) done[r.to] = r; else for (const k of KEYS) delete done[k]; if (body?.isConnected && $(".ot", body)) load(); else if (r.to) toast(`${NAME[r.to]} : c’est prêt.`, "ok", { action: () => bus.emit("goto", { page: "outils", arg: { view: "autres" } }), label: "Voir" }); });
};
const bar = (j) => { const b = $(".m3-bar", body); if (!b) return; b.style.setProperty("--p", j.total ? j.done / j.total : 0); $(".ot-n", body).textContent = j.total ? tr(`${num(j.done || 0)} sur ${num(j.total)}`) : "…"; };
const send = act(async (to, over) => { await api("others.send", { to, over: !!over }); delete done[to]; draw(); });
function end(k, r) {
  const over = act(async () => { if (await confirm("Mettre tes repères à la place ?", [`${plural(r.kept, "fichier a", "fichiers ont")} déjà des repères, posés dans Serato ou par Mixed In Key (« Cue 1 », « Cue 2 »…).`, "Les anciens sont gardés de côté : « Retirer les repères » les remet."], "Remplacer")) send(k, true); });
  return h("div.ot-end", h("p.ot-ok", icon(r.stopped ? "warn" : "check"), h("b", r.stopped ? "Arrêté avant la fin." : k === "serato" ? plural(r.lists, "caisse prête", "caisses prêtes") : plural(r.lists, "playlist prête", "playlists prêtes")), h("span.dim", `${plural(r.cues, "morceau", "morceaux")} avec tes repères`)),
    r.kept > 0 && h("p.ot-kept", h("span", `${plural(r.kept, "fichier avait", "fichiers avaient")} déjà des repères : je n’y ai pas touché.`), h("button.btn.small", { onclick: over }, "Mettre les miens à la place")),
    r.bad?.length > 0 && h("div.m3-bad", r.bad.slice(0, 12).map((x) => h("p", h("b", x.file), h("small", x.why)))),
    !r.stopped && h("ol.ot-next", NEXT[k].map((x) => h("li", x))), h("button.btn.small", { onclick: act(() => api("open", { path: r.dir })) }, icon("folder"), "Montrer"));
}
function card(k) {
  const me = d[k], j = busy(), on = j && j.label?.includes(NAME[k]), r = done[k], can = k !== "virtualdj" || me.found;
  return h("section.ot-card" + (on ? ".on" : ""), { "data-k": k }, h("div.ot-h", h("span.ot-l." + k, NAME[k][0]), h("h2", NAME[k]), h("span.grow"), h("span.chip" + (me.found ? ".ok" : ""), me.found ? "Sur ce PC" : "Pas trouvé sur ce PC")), h("p.dim", WHAT[k]),
    on ? h("div.ot-run", h("i.m3-bar"), h("span.mono.ot-n"), h("button.btn.small", { onclick: act(() => api("stop", { job: "autres" })) }, "Arrêter")) : h("button.btn" + (me.found || k === "traktor" ? ".primary" : ""), { disabled: !!j || !can || !d.n, "data-tip": !can ? "Lance VirtualDJ une fois sur ce PC, puis reviens ici." : undefined, onclick: () => send(k) }, icon("send"), k === "traktor" ? "Préparer les fichiers" : `Envoyer vers ${NAME[k]}`),
    r && !on && end(k, r));
}
function draw() {
  if (!d) return fill(body, h("div.nothing.tall", icon("warn"), h("p", "Je n’arrive pas à lire ta bibliothèque.")));
  const lists = d.lists.reduce((a, [, n]) => a + n, 0);
  const grid = h("div.set-box", h("div.set-r", h("div.grow", h("b", "Envoyer la grille de tempo"), h("small", "Utile si l’autre logiciel se trompe de premier temps. Une grille déjà posée chez lui reste.")), toggle(d.grid, act(async (v) => { d.grid = v; await set({ rb_grid: v }); }), "Envoyer la grille de tempo")),
    d.written > 0 && h("div.set-r", h("div.grow", h("b", "Retirer les repères de mes fichiers"), h("small", `${plural(d.written, "fichier porte", "fichiers portent")} des repères lisibles par Serato et VirtualDJ. Ceux que tu as changés là-bas restent.`)), h("button.btn.small", { disabled: !!busy(), onclick: act(() => api("others.clean")) }, "Retirer")));
  fill(body, h("div.ot", h("p.ot-sum", h("b", plural(d.n, "morceau", "morceaux")), h("i"), h("b", plural(d.cues, "morceau avec des repères", "morceaux avec des repères")), h("i"), h("b", plural(lists, "playlist", "playlists"))),
    h("div.ot-cards", KEYS.map(card)), d.deaf > 0 && h("p.dim.ot-deaf", icon("info"), `${plural(d.deaf, "morceau en WAV, M4A ou OGG part", "morceaux en WAV, M4A ou OGG partent")} sans repères vers Serato et VirtualDJ : ils ne savent pas les y lire.`), grid));
  const j = busy(); if (j) bar(j);
}
