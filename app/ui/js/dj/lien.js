/* Les platines dans leur propre fenêtre. Le son, le contrôleur et les commandes restent ici ; l'autre fenêtre (miroir.js) montre, et demande.
   Les deux se parlent sans passer par le moteur (BroadcastChannel) ; si Windows les a trop séparées, le moteur fait le facteur. */
import { api, bus, toast } from "../lib.js";
import { S } from "../store.js";
import * as T from "./table.js";

const post = "BroadcastChannel" in window ? new BroadcastChannel("platines") : null, wall = () => performance.timeOrigin + performance.now();
let there = false, slow = false, seen = 0, sent = {}, dirty = true, timer = 0, last = 0, evs = [], choice = 0;
export const away = () => there;
/* Le morceau choisi dans la liste de l'autre fenêtre : c'est lui que charge le bouton LOAD. */
export const chosenThere = () => choice;
const say = (m) => { m.to = "pf"; slow || !post ? api("relay", { msg: m }, { quiet: true }).catch(() => {}) : post.postMessage(m); };
export const pageDo = (fn, ...a) => say({ k: "pg", fn, a });

/* ------------------------------------------------------------------ ce qui a changé depuis le dernier envoi */
const LEAVE = new Set(["wave", "f", "id", "heardJob"]);
function diff(name, o) {
  const was = (sent[name] ||= {}), out = {}; let n = 0;
  for (const k in o) { if (LEAVE.has(k) || typeof o[k] === "function") continue; let v = o[k]; if (v && typeof v === "object") { if (!dirty) continue; const j = JSON.stringify(v); if (was[k] === j) continue; was[k] = j; } else { if (was[k] === v || (v !== v && was[k] !== was[k])) continue; was[k] = v; } out[k] = v === undefined ? null : v; n++; }
  return n ? out : null;
}
function push() {
  timer = 0; if (!there) return; last = performance.now(); const { a, b } = T.decks, m = { k: "st", a: diff("a", a), b: diff("b", b), w: [0, 0], evs }, now = wall(), c = T.clock();
  /* l'heure à laquelle cette position s'entend, sur l'horloge du PC : la même pour les deux fenêtres */
  [a, b].forEach((d, i) => { m.w[i] = now + (d.f - c) * 1000; }); m.desk = diff("desk", { ...T.desk, played: undefined, rec: undefined, vu: undefined, air: T.onAir(), loud: { a: T.loud("a"), b: T.loud("b") }, free: T.free(), prefs: T.prefs() }); m.vu = T.desk.vu; m.met = [T.meter("a"), T.meter("b")]; m.midi = dirty ? S.midi : undefined; evs = []; dirty = false; say(m);
}
const soon = () => { if (there && !timer) timer = setTimeout(push, Math.max(0, 8 - (performance.now() - last))); };
for (const e of ["dj", "djknob", "djpower", "djcues", "djmode", "midi"]) bus.on(e, (p) => { if (!there) return; dirty = true; evs.push([e, p && typeof p === "object" && !(p instanceof Node) ? { ...p } : p]); soon(); });
/* Le fil audio donne la position ; on la transmet trente fois par seconde, l'autre fenêtre prolonge entre deux. */
T.hooks.at = () => { if (there && performance.now() - last > 32) push(); };
bus.on("toasted", ([msg, kind]) => { if (there && !document.hasFocus()) say({ k: "toast", msg, kind }); });

/* ------------------------------------------------------------------ ce que l'autre fenêtre demande */
const MAY = new Set("power wake order route outputs beep load eject play cueKey seek jump hot quant lockKey shift sync lead double tempo bpmTo range hold jog touch loopIn loopOut auto loopSize reloop loopX roll cuePad dropPad mark step part knob pfl curve cross mix master phones setSmart fx fxStep fxBeat fxRelease press sound colors setMode setJump setSize regrid keep names".split(" "));
async function got(m) {
  if (m?.to !== "main" || !m.k) return; seen = performance.now();
  if (m.k === "hello") { slow = !!m.slow; const first = !there; there = true; sent = {}; dirty = true; push(); if (first) { bus.emit("detached", true); watch(); } }
  else if (m.k === "bye") gone(); else if (m.k === "at") { choice = m.uid || 0; }
  else if (m.k === "goto") { bus.emit("goto", { page: m.page, arg: m.arg }); api("focus", {}, { quiet: true }).catch(() => {}); window.focus(); }
  else if (m.k === "do" && MAY.has(m.fn)) { let v; try { v = await T[m.fn](...(m.a || [])); } catch (e) { console.warn(e); } if (m.id) say({ k: "re", id: m.id, v: v === undefined || typeof v === "function" ? null : JSON.parse(JSON.stringify(v ?? null)) }); dirty = true; soon(); }
}
post?.addEventListener("message", (e) => got(e.data)); bus.on("relay", got);
function gone() { if (!there) return; there = false; choice = 0; evs = []; bus.emit("detached", false); }
/* Fermée brutalement : elle ne donne plus de nouvelles. */
function watch() { const t = setInterval(() => { if (!there) return clearInterval(t); if (performance.now() - seen > 9000) { clearInterval(t); gone(); } }, 1500); }

export async function detach() {
  if (there) return api("window", { action: "platines" }, { quiet: true }).catch(() => {});
  const r = await api("window", { action: "platines" }, { quiet: true }).catch(() => ({})); if (r.native) return;
  if (!window.open("/?vue=platines", "platines", `popup,width=${Math.min(1400, screen.availWidth - 80)},height=${Math.min(860, screen.availHeight - 80)}`)) toast("Le navigateur a bloqué la nouvelle fenêtre. Autorise-la, puis réessaie.", "error");
}
export const attach = () => say({ k: "close" });
addEventListener("pagehide", () => { if (there) say({ k: "close" }); });
