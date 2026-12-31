/* Les contrôleurs connus : quel message pour quel bouton. Ce sont des faits relevés dans les listes de messages publiées par les fabricants et vérifiés par la communauté ;
   tout le reste peut s'apprendre à la main (midi.js). Une ligne : "état numéro" en hexadécimal -> [geste, platine ou 0, précision]. */
const hx = (n) => n.toString(16).padStart(2, "0");
/* Potentiomètre fin : le numéro donne le gros du chiffre, le numéro + 0x20 le détail. */
const fine = (M, st, n, ...g) => { M[`${hx(st)} ${hx(n)}`] = [...g, "hi"]; M[`${hx(st)} ${hx(n + 0x20)}`] = [...g, "lo"]; };

/* La famille « deux voies » de Pioneer DJ et AlphaTheta : DDJ-FLX4, DDJ-400, DDJ-FLX2, DDJ-200… Mêmes numéros, avec plus ou moins de boutons. */
function pioneer({ smart = false } = {}) {
  const M = {}, L = { a: {}, b: {} }, G = {};
  ["a", "b"].forEach((d, i) => {
    const n = 0x90 + i, c = 0xb0 + i, p = 0x97 + 2 * i, put = (st, num, ...g) => { M[`${hx(st)} ${hx(num)}`] = g; };
    put(n, 0x0b, "play", d); put(n, 0x0e, "envers", d); put(n, 0x47, "envers", d); put(n, 0x0c, "cue", d); put(n, 0x48, "debut", d); put(n, 0x36, "touch", d); put(n, 0x67, "touchfast", d); put(n, 0x3f, "shift", d);
    put(n, 0x58, "sync", d); put(n, 0x5c, "lead", d); put(n, 0x60, "range", d); put(n, 0x10, "loopin", d); put(n, 0x11, "loopout", d); put(n, 0x4c, "adjin", d); put(n, 0x4e, "adjout", d); put(n, 0x4d, "loop4", d); put(n, 0x50, "reloop", d);
    put(n, 0x51, "call-", d); put(n, 0x53, "call+", d); put(n, 0x3e, "memdel", d); put(n, 0x3d, "memadd", d); put(n, 0x54, "pfl", d); put(n, 0x68, "quant", d);
    [[0x1b, "reperes"], [0x69, "pistes"], [0x1e, "effets"], [0x6b, "effets2"], [0x20, "sauts"], [0x6d, "boucles"], [0x22, "sons"], [0x6f, "tons"]].forEach(([k, m]) => { put(n, k, "mode", d, m); });
    put(c, 0x21, "jog", d); put(c, 0x22, "jogtop", d); put(c, 0x23, "jog", d); put(c, 0x29, "jogfast", d); fine(M, c, 0x00, "tempo", d); fine(M, c, 0x04, "trim", d); fine(M, c, 0x07, "hi", d); fine(M, c, 0x0b, "mid", d); fine(M, c, 0x0f, "low", d); fine(M, c, 0x13, "vol", d);
    [[0x00, "reperes"], [0x10, "effets"], [0x20, "sauts"], [0x30, "sons"], [0x40, "pistes"], [0x50, "effets2"], [0x60, "boucles"], [0x70, "tons"]].forEach(([base, m]) => { for (let k = 0; k < 8; k++) { put(p, base + k, "pad", d, m, k); put(p + 1, base + k, "padalt", d, m, k); } });
    /* les voyants : le même message, renvoyé */
    Object.assign(L[d], { play: [[n, 0x0b], [n, 0x47]], cue: [[n, 0x0c], [n, 0x48]], sync: [[n, 0x58]], pfl: [[n, 0x54]], loopin: [[n, 0x10], [n, 0x4c]], loopout: [[n, 0x11], [n, 0x4e]], loop4: [[n, 0x4d], [n, 0x50]], vu: [[c, 0x02]], loaded: [[0x9f, i]], mode: { reperes: [n, 0x1b], pistes: [n, 0x69], effets: [n, 0x1e], effets2: [n, 0x6b], sauts: [n, 0x20], boucles: [n, 0x6d], sons: [n, 0x22], tons: [n, 0x6f] }, pad: { reperes: 0x00, effets: 0x10, sauts: 0x20, sons: 0x30, pistes: 0x40, effets2: 0x50, boucles: 0x60, tons: 0x70 }, pads: [p, p + 1] });
  });
  fine(M, 0xb6, 0x17, "fx", "a"); fine(M, 0xb6, 0x18, "fx", "b"); fine(M, 0xb6, 0x1f, "cross", 0); fine(M, 0xb6, 0x0c, "mix", 0); M["b6 40"] = ["browse", 0]; M["b6 64"] = ["zoom", 0]; M["96 41"] = ["enter", 0]; M["96 42"] = ["back", 0]; M["96 46"] = ["load", "a"]; M["96 47"] = ["load", "b"];
  M["94 63"] = ["fxsel", 0, 1]; M["94 64"] = ["fxsel", 0, -1]; M["94 4a"] = ["fxbeat", 0, -1]; M["94 4b"] = ["fxbeat", 0, 1]; M["94 10"] = ["fxch", "a"]; M["95 11"] = ["fxch", "b"]; for (const s of [0x94, 0x95]) { M[`${hx(s)} 47`] = ["fxon", 0]; M[`${hx(s)} 43`] = ["fxrel", 0]; fine(M, s + 0x20, 0x02, "fxlevel", 0); } G.fx = [[0x94, 0x47], [0x94, 0x43], [0x95, 0x47], [0x95, 0x43]];
  if (smart) { M["96 00"] = ["smartfx", 0]; M["96 08"] = ["smartfxnext", 0]; M["96 01"] = ["smartfader", 0]; G.smartfx = [[0x96, 0x00]]; G.smartfader = [[0x96, 0x01]]; }
  return { map: M, leds: L, global: G };
}
/* La DDJ-FLX2 range ses modes de pads autrement. */
function flx2() { const g = pioneer({ smart: true }); ["a", "b"].forEach((d, i) => { const n = hx(0x90 + i); [["00", "reperes"], ["01", "boucles"], ["03", "sons"], ["05", "sauts"]].forEach(([k, m]) => { g.map[`${n} ${k}`] = ["mode", d, m]; g.leds[d].mode[m] = [0x90 + i, parseInt(k, 16)]; }); for (let k = 0; k < 8; k++) for (const [st, a] of [[0x97 + 2 * i, "pad"], [0x98 + 2 * i, "padalt"]]) g.map[`${hx(st)} ${hx(0x10 + k)}`] = [a, d, "sauts", k]; g.leds[d].pad.sauts = 0x10; delete g.leds[d].pad.effets; }); return g; }
/* La famille Hercules DJControl : Inpulse 200, Inpulse 300, Starlight. */
function hercules(kind) {
  const M = {}, L = { a: {}, b: {} }, G = {}, put = (st, n, ...g) => { M[`${hx(st)} ${hx(n)}`] = g; }; put(0xb0, 0x00, "cross", 0); put(0xb0, 0x01, "browse", 0); put(0x90, 0x00, "enter", 0); put(0x90, 0x03, "shift", "a");
  ["a", "b"].forEach((d, i) => {
    const n = 0x91 + i, c = 0xb1 + i, s = 0x94 + i, p = 0x96 + i; [[7, "play"], [6, "cue"], [5, "sync"], [12, "pfl"], [8, "touch"]].forEach(([k, g]) => put(n, k, g, d)); if (kind !== "star") put(n, 0x0d, "load", d); if (kind === "300") { put(n, 2, "quant", d); put(n, 9, "loopin", d); put(n, 10, "loopout", d); } else if (kind === "200") { put(n, 9, "loop4", d); put(n, 10, "reloop", d); }
    put(s, 6, "debut", d); put(s, 5, "lead", d); put(s, 9, "call-", d); put(s, 10, "call+", d); [[0, "vol"], [1, "fx"], [2, "low"], [3, "mid"], [4, "hi"], [5, "trim"]].forEach(([k, g]) => put(c, k, g, d)); fine(M, c, 0x08, "tempo", d); put(c, 0x09, "jog", d); put(c, 0x0a, "jogtop", d); put(0xb4 + i, 0x0a, "jogfast", d); put(0xb4 + i, 0x09, "jogfast", d);
    for (let k = 0; k < 8; k++) { put(p, k, "pad", d, "reperes", k); if (kind !== "300" && k > 3) break; put(p, 8 + k, "padalt", d, "reperes", k); if (kind === "300") { put(p, 0x70 + k, "pad", d, "sauts", k); if (k < 5) put(p, 0x13 + k, "pad", d, "boucles", k + 2); } else if (k < 4) put(p, 0x10 + k, "pad", d, "boucles", k + 2); }
    Object.assign(L[d], { play: [[n, 7]], cue: [[n, 6]], sync: [[n, 5]], pfl: [[n, 12]], pad: { reperes: 0x00 }, pads: [p] });
  });
  return { map: M, leds: L, global: G, turn: "signed" };
}
const HELLO_FLX = [0xf0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x04, 0x05, 0x00, 0x50, 0x02, 0xf7], HELLO_400 = [0xf0, 0x00, 0x40, 0x05, 0x00, 0x00, 0x02, 0x06, 0x00, 0x03, 0x01, 0xf7];
/* `hello` : demande au contrôleur où sont ses boutons (et le garde éveillé, toutes les `alive` ms) ; `tour` : crans par tour de plateau ; `four` : sa carte son a une sortie casque ;
   `turn` : « signed » quand un cran en arrière vaut 127 (sinon, 64 veut dire immobile). */
