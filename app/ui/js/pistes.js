/* Pistes séparées : la fenêtre pour lancer, la progression, et les touches de la platine qui coupent la voix ou la batterie. */
import { $, h, fill, icon, api, act, bus, plural, num, dialog, confirm, toast, segmented, lively, tr } from "./lib.js";
import { S, track } from "./store.js";

export const COLOR = { voix: "#ff6fcf", instrumental: "#45c4e8", batterie: "#ffb02e", basse: "#ff5f45", melodie: "#35d49a" };
const SHORT = { voix: "Voix", instrumental: "Instru", batterie: "Batterie", basse: "Basse", melodie: "Mélodie" };
/* Ce qui est écrit sur les quatre touches voisines, selon le clavier. */
const K = ["V", "B", "N", ","]; navigator.keyboard?.getLayoutMap?.().then((m) => ["KeyV", "KeyB", "KeyN", "KeyM"].forEach((c, i) => { const x = m.get(c); if (x) K[i] = x.toUpperCase(); })).catch(() => {});
const mo = (n) => `${num(Math.round(n / 1e6))} Mo`;
export const now = () => S.split || {};
const left = (s) => (s > 90 ? `encore ${Math.round(s / 60)} min` : s > 5 ? `encore ${Math.round(s / 5) * 5} s` : "presque fini");
const busyWith = (uid) => { const n = now(); return n.uid === uid ? "now" : n.queue?.includes(uid) ? "wait" : ""; };

/* ------------------------------------------------------------------ lancer */
export const splitDialog = act(async (uids) => {
  const r = await api("stems"), ts = uids.map(track).filter(Boolean); if (!ts.length) return;
  if (!r.supported) return void toast("La séparation a besoin de MusicSorter installé avec son installateur, sur Windows 64 bits.", "error");
  const one = ts.length === 1 ? ts[0] : null, keep = new Set(r.keep), min = ts.reduce((n, t) => n + (t.dur || 0), 0) / 60; let fmt = r.fmt; const say = h("p.hint");
  const draw = () => { const n = r.kinds.filter((k) => keep.has(k.k)).length; say.textContent = tr(n ? `Environ ${mo(min * n * (fmt === "flac" ? 5.3e6 : 2.4e6))} dans « ${r.dir} ». ${["voix", "batterie", "basse", "melodie"].every((k) => keep.has(k)) || (keep.has("voix") && keep.has("instrumental")) ? "Tu pourras couper chaque piste en direct sur la platine." : "Garde aussi l’instrumental pour couper la voix en direct sur la platine."}` : "Choisis au moins une piste."); go.disabled = !n; };
  const kinds = h("div.st-k", r.kinds.map(({ k, label }) => { const b = h("button.st-c", { "aria-pressed": String(keep.has(k)), style: { "--c": COLOR[k] }, onclick: () => { keep.has(k) ? keep.delete(k) : keep.add(k); b.setAttribute("aria-pressed", String(keep.has(k))); draw(); } }, h("i"), label); return b; }));
  const d = dialog({ title: one ? `Séparer « ${one.title || one.file} »` : `Séparer ${plural(ts.length, "morceau", "morceaux")}`, sub: "Chaque partie dans son propre fichier. Ton morceau ne change pas.",
    body: h("div.stack.gapy", kinds, h("div.set-r", h("div.grow", h("b", "Format"), h("small", "FLAC garde tout. MP3 prend deux fois moins de place.")), segmented([{ v: "flac", label: "FLAC" }, { v: "mp3", label: "MP3 320" }], fmt, (v) => { fmt = v; draw(); })), say,
      r.size > 0 ? h("p.note", icon("dl"), h("span", h("b", `Première fois : ${mo(r.size)} à télécharger`), h("span.block", "Une seule fois. Ensuite, tout se passe sur ton PC, sans internet."))) : null,
      h("p.hint", "Compte de quelques secondes à quelques minutes par morceau, selon ton PC. Tu peux continuer à travailler.")),
    actions: [{ label: "Annuler" }, { label: "Séparer", icon: "stems", primary: true, onclick: act(async () => { const x = await api("stems.split", { uids, kinds: [...keep], fmt }); if (!x.n) toast("Déjà dans la file."); }) }] });
  const go = $("footer .primary", d.el); draw();
});
export const stop = act((uid = 0) => api("stems.stop", { uid }));

