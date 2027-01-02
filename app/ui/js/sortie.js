/* Entre le lecteur et tes oreilles : la correction de ton casque, et « comme en club ». Rien de tout ça ne touche aux fichiers, ni à ce
   qui est mesuré ou enregistré. */
const db = (x) => 10 ** (x / 20), TYPES = { PK: "peaking", LSC: "lowshelf", HSC: "highshelf" };
/* La réponse d'un réglage, en dB, aux fréquences `hz` (mêmes formules que le navigateur). */
export function response(bands, hz, sr = 48000) {
  return hz.map((f) => bands.reduce((s, b) => {
    const A = 10 ** (b.g / 40), w0 = (2 * Math.PI * Math.min(b.f, sr * 0.49)) / sr, c = Math.cos(w0), q = b.t === "PK" ? b.q : Math.SQRT1_2, al = Math.sin(w0) / (2 * q), r = 2 * Math.sqrt(A) * al; let B, D;
    if (b.t === "PK") { B = [1 + al * A, -2 * c, 1 - al * A]; D = [1 + al / A, -2 * c, 1 - al / A]; }
    else { const k = b.t === "LSC" ? 1 : -1; B = [A * (A + 1 - k * (A - 1) * c + r), k * 2 * A * (A - 1 - k * (A + 1) * c), A * (A + 1 - k * (A - 1) * c - r)]; D = [A + 1 + k * (A - 1) * c + r, -k * 2 * (A - 1 + k * (A + 1) * c), A + 1 + k * (A - 1) * c - r]; }
    const w = (2 * Math.PI * f) / sr, m = ([x, y, z]) => (x + y * Math.cos(w) + z * Math.cos(2 * w)) ** 2 + (y * Math.sin(w) + z * Math.sin(2 * w)) ** 2; return s + 10 * Math.log10(m(B) / m(D));
  }, 0));
}
/* Ce qu'il faut baisser pour que rien ne sature. */
export const headroom = (bands, k = 1) => { const hz = Array.from({ length: 160 }, (_, i) => 20 * 1000 ** (i / 159)); return -Math.max(0, ...response(bands.map((b) => ({ ...b, g: b.g * k })), hz)); };

export class Sortie {
  constructor(ctx, to) { Object.assign(this, { ctx, in: ctx.createGain(), mid: ctx.createGain(), out: ctx.createGain(), chain: [], rooms: [], room: "", sig: "" }); this.in.connect(this.mid); this.mid.connect(this.out); if (to) this.out.connect(to); }
  /* La correction du casque : `bands` [{ t, f, g, q }], `k` sa force de 0 à 1, `flat` un volume en plus (dB). Sans rien : le son passe tel quel. */
  eq(bands, k = 1, flat = 0) {
    const B = (bands || []).filter((b) => Math.abs(b.g * k) > 0.05 && TYPES[b.t]), sig = JSON.stringify([B, k, flat]); if (sig === this.sig) return; this.sig = sig; const { ctx } = this, t = ctx.currentTime;
    const old = this.chain, L = B.map((b) => { const n = ctx.createBiquadFilter(); n.type = TYPES[b.t]; n.frequency.value = Math.min(b.f, ctx.sampleRate * 0.49); n.Q.value = b.q; n.gain.value = b.g * k; return n; }), pre = ctx.createGain(); pre.gain.value = 0; pre.gain.setTargetAtTime(db(headroom(B, k) + flat), t, 0.02);
    [pre, ...L, this.out].reduce((a, b) => (a.connect(b), b)); this.mid.connect(pre); this.chain = [pre, ...L];
    if (old.length) { old[0].gain.cancelScheduledValues(t); old[0].gain.setTargetAtTime(0, t, 0.02); setTimeout(() => { try { this.mid.disconnect(old[0]); old.at(-1).disconnect(); } catch { /* déjà */ } }, 160); } else this.mid.disconnect(this.out);      // (l'ancien s'efface pendant que le nouveau arrive : pas de clic)
  }
  /* Où l'on écoute : "" (chez toi), "mono", "basses" (les basses seules) ou "club". */
  place(room) {
    if (room === this.room) return; this.room = room; const { ctx } = this, old = this.rooms, was = this.door || null, G = (v) => { const g = ctx.createGain(); g.gain.value = v; return g; };
    const F = (type, f, q = Math.SQRT1_2) => { const n = ctx.createBiquadFilter(); n.type = type; n.frequency.value = f; n.Q.value = q; return n; }, one = () => { const g = G(1); g.channelCount = 1; g.channelCountMode = "explicit"; g.channelInterpretation = "speakers"; return g; }, line = (...N) => { N.reduce((a, b) => (a.connect(b), b)); return N; };
    this.in.disconnect(); for (const n of old) try { n.disconnect(); } catch { /* déjà */ } this.rooms = []; void was; if (!room) return void this.in.connect(this.mid);
    if (room === "mono") { this.rooms = line(this.in, one(), this.mid).slice(1, -1); return; }
    const cap = ctx.createDynamicsCompressor(); cap.threshold.value = -4; cap.knee.value = 3; cap.ratio.value = 16; cap.attack.value = 0.002; cap.release.value = 0.12; const end = G(0.9); cap.connect(end); end.connect(this.mid);
    const low = line(this.in, one(), F("highpass", 30), F("lowpass", 120), F("lowpass", 120), G(room === "basses" ? 1.5 : 1.55), cap).slice(1); this.rooms = [...low, end]; if (room === "basses") return;
    /* En club : des basses en mono et plus fortes, le haut un peu en retrait, et la salle derrière. */
    const top = line(this.in, F("highpass", 120), F("highpass", 120), F("highshelf", 9000), G(0.6), cap).slice(1); top[2].gain.value = -3; const hall = ctx.createConvolver(); hall.normalize = true; hall.buffer = this.hall ||= echo(ctx); const wet = line(top[1], hall, G(0.34), cap).slice(1); this.rooms = [...low, ...top, ...wet, end];
  }
}
/* Une salle : des échos de plus en plus serrés, qui perdent leurs aigus en s'éteignant. */
function echo(ctx) {
  const sr = ctx.sampleRate, n = Math.round(sr * 1.3), b = ctx.createBuffer(2, n, sr); let s = 7; const rnd = () => ((s = (s * 16807) % 2147483647) / 2147483647) * 2 - 1;
  for (let c = 0; c < 2; c++) { const d = b.getChannelData(c); let y = 0; for (let i = Math.round(sr * 0.018); i < n; i++) { const t = i / sr, a = Math.exp(-2 * Math.PI * (5200 * Math.exp(-t * 2.2) + 500) / sr); y = y * a + rnd() * (1 - a); d[i] = y * Math.exp(-t * 4.6) * Math.min(1, (t - 0.018) * 60); } }
  return b;
}