export const GEAR = [
  { id: "flx4", name: "DDJ-FLX4", test: /DDJ-?FLX4/i, hello: HELLO_FLX, alive: 200, tour: 720, four: true, full: true, ...pioneer({ smart: true }) },
  { id: "flx2", name: "DDJ-FLX2", test: /DDJ-?FLX2/i, hello: HELLO_FLX, alive: 200, tour: 720, four: true, full: true, ...flx2() },
  { id: "400", name: "DDJ-400", test: /DDJ-?400/i, hello: HELLO_400, alive: 0, tour: 720, four: true, full: true, ...pioneer() },
  { id: "200", name: "DDJ-200", test: /DDJ-?200/i, hello: null, alive: 0, tour: 128, four: false, full: true, ...pioneer() },
  { id: "i300", name: "DJControl Inpulse 300", test: /Inpulse 300/i, hello: null, alive: 0, tour: 248, four: true, full: true, ...hercules("300") },
  { id: "i200", name: "DJControl Inpulse 200", test: /Inpulse 200/i, hello: null, alive: 0, tour: 248, four: true, full: true, ...hercules("200") },
  { id: "star", name: "DJControl Starlight", test: /Starlight/i, hello: null, alive: 0, tour: 248, four: true, full: true, ...hercules("star") },
  /* Les autres de la même famille : lecture, cue, plateaux, égaliseur, faders et pads ont les mêmes numéros. Le reste s'apprend. */
  { id: "ddj", name: "", test: /DDJ|XDJ|Pioneer|AlphaTheta/i, hello: null, alive: 0, tour: 720, four: true, full: false, ...pioneer() },
];
export const known = (name) => GEAR.find((g) => g.test.test(name || ""));
export { hx };
