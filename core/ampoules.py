"""Ampoules WiZ au rythme de la musique.

Tout se passe sur ton réseau : MusicSorter parle directement aux ampoules (UDP, port 38899), sans compte et sans internet.
Leur état d'avant est retenu, et remis à la fin. Les prises WiZ répondent au même langage : elles sont laissées de côté,
pour ne jamais couper un appareil. Jamais plus de trois changements par seconde : pas d'effet stroboscope."""
from __future__ import annotations

import base64
import colorsys
import hashlib
import hmac
import json
import math
import os
import re
import socket
import threading
import time
from bisect import bisect_right
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .config import data_dir

PORT = int(os.environ.get("MUSICSORTER_WIZ_PORT") or 38899)
FASTEST = 1 / 3.0                    # secondes au minimum entre deux changements d'une même ampoule
LOW, HIGH = 10, 100                  # luminosité acceptée par les ampoules
MODES = ("doux", "rythme", "fort")
PALETTES = {                         # teintes (degrés) ; « style » et « pochette » viennent du morceau
    "neon": (300, 185, 265, 330),
    "feu": (0, 24, 42, 350),
    "glace": (200, 225, 180, 250),
    "arc": tuple(range(0, 360, 30)),
}


@dataclass
class Lamp:
    mac: str
    ip: str
    module: str = ""
    name: str = ""
    color: bool = True                # change de couleur (sinon : seulement la luminosité)
    white: bool = True                # blanc réglable
    on: bool = True                   # suit la musique
    ok: bool = True                   # a répondu la dernière fois
    locked: bool = False              # refuse les commandes sans la clé de l'appli WiZ
    seen: float = 0.0


# ======================================================================================
# Le langage des ampoules
# ======================================================================================
def sign(msg: dict, key: bytes, now: float | None = None) -> dict:
    """Commande signée, demandée par les ampoules récentes (clé exportée par l'appli WiZ)."""
    params = {**msg.get("params", {}), "sigTs": int(time.time() if now is None else now)}
    raw = json.dumps(params, separators=(",", ":")).encode("utf-8")
    return {"method": msg["method"], "env": "pro", "params": params, "hmac": base64.b64encode(hmac.new(key, raw, hashlib.sha256).digest()).decode("ascii")}


def pack(method: str, params: dict | None = None, key: bytes = b"") -> bytes:
    msg = {"method": method, "params": params or {}}
    return json.dumps(sign(msg, key) if key and method.startswith("set") else msg, separators=(",", ":")).encode("utf-8")


def ask(ip: str, method: str, params: dict | None = None, key: bytes = b"", tries: int = 3, wait: float = 0.5) -> dict | None:
    """Envoie une demande et attend la réponse (le Wi-Fi en perd parfois une)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        for i in range(tries):
            try:
                s.sendto(pack(method, params, key), (ip, PORT))
                s.settimeout(wait * (1 + i * 0.5))
                while True:
                    raw, who = s.recvfrom(4096)
                    r = json.loads(raw)
                    if who[0] == ip and r.get("method") in (method, None):
                        return r
            except (OSError, ValueError):
                continue
    return None


def local_ips() -> list[str]:
    """Adresses de ce PC sur ses réseaux."""
    out = []
    try:
        out = [x[4][0] for x in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    try:                                                     # celle par où passe internet, d'abord
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            out.insert(0, s.getsockname()[0])
    except OSError:
        pass
    return [ip for ip in dict.fromkeys(out) if not ip.startswith(("127.", "169.254."))]


def _hear(socks: list, end: float, got: dict, more=lambda: None) -> None:
    """Ramasse les réponses jusqu'à `end`."""
    import select
    while (left := end - time.monotonic()) > 0:
        try:
            ready, _, _ = select.select(socks, [], [], min(left, 0.25))
        except (OSError, ValueError):
            return
        for s in ready:
            try:
                raw, who = s.recvfrom(4096)
                mac = (json.loads(raw).get("result") or {}).get("mac")
            except (OSError, ValueError, AttributeError):
                continue
            if mac:
                got[str(mac).lower()] = who[0]
        more()


