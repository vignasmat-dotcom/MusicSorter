/* La fiche d'un artiste : ce que tu as de lui est dans la liste ; ici, ce qui te manque, ses sorties, ses dates et ceux qui lui ressemblent.
   Le moteur va voir en ligne (app/autour.py) et répond morceau par morceau : chaque partie s'affiche dès qu'elle arrive. */
import { $$, h, fill, icon, api, act, bus, num, plural, time, day, menu, segmented, animated, hold, LOC } from "./lib.js";
import { fold, named } from "./noms.js";
import { S, track } from "./store.js";
import { cover, remote, shopMenu } from "./parts.js";
import { play, preview, previewing } from "./player.js";
import { openRelease } from "./pages/nouveautes.js";

/* ------------------------------------------------------------------ vers sa fiche */
export const openArtist = (name) => name && bus.emit("goto", { page: "biblio", arg: { artist: name, from: S.page === "biblio" ? "" : S.page } });
/* Plusieurs noms sur le morceau : on demande lequel. */
export function pickArtist(anchor, t) { const L = named(t); if (L.length < 2) return openArtist(L[0]); menu(anchor, L.slice(0, 8).map((n) => ({ label: n, icon: "artist", onclick: () => openArtist(n) }))); }
bus.on("artist-ask", ({ anchor, uid }) => pickArtist(anchor, track(uid)));

/* ------------------------------------------------------------------ la fiche */
const MEM = new Map(), FRESH = 20 * 60e3, FEW = { top: 6, out: 6, gigs: 4, kin: 6 };            // (déjà lue : y revenir est immédiat)
const KIND = { single: "Single", ep: "EP", album: "Album", compile: "Compilation" };
const pic = (url, cls = "") => h("img" + cls, { src: remote(url), alt: "", loading: "lazy", decoding: "async", onload: (e) => e.target.classList.add("in"), onerror: (e) => e.target.remove() });
const son = (x) => ({ url: x.preview, title: x.title, artist: x.artist, cover: remote(x.cover), source: "Deezer", dur: x.dur, link: x.link });
let live = null, half = "mine"; export const shown = () => half;
bus.on("artist", (e) => live?.take(e)); bus.on("preview", () => live?.sound());

