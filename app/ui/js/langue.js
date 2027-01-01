/* La langue de l'interface. Tout est écrit en français dans le code ; ici, chaque phrase devient sa traduction au moment de s'afficher.
   Le dictionnaire (app/ui/langues/en.json, nl.json) associe la phrase française à la traduction ; « {0} » y tient la place de ce qui change.
   Pour en ajouter : outils/langues.py. */
export const lang = document.documentElement.lang || "fr";
export const LOC = { fr: "fr-BE", en: "en-GB", nl: "nl-BE" }[lang] || "fr-BE", TO = lang === "nl" ? "tot" : "to";
export const DEC = lang === "en" ? "." : ",";
export const AT = { en: "at", nl: "om" }[lang] || "à";
/* Deux écritures d'une même phrase ne comptent que pour une : apostrophes droites ou courbes, espaces insécables. */
export const flat = (s) => s.replace(/[’‘]/g, "'").replace(/[\u00a0\u202f]/g, " ");
const words = new Map(), known = new Map(), open = [], byStart = new Map(), kept = new Set(); let own = () => false;
/* Les titres et les artistes ne se traduisent jamais, même quand ils ressemblent à un mot de l'interface : ceux de ta musique
   (guard) et ceux trouvés en ligne (keep). */
export const guard = (f) => { own = f; };
export const keep = (...names) => { if (lang !== "fr") for (const n of names.flat()) if (n) { if (kept.size > 6000) kept.clear(); kept.add(flat(String(n)).trim()); } };
const names = (s) => kept.has(s) || own(s), RAW = new Set(["title", "titre", "artist", "artiste", "artists", "album", "venue", "town", "file", "mine", "with"]);
/* Les titres d'une réponse du moteur (résultats, sorties, concerts, listes) : tels quels. */
export function hold(o, deep = 0) { if (lang === "fr" || !o || typeof o !== "object" || deep > 5) return; for (const [k, v] of Object.entries(o)) if (typeof v === "string") { if (RAW.has(k)) keep(v); } else if (Array.isArray(v) && typeof v[0] === "string") { if (RAW.has(k)) keep(v); } else hold(v, deep + 1); }

if (lang !== "fr") try {
  const D = await (await fetch(`/langues/${lang}.json`)).json();
  /* « · vérifié {0} » : aussi sans son point, quand la ligne est lue morceau par morceau. */
  for (const [f, to] of Object.entries(D)) for (const c of [/^(?:· |, )/, / ?:$/]) if (c.test(f) && !(f.replace(c, "") in D)) D[f.replace(c, "")] = to.replace(c, "");
  for (const [f, to] of Object.entries(D)) {
    if (!/\{\d+\}/.test(f)) { words.set(f, to); continue; }
    const parts = f.split(/\{\d+\}/), order = [...f.matchAll(/\{(\d+)\}/g)].map((m) => +m[1]), key = parts.reduce((a, b) => (b.trim().length > a.trim().length ? b : a), ""), weight = parts.join("").replace(/[^A-Za-zÀ-ÿ]/g, "").length;
    if (!weight) continue; const p = { re: null, like: f.replace(/\{\d+\}/g, "X"), named: new Set([...f.matchAll(/« \{(\d+)\} »/g)].map((m) => +m[1])), src: "^" + parts.map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("([\\s\\S]*?)") + "$", order, to, key, weight, start: parts[0], end: parts[parts.length - 1] }; const k = parts[0].slice(0, 3); if (k.length === 3) (byStart.get(k) || byStart.set(k, []).get(k)).push(p); else open.push(p);
  }
  for (const L of [open, ...byStart.values()]) L.sort((a, b) => b.weight - a.weight || b.like.length - a.like.length);                          // la plus précise d'abord
} catch (e) { console.error("Traduction", e); }

/* Le gabarit le plus précis qui colle à la phrase : [ce qu'il en connaît, comment la dire]. */
const seek = (s, L) => { for (const p of L) { if (s.length < p.weight || !s.startsWith(p.start) || !s.endsWith(p.end) || !s.includes(p.key)) continue; const m = (p.re ||= new RegExp(p.src)).exec(s); if (m) return [p.weight, p, m]; } return null; };
const best = (s) => { const a = seek(s, byStart.get(s.slice(0, 3)) || []), b = seek(s, open); return a && (!b || a[0] >= b[0]) ? a : b; };
/* Le dossier « À vérifier » garde son nom : c'est celui qu'il a sur le disque.
   « {0} sur {1} » ne dit presque rien : il faut un nombre ou un mot connu devant, et pas de phrase française inconnue dans le reste. */