/* ------------------------------------------------------------------ la progression, visible partout */
let pill = null, ring, name, sub;
function draw() {
  const n = now(), on = !!n.phase;
  if (!on) { if (pill) { const p = pill; pill = null; p.classList.add("out"); setTimeout(() => p.remove(), 260); } return; }
  if (!pill) { document.body.append((pill = h("div.split-pill", { role: "status" }, (ring = h("i.sp-ring", icon("stems"))), h("button.names.left", { onclick: () => { const u = now().uid; if (u) bus.emit("inspect", { uid: u, tab: "infos" }); } }, (name = h("b")), (sub = h("small.mono"))), h("button.ico.small", { "aria-label": "Arrêter la séparation", "data-tip": "Arrêter", onclick: () => stop() }, icon("x"))))); }
  const t = track(n.uid), more = (n.queue?.length || 1) - 1; ring.style.setProperty("--p", n.pct || 0);
  name.textContent = tr(n.phase === "module" ? "Module de séparation" : t?.title || "Séparation"); sub.textContent = tr([n.phase === "module" ? `téléchargement ${Math.round((n.pct || 0) * 100)} %` : n.pct ? `${Math.round(n.pct * 100)} %` : "je prépare le calcul", n.phase !== "module" && n.left > 0 && left(n.left), more > 0 && `+ ${more}`].filter(Boolean).join(" · "));
}
bus.on("split", draw); bus.on("split-ask", ({ uids }) => splitDialog(uids));
bus.on("redist", async ({ url }) => { if (await confirm("Il manque un composant de Microsoft", ["La séparation utilise « Visual C++ », qui n’est pas installé sur ce PC.", "C’est gratuit, et ça vient du site de Microsoft. Installe-le, puis relance."], "Le télécharger")) api("web", { url }).catch(() => {}); });

/* ------------------------------------------------------------------ dans le panneau */
export function panel(t, d, listen) {
  const st = busyWith(t.uid), n = now();
  if (st) return h("div.kv.col.st-p", h("span", "Pistes séparées"), h("div.st-run", h("i.st-bar", { style: { "--p": st === "now" ? n.pct || 0 : 0 } }), h("small.mono", st === "now" ? `${Math.round((n.pct || 0) * 100)} %${n.left ? " · " + left(n.left) : ""}` : "dans la file"), h("button.link.small", { onclick: () => stop(t.uid) }, "Arrêter")));
  if (!d.stems) return null;
  return h("div.kv.col.st-p", h("span", "Pistes séparées"), h("div.st-k", d.stems.files.map(({ k, label }) => h("button.st-c", { "aria-pressed": "true", style: { "--c": COLOR[k] }, "data-tip": d.stems.live.some((x) => x.k === k) ? "L’écouter seule" : "Dans le dossier", onclick: () => (d.stems.live.some((x) => x.k === k) ? listen(k) : api("stems.open", { uid: t.uid })) }, h("i"), label))),
    h("div.row", h("button.link.small", { onclick: act(() => api("stems.open", { uid: t.uid })) }, icon("folder"), "Ouvrir le dossier"), h("button.link.small", { onclick: act(async () => { if (await confirm("Effacer les pistes séparées ?", "Ton morceau reste. Tu pourras les refaire.", "Effacer", { danger: true })) await api("stems.delete", { uid: t.uid }); }) }, icon("trash"), "Effacer")));
}

