/* Les ampoules WiZ au rythme de la musique : le choix des lampes, l'ambiance, et ce qu'on dit au moteur (qui, lui, envoie les couleurs au bon moment). */
import { h, fill, icon, api, act, bus, dialog, toast, segmented, toggle, debounce, plural } from "./lib.js";
import { S, track, styleColor } from "./store.js";
import { volume } from "./player.js";
import { air } from "./dj/antenne.js";
import { hex, ofTrack } from "./couleurs.js";
import { partAt } from "./temps.js";

export const lamps = () => S.lamps || { lamps: [] };
const PAL = { style: ["Style", null], pochette: ["Pochette", null], neon: ["Néon", ["#ff2bd6", "#22e0ff", "#7a5cff"]], feu: ["Feu", ["#ff2a1f", "#ff7a1a", "#ffc53d"]], glace: ["Glace", ["#2f7bff", "#35d6ff", "#e8f6ff"]], arc: ["Arc-en-ciel", ["#ff3d3d", "#ffd23d", "#2fe270", "#2f9dff", "#c25cff"]] };

/* ------------------------------------------------------------------ dire où en est la musique */
let sent = "", cols = [], said = null;
const now = (P) => { const t = track(P.uid || P.twin) || track(partAt(P)?.uid); return { t, name: P.kind === "mix" ? "mix:" + P.id : P.kind === "track" || P.twin ? "" : P.kind, uid: P.kind === "mix" ? 0 : P.uid || P.twin || 0 }; };
async function tell() {
  if (!lamps().live) return; const P = air(), { t, name, uid } = now(P), pal = lamps().pal, k = [t?.uid, t?.cv, pal, t?.genre].join();
  if (k !== sent) { sent = k; cols = pal === "pochette" ? (await ofTrack(t, undefined, styleColor(t?.genre))).map(hex) : [hex(t ? styleColor(t.genre) : "var(--accent)")]; }
  said = { P, uid, pos: P.pos, rate: P.rate || 1, on: P.playing, at: performance.now() }; api("lamps.follow", { name, uid, pos: P.pos, rate: said.rate, playing: P.playing && (P.deck || volume() > 0) && !P.wait, colors: cols }, { quiet: true, only: "lamps" }).catch(() => {});
}
const soon = debounce(tell, 40); let last = 0;
for (const ev of ["playing", "playstate"]) bus.on(ev, soon);
bus.on("frame", (force) => { if (force) soon(); }); bus.on("time", () => { if (performance.now() - last > 4000) { last = performance.now(); tell(); } });
bus.on("lamps", soon);
/* Les platines sautent, bouclent et changent de vitesse : dès que ce n'est plus ce qu'on a annoncé, on le redit. */
setInterval(() => { if (!lamps().live) return; const P = air(); if (!P.deck && !said?.P.deck) return; const t = performance.now(), due = said && said.pos + (said.on ? ((t - said.at) / 1000) * said.rate : 0); if (!said || said.P !== P || said.uid !== P.uid || said.on !== P.playing || Math.abs(said.rate - (P.rate || 1)) > 0.004 || Math.abs(P.pos - due) > 0.05 || t - said.at > 4000) tell(); }, 200);

