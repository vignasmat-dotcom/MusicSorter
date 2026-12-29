/* « Dossiers » : l'arborescence telle qu'elle sera, avant de ranger. On y glisse les morceaux mal placés. */
import { $, h, fill, icon, num, plural, cmpText, animated } from "./lib.js";
import { S, styleColor, styleRank } from "./store.js";

const DUP = "_Doublons";
export const dirOf = (t) => (t.dest || "").split("/").slice(0, -1).join("/");

export class FolderTree {
  /* onpick(dossier) : clic ; ondrop(morceaux, dossier, ligne) : morceaux lâchés dessus. */
  constructor({ onpick, onnew }) { Object.assign(this, { onpick, onnew, dir: null, rows: new Map(), sig: "" }); this.head = h("p.tr-h"); this.list = h("div.tr-l"); this.el = h("aside.tree", this.head, this.list); }
  /* Nouveaux morceaux (à ranger) et morceaux déjà rangés, par dossier (les sous-dossiers comptent dans leur parent). */
  update(tracks, lib) {
    const D = new Map(), at = (dir) => D.get(dir) || D.set(dir, { add: 0, has: 0 }).get(dir);
    const count = (t, k) => { const parts = dirOf(t).split("/").filter(Boolean); for (let i = 1; i <= parts.length; i++) at(parts.slice(0, i).join("/"))[k]++; };
    let excl = 0; const news = tracks.filter((t) => { if (t.excl) excl++; return !t.excl && ["ready", "dup"].includes(t.st) && t.dest; }); for (const t of news) count(t, "add"); for (const t of lib) count(t, "has");
    if (S.settings.doubts_apart) at(S.info.doubtsDir);
    const rank = styleRank(), w = (d) => (d === S.info.doubtsDir ? -1 : d.startsWith("_") ? 1e9 : rank(d)), order = [...D.keys()].sort((a, b) => { const A = a.split("/"), B = b.split("/"); for (let i = 0; i < Math.min(A.length, B.length); i++) if (A[i] !== B[i]) return (i ? 0 : w(A[0]) - w(B[0])) || cmpText(A[i], B[i]); return A.length - B.length; });
    const sig = JSON.stringify([order.map((d) => [d, D.get(d)]), excl, news.length, this.dir, S.settings.accent]); if (sig === this.sig) return; this.sig = sig;
    if (this.dir && !D.has(this.dir)) this.dir = null;
    const into = order.filter((d) => D.get(d).add > 0 && !order.some((x) => x.startsWith(d + "/") && D.get(x).add === D.get(d).add)), fresh = into.filter((d) => !D.get(d).has && d !== DUP).length;
    fill(this.head, news.length ? [h("b", `${plural(news.length, "morceau", "morceaux")} dans ${plural(into.length, "dossier")}`), fresh ? h("span", `dont ${plural(fresh, "nouveau", "nouveaux")}`) : ""] : h("span", "Rien à ranger pour l’instant."), h("small", "Mal placé ? Glisse-le dans le bon dossier."));
    const before = this.rows, st = this.list.scrollTop; this.rows = new Map();
    const row = (dir) => {
      const x = D.get(dir), depth = dir.split("/").length - 1, name = dir.split("/").pop(), old = before.get(dir), top = dir.split("/")[0];
      const el = h("button.tr-f" + (x.add ? "" : ".idle"), { "data-drop": dir === DUP ? undefined : dir, "aria-pressed": String(this.dir === dir), style: { "--d": depth, "--c": depth ? "transparent" : S.settings.sort_by === "artist" && dir !== S.info.doubtsDir ? "var(--accent)" : styleColor(top) }, onclick: () => { this.dir = this.dir === dir ? null : dir; this.sig = ""; this.onpick(this.dir); } },
        dir === S.info.doubtsDir ? icon("eye") : depth ? icon("folder") : h("i.dot"), h("span.grow.ell", name), x.add > 0 && !x.has && dir !== DUP && h("small.tr-new", "nouveau"), x.add > 0 && h("b.mono", `+${num(x.add)}`), x.has > 0 && h("small.mono.dim", num(x.has)));
      if (old && x.add > old.add && animated()) requestAnimationFrame(() => el.animate([{ background: "color-mix(in oklab, var(--accent) 40%, transparent)" }, { background: "transparent" }], { duration: 900, easing: "ease-out" }));
      this.rows.set(dir, x); return el;
    };
    fill(this.list, order.map(row), h("button.tr-f.tr-plus", { "data-drop": "+", onclick: (e) => this.onnew(e.currentTarget) }, icon("plus"), h("span.grow", "Nouveau dossier")), h("button.tr-f.idle", { "data-drop": "-", "data-tip": "Lâche ici ce que tu ne veux pas ranger", onclick: () => this.onpick("-") }, icon("ban"), h("span.grow", "Ne pas ranger"), excl > 0 && h("small.mono.dim", num(excl))));
    this.list.scrollTop = st;
  }
  /* Défile tout seul quand on tient un morceau près du haut ou du bas. */
  scroll(y) { const r = this.list.getBoundingClientRect(), v = y < r.top + 44 ? -10 : y > r.bottom - 44 ? 10 : 0; if (v) this.list.scrollTop += v; }
  $(dir) { return $(`[data-drop="${CSS.escape(dir)}"]`, this.list); }
}