def find(wait: float = 2.4, known: list[str] = (), stop=lambda: False) -> list[Lamp]:
    """Les ampoules du réseau : un appel à tout le monde, puis, si personne ne répond (certaines box le bloquent),
    un appel à chaque adresse."""
    got: dict[str, str] = {}
    ips, hello = local_ips(), pack("getPilot")
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)          # (jamais attaché à une adresse : Windows ne demande rien pour le pare-feu)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

    def say(*to: str) -> None:
        for x in dict.fromkeys(to):
            try:
                s.sendto(hello, (x, PORT))
            except OSError:
                pass
    try:
        end = time.monotonic() + wait
        while time.monotonic() < end and not stop():
            say("255.255.255.255", *[re.sub(r"\.\d+$", ".255", ip) for ip in ips], *known)
            _hear([s], min(end, time.monotonic() + 0.8), got)
        if not got and not stop():
            for ip in ips[:3]:
                head = ip.rpartition(".")[0]
                for n in range(1, 255, 32):
                    say(*[f"{head}.{k}" for k in range(n, min(255, n + 32))])
                    time.sleep(0.01)
            _hear([s], time.monotonic() + 1.8, got)
    finally:
        s.close()
    out = [describe(mac, ip) for mac, ip in got.items()]
    return sorted((x for x in out if x is not None), key=lambda x: tuple(int(n) for n in x.ip.split(".")))


def describe(mac: str, ip: str) -> Lamp | None:
    """Ce que sait faire l'ampoule. None : ce n'est pas une lampe (prise, ventilateur…)."""
    r = (ask(ip, "getSystemConfig") or {}).get("result") or {}
    m = str(r.get("moduleName") or "").upper()
    if any(x in m for x in ("SOCKET", "PLUG", "FAN")):
        return None
    pilot = (ask(ip, "getPilot") or {}).get("result") or {}
    if "SOCKET" in m or (not m and "pc" in pilot):
        return None
    color = "RGB" in m if m else "r" in pilot or "sceneId" in pilot
    return Lamp(mac=mac, ip=ip, module=m, color=color, white=color or "TW" in m, seen=time.time())


def before(ip: str) -> dict | None:
    """L'état de l'ampoule, pour le remettre à la fin."""
    r = (ask(ip, "getPilot") or {}).get("result")
    return r if isinstance(r, dict) and "state" in r else None


def back(pilot: dict) -> dict:
    """La commande qui remet l'état d'avant."""
    if not pilot.get("state", True):
        return {"state": False}
    dim = {"dimming": max(LOW, min(HIGH, int(pilot["dimming"])))} if pilot.get("dimming") else {}
    if pilot.get("sceneId"):
        return {"sceneId": int(pilot["sceneId"]), **({"speed": int(pilot["speed"])} if pilot.get("speed") else {}), **dim}
    if pilot.get("temp"):
        return {"temp": int(pilot["temp"]), **dim}
    rgb = {k: int(pilot[k]) for k in ("r", "g", "b", "c", "w") if pilot.get(k) is not None}
    return {**rgb, **dim} if rgb else {"state": True, **dim}


def read_key(path: str | Path) -> str:
    """La clé locale, dans le fichier exporté par l'appli WiZ (« udp_signing_key »)."""
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    try:
        todo = [json.loads(raw)]
    except ValueError:
        todo = []
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            v = x.get("udp_signing_key") or x.get("udpSigningKey")
            if isinstance(v, str) and re.fullmatch(r"[0-9a-fA-F]{32}", v.strip()):
                return v.strip().lower()
            todo += x.values()
        elif isinstance(x, list):
            todo += x
    m = re.fullmatch(r"\s*([0-9a-fA-F]{32})\s*", raw)
    return m.group(1).lower() if m else ""


# ======================================================================================
# Où tombent les temps
# ======================================================================================
@dataclass
class Part:
    """Un morceau dans ce qui joue. `out` et `src` : le même instant dans le son qu'on entend et dans le fichier."""
    start: float
    end: float
    t0: float = 0.0                                         # premier temps d'une mesure (dans le fichier)
    period: float = 0.0                                     # secondes par temps ; 0 : tempo inconnu
    cues: list = field(default_factory=list)                # (position dans ce qu'on entend, sorte)
    out: list = field(default_factory=list)
    src: list = field(default_factory=list)

    def _map(self, x: float, a: list, b: list) -> float:
        if len(a) < 2:
            return x
        i = min(max(bisect_right(a, x) - 1, 0), len(a) - 2)
        d = a[i + 1] - a[i]
        return b[i] + (x - a[i]) / d * (b[i + 1] - b[i]) if d > 0 else b[i]

    def beat(self, pos: float) -> float:
        return (self._map(pos, self.out, self.src) - self.t0) / self.period

    def time_of(self, beat: float) -> float:
        return self._map(self.t0 + beat * self.period, self.src, self.out)


