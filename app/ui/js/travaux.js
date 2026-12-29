/* Le travail en cours : enregistré tout seul, repris plus tard, et prévenu quand un dossier manque. */
import { h, fill, icon, api, act, bus, num, plural, base, toast, dialog, confirm, menu, when } from "./lib.js";
import { S, memo, all, main } from "./store.js";
import { pickFolder } from "./parts.js";

const W = () => S.work || {};
const on = (d) => (d ? ` (disque ${d})` : "");
const busy = () => main();

/* ------------------------------------------------------------------ la petite pastille « Enregistré » */
export function savedMark() {
  const w = W(); if (!w.id) return null;
  return w.error ? h("button.link.small.warnc", { "data-tip": `Le travail n’a pas pu être écrit : ${w.error}. Je réessaie tout seul.`, onclick: save }, icon("warn"), "Pas enregistré")
    : h("button.link.small.saved", { "data-tip": "Ta liste, tes corrections et tes vérifications sont gardées au fur et à mesure. Clique pour voir tes travaux.", onclick: works }, icon("check"), "Travail enregistré");
}
export const save = act(async () => { const r = await api("work.save"); if (r.ok && r.n) toast(`Travail enregistré : ${plural(r.n, "morceau", "morceaux")}`, "ok"); else if (r.ok) toast("Rien à enregistrer : la liste est vide."); });
export const resume = act(async () => { await api("resume"); });

/* ------------------------------------------------------------------ le bandeau : une seule chose à la fois, la plus importante */
const find = (e, old, title) => pickFolder(e.currentTarget, { title, value: "", onpick: act(async (p) => { const r = await api("relocate", { folder: p, old }); toast(`Retrouvé : ${plural(r.n, "morceau", "morceaux")}`, "ok"); }) });
const retry = act(async (e) => { const b = e.currentTarget; b.disabled = true; const w = await api("look").finally(() => { b.disabled = false; }); S.work = w; bus.emit("work"); if (w.away.length || w.lib) toast("Toujours pas là. Vérifie que le disque est bien branché."); });
const btn = (label, onclick, cls = "") => h("button.btn.small" + cls, { onclick }, label);
const later = (k) => { hidden = k; bus.emit("work"); };
let hidden = "";                                        // « plus tard » : jusqu'à ce que ça change

function what(page) {
  const w = W(), job = busy();
  if (w.lib) return { k: "lib", ic: "warn", cls: ".warn", t: `Ta bibliothèque n’est pas accessible${on(w.libDrive)}.`, d: w.libCopy ? "Tu la vois d’après ma copie. Rebranche-la pour écouter ou corriger." : "Rebranche son disque : rien n’est effacé.",
    b: [btn("Réessayer", retry), btn("Où est-elle ?", (e) => find(e, w.lib, "Où est ta bibliothèque ?")), h("button.ico.small", { "aria-label": "Autres choix", onclick: (e) => menu(e.currentTarget, [{ label: "Repartir d’une bibliothèque vide…", icon: "plus", onclick: again }]) }, icon("dots"))] };
  if (page !== "trier") return null;
  if (w.away?.length) return { k: "away", ic: "warn", cls: ".warn", t: `« ${w.awayName} » n’est pas accessible${on(w.drive)}.`, d: "Rien n’est perdu : tu peux continuer à vérifier.", b: [btn("Réessayer", retry), btn("Où est-il ?", (e) => find(e, w.away[0], `Où est « ${w.awayName} » ?`))] };
  if (job) return null;
  if (w.left) return { k: `left${w.left}`, ic: "clock", t: S.tracks.size ? `L’analyse n’est pas finie : il reste ${plural(w.left, "morceau", "morceaux")}.` : `${plural(w.left, "morceau", "morceaux")} à analyser.`, d: "Ce qui est déjà fait n’est pas refait.", b: [btn("Reprendre l’analyse", resume, ".primary")], no: 1 };
  if (w.fresh) return { k: `fresh${w.fresh}`, ic: "spark", t: `${plural(w.fresh, "nouveau morceau", "nouveaux morceaux")} dans « ${base(S.source)} ».`, d: "Le reste de ta liste ne bouge pas.", b: [btn("Les ajouter", act(() => api("fresh.add")), ".primary"), h("button.link.small", { onclick: act(() => api("fresh.skip")) }, "Ignorer")] };
  if (w.absent) return { k: `absent${w.absent}`, ic: "search", t: `${plural(w.absent, "fichier introuvable", "fichiers introuvables")}.`, d: "Déplacés ou effacés. Je les garde en gris, au cas où ils reviennent.", b: [btn("Les voir", () => bus.emit("goto", { page: "trier", arg: { filter: "away" } })), btn("Les retirer", act(() => api("absent.drop")))], no: 1 };
  return null;
}
const again = act(async () => { if (await confirm("Repartir d’une bibliothèque vide ?", [`Un dossier vide sera créé ici : ${W().lib}`, "À faire seulement si tu as effacé l’ancienne exprès."], "Repartir de zéro", { danger: true })) await api("library.new"); });
/* Remplit `el` ; ne redessine que si le message change. */
export function notice(el, page = "trier") {
  let n = what(page); if (n && n.k === hidden) n = null; const sig = n ? n.k + n.t + n.d : "";
  if (el.dataset.sig === sig) return; el.dataset.sig = sig; el.className = "notice" + (n ? " on" + (n.cls || "").replace(".", " ") : "");
  fill(el, n && [icon(n.ic), h("span.grow", h("b", n.t), " ", h("span", n.d)), h("span.row", n.b, n.no && h("button.ico.small", { "aria-label": "Plus tard", "data-tip": "Plus tard", onclick: () => later(n.k) }, icon("x")))]);
}

