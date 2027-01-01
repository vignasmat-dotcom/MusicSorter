/* La fenêtre détachée : la page des platines, seule, sur un deuxième écran. */
import { $, h, fill, api, bus, toast, icon, lang } from "../lib.js";
import { S, refresh, connect } from "../store.js";
import { applyTheme } from "../themes.js";
import * as player from "../player.js";
import * as page from "../pages/platines.js";
import * as T from "./table.js";                                            // (ici, c'est miroir.js)
import * as dj from "./dehors.js";

const root = document.documentElement;
async function start() {
  await refresh(); applyTheme(); connect(); bus.on("settings", () => { if (S.settings.lang !== lang) return location.reload(); applyTheme(); }); S.page = "platines"; root.dataset.page = "platines"; root.classList.add("solo");
  const box = h("div.page.page-platines"); page.mount(box); fill($("#main"), box); page.show();
  /* Rien ne joue ici : « Écouter » charge sur la platine libre, le reste s'ouvre dans la fenêtre principale. */
  player.guard((uid) => { if (uid) page.into(uid); return true; }); bus.on("goto", ({ page: p, arg }) => { if (p !== "platines") T.goto(p, arg); }); for (const [e, p, f] of [["inspect", "biblio", (x) => ({ uid: x.uid })], ["mixwith", "mixer", (x) => ({ uids: x.uids, now: true })]]) bus.on(e, (x) => T.goto(p, f(x)));
  bus.on("attach", T.shut); bus.on("gear", () => { toast("Le contrôleur se règle dans la fenêtre principale.", "info", { label: "La montrer", action: () => T.goto("platines") }); }); bus.on("toast", (t) => toast(t.msg, t.kind));
  T.pageIs({ browse: page.browse, zoom: page.zoom, cycleFits: page.cycleFits, focusSearch: page.focusSearch }); T.hello(); let was = 0; setInterval(() => { const u = page.chosen(); if (u !== was) { was = u; T.at(u); } }, 120);
  addEventListener("keydown", (e) => { if (e.key === "F11") { e.preventDefault(); return void full(); } if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") { e.preventDefault(); return page.focusSearch(); } if (e.target.closest?.("input, textarea") || $("dialog[open]")) return; if (/^F[1-8]$/.test(e.key)) { e.preventDefault(); return; } dj.key(e); }); addEventListener("keyup", dj.keyUp);
  setTimeout(() => { if (!T.linked()) fill($("#main"), h("div.nothing", icon("decks"), h("p", "Cette fenêtre montre les platines de MusicSorter. Ouvre-la depuis la page Platines."))); }, 9000);
}
async function full() { const r = await api("window", { action: "platines-plein" }, { quiet: true }).catch(() => ({})); if (!r.native) document.fullscreenElement ? document.exitFullscreen() : root.requestFullscreen?.().catch(() => {}); }
start().catch((e) => { console.error(e); document.body.append(h("p.fatal", "Les platines n’ont pas pu s’ouvrir : " + e.message)); });