/* ------------------------------------------------------------------ la fenêtre des réglages */
export const live = act(async (on = !lamps().live) => { if (on && !lamps().lamps.some((x) => x.on)) return void settings(); S.lamps = await api("lamps.live", { on }); sent = ""; bus.emit("lamps"); toast(on ? "Tes ampoules suivent la musique" : "Tes ampoules sont revenues comme avant", "ok"); });
const change = act(async (changes) => { S.lamps = await api("lamps.set", { changes }); sent = ""; bus.emit("lamps"); });
let win = null;
export function settings() {
  if (win?.el.isConnected) return; let busy = false; const box = h("div.stack.gapy");
  const find = act(async () => { busy = true; draw(); try { S.lamps = await api("lamps.find"); bus.emit("lamps"); if (!S.lamps.lamps.length) toast("Aucune ampoule WiZ trouvée sur ce réseau.", "info"); } finally { busy = false; draw(); } });
  const row = (x) => {
    const name = h("input.lp-name", { value: x.name, maxlength: 40, spellcheck: "false", "aria-label": "Nom de l’ampoule", onchange: () => change({ mac: x.mac, name: name.value }), onkeydown: (e) => { if (e.key === "Enter") name.blur(); } });
    const test = h("button.btn.small", { "data-tip": "Elle passe au bleu un instant", onclick: act(async () => { test.disabled = true; try { const r = await api("lamps.test", { mac: x.mac }); if (!r.ok) toast(r.locked ? `« ${x.name} » demande la clé de l’appli WiZ.` : `« ${x.name} » ne répond pas. Est-elle allumée à l’interrupteur ?`, "error"); } finally { test.disabled = false; } }) }, icon("bulb"), "C’est laquelle ?");
    return h("div.lp-r" + (x.ok ? "" : ".off"), toggle(x.on, (v) => change({ mac: x.mac, on: v }), `Utiliser ${x.name}`), h("div.names", name, h("small", x.locked ? "demande la clé de l’appli WiZ" : !x.ok ? "ne répond pas" : x.color ? "couleurs" : "blanc : la lumière bat, sans couleur")), test, !x.ok && h("button.ico.small", { "aria-label": "Oublier cette ampoule", "data-tip": "Oublier", onclick: () => change({ forget: x.mac }) }, icon("x")));
  };
  const slider = (label, hint, k, lo, hi, step, show) => { const out = h("b.mono", show(lamps()[k])), i = h("input", { type: "range", min: lo, max: hi, step, value: lamps()[k], "aria-label": label, oninput: () => { out.textContent = show(+i.value); }, onchange: () => change({ [k]: +i.value }) }); return h("div.set-r", h("div.grow", h("b", label), hint && h("small", hint)), h("div.lp-sl", i, out)); };
  let shown = ""; const draw = () => {
    const L = lamps(), sig = JSON.stringify([L.lamps, L.live, L.mode, L.pal, L.key, L.bad, busy]); if (sig === shown || box.contains(document.activeElement) && document.activeElement.matches(".lp-name, [type=range]")) return; shown = sig;
    if (!L.lamps.length) return fill(box, h("div.nothing.lp-none", icon("bulb"), h("p", busy ? "Je cherche tes ampoules…" : "MusicSorter parle directement à tes ampoules WiZ, par ton Wi-Fi, sans compte ni internet. Allume-les à l’interrupteur, puis lance la recherche."), busy ? h("i.scan.big") : h("button.btn.primary", { onclick: find }, icon("search"), "Chercher mes ampoules"), h("p.hint", "Elles doivent être sur le même réseau que ce PC, avec « communication locale » permise dans l’appli WiZ (elle l’est d’origine).")));
    fill(box, h("div.set-r.lp-main", h("div.grow", h("b", "Suivre la musique"), h("small", L.live ? "Elles reviendront comme avant quand tu arrêtes." : "Même hors du mode soirée, même fenêtre réduite.")), toggle(L.live, (v) => live(v), "Suivre la musique")),
      h("div.lp-list", L.lamps.map(row)), h("button.btn.small.lp-again", { disabled: busy, onclick: find }, busy ? h("i.spin") : icon("search"), busy ? "Je cherche…" : "Chercher à nouveau"),
      (L.bad || L.lamps.some((x) => x.locked)) && h("div.mx-back", icon("warn"), h("span.grow", L.key ? "La clé enregistrée n’est pas la bonne pour ces ampoules. Exporte-la à nouveau depuis l’appli WiZ." : "Tes ampoules ont un logiciel récent : elles n’obéissent qu’avec la clé de ta maison. Dans l’appli WiZ, exporte ta maison pour l’intégration locale, puis choisis ce fichier ici. Il reste sur ton PC."), h("button.btn.small", { onclick: act(async () => { const { paths } = await api("pick", { kind: "json", title: "Fichier exporté par l’appli WiZ" }); if (paths[0]) { S.lamps = await api("lamps.key", { path: paths[0] }); bus.emit("lamps"); toast("Clé enregistrée", "ok"); } }) }, "Choisir le fichier")),
      h("div.set-r", h("div.grow", h("b", "Ambiance"), h("small", { doux: "Elles changent toutes les deux mesures.", rythme: "Une couleur par temps dans les drops, tamisé dans les breaks.", fort: "Une ampoule sur deux, en alternance. Fort contraste." }[L.mode])), segmented([{ v: "doux", label: "Doux" }, { v: "rythme", label: "Rythmé" }, { v: "fort", label: "Fort" }], L.mode, (v) => change({ mode: v }))),
      h("div.set-r.lp-pal", h("div.grow", h("b", "Couleurs")), h("div.chips", Object.entries(PAL).map(([k, [n, cs]]) => h("button.lp-c", { "aria-pressed": String(L.pal === k), onclick: () => change({ pal: k }) }, h("i", { style: { background: cs ? `linear-gradient(90deg, ${cs.join(", ")})` : k === "style" ? "var(--accent)" : "conic-gradient(#ff5168, #ffc53d, #35d49a, #2f9dff, #ff5168)" } }), n)))),
      slider("Luminosité", "", "power", 0.2, 1, 0.05, (v) => `${Math.round(v * 100)} %`), slider("Décalage", "Avec une enceinte Bluetooth, le son arrive en retard : fais attendre la lumière.", "delay", -0.2, 0.6, 0.02, (v) => `${v > 0 ? "+" : ""}${Math.round(v * 1000)} ms`));
  };
  const off = bus.on("lamps", draw); win = dialog({ title: "Ampoules", sub: lamps().lamps.length ? `${plural(lamps().lamps.length, "ampoule WiZ", "ampoules WiZ")} sur ton réseau` : "", body: box, onclose: () => { off(); win = null; } }); draw();
}
