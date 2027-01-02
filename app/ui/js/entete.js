/* Le titre d'une page tient sur une ligne : s'il manque de place, il rapetisse un peu. Et s'il en manque vraiment, les boutons passent dessous. */
import { h, $$, bus, raf, debounce, animated } from "./lib.js";

const seen = new WeakSet(), said = new WeakMap(), sum = (L, gap = 10) => L.reduce((a, x) => a + (x.offsetWidth && !x.hidden ? x.offsetWidth + gap : 0), 0);
/* La largeur se mesure à côté : à l'arrivée, le vrai titre est encore en train de s'étirer. */
let ruler = null; const width = (text, px) => { if (!ruler) document.body.append((ruler = h("span.b-rule", { "aria-hidden": "true" }))); ruler.style.fontSize = `${px}px`; ruler.textContent = text; return ruler.offsetWidth + 2; };
function fit(head, fresh) {
  const e = head.querySelector(".b-title h1"); if (!e || !head.clientWidth) return; const title = e.closest(".b-title"); e.style.fontSize = ""; const px = parseFloat(getComputedStyle(e).fontSize), full = width(e.textContent, px);
  const own = [...title.children].filter((x) => x !== e.parentNode && !x.matches("span.grow")), gap = Math.max(10, parseFloat(getComputedStyle(title).columnGap) || 0), back = sum(own.filter((x) => x.matches(".ico:first-child, .fa-pic")), gap), acts = sum(own, gap) - back, find = head.querySelector(":scope > .search"), room = head.clientWidth - back - (back && 12), tools = sum([...head.children].slice(1).filter((x) => x !== find)) + (find ? 190 : 0);
  const yr = e.matches(".yr"), side = (room - 8 - acts - tools) / full, two = yr ? side * full < width("2000", px) * 1.05 : side < 0.62, k = Math.max(yr ? 0.3 : 0.5, Math.min(1, two ? (yr ? room - 8 - acts : room) / full : side)), fits = full * k <= room;          // (une année : tout reste sur la même ligne, la frise ne bouge pas)
  head.classList.toggle("deux", two); e.style.fontSize = k < 1 ? `${Math.floor(px * k)}px` : ""; e.style.whiteSpace = fits ? "nowrap" : "";
  /* les boutons du titre restent ensemble : à côté de lui, ou tous à la ligne */ title.classList.toggle("coupe", !yr && acts > 0 && Math.max(full * k, 208) + acts > room - (two ? 0 : tools));
  /* il s'étire quand la page arrive ou que le titre change, pas à chaque chiffre qui bouge dessous */
  const was = said.get(head) || {}, now = performance.now(), go = fresh || was.text !== e.textContent, at = go ? now : was.at || 0; said.set(head, { text: e.textContent, at, e }); if ((!go && (was.e === e || now - at > 650)) || yr || !animated()) return;
  e.animate([{ fontStretch: "50%", opacity: 0 }, { opacity: 1, offset: 0.3 }, {}], { duration: 700, easing: "cubic-bezier(.2,.9,.25,1)" }).currentTime = now - at;
}
/* La page arrive dans la fenêtre juste après l'annonce : on la suit dès qu'elle y est. */
function follow(x) {
  seen.add(x); let w = 0; new MutationObserver(raf(() => fit(x))).observe(x, { childList: true, subtree: true, characterData: true });
  new ResizeObserver(() => { const n = x.clientWidth, back = !w; if (n === w) return; w = n; if (n) fit(x, back); }).observe(x);
}
const all = raf(() => { for (const x of $$("#main .b-head")) seen.has(x) ? fit(x) : follow(x); });
bus.on("page", () => { all(); setTimeout(all, 120); });
document.fonts?.ready.then(all); addEventListener("resize", debounce(all, 120));
