/* Tes notes sur un morceau : « Marche bien après Tsunami ». Écrite une fois, elle te suit partout : panneau, liste, recherche et platines.
   Les titres de ta musique qu'elle cite deviennent des boutons. */
import { h, icon, api, act, bus, popover, closePopover, fold } from "./lib.js";
import { library, all, track } from "./store.js";
import { cover } from "./parts.js";
import { cutTitle } from "./dessin.js";

const key = (s) => fold(s || "").replace(/[^a-z0-9]+/g, " ").trim(), base = (t) => key(cutTitle(t?.title || "")[0]);
/* Des mots de tous les jours, qui sont aussi des titres. */
const PLAIN = new Set("marche bien apres avant avec pour juste intro outro drop break super top parfait ideal mix monte fin debut milieu garder jouer after before with good great perfect start goed naar voor".split(" "));
let titles = null; bus.on("library", () => { titles = null; });
function index() { if (!titles) { titles = new Map(); for (const t of [...library(), ...all()]) { const k = base(t); if (k.length > 2 && !titles.has(k)) titles.set(k, t.uid); } } return titles; }
/* Les morceaux cités dans une note : le titre entier, et avec sa majuscule s'il n'a qu'un mot. */
export function cited(text, but = 0) {
  const W = [...(text || "").matchAll(/[\p{L}\p{N}]+/gu)].map((m) => m[0]), K = W.map(key), X = index(), out = [];
  for (let i = 0; i < W.length; i++) for (let n = Math.min(7, W.length - i); n > 0; n--) { const k = K.slice(i, i + n).join(" "), u = X.get(k); if (!u || (n === 1 && (PLAIN.has(k) || W[i][0] === W[i][0].toLowerCase()))) continue; if (u !== but && !out.some((o) => o.uid === u)) out.push({ uid: u, name: cutTitle(track(u)?.title || "")[0] }); i += n - 1; break; }
  return out;
}
/* Cette note parle-t-elle de ce morceau ? (n'importe quelle version) */
export const cites = (text, uid) => { const b = base(track(uid)); return !!text && b.length > 2 && ` ${key(text)} `.includes(` ${b} `) && !(PLAIN.has(b)); };

export function editNote(anchor, uid) {
  const t = track(uid); if (!t) return; const i = h("textarea.nt-in", { rows: "3", maxlength: "400", placeholder: "Marche bien après Tsunami…", autofocus: true, "aria-label": "Ta note" }); i.value = t.nt || "";
  const save = act(async () => { const v = i.value.trim(); if (v === (t.nt || "")) return; t.nt = (await api("note", { uid, text: v })).note; t._h = null; bus.emit("tracks", new Set([uid])); });
  i.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); closePopover(); } if (e.key === "Escape") i.value = t.nt || ""; });
  popover(anchor, h("div.nt-pop", h("b", "Ta note"), i, h("div.row", h("small.dim.grow", "Tu la revois sur les platines."), h("button.btn.small.primary", { onclick: () => closePopover() }, "OK"))), { onclose: save });
}
/* Dans le panneau du morceau : la note et ceux qu'elle cite, ou de quoi en écrire une. */
export const noteChip = (t) => !t.nt && h("button.chip.add", { onclick: (e) => editNote(e.currentTarget, t.uid) }, icon("note"), "note");
export const noteCard = (t) => t.nt && h("div.nt-card", h("button.nt-t", { "data-tip": "Modifier la note", onclick: (e) => editNote(e.currentTarget, t.uid) }, icon("note"), h("span", t.nt)),
  cited(t.nt, t.uid).slice(0, 4).map((c) => h("button.nt-c", { "data-tip": "Le montrer", onclick: () => bus.emit("inspect", { uid: c.uid }) }, h("span.nt-a", cover(track(c.uid), 1.75)), h("span.ell", c.name))));
bus.on("note-ask", ({ anchor, uid }) => editNote(anchor, uid));