class Score:
    """Les temps et les passages de ce qui joue : un morceau, ou tout un mix."""

    def __init__(self, parts: list[Part]):
        self.parts = parts

    @classmethod
    def of_track(cls, dur: float, cues: list[dict]) -> "Score":
        from . import structure
        g = structure.grid_of(cues) or {}
        bpm = float(g.get("bpm") or 0)
        period = 60 / bpm if bpm > 0 else 0.0
        t0 = float(g.get("pos") or 0) - (int(g.get("beat") or 1) - 1) * period
        marks = sorted((float(c.get("pos") or 0), structure.kind_of(c)) for c in cues or [] if structure.kind_of(c) in KINDS)
        return cls([Part(0.0, float(dur or 0) or 1e9, t0, period, marks)])

    @classmethod
    def of_mix(cls, plan: dict) -> "Score":
        parts, clips, trans = [], plan["clips"], plan["transitions"]
        for i, c in enumerate(clips):
            a = trans[i - 1]["swap"] if i else c["start"]                       # le morceau suivant prend la main au milieu du passage
            b = trans[i]["swap"] if i < len(trans) else c["end"]
            parts.append(Part(a, b, c["t0"], c["barLen"] / 4, sorted((x["pos"], x["kind"]) for x in c["cues"] if x["kind"] in KINDS),
                              [m[0] for m in c["map"]], [m[1] for m in c["map"]]))
        return cls(parts)

    def at(self, pos: float) -> Part | None:
        for p in reversed(self.parts):
            if pos >= p.start:
                return p
        return self.parts[0] if self.parts else None

    def passage(self, p: Part, pos: float) -> tuple[str, float]:
        """(sorte de passage, avancée dedans de 0 à 1)"""
        i = bisect_right([c[0] for c in p.cues], pos + 0.02) - 1
        a, kind = p.cues[i] if i >= 0 else (p.start, "intro" if p.cues else "")
        b = p.cues[i + 1][0] if i + 1 < len(p.cues) else p.end
        return kind, min(1.0, max(0.0, (pos - a) / (b - a))) if b > a else 1.0


KINDS = ("intro", "break", "build", "drop", "outro")


# ======================================================================================
# Les couleurs
# ======================================================================================
def hues_of(colors: list[str]) -> list[float]:
    """Teintes d'une liste de couleurs « #rrggbb » (les gris ne disent rien)."""
    out = []
    for c in colors or []:
        m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(c).strip())
        if m:
            r, g, b = (int(m.group(1)[i:i + 2], 16) / 255 for i in (0, 2, 4))
            h, s, v = colorsys.rgb_to_hsv(r, g, b)
            if s > 0.12 and v > 0.08:
                out.append(h * 360)
    return out


def palette(name: str, colors: list[str]) -> list[float]:
    if name in PALETTES:
        return list(PALETTES[name])
    own = hues_of(colors)
    if name == "pochette" and len(own) > 1:
        return own[:5]
    h = own[0] if own else 210.0                                # la couleur du style, et trois voisines
    return [h, h + 28, h - 28, h + 180]


def rgb(hue: float, white: float = 0.0) -> tuple[int, int, int]:
    """Couleur franche ; `white` l'éclaircit un peu."""
    r, g, b = colorsys.hsv_to_rgb((hue % 360) / 360, 1 - min(0.6, white), 1)
    return round(r * 255), round(g * 255), round(b * 255)