/* ------------------------------------------------------------------ tous les travaux gardés */
const state = (w) => [w.ready ? plural(w.ready, "prêt") : "", w.seen ? plural(w.seen, "vérifié") : "", w.done ? plural(w.done, "rangé") : "", w.left ? `${num(w.left)} à analyser` : ""].filter(Boolean).join(" · ") || "vide";
export const openWork = act(async (id) => { const r = await api("work.open", { id }); bus.emit("goto", { page: "trier" }); toast(`Repris : ${plural(r.n, "morceau", "morceaux")}`, "ok"); });
export async function lastWorks() { return (await api("work.list", {}, { quiet: true }).catch(() => ({ items: [] }))).items; }
export const row = (w, close = () => {}, redo = () => {}) => {
  const name = h("b.ell", w.name || base(w.source) || "Sans nom");
  const edit = () => { let over = false; const i = h("input.txt", { value: name.textContent, maxlength: "80", "aria-label": "Nom du travail" }), end = act(async (ok) => { if (over) return; over = true; const v = i.value.trim(); i.replaceWith(name); if (ok && v && v !== name.textContent) { name.textContent = v; await api("work.rename", { id: w.id, name: v }); } });
    i.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") end(true); if (e.key === "Escape") { e.preventDefault(); end(false); } }); i.addEventListener("blur", () => end(true)); name.replaceWith(i); i.focus(); i.select(); };
  const drop = act(async () => { if (!(await confirm("Effacer ce travail ?", [`« ${w.name} » : la liste, les corrections et les vérifications.`, "Ta musique n’est pas touchée."], "Effacer", { danger: true }))) return; await api("work.delete", { id: w.id }); redo(); });
  return h("div.wk-r" + (w.now ? ".now" : ""), icon(w.broken ? "warn" : w.here ? "save" : "ban"), h("div.wk-t", name, h("small", { "data-tip": w.source }, w.broken ? "Fichier abîmé" : `${plural(w.n, "morceau", "morceaux")} · ${state(w)}`), h("small.dim", `${when(w.saved)}${w.here || w.broken ? "" : " · dossier pas accessible en ce moment"}`)),
    w.now ? h("span.tagx.okc", "ouvert") : h("button.btn.small.primary", { onclick: () => { close(); openWork(w.id); } }, "Reprendre"),
    h("button.ico.small", { "aria-label": "Renommer", "data-tip": "Renommer", onclick: edit }, icon("edit")), h("button.ico.small", { "aria-label": "Effacer", "data-tip": "Effacer", onclick: drop }, icon("trash")));
};
export const works = act(async () => {
  const box = h("div.wk-l"); let d;
  const draw = async () => { const L = await lastWorks(); fill(box, L.length ? L.map((w) => row(w, () => d.close(), draw)) : h("p.dim", "Rien pour l’instant. Analyse un dossier : il apparaîtra ici.")); };
  await draw();
  d = dialog({ title: "Travaux enregistrés", sub: "Tout est gardé au fur et à mesure, même si le PC s’éteint. Les 15 derniers restent ici.", cls: "wk-dlg", body: box, actions: [{ label: "Fermer", primary: true }] });
});

/* ------------------------------------------------------------------ au lancement : exactement où on en était */
export function hello() {
  const r = S.info.restored || {}; if (!r.n || memo.get("repris") === `${W().id}:${r.saved}`) return; memo.set("repris", `${W().id}:${r.saved}`);
  toast(`Ton travail est repris : ${plural(r.n, "morceau", "morceaux")}${r.seen ? `, dont ${plural(r.seen, "vérifié")}` : ""}${r.spare ? " (d’après la copie de secours)" : ""}.`, "ok");
}
/* Tout refaire : les corrections restent dans l'ancien travail. */
export async function startOver() {
  const n = all().filter((t) => t.edited).length;
  if (n && !(await confirm("Analyser à nouveau ?", [`La liste repart de zéro. ${n > 1 ? `Tes ${num(n)} vérifications restent` : "Ta vérification reste"} dans le travail actuel, que tu retrouves dans « Travaux enregistrés ».`, W().left ? "Pour finir l’analyse sans rien perdre, choisis plutôt « Reprendre l’analyse »." : ""].filter(Boolean), "Tout refaire"))) return;
  await api("analyze", {});
}
/* Retour sur la fenêtre : un coup d'œil aux dossiers, pas plus d'une fois par minute. */
let seen = Date.now();
addEventListener("focus", () => { if (Date.now() - seen < 60000 || busy() || !(S.tracks.size || W().lib || W().left)) return; seen = Date.now(); api("look", {}, { quiet: true }).catch(() => {}); });
