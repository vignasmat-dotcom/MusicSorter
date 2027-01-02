/* Les noms d'artistes, hors du navigateur. Lancé par test_v81.py quand Node est là. */
import { fileURLToPath } from "url"; import { dirname, join } from "path";
const { named, par } = await import(join(dirname(fileURLToPath(import.meta.url)), "..", "app", "ui", "js", "noms.js"));
let bad = 0; const ok = (c, t) => { console.log((c ? "ok  " : "KO  ") + t); if (!c) bad++; }, is = (t, L) => { const r = named(t); ok(JSON.stringify(r) === JSON.stringify(L), `${t.artist} – ${t.title} : ${r.join(" | ")}`); };
is({ artist: "Bassjackers vs. dj Furax", title: "Big Orgus 2020", main: "Bassjackers" }, ["Bassjackers", "dj Furax"]);
is({ artist: "Dimitri Vegas & Like Mike vs Ummet Ozcan", title: "The Hum", main: "Dimitri Vegas & Like Mike" }, ["Dimitri Vegas & Like Mike", "Ummet Ozcan"]);
is({ artist: "Cascada", title: "Everytime We Touch (Hardwell & Maurice West Remix)", main: "Cascada" }, ["Cascada", "Hardwell", "Maurice West"]);
is({ artist: "DVBBS & Borgeous", title: "Tsunami (Radio Edit)", main: "DVBBS" }, ["DVBBS", "Borgeous"]);
is({ artist: "Tiesto", title: "Traffic (Arkham Knights Extended Remix)", main: "Tiësto" }, ["Tiësto", "Arkham Knights"]);
is({ artist: "Coone feat. K19", title: "D.W.X (Extended Mix)", main: "Coone" }, ["Coone", "K19"]);
is({ artist: "Sub Zero Project x Da Tweekaz", title: "Our Fairytale", main: "Sub Zero Project" }, ["Sub Zero Project", "Da Tweekaz"]);
is({ artist: "Anderex", title: "Extraction (Original Mix)", main: "Anderex" }, ["Anderex"]);
is({ artist: "", title: "Piste 08" }, []);
/* C'est lui (1), il l'a remixé (2), ou rien à voir (0). */
for (const [who, artist, title, main, r] of [["Tiësto", "Tiesto", "Traffic", "Tiësto", 1], ["Borgeous", "DVBBS & Borgeous", "Tsunami", "DVBBS", 1], ["Hardwell", "Cascada", "Everytime We Touch (Hardwell & Maurice West Remix)", "Cascada", 2], ["Maurice West", "Cascada", "Everytime We Touch (Hardwell & Maurice West Remix)", "Cascada", 2], ["Angel", "Angel City", "Love Me Right", "Angel City", 0], ["Dimitri Vegas & Like Mike", "Ummet Ozcan, Dimitri Vegas & Like Mike", "The Hum", "Ummet Ozcan", 1], ["Armin van Buuren", "Alok", "Euphoria (Extended Mix)", "Alok", 0], ["W&W", "W&W vs. Blasterjaxx", "Rocket", "W&W", 1], ["P!nk", "P!nk", "So What", "P!nk", 1], ["Da Tweekaz", "Darren Styles", "Us Against The World (Da Tweekaz' Festival Remix)", "Darren Styles", 2], ["X", "Sub Zero Project x Da Tweekaz", "Our Fairytale", "Sub Zero Project", 0]])
  ok(par(who)({ artist, title, main }) === r, `${who} sur ${artist} – ${title} : ${par(who)({ artist, title, main })}`);
console.log(`fini ${bad}`); process.exit(bad ? 1 : 0);