export class Fiche {
  /* `mine` : ses morceaux chez toi. `best` : celui dont la pochette attend sa photo. */
  constructor(name, mine, best) {
    Object.assign(this, { name, n: mine, d: MEM.get(name)?.d || {}, all: new Set(), parts: {} }); this.pic = h("span.fa-pic", best ? cover(best, 7) : icon("artist"));
    this.tabs = segmented([{ v: "mine", label: "Chez toi" }, { v: "web", label: "Autour de lui" }], half, (v) => { half = v; const e = this.el.closest(".fa"); if (e) e.dataset.tab = v; }, "fa-tabs");                       // (quand il n'y a pas la place pour deux colonnes)
    this.el = h("aside.fa-r", { "aria-label": name }); this.say = h("div"); for (const k of Object.keys(FEW)) this.parts[k] = h("section.fa-s", { class: "fa-" + k }); this.src = h("p.hint.fa-src"); fill(this.el, this.say, Object.values(this.parts), this.src);
    live = this; hold({ artists: [name] }); if (this.d.me) this.face(false); this.draw(); if (Date.now() - (MEM.get(name)?.at || 0) > FRESH) this.ask(); else this.done = true;
  }
  async ask() { try { Object.assign(this.d, await api("artist", { name: this.name }, { quiet: true })); } catch (e) { this.d.why = e.message; } if (this.d.online === false) this.done = true; if (live === this) this.draw(); }
  close() { if (live === this) live = null; if (!this.done) api("artist.stop", {}, { quiet: true }).catch(() => {}); }
  /* Une partie vient d'arriver. */
  take({ name, ev, ...e }) { if (name !== this.name) return; Object.assign(this.d, e); hold({ artists: [...(e.kin || []).map((x) => x.name), ...(e.gigs || []).flatMap((x) => [x.name, x.place, x.city])] }); if (e.me) this.face(true); if (e.done) { this.done = true; if (!this.d.why) MEM.set(name, { at: Date.now(), d: this.d }); } this.draw(Object.keys(e)); }
  /* Sa photo prend la place de la pochette. */
  face(show) { const u = this.d.me?.pic; if (!u) return; const i = pic(u); this.pic.append(i); if (show && animated()) i.addEventListener("load", () => this.pic.animate([{ transform: "scale(.82) rotate(-6deg)" }, { transform: "none" }], { duration: 620, easing: "cubic-bezier(.34,1.35,.5,1)" }), { once: true }); }
  draw(only) {
    const d = this.d, P = this.parts, off = d.online === false, seen = (k) => !only || only.includes(k) || only.includes("done") || only.includes("why");
    if (!only || seen("why")) fill(this.say, off ? h("div.note", icon("info"), h("div.grow", "La recherche en ligne est coupée : je montre seulement ce que tu as."), h("button.btn.small", { onclick: () => bus.emit("goto", { page: "reglages", arg: { tab: "internet" } }) }, "Réglages")) : d.why && h("p.note", icon("info"), h("span", d.why)));
    this.el.classList.toggle("seul", !d.me && (off || !!this.done || !!d.why));
    const wait = !off && !this.done; for (const k of ["top", "out", "kin"]) if (seen(k)) this[k](P[k], d[k], wait); if (seen("gigs") || seen("gigsWhy")) this.gigs(P.gigs, d.gigs, wait);
    if (seen("me")) fill(this.src, d.me && ["Titres, photos et sorties : ", h("button.link", { onclick: act(() => api("web", { url: d.me.link })) }, "Deezer"), d.gigs?.length > 0 && ". Dates : Ticketmaster"]);
  }
  /* Une partie : son titre, ce qu'elle montre, et « voir la suite ». */
  part(box, k, title, L, make, wrap) {
    const few = FEW[k] * (this.n ? 1 : 2), all = this.all.has(k), X = all ? L : L.slice(0, few);
    fill(box, h("header", h("h2", title), L.length > 0 && h("small.mono", num(L.length))), wrap(X.map(make)), L.length > few && h("button.link.fa-more", { onclick: () => { all ? this.all.delete(k) : this.all.add(k); this[k](box, this.d[k], false); } }, all ? "Voir moins" : `Voir les ${num(L.length - few)} autres`)); box.hidden = false;
  }
  hold(box, title, wait) { if (!(box.hidden = !wait)) fill(box, h("header", h("h2", title)), h("div.skeleton", h("i"), h("i"), h("i"))); }
  top(box, L, wait) {
    const own = this.n > 0, title = own ? "Ce qui te manque" : "Ses titres les plus écoutés"; if (!L) return this.hold(box, title, wait); const X = own ? L.filter((x) => x.st !== "ok") : L;
    if (!X.length) { box.hidden = !L.length; return fill(box, h("header", h("h2", title)), h("p.dim.fa-none", icon("check"), "Rien : tu as tous ses titres les plus écoutés.")); }
    this.part(box, "top", title, X, (x) => this.song(x, X), (r) => h("div.fa-l1", r)); this.sound();
  }
  song(x, L) {
    const t = track(x.uids[0]), have = x.st === "ok" && t;
    return h("div.fa-t", h("button.res-art", { "aria-label": "Écouter", onclick: () => (have ? play(t.uid) : preview(x.preview, undefined, { ...son(x), list: L.filter((y) => y.preview && y.st !== "ok").map(son) })) }, x.cover ? pic(x.cover) : icon("music"), h("span.pl", { "data-p": have ? "" : x.preview }, icon("play"))),
      h("div.names", h("b", x.title), (x.st === "autre" && t ? h("small", "Tu as une autre version") : fold(x.artist) !== fold(this.name) && h("small", x.artist))), h("span.mono.dim", time(x.dur)), have ? h("span.okc", { "data-tip": "Dans ta musique" }, icon("check")) : h("button.ico.small", { "aria-label": "Où le trouver", "data-tip": "Où le trouver", onclick: (e) => shopMenu(e.currentTarget, `${x.artist} ${x.title}`, x.link) }, icon("link")));
  }
  sound() { const now = previewing(); for (const e of $$(".pl", this.parts.top)) { const on = !!e.dataset.p && e.dataset.p === now; fill(e, icon(on ? "pause" : "play")); e.classList.toggle("on", on); } }
  out(box, L, wait) {
    if (!L) return this.hold(box, "Ses sorties", wait); if (!L.length) return void (box.hidden = true);
    this.part(box, "out", "Ses sorties", L, (x) => h("button.fa-o", { "data-tip": x.titre, onclick: () => openRelease(x) }, h("span.fa-oa", icon("disc"), pic(x.pochette)), h("b", x.titre), h("small", x.avenir ? `sort le ${day(x.date)}` : [x.date.slice(0, 4), KIND[x.type]].filter(Boolean).join(" · "))), (r) => h("div.fa-g", r));
  }
  gigs(box, L, wait) {
    const d = this.d, off = d.online === false; if (off || (d.why && !d.me)) return void (box.hidden = true);
    if (d.key === false) { box.hidden = !d.me; return fill(box, h("header", h("h2", "Ses concerts")), h("p.dim.fa-none", "Ajoute ta clé Ticketmaster, gratuite, et ses prochaines dates s’affichent ici."), h("div.row.wrap", h("button.btn.small", { onclick: () => bus.emit("goto", { page: "outils", arg: { view: "concerts" } }) }, "Ajouter ma clé"), this.kick())); }
    if (!L) return this.hold(box, "Ses concerts", wait && !!d.key); if (!L.length) { box.hidden = false; return fill(box, h("header", h("h2", "Ses concerts")), h("p.dim.fa-none", d.gigsWhy || "Aucune date annoncée sur Ticketmaster."), this.kick()); }
    this.part(box, "gigs", "Ses concerts", L, (x) => this.gig(x), (r) => h("div.fa-l1", r));
  }
  /* Songkick s'ouvre dans ton navigateur : rien n'y est lu d'ici. */
  kick() { return h("button.link.small", { onclick: act(() => api("web", { url: `https://www.songkick.com/search?type=upcoming&query=${encodeURIComponent(this.name)}` })) }, "Voir sur Songkick"); }
  gig(x) {
    const t = new Date(x.day + "T12:00:00"), F = (o) => t.toLocaleDateString(LOC, o).replace(".", ""), far = x.km != null && x.km > 999;
    return h("div.fa-d", h("div.cc-d", h("b.mono", String(t.getDate())), h("small", F({ month: "short" }))), h("div.names", h("b", [x.city, x.place].filter(Boolean).join(", ")), h("small", [t.getFullYear() !== new Date().getFullYear() && String(t.getFullYear()), x.km != null && !far && `à ${num(x.km)} km de chez toi`, x.name].filter(Boolean).join(" · "))), x.url && h("button.ico.small", { "aria-label": "Billets", "data-tip": "Billets", onclick: act(() => api("web", { url: x.url })) }, icon("link")));
  }
  kin(box, L, wait) {
    if (!L) return this.hold(box, "Dans le même esprit", wait); if (!L.length) return void (box.hidden = true);
    this.part(box, "kin", "Dans le même esprit", L, (x) => h("button.fa-k", { onclick: () => openArtist(x.name) }, h("span.fa-ka", icon("artist"), x.pic && pic(x.pic)), h("b", x.name), h("small", x.n ? plural(x.n, "morceau", "morceaux") : "à découvrir")), (r) => h("div.fa-kg", r));
  }
}
