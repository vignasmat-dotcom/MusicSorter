/* Grande liste de morceaux : seules les lignes visibles existent vraiment, donc fluide même avec des
   dizaines de milliers de morceaux. Quand un morceau change, seule la case concernée est refaite.
   Groupes repliables, tri par colonne, sélection au clavier. */
import { h, fill, icon, act, bus, toast, time, bpm, cmpText, clamp, rem, raf, plural, animated, lively, EASE, segmented, menu, fold, touchy } from "./lib.js";
import { S, memo, track, styleColor, byStyle, styleBox, boxOrder, fam, prefer } from "./store.js";
import { cover, keyPill, energy, stars, quality, rate, trackMenu, labelPicker, pickStyle, setStyle, confirmStyle, usable, editDialog } from "./parts.js";
import { loadMini, drawWave, paintSoon, palette, inverted } from "./wave.js";
import { P, play, toggle } from "./player.js";
import { moodTag, pickMood, moods, moodColor, passages } from "./sons.js";
import { Letters, letterOf } from "./lettres.js";

export const COLS = {
  title: { label: "Morceau", w: "minmax(13rem, 2.600fr)", val: (t) => t.title || t.file, cmp: "text" }, wave: { label: "", w: "minmax(8.500rem, 1.250fr)", nosort: true },
  genre: { label: "Style", w: "minmax(8.500rem, 1fr)", val: (t) => t.genre || "~", cmp: "style" }, bpm: { label: "BPM", w: "3.750rem", val: (t) => t.bpm, num: true }, cam: { label: "Clé", w: "3.500rem", val: (t) => camVal(t.cam) },
  energy: { label: "Énergie", w: "5rem", val: (t) => t.energy }, mood: { label: "Ambiance", w: "6.500rem", val: (t) => (moods().indexOf(t.mood) + 9) % 9 }, rating: { label: "Étoiles", w: "5.500rem", val: (t) => t.rating, desc: true }, q: { label: "Qualité", w: "4.750rem", val: (t) => QR[t.q] ?? 2.5, },
  dur: { label: "Durée", w: "3.750rem", val: (t) => t.dur, num: true }, dest: { label: "Ira dans", w: "minmax(8rem, 1.200fr)", val: (t) => t.dest || "~", cmp: "text" }, added: { label: "Ajouté", w: "6rem", val: (t) => t.added || "", desc: true }, artist: { label: "Artiste", val: (t) => t.artist || "~", cmp: "text" },
};
const LISTEN = "En cours d’écoute";
const QR = { "abîmée": 0, "faible": 1, "gonflée": 1, "correcte": 2, "bonne": 3 };
const camVal = (c) => { const m = /^(\d+)([AB])$/.exec(c || ""); return m ? +m[1] * 2 + (m[2] === "B" ? 1 : 0) : 99; };
/* Clé de tri : sans accents ni majuscules, « Piste 2 » avant « Piste 10 ». Calculée une fois par morceau. */
const words = (s) => fold(s).replace(/\d+/g, (d) => d.padStart(7, "0"));
const ka = (t) => t._ka ?? (t._ka = words(t.artist || "\uffff")), kt = (t) => t._kt ?? (t._kt = words(t.title || t.file));
const less = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

/* Ce qui, dans un morceau, change l'apparence de chaque case. */
const J = (...x) => x.join("\u0001");
const SIG = {
  title: (t, L) => { const g = fam.get(t.uid); return J(t.title, t.artist, t.file, !!t.edited, t.cv, t.genre, t.labels, t.nt, t.st === "error" ? t.err : "", g ? g.uids.length : 0, L.group === "version" ? J(g?.uids[0] === t.uid, g?.chosen) : ""); },
  wave: (t) => (t.st === "work" || t.st === "wait" ? t.st : t.video || t.st === "error" ? "-" : J(t.vs, t.dur)), genre: (t) => J(t.genre, t.heard?.[0], t.byear, t.doubt, t.video, t.st === "error" || t.st === "work" ? t.st : "", S.settings.unknown_genre), bpm: (t) => t.bpm, cam: (t) => J(t.cam, t.key, t.kh?.[0], t.kq), energy: (t) => t.energy, mood: (t) => J(t.mood, t.mm),
  rating: (t) => J(t.rating, t.video, t.st === "error"), q: (t) => J(t.q, t.qt, t.br, t.ll, t.ext), dur: (t) => t.dur, added: (t) => t.added, dest: (t) => J(t.st, t.dest, t.away, t.part, t.excl, t.review, t.err, t.dup, t.video),
};

