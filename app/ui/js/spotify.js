/* Relier Spotify : sa recherche demande une clé personnelle, créée avec un compte Premium. */
import { h, icon, api, act, dialog, toast, tr } from "./lib.js";

const DASH = "https://developer.spotify.com/dashboard", BACK = "http://127.0.0.1:8888/callback";
export function spotifyDialog(done = () => {}) {
  const field = (label, hint) => h("input.txt", { type: "password", autocomplete: "off", spellcheck: "false", placeholder: hint, "aria-label": label }), id = field("Client ID", "colle le Client ID"), secret = field("Client secret", "colle le Client secret"), why = h("p.note", { hidden: true }), msg = h("span");
  why.append(icon("info"), msg); const say = (t) => { msg.textContent = tr(t); why.hidden = !t; };
  const go = act(async () => {
    if (!id.value.trim() || !secret.value.trim()) { say("Il manque un des deux codes."); return false; }
    say("Je vérifie avec Spotify…"); let r; try { r = await api("spotify.connect", { id: id.value, secret: secret.value }, { quiet: true }); } catch (e) { say(e.message); return false; }
    if (!r.ok) { say(r.why || "Spotify n’a pas accepté cette clé."); return false; } toast("Spotify est relié", "ok"); d.close(); done();
  });
  const step = (n, ...x) => h("li", h("b.mono", String(n)), h("div", ...x)), d = dialog({ title: "Relier Spotify", sub: "Gratuit, mais il te faut un compte Premium : c’est Spotify qui l’exige. Deux minutes, une seule fois.", cls: "sp-dlg",
    body: h("div.stack.gapy", h("ol.sp-steps", step(1, "Ouvre la page Spotify et connecte-toi. ", h("button.link", { onclick: act(() => api("web", { url: DASH })) }, icon("link"), "Ouvrir la page")), step(2, "Clique sur ", h("b", "Create app"), ". Mets le nom que tu veux, coche ", h("b", "Web API"), ", et dans « Redirect URI » colle : ", h("button.link.mono", { "data-tip": "Copier", onclick: act(async () => { await navigator.clipboard.writeText(BACK); toast("Adresse copiée", "ok"); }) }, BACK)), step(3, "Ouvre les réglages de l’app créée, copie les deux codes et colle-les ici.")),
      h("div.sp-keys", h("label.f", "Client ID", id), h("label.f", "Client secret", secret)), why, h("p.hint", "Les codes restent sur ce PC. Un résultat Spotify sert à reconnaître et à écouter : Spotify interdit de copier ses infos, alors « C’est lui » prend celles du même morceau sur Deezer ou Apple Music.")),
    actions: [{ label: "Annuler" }, { label: "Relier", primary: true, onclick: async () => (await go()) !== false && false }] });
  return d;
}
