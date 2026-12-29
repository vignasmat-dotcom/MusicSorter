/* La voix et l'ambiance d'un morceau : couleurs, étiquettes et menus partagés. */
import { h, icon, api, act, menu, toast, plural } from "./lib.js";
import { S, track } from "./store.js";

const MOOD = { Joyeux: ["#ffc53d", "sun", "lumineux, entraînant"], Sombre: ["#9384ff", "moon", "grave, mystérieux"], Agressif: ["#ff5b4d", "bolt", "dur, puissant"], Planant: ["#35cfc3", "cloud", "aérien, rêveur"] };
export const moods = () => S.info.moods || Object.keys(MOOD);
export const moodColor = (m) => MOOD[m]?.[0] || "var(--faint)";
export const moodIcon = (m) => MOOD[m]?.[1] || "spark";
export const moodHint = (m) => MOOD[m]?.[2] || "";
export const voices = () => S.info.voices || ["Instrumental", "Un peu de voix", "Chanté"];

/* Les passages chantés : « 12.3-45.1;60-72.5 » -> [[12.3, 45.1], [60, 72.5]] */
const seen = new Map();
export function passages(t) {
  if (!t?.vs) return []; let p = seen.get(t.vs);
  if (!p) { p = t.vs.split(";").map((x) => x.split("-").map(Number)); if (seen.size > 4000) seen.clear(); seen.set(t.vs, p); }
  return p;
}
export const sung = (t) => (t.dur ? Math.min(1, passages(t).reduce((a, [x, y]) => a + y - x, 0) / t.dur) : 0);
export const voiceTag = (t) => t.vk && h("span.voice", { "data-k": String(voices().indexOf(t.vk)), "data-tip": passages(t).length ? `Une voix pendant ${Math.round(sung(t) * 100)} % du morceau : le trait rose sur la forme d’onde` : "Pas de voix : il passe sous n’importe quel morceau chanté" }, icon("mic"), t.vk);

/* `uids` vide : dans une liste, c'est elle qui écoute le clic. */
export function moodTag(t, uids = [t.uid]) {
  if (!t.mood) return null;
  return h("button.mood", { style: { "--c": moodColor(t.mood) }, tabindex: uids ? undefined : "-1", "data-a": uids ? undefined : "mood", "data-tip": t.mm ? "Ton choix d’ambiance" : `Ambiance estimée : ${moodHint(t.mood)}. Clique pour corriger`, onclick: uids && ((e) => pickMood(e.currentTarget, uids)) }, icon(moodIcon(t.mood)), h("span", t.mood));
}
/* Corriger une ambiance : les morceaux qui sonnent pareil suivent. */
export const pickMood = act(async (anchor, uids) => {
  const one = uids.length === 1 ? track(uids[0]) : null, d = one && (await api("detail", { uid: one.uid }, { quiet: true }).catch(() => null)), pct = new Map(d?.moods || []);
  const put = act(async (m) => { const r = await api("mood", { uids, mood: m }); if (r.also) toast(`${plural(r.also, "autre morceau qui sonne pareil a", "autres morceaux qui sonnent pareil ont")} suivi`, "ok"); });
  menu(anchor, [{ title: "Ambiance" }, ...moods().map((m) => ({ label: m, swatch: moodColor(m), checked: one?.mood === m, key: pct.has(m) ? `${pct.get(m)} %` : "", onclick: () => put(m) })), one?.mm && { sep: 1 }, (one?.mm || !one) && { label: "Laisser MusicSorter deviner", icon: "undo", onclick: () => put("") }]);
});