/* ------------------------------------------------------------------ la table de la platine */
/* Un son à 4 ou 8 canaux entre ; chaque paire de canaux a son volume. Tout vient du même fichier : rien ne peut se décaler. */
export class Desk {
  constructor(ctx, kinds) {
    this.ctx = ctx; this.kinds = kinds; this.on = kinds.map(() => true); this.input = ctx.createChannelSplitter(kinds.length * 2); this.out = ctx.createGain(); this.lv = kinds.map(() => 0); this.bins = new Uint8Array(256);
    this.lines = kinds.map((_, i) => { const m = ctx.createChannelMerger(2), g = ctx.createGain(), a = ctx.createAnalyser(); a.fftSize = 256; this.input.connect(m, 2 * i, 0); this.input.connect(m, 2 * i + 1, 1); m.connect(g); g.connect(this.out); g.connect(a); return { g, a }; });
  }
  set(i, on) { this.on[i] = on; this.lines[i].g.gain.setTargetAtTime(on ? 1 : 0, this.ctx.currentTime, 0.012); }      // (12 ms : pas de clic)
  solo(i) { const only = this.on.every((x, k) => x === (k === i)); this.kinds.forEach((_, k) => this.set(k, only || k === i)); }
  /* Une part de chaque piste ; négative, elle se retranche. */
  mix(parts) { parts.forEach((v, i) => this.lines[i].g.gain.setTargetAtTime(v, this.ctx.currentTime, 0.008)); }
  /* Niveau de chaque piste, de 0 à 1. */
  levels(playing) { return this.lines.map(({ a }, i) => { let m = 0; if (playing) { a.getByteTimeDomainData(this.bins); for (const x of this.bins) { const y = Math.abs(x - 128); if (y > m) m = y; } } const v = m > 1 ? Math.max(0, 1 + (20 * Math.log10(m / 128)) / 33) : 0; return (this.lv[i] = Math.max(v, this.lv[i] - 0.09)); }); }
  drop() { try { this.out.disconnect(); } catch { /* déjà */ } }
}
/* Les touches, à droite de l'onde. `P` : ce qui joue ; `use(i, solo)` : la platine fait le reste. */
export function pads(el, P, desk, use) {
  const t = track(P.uid), st = P.kind === "track" && t ? busyWith(P.uid) : "", live = P.stems?.live || [], sig = [P.kind, P.uid, st, st === "now" ? "" : "", live.map((x) => x.k).join(), desk?.on.join()].join("|");
  if (st === "now") { el.style.setProperty("--p", now().pct || 0); const s = $(".dk-split span", el); if (s) s.textContent = tr(now().pct ? `${Math.round(now().pct * 100)} %` : "Séparation…"); } if (el.dataset.sig === sig) return; el.dataset.sig = sig; el.hidden = P.kind !== "track" || t?.video;
  if (live.length) fill(el, live.map((x, i) => h("button.dk-st", { style: { "--c": COLOR[x.k] }, "aria-pressed": String(!desk || desk.on[i]), "data-tip": `Couper ou remettre (touche ${K[i]}). Clic droit ou Maj : l’écouter seule`, onclick: (e) => use(i, e.shiftKey), oncontextmenu: (e) => { e.preventDefault(); use(i, true); } }, h("i"), h("span", SHORT[x.k]))));
  else fill(el, h("button.dk-split" + (st ? ".run" : ""), { "data-tip": st ? "" : "Voix, batterie, basse et mélodie chacune de leur côté", onclick: () => (st ? stop(P.uid) : splitDialog([P.uid])) }, h("i"), icon(st ? "x" : "stems"), h("span", st === "now" ? "Séparation…" : st ? "Dans la file" : "Séparer")));
}
export function meter(el, desk, playing) { if (!desk || !lively()) return false; let any = false; desk.levels(playing).forEach((v, i) => { const q = Math.round(v * 14) / 14, b = el.children[i]; if (b && b._q !== q) { b._q = q; b.firstChild.style.transform = `scaleX(${q})`; } if (q) any = true; }); return any; }