const FR = /(?:^|\s)(?:les?|la|des|une?|du|et|est|pour|ton|ta|tes|sur|dans|qui|que|cette?|en|aux?|mon|ma|mes|avec|à)\s/i;
const told = ([w, p, m], deep, known) => { const v = []; let odd = !p.start && w < 5; p.order.forEach((n, i) => { const x = m[i + 1], y = deep > 3 || (p.named.has(n) && x === "À vérifier") ? x : tr(x, deep + 1), same = y === x || y === neat(x); v[n] = y; if (!i && (/^\D?\d/.test(x) || !same)) odd = false; }); if (!odd && w < known * 0.35) odd = p.order.some((n, i) => { const x = m[i + 1]; return !p.named.has(n) && (v[n] === x || v[n] === neat(x)) && FR.test(x.replace(/« .*? »/g, "") + " ") && !names(x.trim()); }); return odd ? null : p.to.replace(/\{(\d+)\}/g, (_, n) => v[n] ?? ""); };
/* Hors du français : « La♯ mineur » se dit par lettres, « 2005 à 2009 », et pas d'espace devant : ; ? ! %. */
const LETTER = { La: "A", Si: "B", Do: "C", Ré: "D", Mi: "E", Fa: "F", Sol: "G" }; export const letter = (n) => n.replace(/^(Sol|La|Si|Do|Ré|Mi|Fa)(?=[♭♯]?$)/, (x) => LETTER[x]);
const neat = (s) => { s = s.replace(/« ?/g, "“").replace(/ ?»/g, "”").replace(/(\S) (?=[:;?!%](?:[ ).,]|$))/g, "$1").replace(/(\d) à (?=\d)/g, `$1 ${TO} `); return lang === "en" ? s.replace(/(\d),(\d{1,2})(?= ?(?:%|s|min|GB|MB|BPM)(?:\W|$))/g, "$1.$2") : s; };
const flip = (s) => { const c = s[0], u = c.toUpperCase(); return (u === c ? c.toLowerCase() : u) + s.slice(1); };
/* La traduction, ou null si la phrase n'est pas connue. */
function look(s, deep) {
  const w = words.get(s); if (w != null) return w; if (!/[A-Za-zÀ-ÿ]{2}/.test(s)) return null;
  const known = s.replace(/[^A-Za-zÀ-ÿ]/g, "").length; let t = best(s), up = false, end = "";
  if (!t || t[0] < known * 0.6) {                                                                              // la même avec ou sans point, avec ou sans majuscule ?
    const dot = /[^.](\.| :)$/.exec(s)?.[1], bare = dot ? s.slice(0, -dot.length) : s, stop = (dot || "").trim();
    for (const [x, u, d] of [[flip(s), true, false], ...(dot ? [[bare, false, true], [flip(bare), true, true]] : [])]) { const e = words.get(x); if (e != null) return (u ? flip(e) : e) + (d ? stop : ""); const y = best(x); if (y && (!t || y[0] > t[0])) { t = y; up = u; end = d ? stop : ""; } }
  }
  const say = () => { if (!t) return null; const r = told(t, deep, known); t = null; return r == null ? null : (up ? flip(r) : r) + end; };
  let r = t && t[0] >= known * 0.6 ? say() : null; if (r != null) return r; if (deep > 5) return null;
  /* « a · b », « a : b », « Phrase. Phrase suivante. » : morceau par morceau, dès qu'on en connaît un ; un gabarit qui a déjà ce signe passe avant */
  for (const [cut, join] of CUTS) { const L = s.split(cut); if (L.length < 2) continue; if (t && cut.test(t[1].like) && (r = say()) != null) return r; r = L.map((x) => tr(x, deep + 1)).join(join); if (r !== L.join(join)) return r; }
  if ((r = say()) != null) return r;
  const n = /^([−+-]?[\d.,  ]+ )(\D.*)$/.exec(s); if (n && (r = look(n[2], deep + 1)) != null) return n[1] + r;
  const m = /^((?:Sol|La|Si|Do|Ré|Mi|Fa)[♭♯]?) (mineur|majeur)$/.exec(s); if (m) return `${letter(m[1])} ${words.get(m[2]) || m[2]}`;
  /* « Montée 2 », « étoiles 4 à 5 » */
  const e = /^(\D+?) (\d[^A-Za-zÀ-ÿ]*(?: à [\d.,]+)?)$/.exec(s); if (e && !e[1].includes(", ")) { r = words.get(e[1]) ?? (words.has(flip(e[1])) ? flip(words.get(flip(e[1]))) : null); if (r != null) return `${r} ${e[2]}`; }
  /* « a, b, c » : une liste, si on en connaît une partie et que le reste n'est pas une phrase (« Deezer », « tags ») */
  if (s.includes(", ")) { const X = s.split(", "), P = X.map((x) => (/[A-Za-zÀ-ÿ]{2}/.test(x) ? look(x, deep + 1) : x)); if (P.some((x, i) => x != null && x !== X[i]) && X.every((x, i) => P[i] != null || !FR.test(x + " "))) return P.map((x, i) => x ?? X[i]).join(", "); }
  return null;
}
const CUTS = [[/ · /, " · "], [/\n/, "\n"], [/ — /, " — "], [/(?<=[.!?…]) (?=[A-ZÀ-Ý«0-9])/, " "], [/ : /, ": "]];
export function tr(s, deep = 0) {
  if (lang === "fr" || typeof s !== "string" || s.length < 2) return s; const k = known.get(s); if (k !== undefined) return k; const mid = flat(s).trim(); if (!mid || names(mid)) return s;
  const a = s.match(/^\s*/)[0], z = s.match(/\s*$/)[0], r = look(mid, deep); if (r == null && window.untold && !deep) window.untold.add(mid); const out = /[/\\]/.test(mid) && r == null ? s : (/^[:;,.?!]/.test(r || "") ? "" : a) + neat(r ?? s.slice(a.length, s.length - z.length)) + z; if (known.size > 20000) known.clear(); known.set(s, out); if (out !== s && !words.has(flat(out).trim())) known.set(out, out);        // (déjà traduite : elle peut repasser ici sans changer)
  return out;
}
/* Le dessin aussi (les images de l'année). */
export function speak(x) { if (lang === "fr") return x; const f = x.fillText.bind(x), m = x.measureText.bind(x); x.fillText = (s, ...a) => f(tr(String(s)), ...a); x.measureText = (s) => m(tr(String(s))); return x; }
/* Ce qui est écrit dans la page elle-même. */
if (lang !== "fr") { for (const e of document.querySelectorAll("[aria-label], [data-say]")) { const l = e.getAttribute("aria-label"); if (l) e.setAttribute("aria-label", tr(l)); else e.textContent = tr(e.textContent); } document.documentElement.style.setProperty("--lost", JSON.stringify(tr("MusicSorter ne répond plus. Ferme puis relance l'application."))); }
