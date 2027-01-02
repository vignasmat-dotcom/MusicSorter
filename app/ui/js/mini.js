/* Mini-lecteur : petite fenêtre toujours visible. Il commande la fenêtre principale. */
import { h, add, fill, icon, time, bpm, clamp, tr } from "./lib.js";
import { loadWave, drawWave, sharp, using } from "./wave.js";
export function mountMini(win = null, send = null) {
  const doc = win ? win.document : document, W = win || window;
  let m = { dur: 1, pos: 0 }, at = performance.now(), wave = null;
  const say = (cmd, v) => { const msg = { to: "main", cmd, v }; send ? send(msg) : fetch("/api/relay", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ msg }) }); };
  doc.documentElement.classList.add("is-mini");
  const art = h("div.m-art"), title = h("b.m-title"), who = h("span.m-artist"), cv = h("canvas"), top = h("canvas"), now = h("small.mono"), pl = h("button.p-play", { onclick: () => say("toggle") }, icon("play"));
  const wv = h("div.m-wave", { onpointerdown: (e) => { const r = wv.getBoundingClientRect(); say("seek", clamp((e.clientX - r.left) / r.width, 0, 1) * m.dur); } }, cv, top);
  doc.body.replaceChildren(h("div.mini", art, h("div.m-main", h("div.m-names", title, who), wv, h("div.m-ctl", h("button.ico.small", { onclick: () => say("prev") }, icon("prev")), pl, h("button.ico.small", { onclick: () => say("next") }, icon("next")), h("span.grow"), now))));
  const pos = () => (m.playing ? m.pos + (performance.now() - at) / 1000 : m.pos);
  const draw = () => using(robe, () => { for (const [c, dim] of [[cv, true], [top, false]]) { const [x, w, hh, d] = sharp(c); if (wave) drawWave(x, wave, w, hh, { bar: Math.round(d) || 1, gap: Math.round(d * 0.6), dim }); } });
  /* Les mêmes couleurs que la fenêtre principale : elles changent avec le morceau. */
  let robe = null, worn = ""; const wear = (x) => { const k = JSON.stringify(x || ""); if (!x || k === worn) return; worn = k; robe = Object.keys(x.css).length ? x.css : null; const r = doc.documentElement; Object.assign(r.dataset, x.data); r.toggleAttribute("data-nuit", x.nuit); for (const [a, b] of Object.entries(x.css)) r.style.setProperty(a, b); draw(); };
  const got = async (x) => {
    const change = x.uid !== m.uid || x.cv !== m.cv; m = x; at = performance.now(); wear(x.habit);
    title.textContent = x.title || tr("Rien en lecture"); who.textContent = [x.artist, x.bpm ? bpm(x.bpm) + " BPM" : "", x.cam].filter(Boolean).join(" · "); fill(pl, icon(x.playing ? "pause" : "play"));
    if (change) { fill(art, x.uid && x.cv ? h("img", { src: `/cover/${x.uid}?s=256&v=${x.cv}`, alt: "" }) : icon("music")); wave = x.uid ? await loadWave(x.uid) : null; draw(); }
  };
  if (win) win.addEventListener("mini", (e) => got(e.detail)); else { const go = () => { const ws = new WebSocket(`ws://${location.host}/ws`); ws.onmessage = (e) => { const d = JSON.parse(e.data); if (d.ev === "relay" && d.msg?.to === "mini") got(d.msg); }; ws.onopen = () => say("hello"); ws.onclose = () => setTimeout(go, 1000); }; go(); }
  /* Quatre fois par seconde suffisent : la fenêtre ne coûte presque rien. */
  let was = ""; const loop = () => { const f = clamp(pos() / (m.dur || 1), 0, 1), t = m.uid || m.kind ? `${time(pos())} / ${time(m.dur)}` : "", k = `${(f * 500) | 0}${t}`; if (k !== was) { was = k; top.style.clipPath = `inset(0 0 0 ${(f * 100).toFixed(2)}%)`; now.textContent = t; } };
  W.setInterval(loop, 250); loop(); new W.ResizeObserver(draw).observe(wv); add(doc.head, []);
}
