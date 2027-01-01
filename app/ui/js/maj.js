/* Les mises à jour : un bouton discret dans la barre de gauche quand il y a du neuf, et la page des réglages. */
import { h, fill, icon, api, act, bus, toast, dialog, confirm, toggle, when, tr, lang, hold } from "./lib.js";
import { S, set, main } from "./store.js";

const U = () => S.info.update || {};
const vers = (v) => (v || "").replace(/\.0$/, "");
let shown = "";                                          // déjà montrée d'elle-même : le bouton reste, la fenêtre ne revient pas

export const list = (points) => h("div.neuf", (points || []).map(([ic, t, x], i) => h("div", { style: { "--i": i } }, h("span.tool-i", icon(ic)), h("span", h("b", t), h("small", x)))));
/* Ce qui change, dans la langue de l'interface (« en » et « nl » à côté du français, dans nouveautes.json). */
export const told = (n) => { const o = n?.[lang]; if (o) hold({ titre: o.titre, artists: (o.points || []).flat() }); return o ? { ...n, titre: o.titre, points: n.points.map(([ic, t, x], i) => [ic, ...(o.points?.[i] || [t, x])]) } : n || {}; };
const notes = (n) => (n?.points?.length ? list(n.points) : h("p.dim", "Corrections et améliorations."));

/* ------------------------------------------------------------------ le bouton de la barre */
export const mark = () => h("button.nav-b.maj", { hidden: true, onclick: open }, h("span.nav-i", icon("dl"), h("i.badge.on")), h("span", "Mise à jour"));
export function draw() {
  const u = U(), b = document.querySelector("#nav .maj"); if (!b) return;
  const on = ["prete", "dispo", "charge", "fichier"].includes(u.state) && (u.installed || u.state === "dispo");
  b.hidden = !on; b.classList.toggle("wait", u.state === "charge"); b.setAttribute("data-tip", tr(on ? (u.state === "prete" ? `MusicSorter ${vers(u.version)} est prêt` : `MusicSorter ${vers(u.version)}`) : ""));
}

/* ------------------------------------------------------------------ la fenêtre */
const restart = act(async () => {
  if (main()) return toast("Attends la fin de l’opération en cours, puis redémarre.");
  await api("update.restart"); leaving("MusicSorter redémarre…");
});
function leaving(text) { document.body.append(h("div.leaving", h("div.logo.big", h("i"), h("i"), h("i")), h("b", text), h("small.dim", "Ton travail est enregistré."))); }
export function open() {
  const u = U(), v = vers(u.version); if (!u.state) return;
  const actions = u.state === "prete" ? [{ label: "Plus tard" }, { label: "Redémarrer maintenant", primary: true, onclick: restart }]
    : u.state === "fichier" ? [{ label: "Annuler", onclick: () => api("update.later", {}, { quiet: true }) }, { label: "Installer et redémarrer", primary: true, onclick: act(async () => { await api("update.file"); await restart(); }) }]
      : !u.installed ? [{ label: "Fermer", primary: true }] : u.state === "charge" ? [{ label: "Fermer", primary: true }] : [{ label: "Plus tard" }, { label: "Installer", primary: true, onclick: act(async () => { await api("update.get"); toast("Je la télécharge. Tu peux continuer à travailler."); }) }];
  const sub = u.state === "prete" ? (u.heavy ? "Elle est prête. MusicSorter se ferme, s’installe et se rouvre en une minute environ." : "Elle est prête. Sinon, elle s’installera toute seule à la prochaine ouverture.") : u.state === "charge" ? "Téléchargement en cours…" : u.state === "fichier" ? "N’installe que les fichiers de mise à jour que tu attends." : !u.installed ? "Installe MusicSorter avec son installateur pour recevoir les mises à jour." : u.heavy ? "Cette version change aussi le moteur : le téléchargement est plus gros." : "";
  const n = told(u.news); dialog({ title: `MusicSorter ${v}`, sub: n.titre || sub, body: h("div.stack.gapy", notes(n), n.titre && sub && h("p.hint", sub), u.error && h("p.hint.warnc", `Raté : ${u.error}.`)), actions });
}

