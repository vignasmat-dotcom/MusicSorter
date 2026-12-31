/* Repérer les coups francs (kick, caisse claire) pendant que le son arrive : le moteur s'y recale pour garder des attaques nettes à tempo changé. */
const HOP = 64;
export class Hits {
  constructor() { this.E = []; this.k0 = 0; this.rest = null; this.mean = 0; this.last = -1e9; this.at = 0; }
  /* x : son à deux canaux entrelacés, à la suite du précédent. Rend les positions trouvées. */
  push(x, end) {
    const n = x.length / 2, out = []; let i = 0, e = this.part || 0, c = this.count || 0;
    for (; i < n; i++) { const m = (x[2 * i] + x[2 * i + 1]) / 65536; e += m * m; if (++c === HOP) { this.E.push(e); e = c = 0; } } this.part = e; this.count = c;
    const E = this.E, A = 4, B = 10, G = 2, score = (k) => { let a = 0, b = 1e-7; for (let j = 0; j < A; j++) a += E[k + j]; for (let j = 0; j < B; j++) b += E[k - G - j]; return [a / A, (a / A) / (b / B + 0.02 * this.mean)]; };
    let k = Math.max(B + G, this.next || 0); const stop = E.length - A - 18;
    for (; k < stop; k++) {
      this.mean += (E[k] - this.mean) * 0.0006; const [a, r] = score(k); if (r < 3 || a < 0.35 * this.mean) continue; let best = r, at = k; for (let j = 1; j <= 8 && k + j < stop + 8; j++) { const q = score(k + j)[1]; if (q > best) { best = q; at = k + j; } }
      const f = (this.k0 + at) * HOP; if (f - this.last > 2600) { out.push(f - HOP / 2); this.last = f; } k = at + 24;
    }
    this.next = Math.max(k, stop); if (E.length > 4000) { const cut = this.next - 400; if (cut > 0) { E.splice(0, cut); this.k0 += cut; this.next -= cut; } } return out;
  }
}
