"""Tes sets : ce qui est passé sur les platines et à quelle heure, et tes mix enregistrés. Rien ne sort de ton PC.
Un enregistrement part en MP3 au fur et à mesure : si le PC s'éteint en plein set, ce qui a été joué est déjà sur le disque."""
from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from .config import MIX_DIR, data_dir
from .marks import key_of
from .textutil import safe_component

GAP = 1800                                                 # une demi-heure sans rien jouer : le set est fini
HEARD = 20                                                 # un morceau compte après vingt secondes dans les enceintes
HOP = 1024                                                 # une colonne de l'onde
RATES = (48000, 44100, 32000)                              # ce qu'un MP3 sait garder

_lock = threading.RLock()
_store: "Sets | None" = None


# ======================================================================================
# L'historique
# ======================================================================================
class Sets:
    """Du plus ancien au plus récent. Un set : {id, t, u, name, items: [{a, b, k, p, t, e, s, bpm, cam, g}], recs: [{id, f, t, d, n}]}."""

    def __init__(self, path: Path):
        self.path = path
        self.items: list[dict] = []
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            self.items = [x for x in d.get("sets") or [] if isinstance(x, dict) and x.get("id") and isinstance(x.get("items"), list)]
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    def save(self) -> None:
        with _lock:
            tmp = self.path.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps({"v": 1, "sets": self.items}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                os.replace(tmp, self.path)
            except OSError:
                pass

    def get(self, id: str) -> dict | None:                                  # noqa: A002
        return next((x for x in self.items if x["id"] == id), None)

    def around(self, t: float) -> dict | None:
        """Le set en cours à cet instant, s'il y en a un."""
        for x in reversed(self.items):
            if x["t"] - GAP <= t <= x["u"] + GAP:
                return x
        return None

    def at(self, t: float) -> dict:
        """Le set en cours à cet instant, ou un nouveau."""
        x = self.around(t)
        if x is None:
            x = {"id": "s" + time.strftime("%Y%m%d%H%M%S", time.localtime(t)), "t": t, "u": t, "name": "", "items": [], "recs": []}
            while self.get(x["id"]):
                x["id"] += "b"
            self.items.append(x)
            self.items.sort(key=lambda s: s["t"])
        return x

    def note(self, t: float, e: float, s: float, a: str, b: str, **more) -> dict:
        """Un morceau entendu de `t` à `e` (heures du PC), `s` secondes en tout. Le même passage, redit plus tard, se met à jour."""
        k = key_of(a, b) or str(more.get("p") or b)
        with _lock:
            x = self.at(t)
            # le même morceau, sur la même platine ou doublé sur l'autre : un seul passage
            i = next((i for i in reversed(x["items"]) if i["k"] == k and i["t"] - 2 <= t <= i["e"] + 5), None)
            if i is None:
                i = {"a": a, "b": b, "k": k, "t": round(t, 1), "e": round(e, 1), "s": round(s)}
                x["items"].append(i)
                x["items"].sort(key=lambda y: y["t"])
            i["t"], i["e"], i["s"] = min(i["t"], round(t, 1)), max(i["e"], round(e, 1)), max(i["s"], round(s))
            i.update({n: v for n, v in more.items() if v})
            x["t"], x["u"] = min(x["t"], i["t"]), max(x["u"], i["e"])
            self.save()
            return x


def get() -> Sets:
    global _store
    p = data_dir() / "sets.json"
    with _lock:
        if _store is None or _store.path != p:
            _store = Sets(p)
        return _store


def rest(x: dict) -> float:
    """Combien de temps le set a duré, du premier au dernier son."""
    return max(0.0, x["u"] - x["t"])


def heard_in(x: dict, r: dict) -> list[tuple[float, dict]]:
    """Ce qu'on entend dans un enregistrement : (seconde, morceau). Le premier commence à zéro."""
    a, b, out = r["t"], r["t"] + r["d"], []
    for i in x["items"]:
        if min(b, i["e"]) - max(a, i["t"]) >= min(15, HEARD):
            out.append((max(0.0, i["t"] - a), i))
    if out and out[0][0] < 30:
        out[0] = (0.0, out[0][1])
    return out


def clock(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def tracklist(x: dict, r: dict | None = None) -> str:
    """Une ligne par morceau. Avec un enregistrement : la minute devant, comme YouTube et SoundCloud les lisent."""
    if r is not None:
        return "\n".join(f"{clock(s)} {i['a']} - {i['b']}" for s, i in heard_in(x, r)) + "\n"
    return "\n".join(f"{n}. {i['a']} - {i['b']}" for n, i in enumerate(x["items"], 1)) + "\n"


# ======================================================================================
# L'onde d'un long mix : calculée paquet par paquet
# ======================================================================================
class Columns:
    """Basses, médiums et aigus d'un son qui arrive petit à petit."""

    def __init__(self, rate: int):
        self.rate = rate
        self.left = np.zeros(0, np.float32)
        self.win = np.hanning(HOP).astype(np.float32)
        f = np.fft.rfftfreq(HOP, 1 / rate)
        self.cut = int(np.searchsorted(f, 200)), int(np.searchsorted(f, 3000))
        self.rows: list[np.ndarray] = []

    def add(self, y: np.ndarray) -> None:
        y = np.concatenate([self.left, y.astype(np.float32).mean(axis=1) / 32768 if y.dtype == np.int16 else y.mean(axis=1).astype(np.float32)])
        n = len(y) // HOP
        self.left = y[n * HOP:]
        if n:
            s = np.abs(np.fft.rfft(y[:n * HOP].reshape(n, HOP) * self.win, axis=1)) ** 2
            a, b = self.cut
            self.rows.append(np.sqrt(np.stack([s[:, 1:a + 1].sum(1), s[:, a + 1:b].sum(1), s[:, b:].sum(1)], 1)).astype(np.float32))

    def wave(self) -> bytes:
        from .waves import MAGIC
        d = np.concatenate(self.rows) if self.rows else np.zeros((1, 3), np.float32)

        def q(a, share):
            top = float(np.percentile(a, 99.6)) or 1.0
            return (np.clip(a / top, 0, 1) ** 0.85 * share * 255).astype(np.uint8)
        data = np.concatenate([q(d[:, 0], 1.0), q(d[:, 1], 0.74), q(d[:, 2], 0.46)]).tobytes()
        return MAGIC + struct.pack("<Iff", len(d), HOP / self.rate, HOP / 2 / self.rate) + data


def wave_of(path: Path, stop=lambda: False) -> bytes:
    """L'onde d'un long fichier, lue par morceaux d'une demi-minute (un mix de trois heures ne tient pas en mémoire)."""
    import soundfile as sf
    with sf.SoundFile(str(path)) as f:
        c = Columns(f.samplerate)
        while not stop():
            y = f.read(f.samplerate * 30, dtype="float32", always_2d=True)
            if not len(y):
                break
            c.add(y)
    return c.wave()


# ======================================================================================
# L'enregistrement
# ======================================================================================
class NoTape(Exception):
    pass


def tape_dir() -> Path:
    d = data_dir() / "enregistrement"
    d.mkdir(parents=True, exist_ok=True)
    return d


class Tape:
    """Un enregistrement en cours. Le son arrive par paquets (16 bits, stéréo) et part aussitôt dans un MP3."""

    def __init__(self, rate: int, bitrate: int = 320):
        from .media import _NOWINDOW, ffmpeg_exe, why_unavailable
        exe = ffmpeg_exe()
        if not exe:
            raise NoTape(why_unavailable())
        if not 8000 <= int(rate) <= 384000:
            raise NoTape("Cette sortie son n'est pas prise en charge.")
        self.rate, self.t, self.frames, self.next, self.broken = int(rate), 0.0, 0, 0, ""
        self.id = time.strftime("%Y%m%d-%H%M%S") + f"{time.time_ns() // 1_000_000 % 1000:03d}"
        d = tape_dir()
        while (d / f"{self.id}.mp3").exists():
            self.id += "b"
        self.file, self.note = d / f"{self.id}.mp3", d / f"{self.id}.json"
        keep = ["-ar", "48000"] if self.rate not in RATES else []
        cmd = [exe, "-hide_banner", "-v", "error", "-y", "-f", "s16le", "-ar", str(self.rate), "-ac", "2", "-i", "pipe:0", *keep, "-c:a", "libmp3lame", "-b:a", f"{int(bitrate)}k",
               "-id3v2_version", "3", "-write_xing", "1", "-flush_packets", "1", str(self.file)]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **_NOWINDOW)
        self.cols = Columns(self.rate)
        self.lock = threading.Lock()
        self.noted = 0.0

    @property
    def sec(self) -> float:
        return self.frames / self.rate

    def feed(self, n: int, raw: bytes, t: float = 0.0) -> None:
        """Le paquet numéro `n` (un paquet redit ne compte qu'une fois). `t` : l'heure du premier son."""
        with self.lock:
            if self.broken or n < self.next:
                return
            self.next = n + 1
            raw = raw[:len(raw) // 4 * 4]
            if not raw:
                return
            if not self.frames:
                self.t = t or time.time()
            try:
                self.p.stdin.write(raw)
                self.p.stdin.flush()
            except OSError as e:                                           # (disque plein, ffmpeg arrêté : ce qui est écrit reste)
                self.broken = str(e) or type(e).__name__
                return
            self.frames += len(raw) // 4
            self.cols.add(np.frombuffer(raw, "<i2").reshape(-1, 2))
            if time.monotonic() - self.noted > 10:                         # de quoi le retrouver si le PC s'éteint
                self.noted = time.monotonic()
                try:
                    self.note.write_text(json.dumps({"t": self.t, "d": self.sec}), encoding="utf-8")
                except OSError:
                    pass

    def close(self) -> float:
        """Ferme le fichier. Rend sa durée."""
        with self.lock:
            try:
                self.p.stdin.close()
            except OSError:
                pass
            try:
                self.p.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait(timeout=5)
            return self.sec

    def drop(self) -> None:
        self.close()
        for f in (self.file, self.note):
            f.unlink(missing_ok=True)


def free_name(folder: Path, name: str, suffix: str = ".mp3", but: Path | None = None) -> Path:
    """Un nom libre dans ce dossier, pour le son et sa tracklist."""
    name = safe_component(name) or "Mix"
    f, k = folder / (name + suffix), 2
    while f != but and (f.exists() or f.with_suffix(".txt").exists()):
        f, k = folder / f"{name} ({k}){suffix}", k + 1
    return f


def put_away(src: Path, folders: list[Path], name: str) -> Path:
    """Range l'enregistrement dans le premier dossier qui répond. S'il n'y en a aucun, il reste où il est."""
    for d in folders:
        try:
            if not d.parent.is_dir():
                continue
            d.mkdir(exist_ok=True)
            out = free_name(d, name)
            part = out.with_name(out.name + ".part")
            shutil.copyfile(src, part)                                     # (un autre disque : copié en entier, puis nommé)
            if part.stat().st_size != src.stat().st_size:
                part.unlink(missing_ok=True)
                continue
            os.replace(part, out)
            src.unlink(missing_ok=True)
            return out
        except OSError:
            continue
    return src


def stamp(x: dict, r: dict, title: str = "") -> None:
    """Écrit la tracklist dans le MP3 (chapitres, paroles) et dans un fichier texte à côté."""
    f, rows = Path(r["f"]), heard_in(x, r)
    text = tracklist(x, r)
    try:
        from mutagen.id3 import CHAP, CTOC, ID3, TDRC, TIT2, USLT, CTOCFlags
        from mutagen.id3 import ID3NoHeaderError
        try:
            tag = ID3(str(f))
        except ID3NoHeaderError:
            tag = ID3()
        for k in ("CHAP", "CTOC", "USLT"):
            tag.delall(k)
        tag.setall("TIT2", [TIT2(encoding=3, text=title or f.stem)])
        tag.setall("TDRC", [TDRC(encoding=3, text=time.strftime("%Y-%m-%d", time.localtime(r["t"])))])
        if rows:
            ids = [f"c{i}" for i in range(len(rows))]
            ends = [s for s, _ in rows[1:]] + [r["d"]]
            tag.add(CTOC(element_id="toc", flags=CTOCFlags.TOP_LEVEL | CTOCFlags.ORDERED, child_element_ids=ids, sub_frames=[]))
            for c, (s, i), e in zip(ids, rows, ends):
                tag.add(CHAP(element_id=c, start_time=int(s * 1000), end_time=int(e * 1000), sub_frames=[TIT2(encoding=3, text=f"{i['a']} - {i['b']}")]))
            tag.add(USLT(encoding=3, lang="und", desc="Tracklist", text=text))
        tag.save(str(f), v2_version=3)
    except Exception as e:                                                 # noqa: BLE001  (le mix reste bon sans ses chapitres)
        from .errlog import log_error
        log_error("Chapitres du mix", e)
    try:
        f.with_suffix(".txt").write_text(text, encoding="utf-8") if rows else f.with_suffix(".txt").unlink(missing_ok=True)
    except OSError:
        pass


def left_over() -> list[dict]:
    """Les enregistrements coupés net (panne de courant) : remis d'aplomb. Rend [{file, t, d, wave}]."""
    from .media import _NOWINDOW, ffmpeg_exe, probe
    out, exe = [], ffmpeg_exe()
    for note in sorted(tape_dir().glob("*.json")):
        f = note.with_suffix(".mp3")
        try:
            d = json.loads(note.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        t = float(d.get("t") or 0) or (f.stat().st_mtime - float(d.get("d") or 0) if f.exists() else 0)
        if not f.exists() or f.stat().st_size < 200_000 or not exe:        # (moins de cinq secondes : rien à garder)
            if exe or not f.exists():
                f.unlink(missing_ok=True)
                note.unlink(missing_ok=True)
            continue
        fixed = f.with_name(f.stem + "-ok.mp3")
        try:
            subprocess.run([exe, "-hide_banner", "-v", "error", "-y", "-i", str(f), "-c", "copy", "-write_xing", "1", "-id3v2_version", "3", str(fixed)],
                           capture_output=True, timeout=600, stdin=subprocess.DEVNULL, **_NOWINDOW)
            long = probe(fixed).get("duration") or 0
            if long > 3:
                os.replace(fixed, f)
                out.append({"file": f, "t": t, "d": long, "note": note})
        except (OSError, subprocess.SubprocessError):
            pass
        finally:
            fixed.unlink(missing_ok=True)
    return out


def places(dest: str) -> list[Path]:
    """Où ranger les mix : avec ta musique, sinon dans « Musique » de Windows."""
    return [Path(d) / MIX_DIR for d in (dest, Path.home() / "Music", Path.home()) if d]