/* ------------------------------------------------------------------ dans les réglages */
export function panel() {
  const box = h("div.stack.gapy"), row = (label, hint, ctl) => h("div.set-r", h("div.grow", h("b", label), hint && h("small", hint)), ctl);
  const pick = act(async () => { const p = (await api("pick", { kind: "maj", title: "Choisis la mise à jour" })).paths?.[0]; if (p) { await api("update.peek", { path: p }); } });
  const back = act(async () => { if (!(await confirm(`Revenir à MusicSorter ${vers(U().back)} ?`, ["Le logiciel redémarre. Tes réglages, ta bibliothèque et ton travail ne bougent pas.", "La version actuelle ne te sera plus proposée toute seule."], "Revenir"))) return; await api("update.back"); leaving("Retour à la version d’avant…"); });
  const redo = () => {
    const u = U(), v = vers(u.version), state = u.state === "prete" ? `MusicSorter ${v} est prêt.` : u.state === "charge" ? `Téléchargement de la ${v} : ${Math.round((u.progress || 0) * 100)} %` : u.state === "dispo" || u.state === "fichier" ? `MusicSorter ${v} est disponible.` : u.checked ? `À jour. Vérifié ${when(u.checked).toLowerCase()}.` : "Tu as la dernière version connue.";
    fill(box, h("section.set-g", h("div.set-box",
      row(`MusicSorter ${S.info.version}`, state, u.state === "prete" ? h("button.btn.small.primary", { onclick: open }, "Redémarrer") : u.state === "dispo" || u.state === "fichier" ? h("button.btn.small.primary", { onclick: open }, "Voir") : u.channel ? h("button.btn.small", { disabled: u.state === "charge" ? "" : null, onclick: act(async (e) => { const b = e.currentTarget; b.disabled = true; try { const r = await api("update.check"); if (!r.state) toast("Tu as déjà la dernière version.", "ok"); } finally { b.disabled = false; } }) }, "Vérifier") : null),
      u.installed && u.channel && row("Préparer les mises à jour toutes seules", "Elles se téléchargent en arrière-plan et s’installent quand tu rouvres MusicSorter.", toggle(S.settings.maj_auto, (x) => set({ maj_auto: x }), "Mises à jour automatiques")),
      u.installed && row("J’ai reçu un fichier", "Une mise à jour qui finit par « .msmaj ». Un double-clic dessus marche aussi.", h("button.btn.small", { onclick: pick }, icon("folder"), "Ouvrir…")),
      u.back && row("Revenir en arrière", `La version ${vers(u.back)} est encore là.`, h("button.btn.small", { onclick: back }, icon("undo"), "Remettre")),
      !u.installed && row("Installation", "Cette copie tourne depuis un simple dossier. Installe MusicSorter avec MusicSorter-Installer.exe pour avoir les mises à jour.", null))),
      h("section.set-g", h("h3", `Dans cette version`), h("div.set-box", h("div.set-pad", S.info.news?.titre && h("p", told(S.info.news).titre), notes(told(S.info.news))))));
  };
  redo(); const off = bus.on("update", () => (box.isConnected ? redo() : off?.()));
  return box;
}

export function start() {
  bus.on("update", () => { draw(); const u = U(); if (u.state === "fichier" && shown !== "f" + u.version) { shown = "f" + u.version; open(); } });
  bus.on("quit", () => { try { window.close(); } catch { /* la vraie fenêtre se ferme toute seule */ } if (!document.querySelector(".leaving")) leaving("MusicSorter se ferme…"); });
  draw(); const u = U(); if (u.state === "fichier") { shown = "f" + u.version; open(); }
  if (u.failed) toast(`La version ${vers(u.failed)} n’a pas démarré sur ce PC : je suis revenu à la ${vers(S.info.version)}.`, "error");
}
