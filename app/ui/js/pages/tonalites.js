/* Outils › Tonalités : ce que disent tes fichiers, ce que j'entends. */
import { h, fill, icon, api, act, bus, num, plural, toast } from "../lib.js";
import { S, track } from "../store.js";
import { cover, keyPill } from "../parts.js";
import { play, P, toggle } from "../player.js";

export function tonalites({ head, body, open, live, working }) {
  let d = { items: [], left: 0, running: false }, busy = false;
  const top = () => { const n = d.items.length, sure = d.items.filter((x) => !x.near);
    head("Tonalités", d.running ? "Je réécoute ta bibliothèque…" : n ? `${plural(n, "morceau", "morceaux")} où j’entends autre chose que ce que dit le fichier.` : d.left ? `${plural(d.left, "morceau", "morceaux")} à réécouter.` : "Tes fichiers disent la même chose que moi.",
      d.running ? h("button.btn", { onclick: act(() => api("stop", { job: "reperes" })) }, icon("x"), "Arrêter") : d.left > 0 && h("button.btn" + (n ? "" : ".primary"), { onclick: start }, icon("ear"), `Réécouter ${plural(d.left, "morceau", "morceaux")}`),
      n > 1 && !d.running && h("button.btn.primary", { disabled: busy, onclick: () => take((sure.length ? sure : d.items).map((x) => x.uid)) }, icon("check"), sure.length && sure.length < n ? `Prendre les ${num(sure.length)} franches` : `Tout prendre (${num(n)})`)); };
  const start = act(async () => { d.running = true; top(); draw(); await api("library.relisten"); });
  const gone = (ids) => { const s = new Set(ids); d.items = d.items.filter((x) => !s.has(x.uid)); };
  const take = act(async (ids) => { busy = true; top(); try { const r = await api("keys.take", { uids: ids }); gone(ids); toast(`${plural(r.n, "tonalité corrigée", "tonalités corrigées")}`, "ok"); } finally { busy = false; if (open()) { top(); draw(); } } });
  const row = (x) => {
    const t = track(x.uid); if (!t) return null;
    const el = h("div.lg-r.ed-r.ky-r", h("button.res-art", { "aria-label": "Écouter", onclick: () => (P.uid === t.uid ? toggle() : play(t.uid, { at: (t.dur || 0) * 0.35 })) }, cover(t, 4), h("span.pl", icon("play"))),
      h("button.names.left", { onclick: () => bus.emit("goto", { page: t.lib ? "biblio" : "trier", arg: t.lib ? { view: "morceaux", filters: { only: [t.uid], onlyLabel: t.title } } : { uid: t.uid } }) }, h("b", t.title || t.file), h("small", t.artist)),
      h("div.ky-t", h("span", h("small", "Fichier"), keyPill(x.cam, x.fr)), icon("right"), h("span", h("small", "J’entends"), keyPill(x.hcam, x.hfr)), h("span.ky-s", { "data-tip": x.near ? "Tonalité voisine : les deux se mixent ensemble" : "À quel point j’en suis sûr", style: { "--p": x.sure / 100 } }, h("i"), h("small.mono", `${x.sure} %`))),
      h("div.row", h("button.btn.small", { onclick: () => take([x.uid]) }, `Prendre ${x.hcam}`), h("button.btn.small.ghost", { "data-tip": "Ne plus me le montrer", onclick: act(async () => { await api("keys.keep", { uids: [x.uid] }); el.classList.add("bye"); setTimeout(() => { gone([x.uid]); if (open()) { top(); draw(); } }, 220); }) }, "Garder")));
    return el;
  };
  const draw = () => {
    if (d.running && !d.items.length) return working(S.jobs.get("reperes"));
    const G = [["Autre tonalité", "Le mélange sonnerait faux si le fichier se trompe.", d.items.filter((x) => !x.near)], ["Tonalité voisine", "Les deux se mixent ensemble : rien de grave.", d.items.filter((x) => x.near)]].filter((g) => g[2].length);
    fill(body, G.length ? h("div.lg", G.map(([n, s, xs]) => [h("h3.sect.nw-s", n, h("small.mono", num(xs.length))), h("p.hint", s), xs.map(row)])) : h("div.nothing.tall", icon(d.left ? "wheel" : "check"), h("p", d.left ? "Je réécoute chaque morceau et je compare avec la tonalité écrite dans le fichier. Je recale aussi les repères au millième et je mesure la grosse caisse. Rien ne change dans tes fichiers." : "Rien à signaler."), d.left > 0 && h("button.btn.primary", { onclick: start }, icon("ear"), "Réécouter ma bibliothèque")));
  };
  const load = async () => { try { const x = await api("keys"); if (!open()) return; d = x; top(); draw(); } catch { /* fermé entre-temps */ } };
  live((j) => { if (!j) return; d.running = j.state === "run"; if (d.running && !d.items.length) working(j); if (!d.running) load(); });
  top(); return load();
}