def scene(kind: str, k: int, into: float, i: int, hues: list[float], mode: str = "rythme") -> tuple[tuple[int, int, int], float]:
    """Couleur et luminosité (0 à 1) de l'ampoule n° `i` au temps `k`."""
    n = len(hues)
    bar, beat = k // 4, k % 4
    if kind == "break":
        return rgb(hues[(k // 16 + i) % n]), 0.34 + 0.08 * (i % 2)
    if kind in ("intro", "outro"):
        return rgb(hues[(k // (16 if mode == "doux" else 8) + i) % n]), 0.52 + (0.1 if beat == 0 and mode != "doux" else 0)
    if kind == "build":                                                     # ça monte : plus clair, et de plus en plus vite
        step = 4 if into < 0.5 or mode == "doux" else 2 if into < 0.8 else 1
        return rgb(hues[(k // step + i) % n], into * 0.25), 0.25 + 0.7 * into
    if mode == "doux":
        return rgb(hues[(bar // 2 + i) % n]), 0.85 if kind == "drop" else 0.7
    if kind == "drop":
        if mode == "fort":                                                  # une ampoule sur deux, en alternance
            return rgb(hues[(k + i) % n]), 1.0 if (k + i) % 2 == 0 else 0.22
        return rgb(hues[(k + i) % n]), 1.0 if beat == 0 else 0.74
    return rgb(hues[(k // 2 + i) % n]), 0.88 if beat == 0 else 0.66


def command(lamp: Lamp, color: tuple[int, int, int], light: float, power: float) -> dict:
    dim = max(LOW, min(HIGH, round(100 * light * power)))
    if lamp.color:
        return {"r": color[0], "g": color[1], "b": color[2], "dimming": dim}
    if lamp.white:                                                          # blanc seulement : du chaud au froid
        warm = color[0] / 255 - color[2] / 255
        return {"temp": round(4200 - 1500 * warm), "dimming": dim}
    return {"dimming": dim}


# ======================================================================================
# Le spectacle
# ======================================================================================
def raw_key(key: str) -> bytes:
    """La clé de l'appli WiZ, en octets. Illisible : comme s'il n'y en avait pas."""
    try:
        return bytes.fromhex(key or "")
    except ValueError:
        return b""


class Show:
    """Suit la musique : `follow()` dit ce qui joue et où on en est, le reste se fait tout seul, même fenêtre réduite."""

    def __init__(self, lamps: list[Lamp], key: str = "", mode: str = "rythme", pal: str = "style", power: float = 1.0, delay: float = 0.0,
                 on_change=lambda: None):
        self.lamps, self.key = lamps, raw_key(key)
        self.mode, self.pal, self.power, self.delay = mode, pal, power, delay
        self.on_change = on_change
        self.score: Score | None = None
        self.colors: list[str] = []
        self.pos, self.at, self.playing, self.rate = 0.0, time.monotonic(), False, 1.0
        self.states: dict[str, dict] = {}
        self.sent = 0
        self._last: dict[str, tuple] = {}
        self._lock, self._wake = threading.RLock(), threading.Event()
        self._quit = False
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setblocking(False)
        self.thread = threading.Thread(target=self._run, daemon=True, name="ampoules")

    def start(self) -> "Show":
        def look(x: Lamp) -> None:
            p = before(x.ip)
            x.ok = p is not None
            if p:
                self.states[x.mac] = p
        ts = [threading.Thread(target=look, args=(x,), daemon=True) for x in self.lamps]
        [t.start() for t in ts]
        [t.join(3) for t in ts]
        self.thread.start()
        return self

    def follow(self, score: Score | None, pos: float, playing: bool, colors: list[str] | None = None, rate: float = 1.0) -> None:
        """`rate` : une platine accélérée ou ralentie avance plus ou moins vite dans le morceau."""
        with self._lock:
            if score is not None:
                self.score = score
            if colors is not None:
                self.colors = colors
            self.pos, self.at, self.playing = float(pos), time.monotonic(), bool(playing) and self.score is not None
            self.rate = min(3.0, max(0.3, float(rate or 1)))
        self._wake.set()

    def tune(self, **k) -> None:
        with self._lock:
            for name, v in k.items():
                setattr(self, name, v)
            self._last.clear()
        self._wake.set()

    def now(self) -> float:
        """Position de la musique, avec le décalage choisi (enceintes Bluetooth : la lumière attend)."""
        return self.pos + (((time.monotonic() - self.at) if self.playing else 0) - self.delay) * self.rate

    def _run(self) -> None:
        calm = 0.0
        while not self._quit:
            with self._lock:
                score, playing, pos, rate = self.score, self.playing, self.now(), self.rate
                part = score.at(pos) if score else None
                hues = palette(self.pal, self.colors)
            if not playing or part is None:
                if not calm:
                    calm = time.monotonic() + 1.2
                left = calm - time.monotonic()
                if left <= 0 and score is not None and calm != math.inf:
                    self._light([(rgb(hues[i % len(hues)]), 0.35) for i in range(len(self.lamps))])      # pause : elles attendent, tamisées
                    calm = math.inf
                self._pause(None if calm == math.inf or score is None else max(0.02, left))
                continue
            calm = 0.0
            if not part.period:                                                                     # tempo inconnu : une couleur toutes les deux secondes
                k = int(time.monotonic() / 2)
                self._light([(rgb(hues[(k + i) % len(hues)]), 0.7) for i in range(len(self.lamps))])
                self._pause(2 - time.monotonic() % 2)
                continue
            per = part.period / rate
            step = max(1, 2 ** math.ceil(math.log2(FASTEST / per - 1e-6))) if per < FASTEST else 1
            k = math.floor(part.beat(pos) + 0.04)
            k -= k % step
            kind, into = score.passage(part, pos)
            self._light([scene(kind, k // step if kind == "drop" else k, into, i, hues, self.mode) for i in range(len(self.lamps))])
            self._pause(max(0.01, (part.time_of(k + step) - pos) / rate))

    def _pause(self, sec: float | None) -> None:
        if self._wake.wait(sec):
            self._wake.clear()

    def _light(self, scenes: list) -> None:
        now = time.monotonic()
        for x, (color, light) in zip(self.lamps, scenes):
            cmd = command(x, color, light, self.power)
            was = self._last.get(x.mac)
            if was and (was[1] == cmd and now - was[0] < 6 or now - was[0] < FASTEST * 0.8):            # (rien de neuf ; redit de temps en temps, le Wi-Fi en perd)
                continue
            self._last[x.mac] = (now, cmd)
            self._send(x, cmd)
        self._answers()

    def _send(self, x: Lamp, cmd: dict) -> None:
        try:
            self.sock.sendto(pack("setPilot", cmd, self.key), (x.ip, PORT))
            self.sent += 1
        except OSError:
            x.ok = False

    def _answers(self) -> None:
        """Ce que répondent les ampoules : présente, ou « il me faut la clé »."""
        by, news = {x.ip: x for x in self.lamps}, False
        while True:
            try:
                raw, who = self.sock.recvfrom(2048)
                r = json.loads(raw)
            except (BlockingIOError, InterruptedError):
                break
            except (OSError, ValueError):
                continue
            x = by.get(who[0])
            if x is None:
                continue
            locked = bool(isinstance(r.get("error"), dict) and r["error"].get("code") in (-32602, -32605))
            news |= locked != x.locked or not x.ok
            x.locked, x.ok, x.seen = locked, True, time.time()
        if news:
            self.on_change()

    def stop(self) -> None:
        """Arrête, et remet chaque ampoule comme avant."""
        self._quit = True
        self._wake.set()
        if self.thread.is_alive():
            self.thread.join(1)

        def undo(x: Lamp) -> None:
            if x.mac in self.states:
                ask(x.ip, "setPilot", back(self.states[x.mac]), self.key, tries=3, wait=0.35)
        ts = [threading.Thread(target=undo, args=(x,), daemon=True) for x in self.lamps]
        [t.start() for t in ts]
        [t.join(2.5) for t in ts]
        self.sock.close()


def blink(x: Lamp, key: str = "") -> bool:
    """Pour savoir laquelle c'est : elle passe au bleu puis revient comme avant. True si elle a obéi."""
    k = raw_key(key)
    was = before(x.ip)
    r = ask(x.ip, "setPilot", command(x, (0, 60, 255), 1, 1), k)
    x.ok = r is not None
    x.locked = bool(r and isinstance(r.get("error"), dict) and r["error"].get("code") in (-32602, -32605))
    if r and not x.locked:
        time.sleep(1.1)
        ask(x.ip, "setPilot", back(was) if was else {"state": True}, k)
    return x.ok and not x.locked


# ======================================================================================
# Mémoire
# ======================================================================================
def _path() -> Path:
    return data_dir() / "ampoules.json"


def load() -> dict:
    """{"lamps": [Lamp], "mode", "pal", "power", "delay", "always"}"""
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    known = set(Lamp.__dataclass_fields__)
    lamps = [Lamp(**{k: v for k, v in x.items() if k in known}) for x in d.get("lamps") or [] if isinstance(x, dict) and x.get("mac") and x.get("ip")]
    return {"lamps": lamps, "mode": d.get("mode") if d.get("mode") in MODES else "rythme", "pal": str(d.get("pal") or "style"),
            "power": min(1.0, max(0.1, float(d.get("power") or 1))), "delay": min(1.0, max(-0.5, float(d.get("delay") or 0)))}


def save(d: dict) -> None:
    tmp = _path().with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps({**d, "lamps": [asdict(x) for x in d["lamps"]]}, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, _path())
    except OSError:
        pass


def merge(old: list[Lamp], found: list[Lamp]) -> list[Lamp]:
    """Les ampoules retrouvées gardent leur nom ; les absentes restent dans la liste, marquées « ne répond pas »."""
    by = {x.mac: x for x in old}
    for f in found:
        o = by.get(f.mac)
        if o:
            o.ip, o.module, o.color, o.white, o.ok, o.seen = f.ip, f.module or o.module, f.color, f.white, True, f.seen
        else:
            by[f.mac] = f
    here = {f.mac for f in found}
    for x in by.values():
        x.ok = x.mac in here
    out = list(by.values())
    used = {x.name for x in out if x.name}
    for x in out:
        if not x.name:
            n = 1
            while f"Ampoule {n}" in used:
                n += 1
            x.name = f"Ampoule {n}"
            used.add(x.name)
    return out