export class TrackList {
  constructor(host, { cols, group = "", sort = null, onselect = () => {}, menu: extra, empty, store = "", drag = null, onplay = null, badge = null, been = null, tight = false, noted = null }) {
    Object.assign(this, { onplay, badge, been, tight, noted, host, cols, want: cols, onselect, extra, empty, store, sel: new Set(), anchor: 0, collapsed: new Set(), items: [], rows: [], pool: new Map(), spare: new Map(), seen: new Set(), drag, top: 0, vh: 0, vw: 0 });
    const mem = store ? memo.get("list:" + store, {}) : {};
    this.group = mem.group ?? group; this.sort = mem.sort ?? sort;
    this.head = h("div.t-head", { role: "row" }); this.body = h("div.t-body"); this.view = h("div.t-view", { tabindex: "0", role: "grid", "aria-multiselectable": "true" }, this.body); this.none = h("div.t-empty");
    fill(host, h("div.tlist", this.head, this.view, this.none));
    this.el = host.firstChild; this.az = new Letters((c) => this.toLetter(c)); this.el.append(this.az.el);
    this.draw = raf(() => this.render());
    this.view.addEventListener("scroll", () => { this.top = this.view.scrollTop; this.draw(); }, { passive: true });
    new ResizeObserver(() => { if (this.view.offsetWidth) { this.measure(); this.draw(); } }).observe(this.view);
    this.view.addEventListener("keydown", (e) => this.key(e));
    this.body.addEventListener("pointerdown", (e) => this.down(e)); this.body.addEventListener("click", (e) => this.tap(e));
    this.body.addEventListener("contextmenu", (e) => { if (!this.at(e)) return; e.preventDefault(); if (performance.now() - (this.heldAt || -9e9) > 1500) this.menu(e); });
    this.body.addEventListener("touchmove", (e) => { if (this.lifted) e.preventDefault(); }, { passive: false });              // un morceau soulevé ne fait plus défiler la liste
    this.off = [bus.on("playing", () => this.refresh()), bus.on("playstate", () => this.refresh()), bus.on("families", () => { this.group === "version" ? this.layout() : this.update({ has: () => true }); }), bus.on("palette", () => { for (const r of this.pool.values()) if (r.u) delete r.sig.wave; this.spare.clear(); this.update({ has: () => true }); })];
    this.header();
  }
  save() { if (this.store) memo.set("list:" + this.store, { group: this.group, sort: this.sort }); }
  measure() {
    const v = this.view, w0 = v.clientWidth; this.vh = v.clientHeight; if (!w0 || (w0 === this.vw && this.rem === rem())) return; this.vw = w0; this.rem = rem();
    this.head.style.paddingRight = `calc(.875rem + ${v.offsetWidth - w0}px)`;                       // place de la barre de défilement
    const r = rem(); const big = touchy(); this.rh = Math.round((big ? 3.875 : this.tight ? 2.875 : 3.5) * r); this.gh = Math.round((big ? 3.5 : 3.25) * r); this.body.style.setProperty("--rh", `${this.rh}px`); this.body.style.setProperty("--gh", `${this.gh}px`);
    /* colonnes retirées une à une quand la place manque */
    const MIN = { title: 13, wave: 8.500, genre: 8.500, bpm: 3.750, cam: 3.500, energy: 5, mood: 6.500, rating: 5.500, q: 4.750, dur: 3.750, dest: 8, added: 6 }, w = w0 / r - 6;
    let cols = [...this.want]; const need = () => cols.reduce((a, c) => a + MIN[c] + 0.875, 0);
    for (const c of ["added", "wave", "mood", "energy", "dur", "q", "dest", "rating", "genre"]) { if (need() <= w) break; cols = cols.filter((x) => x !== c); }
    if (cols.join() !== this.cols.join()) { this.cols = cols; this.header(); for (const p of this.pool.values()) p.el.remove(); this.pool.clear(); this.spare.clear(); }
    if (this.rows.length) this.place();
  }
  header() {
    const tpl = this.cols.map((c) => COLS[c].w).join(" ") + " 1.875rem";
    this.el.style.setProperty("--cols", tpl);
    fill(this.head, this.cols.map((c) => { const C = COLS[c], on = this.sort?.by === c || (c === "title" && this.sort?.by === "artist"); return C.nosort ? h("span") : h("button" + (on ? ".on" : "") + (C.num ? ".num" : ""), { onclick: () => this.sortBy(c) }, C.label, on && icon(this.sort.desc ? "chev" : "up")); }), h("span"));
  }
  sortBy(c) {
    const s = this.sort;
    if (c === "title") this.sort = !s || !["title", "artist"].includes(s.by) ? { by: "artist" } : s.by === "artist" && !s.desc ? { by: "artist", desc: true } : s.by === "artist" ? { by: "title" } : !s.desc ? { by: "title", desc: true } : null;
    else this.sort = s?.by !== c ? { by: c, desc: !!COLS[c].desc } : s.desc === !!COLS[c].desc ? { by: c, desc: !s.desc } : null;
    this.save(); this.header(); this.glide();
  }
  setGroup(g) { this.group = g; this.collapsed.clear(); this.save(); this.glide(); }
  /* Tri, groupe, bac ouvert ou fermé : les lignes qu'on voit glissent à leur nouvelle place ; celles qui viennent de loin arrivent en fondu. */
  glide() {
    if (!animated() || !lively() || document.hidden || !this.pool.size) return this.layout();
    const was = new Map([...this.pool].map(([k, p]) => [k, p.y - this.top])), far = this.rh * 4; for (const p of this.pool.values()) for (const a of p.el.getAnimations()) a.cancel(); this.layout();
    for (const [k, p] of this.pool) {
      const y = p.y - this.top, d = (was.get(k) ?? 1e6) - y; if (y < -this.rh || y > this.vh || !d) continue; p.el.classList.remove("enter");
      const near = Math.abs(d) <= far, from = near ? d : was.has(k) ? Math.sign(d) * this.rh * 0.8 : 0;
      p.el.animate([{ transform: `translateY(${from}px)`, opacity: near ? 1 : 0 }, { transform: "none", opacity: 1 }], { duration: near ? 230 : 190, easing: EASE });
    }
  }
  /* Nouvelle liste d'identifiants (déjà filtrée). */
  setItems(uids) { this.items = uids; this.layout(); }
  sorted(ts) {
    if (!this.sort) return ts; const { by, desc } = this.sort, C = COLS[by], k = desc ? -1 : 1;
    const f = by === "artist" ? (a, b) => less(ka(a), ka(b)) : by === "title" ? (a, b) => less(kt(a), kt(b)) : C.cmp === "style" ? ((r) => (a, b) => r(C.val(a), C.val(b)))(byStyle()) : (a, b) => { const x = C.val(a), y = C.val(b); return (x > y) - (x < y); };
    return [...ts].sort((a, b) => k * f(a, b) || less(ka(a), ka(b)) || less(kt(a), kt(b)));
  }
  layout() {
    if (!this.rh) this.measure(); if (!this.rh) { const r = rem(); this.rh = Math.round((this.tight ? 2.875 : 3.5) * r); this.gh = Math.round(3.25 * r); }
    const ts = this.sorted(this.items.map(track).filter(Boolean)), rows = [];
    const put = (g, o, xs, open) => { rows.push({ g, ...o, ts: xs, open }); if (open) for (const t of xs) rows.push({ u: t.uid }); };
    if (this.group === "version") {
      const G = new Map(), alone = []; for (const t of ts) { const g = fam.get(t.uid); g ? (G.get(g) || G.set(g, []).get(g)).push(t) : alone.push(t); }
      for (const [g, xs] of [...G].sort((a, b) => cmpText(a[0].title, b[0].title))) xs.length > 1 ? put(g.key, { label: g.title, sub: g.artist }, xs.sort((a, b) => g.uids.indexOf(a.uid) - g.uids.indexOf(b.uid)), !this.collapsed.has(g.key)) : alone.push(xs[0]);
      if (alone.length) put("·seuls", { label: "Une seule version", ordinary: true }, alone, this.collapsed.has("·seuls") || !rows.length);
    } else if (this.group) {
      const G = new Map(), side = (t) => (t.st === "work" || t.st === "wait" ? LISTEN : t.video ? "Vidéos" : t.st === "error" ? "Illisibles" : ""), key = { style: (t) => side(t) || styleBox(t), artist: (t) => side(t) || t.main || "Artiste inconnu", dir: (t) => t.dir, dest: (t) => side(t) || (t.excl ? "Laissés de côté" : (t.dest || "").split("/").slice(0, -1).join(" › ") || "Pas encore rangé"), key: (t) => t.cam || "Sans tonalité", mood: (t) => side(t) || t.mood || "Sans ambiance" }[this.group];
      for (const t of ts) { const k = key(t); (G.get(k) || G.set(k, []).get(k)).push(t); }
      const names = [...G.keys()].sort(this.group === "style" ? boxOrder() : this.group === "key" ? (a, b) => camVal(a) - camVal(b) : this.group === "mood" ? (a, b) => ((moods().indexOf(a) + 9) % 9) - ((moods().indexOf(b) + 9) % 9) : cmpText);
      if (this.group === "dest" && names.includes(S.info.doubtsDir)) names.unshift(...names.splice(names.indexOf(S.info.doubtsDir), 1));
      if (this.group === "dest") names.sort((a, b) => a.startsWith("_") - b.startsWith("_"));                 // les doublons après les vrais dossiers
      for (const n of ["Laissés de côté", "Vidéos", "Illisibles", LISTEN]) if (names.includes(n)) names.push(...names.splice(names.indexOf(n), 1));
      for (const n of names) put(n, {}, G.get(n), !this.collapsed.has(n));
    } else for (const t of ts) rows.push({ u: t.uid });
    this.rows = rows; this.flat = rows.filter((r) => r.u);
    if (this.none.hidden !== rows.length > 0 || !rows.length) { this.none.hidden = rows.length > 0; if (!rows.length) fill(this.none, this.empty?.()); }
    this.head.hidden = !rows.length;
    if (this.sel.size) { const live = new Set(ts.map((t) => t.uid)); for (const u of [...this.sel]) if (!live.has(u)) this.sel.delete(u); }
    this.place(); this.letters(); this.render(true);
  }
  /* La barre de A à Z : quand la liste suit l'alphabet (par artiste ou par titre). Dans ta bibliothèque sans tri, elle trie d'abord par artiste. */
  letters() {
    const by = this.group === "artist" ? "g" : this.group ? "" : this.sort?.by === "artist" ? "a" : this.sort?.by === "title" ? "t" : !this.sort && this.store === "biblio" ? "?" : "", A = (this.abc = new Map());
    if (by && this.flat.length > 60) for (const r of this.rows) { if (by === "g" ? r.g == null || r.g === LISTEN || r.g === "Vidéos" || r.g === "Illisibles" : !r.u) continue; const c = by === "g" ? letterOf(r.g) : letterOf(by === "t" ? kt(track(r.u)) : ka(track(r.u))); if (!A.has(c)) A.set(c, r); }
    this.az.set(A.keys()); this.el.classList.toggle("has-az", !this.az.el.hidden);
  }
  toLetter(c) { if (!this.sort && !this.group) { this.sort = { by: "artist" }; this.save(); this.header(); this.layout(); } const r = this.abc.get(c); if (r) { this.view.scrollTop = r.y; this.draw(); } }
  /* Hauteur de chaque ligne. */
  place() {
    let y = 0; for (const r of this.rows) { r.y = y; r.h = r.g != null ? this.gh : this.rh; y += r.h; }
    if (y !== this.height) { this.height = y; this.body.style.height = `${y}px`; const max = Math.max(0, y - this.vh); if (this.top > max) this.top = max; }
  }
  /* Une petite liste prend juste sa hauteur. */
  fit() { this.el.parentNode.style.height = `${this.height + this.head.offsetHeight + this.rh * 0.2}px`; this.short = true; }
  /* Mise à jour de quelques morceaux sans tout refaire. */
  update(ids) { for (const r of this.pool.values()) if (r.u && ids.has(r.u)) this.fillRow(r); for (const u of this.spare.keys()) if (ids.has(u)) this.spare.get(u).old = true; }
  refresh() { for (const r of this.pool.values()) if (r.u) this.mark(r); }
  render(force) {
    if (!this.rows.length) { for (const r of this.pool.values()) r.el.remove(); this.pool.clear(); return; }
    /* Défilement à toute vitesse (barre tirée d'un coup) : juste le titre et l'artiste, le reste arrive dès que ça ralentit. */
    const jump = Math.abs(this.top - (this.seenTop ?? this.top)), fast = !force && jump > (this.vh || 900) * 0.7; this.seenTop = this.top;
    if (fast) { clearTimeout(this.settle); this.settle = setTimeout(() => { this.settle = 0; this.render(); }, 70); }
    const edge = fast ? 0 : 260, top = this.top - edge, bot = this.top + (this.vh || 900) + edge, rows = this.rows;
    let lo = 0, hi = rows.length; while (lo < hi) { const m = (lo + hi) >> 1; rows[m].y + rows[m].h < top ? (lo = m + 1) : (hi = m); }
    const keep = new Set(), add = document.createDocumentFragment();
    for (let i = lo, n = 0; i < rows.length && rows[i].y < bot; i++, n++) {
      const r = rows[i], k = r.g != null ? "g:" + r.g : r.u; keep.add(k); let p = this.pool.get(k);
      if (!p) {
        p = r.g != null ? { g: r.g, el: h("div.t-group"), sig: "" } : this.spare.get(r.u) || { u: r.u, el: h("div.t-row", { role: "row" }), cells: {}, sig: {}, old: true };
        if (r.u) { this.spare.delete(r.u); if (p.old) fast ? this.sketch(p) : this.fillRow(p); else { this.mark(p); if (p.redo) p.redo(); } }
        if (r.u && !fast && !this.seen.has(r.u)) { this.seen.add(r.u); if (animated() && this.seen.size < 60) { p.el.classList.add("enter"); p.el.style.setProperty("--n", Math.min(n, 16)); p.el.addEventListener("animationend", () => p.el.classList.remove("enter"), { once: true }); } }
        this.pool.set(k, p); add.append(p.el);
      } else if (r.u && (force || (p.old && !fast))) this.fillRow(p);
      if (r.g != null) this.fillGroup(p, r);
      if (p.y !== r.y) { p.y = r.y; p.el.style.top = `${r.y}px`; }
    }
    for (const [k, p] of this.pool) if (!keep.has(k)) { p.el.remove(); this.pool.delete(k); if (p.u) { this.spare.set(p.u, p); if (this.spare.size > 90) this.spare.delete(this.spare.keys().next().value); } }
    if (add.childNodes.length) this.body.append(add);
  }
  /* ---------------------------------------------------------------- lignes de groupe */
  fillGroup(p, r) {
    p.r = r; const c = this.group === "style" ? styleColor(r.g) : this.group === "mood" ? moodColor(r.g) : this.group === "dest" && S.settings.sort_by !== "artist" ? styleColor(r.g.split(" › ")[0]) : "var(--accent)", sig = [c, r.open, r.label || r.g, r.sub, r.ts.length, r.ordinary].join("|"); if (p.sig === sig) return; p.sig = sig;
    p.el.style.setProperty("--c", c); p.el.setAttribute("aria-expanded", String(r.open)); p.el.dataset.g = r.g;
    fill(p.el, icon("chev"), this.group === "version" ? icon(r.ordinary ? "disc" : "layers") : h("i.dot"), h("b", r.label || r.g), r.sub && h("span.dim.g-sub", r.sub), h("span.count.mono", String(r.ts.length)), h("span.grow"), h("span.g-act", h("button.link.small", { "data-a": "all" }, "Tout sélectionner"), h("button.ico.small", { "aria-label": "Écouter ce groupe", "data-a": "hear" }, icon("play"))));
  }
  fold(p, e) {
    const r = p.r; if (r.ordinary) { this.collapsed.has(r.g) ? this.collapsed.delete(r.g) : this.collapsed.add(r.g); return this.glide(); }
    if (e.altKey) { const all = this.rows.filter((x) => x.g != null).map((x) => x.g); this.collapsed = r.open ? new Set(all) : new Set(); } else r.open ? this.collapsed.add(r.g) : this.collapsed.delete(r.g);
    this.glide();
  }
  /* ---------------------------------------------------------------- lignes de morceau */
  at(e) { return +e.target.closest?.(".t-row")?.dataset.uid || 0; }
  ids(u) { return this.sel.has(u) ? [...this.sel] : [u]; }
  /* Au doigt. Un toucher choisit, sur la pochette il écoute, deux touchers écoutent. Le doigt posé un instant soulève le morceau :
     relâché sur place, c'est le menu ; déplacé, il part vers un dossier ou une platine. */
  finger(e) {
    const u = this.at(e); if (!u || e.target.closest("button, input, a, .stars")) return; const x = e.clientX, y = e.clientY, art = e.target.closest(".c-cover"), el = e.target.closest(".t-row"); let up = false;
    const off = () => { clearTimeout(hold); removeEventListener("pointermove", move); removeEventListener("pointerup", end); removeEventListener("pointercancel", off); el.classList.remove("held"); this.lifted = false; };
    const move = (ev) => { if (Math.hypot(ev.clientX - x, ev.clientY - y) < 10) return; off(); if (up && this.drag?.on()) { this.lifted = true; addEventListener("pointerup", () => { this.lifted = false; }, { once: true }); this.grab(ev, u); } };
    const end = (ev) => { off(); if (up) { if (!this.sel.has(u)) this.select([u], u); this.heldAt = performance.now(); return this.menu(ev); } if (this.multi) { this.click(u, { ctrlKey: true }); if (!this.sel.size) this.multi = false; return; } if (art) return P.uid === u && !this.onplay ? toggle() : this.play(u); this.twice(u, ev, 26); this.select([u], u); };
    const hold = setTimeout(() => { up = this.lifted = true; el.classList.add("held"); navigator.vibrate?.(12); }, 380); addEventListener("pointermove", move); addEventListener("pointerup", end); addEventListener("pointercancel", off);
  }
  down(e) {
    if (e.pointerType === "touch") return this.finger(e);
    const u = this.at(e); if (!u) return; const art = this.drag?.on() && !e.button && e.target.closest(".c-cover"); if (e.target.closest("button, input, a, .stars") && !art) return;
    if (e.button === 2) { if (!this.sel.has(u)) this.select([u], u); return; } if (e.button) return;
    const plain = !e.shiftKey && !e.ctrlKey && !e.metaKey, many = this.sel.size > 1 && this.sel.has(u) && plain && this.drag?.on(); if (plain && !art) this.twice(u, e);
    if (!many && !art) this.click(u, e); if (this.drag?.on()) this.grab(e, u, many && !art);
  }
  /* Double-clic : le premier clic ouvre le panneau, donc la liste a pu bouger sous la souris (ou le panneau passer dessous).
     On retient la ligne du premier clic ; ce qui se trouve sous le deuxième ne compte pas. */
  twice(u, e, near = 8) {
    this.forget?.(); const x = e.clientX, y = e.clientY, t = e.timeStamp, eat = (c) => { c.stopPropagation(); c.preventDefault(); };
    const again = (ev) => {
      this.forget(); if (ev.button || ev.timeStamp - t > 450 || Math.hypot(ev.clientX - x, ev.clientY - y) > near) return;
      eat(ev); addEventListener("click", eat, { capture: true, once: true }); setTimeout(() => removeEventListener("click", eat, true), 500); this.play(u);
    };
    const id = setTimeout(() => this.forget?.(), 700); this.forget = () => { clearTimeout(id); removeEventListener("pointerdown", again, true); this.forget = null; };
    addEventListener("pointerdown", again, true);
  }
  /* Un seul écouteur pour tous les boutons de la liste. */
  tap(e) {
    const b = e.target.closest("[data-a]"), a = b?.dataset.a, G = e.target.closest(".t-group"); if (G) { const p = this.pool.get("g:" + G.dataset.g); if (!p) return; if (a === "all") return this.select(p.r.ts.map((t) => t.uid)); if (a === "hear") { const q = p.r.ts.filter(usable).map((t) => t.uid); if (q[0]) play(q[0], { queue: q }); return; } return this.fold(p, e); }
    const u = this.at(e), t = track(u); if (!a || !t) return;
    ({ play: () => (P.uid === u && !this.onplay ? toggle() : this.play(u)), style: () => pickStyle(b, t.genre, (g) => setStyle(this.ids(u), g), t.heard), ok: () => confirmStyle([u]), mood: () => pickMood(b, this.ids(u)), pin: act(() => prefer(u)), ver: () => bus.emit("inspect", { uid: u, tab: "infos" }), conv: () => bus.emit("convert", [u]), more: () => { if (!this.sel.has(u)) this.select([u], u); this.menu(b); } })[a]?.();
  }
  /* Esquisse d'une ligne pendant un défilement très rapide. */
  sketch(p) {
    const t = track(p.u); if (!t || p.cells.title) return; p.el.dataset.uid = p.u;
    p.el.append((p.cells.title = h("div.c.c-title", h("span.c-cover"), h("div.names", h("b", t.title || t.file), h("small", t.artist || "Artiste inconnu"))))); p.sig.title = null;
  }
  /* Chaque case a sa « signature » : tant qu'elle ne change pas, la case reste telle quelle. */
  fillRow(p) {
    const u = p.u, t = track(u), el = p.el; if (!t) return; p.old = false;
    if (el.dataset.uid !== String(u)) el.dataset.uid = u;
    this.cols.forEach((c, i) => { const sig = SIG[c](t, this), old = p.cells[c]; if (old && p.sig[c] === sig) return; p.sig[c] = sig; const n = this[c](t, p); n.className = `c c-${c}` + (n.className ? " " + n.className : ""); p.cells[c] = n; if (old) old.replaceWith(n); else el.insertBefore(n, el.children[i] || null); });
    if (!p.more) el.append((p.more = h("button.more", { "aria-label": "Actions", tabindex: "-1", "data-a": "more" })));
    if (el.dataset.st !== t.st) el.dataset.st = t.st; el.classList.toggle("excl", !!t.excl); el.classList.toggle("away", !!t.away); const c = styleColor(t.genre); if (p.c !== c) { p.c = c; el.style.setProperty("--c", c); }
    this.mark(p);
  }
  mark(p) {
    const el = p.el, u = p.u, on = this.sel.has(u), tag = this.badge?.(u) || "", cur = this.badge ? !!tag : P.uid === u, live = cur && P.playing && !this.badge, past = !cur && !!this.been?.(u), hit = !cur && !!this.noted?.(u), m = `${+on}${+cur}${+live}${+past}${+hit}${tag}`; if (p.m === m) return; p.m = m; if (this.badge) el.dataset.dk = tag; if (this.been) el.classList.toggle("been", past); if (this.noted) el.classList.toggle("noted", hit);
    el.setAttribute("aria-selected", String(on)); if (el.classList.toggle("cur", cur) !== !!p.was) { p.was = cur; const cv = p.cells.wave?.querySelector("canvas"); if (cv && p.ink) paintSoon(cv, p.ink); } el.classList.toggle("live", live); const art = p.cells.title?.querySelector(".c-cover"), eq = art?.querySelector(".eq"); if (cur && art && !eq && !this.badge) art.append(h("span.eq", h("i"), h("i"), h("i"))); else if (!cur) eq?.remove();
  }
  title(t, p) {
    p.m = ""; const u = t.uid, n = this.group !== "version" && fam.get(u)?.uids.length;
    return h("div", h("button.c-cover", { "aria-label": "Écouter", tabindex: "-1", "data-a": "play" }, cover(t, 2.75)), h("div.names", h("b", t.title || t.file, t.edited && h("i.edited", { "data-tip": "Corrigé par toi" }), t.nt && h("span.nt-i", { "data-tip": t.nt }, icon("note"))), h("small", t.artist || (t.st === "error" ? t.err : "Artiste inconnu"), (t.labels || []).slice(0, 3).map((l) => h("span.lab", l)), n && h("button.lab.ver", { tabindex: "-1", "data-a": "ver", "data-tip": "Voir les autres versions de ce titre" }, `${n} versions`))), this.group === "version" && this.pin(u));
  }
  wave(t, p) {
    p.redo = p.ink = null; if (t.st === "work") return h("div", h("i.scan")); if (t.st === "wait") return h("div", h("i.scan.off")); if (t.video || t.st === "error") return h("div");
    const cv = h("canvas"), u = t.uid; let done = false, busy = false;
    const draw = (w) => (p.ink = (x, W, H, d) => (p.el.classList.contains("cur") ? inverted : (f) => f())(() => { done = true; drawWave(x, w, W, H, { bar: Math.max(1, Math.round(d * 1.3)), gap: Math.max(1, Math.round(d * 0.7)) }); x.fillStyle = palette().voice; for (const [a, b] of passages(t)) x.fillRect(Math.round((a / t.dur) * W), H - Math.round(2 * d), Math.max(d, Math.round(((b - a) / t.dur) * W)), Math.round(2 * d)); }));
    (p.redo = () => { if (done || busy) return; busy = true; loadMini(u, () => cv.isConnected).then((w) => { busy = false; if (w) paintSoon(cv, draw(w)); }); })();
    return h("div", cv);
  }
  genre(t) {
    if (t.video || t.st === "error") return h("div");
    return h("div", h("button.c-style", { style: { "--c": styleColor(t.genre) }, tabindex: "-1", "data-a": "style", "data-tip": "Changer le style" }, h("i"), h("span", t.genre || (t.st === "work" ? "…" : S.settings.unknown_genre), this.heard(t))), this.confirm(t));
  }
  bpm(t) { return h("div.mono", t.bpm ? bpm(t.bpm) : "–"); }
  cam(t) { return h("div", keyPill(t.cam, t.key, t)); }
  energy(t) { return h("div", energy(t.energy)); }
  mood(t) { return h("div", moodTag(t, null)); }
  rating(t) { const u = t.uid; return h("div", !t.video && t.st !== "error" && stars(t.rating, (n) => rate(this.ids(u), n))); }
  q(t) { return h("div", quality(t)); }
  dur(t) { return h("div.mono.dim", time(t.dur)); }
  added(t) { return h("div.dim.small", (t.added || "").slice(0, 10).split("-").reverse().join("/")); }
  /* La version préférée d'un titre : elle passe devant les autres. */
  pin(u) { const g = fam.get(u); if (!g || g.uids.length < 2) return null; const on = g.uids[0] === u; return h("button.pin" + (on ? ".on" : ""), { tabindex: "-1", "data-a": "pin", "aria-label": "Ma version préférée", "data-tip": on ? (g.chosen ? "Ta préférée : elle passe devant" : "Passe devant. Clique pour la garder en préférée") : "En faire ma préférée" }, icon("heart")); }
  /* Sous le style : « 57 % » s'il a été reconnu à l'oreille, « Hardstyle ? » s'il y a un doute. */
  heard(t) { const x = t.heard?.[0]; return x && h("small", { "data-tip": t.byear ? "Reconnu au son, en comparant avec ta musique" : `Ça sonne comme du ${x[0]}` }, icon("ear"), h("span", x[0] === t.genre ? `${x[1]} %` : `${x[0]} ?`)); }
  confirm(t) { if (!t.doubt) return null; const known = t.genre && t.genre !== S.settings.unknown_genre, g = known ? t.genre : t.heard?.[0]?.[0]; return g && h("button.c-ok", { tabindex: "-1", "data-a": "ok", "aria-label": `Confirmer ${g}`, "data-tip": `Oui, c’est du ${g}` }, icon("check")); }
  dest(t) {
    const say = (cls, ...x) => h("div", h("span", { class: cls }, ...x));
    if (t.st === "work") return say("dim", "écoute…"); if (t.st === "wait") return say("dim", "en attente");
    if (t.st === "error") return h("div", h("span.bad", { "data-tip": t.err }, icon("warn"), "illisible")); if (t.video) return h("div", h("button.link.small", { "data-a": "conv" }, t.err || "Convertir en MP3"));
    if (t.away) return say("warnc", "fichier introuvable"); if (t.part) return h("div", h("span.dim", { "data-tip": "Son analyse a été arrêtée. Clique sur « Reprendre l’analyse », ou choisis toi-même son style." }, icon("clock"), "analyse à finir")); if (t.excl) return say("dim", "laissé de côté"); if (t.st === "dup") return h("div", h("span.warnc", { "data-tip": `Doublon de : ${t.dup}` }, icon("disc"), "doublon"));
    const parts = (t.dest || "").split("/"), folder = parts.slice(0, -1).join(" › ");
    if (t.st === "done" || t.st === "dupdone") return h("div", h("span.okc", { "data-tip": t.dest }, icon("check"), h("span.ell", folder || "rangé"))); if (t.st === "same") return say("dim", icon("check"), "déjà en place");
    return h("div", h("span.where", { "data-tip": t.dest }, t.review?.length ? h("span.rev", { "data-tip": "À vérifier : " + t.review.join(", ") }, icon("eye")) : null, h("span.ell", folder || "dossier principal")));
  }
  /* ---------------------------------------------------------------- sélection */
  select(uids, cur) { this.sel = new Set(uids); this.anchor = cur ?? uids[uids.length - 1] ?? 0; this.cursor = this.anchor; this.refresh(); this.onselect([...this.sel], this.cursor); }
  click(u, e) {
    if (e.shiftKey && this.anchor) { const ids = this.flat.map((r) => r.u), a = ids.indexOf(this.anchor), b = ids.indexOf(u); if (a >= 0 && b >= 0) { this.sel = new Set(ids.slice(Math.min(a, b), Math.max(a, b) + 1)); this.cursor = u; this.refresh(); this.onselect([...this.sel], u); return; } }
    if (e.ctrlKey || e.metaKey) { this.sel.has(u) ? this.sel.delete(u) : this.sel.add(u); this.anchor = this.cursor = u; this.refresh(); this.onselect([...this.sel], u); return; }
    this.select([u], u);
  }
  /* Glisser les morceaux choisis vers un dossier : un petit paquet de pochettes suit la souris. */
  grab(e, u, one) {
    const x0 = e.clientX, y0 = e.clientY; let g = null, over = null, id = 0, y = y0;
    const light = (el) => { if (el === over) return; over?.classList.remove("over"); over = el; over?.classList.add("over"); }, roll = () => { this.drag.roll(y); id = requestAnimationFrame(roll); };
    const move = (ev) => {
      y = ev.clientY; if (!g) { if (Math.hypot(ev.clientX - x0, y - y0) < 7) return; if (!this.sel.has(u)) this.select([u], u); const ids = [...this.sel]; g = h("div.drag-g", h("span.drag-c", ids.slice(0, 3).map((x, i) => h("i", { style: { "--i": i } }, cover(track(x), 2.750)))), h("b", ids.length > 1 ? plural(ids.length, "morceau", "morceaux") : track(u)?.title || "")); document.body.append(g); document.documentElement.classList.add("dragging"); roll(); }
      g.style.transform = `translate(${ev.clientX + 14}px, ${ev.clientY + 6}px)`; light(document.elementFromPoint(ev.clientX, ev.clientY)?.closest("[data-drop]") || null);
    };
    const stop = () => { removeEventListener("pointermove", move); removeEventListener("pointerup", up); removeEventListener("pointercancel", lost); removeEventListener("keydown", esc, true); cancelAnimationFrame(id); document.documentElement.classList.remove("dragging"); }, lost = () => { light(null); stop(); g?.remove(); }, esc = (ev) => { if (ev.key === "Escape" && g) { ev.stopPropagation(); lost(); } };
    const up = () => { stop(); if (!g) { if (one) this.select([u], u); return; } const t = over; light(null); const eat = (ev) => { ev.stopPropagation(); ev.preventDefault(); }; addEventListener("click", eat, true); setTimeout(() => removeEventListener("click", eat, true), 0); if (t) { g.remove(); this.drag.drop([...this.sel], t.dataset.drop, t); } else if (animated()) g.animate([{ opacity: 1 }, { opacity: 0, transform: `translate(${x0}px, ${y0}px) scale(.6)` }], { duration: 220, easing: "ease-in" }).finished.finally(() => g.remove()); else g.remove(); };
    addEventListener("pointermove", move); addEventListener("pointerup", up); addEventListener("pointercancel", lost); addEventListener("keydown", esc, true);
  }
  key(e) {
    const ids = this.flat?.map((r) => r.u) || []; if (!ids.length) return;
    const i = Math.max(0, ids.indexOf(this.cursor)), page = Math.max(1, Math.floor(this.view.clientHeight / this.rh) - 1);
    const go = { ArrowDown: i + 1, ArrowUp: i - 1, PageDown: i + page, PageUp: i - page, Home: 0, End: ids.length - 1 }[e.key];
    if (go != null) { e.preventDefault(); const n = clamp(this.cursor ? go : 0, 0, ids.length - 1), u = ids[n]; if (e.shiftKey) this.click(u, { shiftKey: true }); else this.select([u], u); this.reveal(u); return; }
    if (e.key === "a" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); this.select(ids, this.cursor || ids[0]); } else if (e.key === "Enter") { e.preventDefault(); if (this.cursor) this.play(this.cursor); } else if (e.key === "F2" && this.sel.size) { e.preventDefault(); editDialog([...this.sel]); } else if (e.key === "Delete" && this.sel.size) bus.emit("exclude", [...this.sel]);
    else if (e.shiftKey && /^Digit[0-5]$/.test(e.code) && this.sel.size) { e.preventDefault(); e.stopPropagation(); rate([...this.sel], +e.code.slice(5)); } else if (e.key === "e" && this.sel.size && !e.ctrlKey) { const r = this.pool.get(this.cursor); if (r) labelPicker(r.el, [...this.sel]); }
  }
  reveal(u, center) { const r = this.flat?.find((x) => x.u === u); if (!r) return; const v = this.view; if (center) v.scrollTop = r.y - v.clientHeight / 2; else if (r.y < v.scrollTop) v.scrollTop = r.y - this.gh; else if (r.y + r.h > v.scrollTop + v.clientHeight) v.scrollTop = r.y + r.h - v.clientHeight; }
  play(u) { if (this.onplay) return this.onplay(u); const t = track(u); if (usable(t)) play(u, { queue: this.flat.map((r) => r.u).filter((x) => usable(track(x))) }); }
  menu(e) { const a = e.getBoundingClientRect ? e : { getBoundingClientRect: () => ({ left: e.clientX, right: e.clientX, top: e.clientY, bottom: e.clientY, width: 0, height: 0 }) }; trackMenu(a, [...this.sel], { extra: [...(touchy() ? [{ label: this.multi ? "Ne plus en choisir plusieurs" : "En choisir plusieurs", icon: "check", onclick: () => { this.multi = !this.multi; if (this.multi) toast("Touche chaque morceau à ajouter ou à retirer.", "info"); } }, { sep: 1 }] : []), ...(this.extra?.([...this.sel]) || [])] }); }
  rowEl(u) { return this.pool.get(u)?.el; }
  destroy() { this.off.forEach((f) => f()); }
}
/* Grouper la liste : tous les choix côte à côte, ou un seul bouton quand la fenêtre est étroite (c'est la feuille de style qui choisit). */
export function groupPicker(list, opts, after) {
  const go = (v) => { list.setGroup(v === "none" ? "" : v); after?.(v); }, seg = segmented(opts, list.group || "none", (v) => { go(v); one.say(); }, "small"), one = groupMenu(list, opts, (v) => { seg.set(v); after?.(v); });
  return h("div.grpk", seg, one);
}
/* Quand il y a beaucoup de façons de grouper : un seul bouton, et un menu. */
export function groupMenu(list, opts, after) {
  const now = () => opts.find((o) => o.v === (list.group || "none")) || opts[0], b = h("button.btn.small.grp", { "data-tip": "Grouper la liste", onclick: () => menu(b, opts.map((o) => ({ label: o.label, icon: o.icon, checked: o.v === now().v, onclick: () => { list.setGroup(o.v === "none" ? "" : o.v); say(); after?.(o.v); } })), { align: "end" }) }), say = () => fill(b, now().icon && icon(now().icon), now().label, icon("chev"));
  say(); b.say = say; return b;
}
export { plural };
