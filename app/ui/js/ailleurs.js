/* YouTube et Spotify, vus par la platine comme un son ordinaire : même lecture, pause, position, volume et fin. Le son
   sort de leur lecteur officiel, toujours visible dans un coin, et on lui parle par messages. Aucun script étranger. */
import { h, clamp } from "./lib.js";

const TUBE = "https://www.youtube-nocookie.com", SPOT = "https://open.spotify.com";

export class Ailleurs extends EventTarget {
  /* `ids` : la vidéo, puis celles à essayer si elle ne se lit pas ici. `at` : départ en secondes. */
  constructor(kind, ids, { dur = 0, volume = 1, at = 0 } = {}) {
    super(); this.kind = kind; this.ids = [...ids]; this.duration = dur; this.seeking = false; this.ended = false; this.paused = false; this.readyState = 0;
    this._v = volume; this._pos = at; this._at = performance.now(); this._run = false; this._start = at; this._gone = false;
    this._hear = (e) => this._message(e); addEventListener("message", this._hear); this._mount();
  }
  get origin() { return this.kind === "yt" ? TUBE : SPOT; }
  _tell(name, more = {}) { if (!this._gone) this.dispatchEvent(Object.assign(new Event(name), more)); }
  _mount() {
    const yt = this.kind === "yt", id = this.ids[0]; this.box?.remove(); this._heard = this._up = false; this._st = -1; this.id = id;
    this.frame = h("iframe", { title: yt ? "YouTube" : "Spotify", allow: "autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture", referrerpolicy: "strict-origin-when-cross-origin",
      src: yt ? `${TUBE}/embed/${encodeURIComponent(id)}?enablejsapi=1&autoplay=1&playsinline=1&rel=0${this._start > 1 ? `&start=${Math.floor(this._start)}` : ""}&origin=${encodeURIComponent(location.origin)}` : `${SPOT}/embed/track/${encodeURIComponent(id)}?theme=0&utm_source=iframe-api` });
    this.box = h("div", { id: "tube", class: this.kind }, this.frame); const p = document.getElementById("player"); p.parentNode.insertBefore(this.box, p);
    const mine = () => !this._gone && this.id === id; this.frame.addEventListener("load", () => { if (mine()) this._up = true; }, { once: true });
    if (yt) { let n = 0; const knock = () => { if (!mine() || this._heard || n++ > 40) return; this._say({ event: "listening" }); setTimeout(knock, 250); }; this.frame.addEventListener("load", knock, { once: true }); }
    setTimeout(() => { if (mine() && !this._run && !this.paused) { this._set(false); this._tell("blocked"); } }, yt ? 7000 : 6000);
  }
  _say(o) { if (this._up) this.frame?.contentWindow?.postMessage(this.kind === "yt" ? JSON.stringify({ ...o, id: 1, channel: "widget" }) : o, this.origin); }
  _cmd(func, ...args) { this._say({ event: "command", func, args }); }
  _message(e) {
    if (this._gone || !this.frame || e.source !== this.frame.contentWindow || e.origin !== this.origin) return;
    let d = e.data; if (this.kind === "yt") { try { d = JSON.parse(d); } catch { return; } } if (!d || typeof d !== "object") return;
    if (this.kind === "yt") {
      if (!this._heard) { this._heard = true; this.volume = this._v; }
      if (d.event === "onError") { if (this.ids.length > 1) { this.ids.shift(); return this._mount(); } this._set(false); return this._tell("lost", { why: d.info === 100 ? "Cette vidéo n’existe plus." : "Cette vidéo ne se lit que sur YouTube." }); }
      const i = d.info; if (!i || typeof i !== "object") return; if (i.duration) this._long(i.duration);
      if (i.playerState !== undefined) this._st = i.playerState;           // 1 : lecture, 2 : pause, 3 : chargement, 0 : fin
      if (i.playerState !== undefined || i.currentTime !== undefined) this._sync(i.currentTime, this._st === 1, this._st);
    } else if (d.type === "ready") { this._say({ command: "load_complete_ack" }); this._say({ command: "play" }); }
    else if (d.type === "playback_update" && d.payload) { this._long((d.payload.duration || 0) / 1000); this._sync((d.payload.position || 0) / 1000, !d.payload.isPaused && !d.payload.isBuffering, d.payload.isPaused ? 2 : d.payload.isBuffering ? 3 : 1); }
    else if (d.type === "error") { this._set(false); this._tell("lost", { why: "Spotify ne peut pas lire ce morceau ici." }); }
  }
  _long(s) { if (s > 0 && Math.abs(s - this.duration) > 0.2 || s > 0 && !this.readyState) { this.duration = s; const first = !this.readyState; this.readyState = 4; this._tell(first ? "loadedmetadata" : "durationchange"); } }
  _sync(pos, run, st) {
    const was = this._run; if (pos !== undefined) { this._pos = pos; } else if (was) this._pos = this.currentTime; this._at = performance.now(); this._run = run;
    if (st === 0) { this._pos = 0; this.paused = true; this.ended = true; this._tell("ended"); this.ended = false; return this._tell("pause"); }
    if (st === 2 && !this.paused) { this.paused = true; this._tell("pause"); }
    if (st === 1 && this.paused) { this.paused = false; this._tell("play"); }
    if (run && !was) this._tell("playing"); else if (st === 3 && was) this._tell("waiting"); else if (pos !== undefined) this._tell("timeupdate");
  }
  _set(on) { if (!on) this._pos = this.currentTime; this._run = false; this._at = performance.now(); const change = this.paused === on; this.paused = !on; if (change) this._tell(on ? "play" : "pause"); }
  get currentTime() { const t = this._pos + (this._run ? (performance.now() - this._at) / 1000 : 0); return this.duration ? Math.min(t, this.duration) : t; }
  set currentTime(s) { s = clamp(s, 0, Math.max(0, (this.duration || 1e9) - 0.25)); this._pos = s; this._at = performance.now(); this.kind === "yt" ? this._cmd("seekTo", s, true) : this._say({ command: "seek", timestamp: Math.round(s) }); this._tell("seeked"); }
  set volume(v) { this._v = v; if (this.kind === "yt") this._cmd("setVolume", Math.round(v * 100)); }
  get volume() { return this._v; }
  play() { this.kind === "yt" ? this._cmd("playVideo") : this._say({ command: "resume" }); this._set(true); return Promise.resolve(); }
  pause() { this.kind === "yt" ? this._cmd("pauseVideo") : this._say({ command: "pause" }); this._set(false); }
  destroy() { this._gone = true; removeEventListener("message", this._hear); this.box?.remove(); this.frame = this.box = null; }
}
