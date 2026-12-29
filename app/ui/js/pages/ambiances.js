/* Outil « Voix et ambiance » : ta musique vue par ce qu'on ressent, et par ce qui chante. */
import { h, fill, icon, api, act, bus, num, plural } from "../lib.js";
import { S, library, set } from "../store.js";
import { cover } from "../parts.js";
import { moods, moodColor, moodIcon, moodHint, voices, sung } from "../sons.js";

const see = (filters) => bus.emit("goto", { page: "biblio", arg: { view: "morceaux", filters } });
/* Trois pochettes, les mieux notées d'abord. */
const fan = (ts) => { const seen = new Set(), L = []; for (const t of [...ts].sort((a, b) => (b.rating || 0) - (a.rating || 0) || !!b.cv - !!a.cv)) { const k = t.album || t.cv || t.uid; if (seen.has(k)) continue; seen.add(k); L.push(t); if (L.length === 3) break; } return h("span.am-art", { "aria-hidden": "true" }, L.map((t, i) => h("i", { style: { "--k": i } }, cover(t, 3.500)))); };

export function ambiances(head, body, soft) {
  const lib = library(), heard = lib.filter((t) => t.vk), left = lib.filter((t) => t.vk == null).length, job = S.jobs.get("voix"), n = lib.length || 1;
  const listen = h("button.btn.primary", { disabled: !!job, onclick: act(async () => { if (!S.settings.find_voice) await set({ find_voice: true }); await api("voices.listen"); }) }, job ? h("i.spin") : icon("mic"), job ? `${num(job.done || 0)} / ${num(job.total || left)}` : `Écouter ${left > 1 ? `les ${num(left)} morceaux restants` : "le morceau restant"}`);
  head("Voix et ambiance", lib.length ? "Choisis une humeur, ou ce qui peut passer sous une voix." : "", left > 0 && S.info.voice && listen);
  const by = (k, v) => lib.filter((t) => t[k] === v);
  const mood = (m, i) => { const ts = by("mood", m); return h("button.am-t", { disabled: !ts.length, style: { "--c": moodColor(m), "--i": soft ? 0 : i, "--v": ts.length / n }, onclick: () => see({ mood: [m] }) }, h("span.am-i", icon(moodIcon(m))), h("span.am-n", h("b", m), h("small", moodHint(m))), h("span.am-c", h("b", num(ts.length)), h("small", ts.length > 1 ? "morceaux" : "morceau")), fan(ts), h("i.am-bar")); };
  const V = [...voices()].reverse(), what = ["les paroles prennent la place", "un sample, un refrain, quelques mots", "passe sous n’importe quelle voix"];
  const voice = (v, i) => { const ts = by("vk", v), avg = ts.length ? ts.reduce((a, t) => a + sung(t), 0) / ts.length : 0; return h("button.am-t.v", { disabled: !ts.length, style: { "--c": i < 2 ? "var(--voice)" : "var(--dim)", "--i": soft ? 0 : i + 4, "--v": ts.length / (heard.length || 1) }, onclick: () => see({ voice: [v] }) }, h("span.am-i", icon(i < 2 ? "mic" : "wave")), h("span.am-n", h("b", v), h("small", what[i])), h("span.am-c", h("b", num(ts.length)), h("small", i < 2 && ts.length ? `voix ${Math.round(avg * 100)} % du temps` : ts.length > 1 ? "morceaux" : "morceau")), h("i.am-bar")); };
  const sig = [lib.length, heard.length, !!job, ...moods().map((m) => by("mood", m).length), ...V.map((v) => by("vk", v).length)].join(); if (soft && body.firstElementChild?.dataset.sig === sig) return;
  fill(body, h("div.am" + (soft ? "" : ".fresh"), { "data-sig": sig }, h("h3.sect", "Ambiance"), h("div.am-g", moods().map(mood)), h("p.hint", "Une estimation, faite au son. Clique sur l’ambiance d’un morceau pour la corriger : ceux qui sonnent pareil suivent."),
    S.info.voice && [h("h3.sect", "Voix"), heard.length ? h("div.am-g.three", V.map(voice)) : h("div.nothing", icon("mic"), h("p", job ? "J’écoute où ça chante…" : "Je n’ai pas encore cherché où ça chante dans ta bibliothèque.")), h("p.hint", heard.length ? "Sur la forme d’onde, le trait rose montre où ça chante. Le Mixer s’en sert pour ne pas mélanger deux voix." : "")]));
}
export { plural };
