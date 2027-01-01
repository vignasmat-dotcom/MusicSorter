"""Est-ce vraiment ce morceau ? Deux questions, posées au son et plus seulement au nom :

- `check` : l'extrait que donne Deezer, Apple ou Audius est-il le même enregistrement que le fichier ? (voir empreinte.py)
- `identify` : quel est ce morceau dont on ne sait rien ? AcoustID (gratuit), puis AudD, si une clé est donnée.
Shazam n'est pas ouvert aux logiciels Windows : on n'essaie pas de passer par derrière."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import numpy as np

from . import analysis, empreinte, identity, memo
from .errlog import log_error
from .model import Track
from .textutil import norm, similarity

SURE = 0.97                       # même artiste, même titre, même durée : pas besoin d'écouter pendant l'analyse
PLAUSIBLE = 0.35
HAVE_CLIP = ("Deezer", "iTunes", "Audius")
_NAMELESS = re.compile(r"^(?:(?:piste|track|audio|titre|title|untitled|sans titre|unknown|inconnu|son|sound|rec(?:ording)?|enregistrement|new recording|"
                       r"voice|video|vid|videoplayback|file|download|audio track)?[\s_\-.#()]*\d*[)\s]*|[0-9a-f]{8,}|[\W\d_]+)$", re.I)


def real_artist(a: str) -> str:
    from .online import real_artist as real
    return real(a)


def nameless(t: Track) -> bool:
    """« Piste 01 », « audio (3) », « 7f3a9c21 » : le nom ne dit rien du morceau."""
    title = (t.title or t.path.stem).strip()
    return bool(_NAMELESS.match(title)) and not real_artist(t.artist)


def clip_of(m) -> tuple[str, str, str, str, float] | None:
    """(site, numéro, artiste, titre, durée) de l'extrait d'un résultat."""
    p = m.preview or ""
    if p.startswith("/extrait/"):
        u = urlparse(p)
        parts = u.path.split("/")
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        return parts[2], unquote("/".join(parts[3:])), q.get("a", ""), q.get("t", ""), float(q.get("d") or 0)
    if p.startswith("https://") and m.source == "iTunes":
        return "apple", p, "", "", 0.0
    return None


class Reconnaissance:
    def __init__(self, enricher):
        from .extraits import Extraits
        self.enr = enricher
        self.extraits = Extraits(lambda: enricher)
        self._songs: OrderedDict[str, empreinte.Song] = OrderedDict()
        self._clips: OrderedDict[str, np.ndarray] = OrderedDict()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ le fichier et l'extrait
    def song(self, t: Track) -> empreinte.Song | None:
        k = memo.audio_key(t.path)
        with self._lock:
            s = self._songs.get(k)
            if s is not None:
                self._songs.move_to_end(k)
                return s
        try:
            s = empreinte.Song(empreinte.of_file(t.path, k))
        except (analysis.AnalysisError, OSError):
            return None
        with self._lock:
            self._songs[k] = s
            while len(self._songs) > 40:
                self._songs.popitem(last=False)
        return s

    def clip(self, m) -> np.ndarray | None:
        """Points de l'extrait d'un résultat (30 s ; le milieu du morceau quand le site le donne en entier)."""
        c = clip_of(m)
        if c is None:
            return None
        key = f"{c[0]}:{c[1]}"
        with self._lock:
            if key in self._clips:
                return self._clips[key]
        got = self.extraits.get(*c)
        if not got:
            return None
        fd, name = tempfile.mkstemp(suffix=".m4a" if got[1] == "audio/mp4" else ".mp3", prefix="extrait-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(got[0])
            y, sr = analysis.decode(Path(name))
            if len(y) > 45 * sr:
                a = max(0, len(y) // 2 - 15 * sr)
                y = y[a:a + 30 * sr]
            p = empreinte.points(y, sr)
        except analysis.AnalysisError:
            return None
        finally:
            try:
                os.unlink(name)
            except OSError:
                pass
        with self._lock:
            self._clips[key] = p
            while len(self._clips) > 200:
                self._clips.popitem(last=False)
        return p

    # ------------------------------------------------------------------ même enregistrement ?
    def check(self, t: Track, m) -> str:
        """« oui », « non », « ? » (ni l'un ni l'autre) ou "" si on ne peut pas écouter. Retenu pour toujours."""
        if m.heard:
            return m.heard
        c = clip_of(m) if m.source in HAVE_CLIP else None
        if c is None:
            return ""
        k, tag = memo.audio_key(t.path), f"{c[0]}:{c[1][-80:]}"
        known = (memo.get(k).get("clips") or {}).get(tag)
        if not known:
            song = self.song(t)
            if song is None or song.n < 60:
                return ""
            p = self.clip(m)
            if p is None or len(p) < 60:
                return ""
            v = song.find(p)
            known = [round(v.score, 3), round(v.at, 2), round(v.speed, 4)]
            with self._lock:
                memo.put(k, clips={**(memo.get(k).get("clips") or {}), tag: known})
        v = empreinte.Verdict(*known)
        m.at, m.speed = v.at, v.speed
        m.heard = "oui" if v.same else "non" if v.other else "?"
        return m.heard

    def confirm(self, t: Track, deep: bool = False) -> str:
        """Vérifie au son le résultat retenu. S'il est faux, essaie les autres du même nom et prend celui qui est vraiment
        ce morceau. Renvoie « oui » (certain), « autre » (corrigé), « non » (aucun n'est ce son) ou ""."""
        ms = list(getattr(t, "_matches", None) or [])
        main = next((m for m in ms if m.title and m.source in HAVE_CLIP), None)
        first = next((m for m in ms if m.title), None)
        if main is not None and self.check(t, main) == "oui":
            main.approx, main.score = False, max(main.score, 1.0)
            t._sound = "oui"                                             # type: ignore[attr-defined]
            return "oui"
        tried, seen = 0, {id(main)}
        pool = sorted((m for m in getattr(t, "_cands", None) or [] if m.title and m.source in HAVE_CLIP and m.score >= PLAUSIBLE), key=lambda m: -m.score)
        for m in pool:
            if id(m) in seen or main is not None and m.preview == main.preview:
                continue
            if tried >= (10 if deep else 4):
                break
            tried += 1
            if self.check(t, m) == "oui":
                self.adopt(t, m, first)
                return "autre"
        verdict = main.heard if main is not None else ""
        t._sound = "non" if verdict == "non" else ""                     # type: ignore[attr-defined]
        if verdict == "non" and not main.approx:                         # le même nom, mais pas le même son : ni son style, ni son album
            main.approx, main.score = True, min(main.score, 0.74)
            alone = not real_artist((getattr(t, "_asked", None) or ("?",))[0])
            self._withdraw(t, main, cover=alone)                         # (la pochette d'un titre du même artiste peut rester)
            if alone:
                ms = [m for m in ms if m is not main]
            self._again(t, ms)
        return t._sound                                                  # type: ignore[attr-defined]

    def adopt(self, t: Track, m, wrong=None) -> None:
        """Ce résultat-là est le bon : ses infos remplacent celles de l'homonyme."""
        m.approx, m.score = False, 1.0
        m.heard = m.heard or "oui"
        t._sound = "oui"                                                 # type: ignore[attr-defined]
        self.enr.details(m)
        rest = [x for x in getattr(t, "_matches", None) or [] if x is not m and x is not wrong and not (x.title and x.source in HAVE_CLIP)]
        if wrong is not None:
            self._withdraw(t, wrong, cover=True)
        if nameless(t) or not real_artist(t.artist):
            t.from_filename |= {"artist", "title"}
            if nameless(t):
                t.title = ""
        self._again(t, [m] + rest)
        t.add_source("reconnu à son empreinte")

    @staticmethod
    def _withdraw(t: Track, wrong, cover: bool) -> None:
        """Ce qu'un mauvais résultat avait écrit s'en va ; ce que disait le fichier revient."""
        if t.edited:
            return
        for f in ("album", "albumartist", "year", "label", "isrc"):
            v = getattr(wrong, f, "")
            if v and getattr(t, f) == v:
                setattr(t, f, t.existing.get(f) or "")
        asked = getattr(t, "_asked", None)
        if asked and not real_artist(asked[0]) and t.artist == wrong.artist:      # l'artiste venait de lui
            t.artist, t.title = asked
            t.from_filename |= {"artist", "title"}
        if cover and t.cover_file and wrong.source in (t.cover_source or ""):
            t.cover_file = t.cover_source = ""
            t._cover_embedded = False                                    # type: ignore[attr-defined]

    def _again(self, t: Track, ms: list) -> None:
        t._matches = ms                                                  # type: ignore[attr-defined]
        if t.edited:
            return
        self.enr.apply(t, ms)
        if self.enr.s.fetch_covers:
            self.enr._try("Pochette", self.enr.fetch_cover, t)

    # ------------------------------------------------------------------ un son sans nom
    @property
    def can_identify(self) -> bool:
        return self.enr.acoustid.available or self.enr.audd.available

    def identify(self, t: Track):
        """Le nom d'un morceau d'après son seul son (Match), ou None."""
        m = self.enr._try("AcoustID", self.enr.acoustid.lookup, t.path, t.duration) if self.enr.acoustid.available else None
        if m is None and self.enr.audd.available:
            m = self.enr._try("AudD", self.enr.audd.lookup, t.path, t.duration)
        if m is None:
            return None
        m.heard = "oui"
        if m.source != "Deezer":                                         # le même, chez Deezer : pochette HD, extrait, album
            d = self.enr._try("Deezer", self.enr.deezer.search, m.artist, m.title, t.duration or m.duration)
            if d is not None and not d.approx and d.score >= 0.85:
                d.heard = "oui" if self.check(t, d) != "non" else "non"
                if d.heard == "oui":
                    d.found_by = m.source
                    return d
        return m

    def name_it(self, t: Track) -> str:
        """Cherche le nom au son et l'écrit si le fichier n'en avait pas. Renvoie « nommé », « idée » (le fichier dit autre
        chose : à toi de voir) ou ""."""
        m = self.identify(t)
        if m is None:
            return ""
        blank = nameless(t) or not real_artist(t.artist) or not t.title
        mine = norm(f"{t.artist} {identity.version(t.title)['base']}")
        close = similarity(norm(identity.version(m.title)["base"]), norm(identity.version(t.title or t.path.stem)["base"])) >= 0.6 \
            or norm(m.artist) and norm(m.artist) in mine
        if (blank or close) and not t.edited:
            wrong = next((x for x in getattr(t, "_matches", None) or [] if x.title), None)
            self.adopt(t, m, wrong)
            t.add_source(f"reconnu au son par {getattr(m, 'found_by', '') or m.source}")
            return "nommé"
        t._idea = f"{m.artist} – {m.title}".strip(" –")                  # type: ignore[attr-defined]
        t._cands = [m] + list(getattr(t, "_cands", None) or [])          # type: ignore[attr-defined]
        return "idée"


# ======================================================================================
# Les deux services
# ======================================================================================
def _hide() -> dict:
    return {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}


def chromaprint(fpcalc: str, path: Path) -> str:
    """Empreinte Chromaprint (les 2 premières minutes), à partir du son déjà décodé par nous : tous les formats, tous les noms."""
    y, sr = analysis.decode(Path(path))
    pcm = (np.clip(y[:120 * sr], -1, 1) * 32767).astype("<i2").tobytes()
    out = subprocess.run([fpcalc, "-json", "-format", "s16le", "-rate", str(sr), "-channels", "1", "-length", "120", "-"], input=pcm, capture_output=True, timeout=60, **_hide())
    return json.loads(out.stdout.decode("utf-8", "replace"))["fingerprint"]


class AcoustID:
    URL = "https://api.acoustid.org/v2/lookup"

    def __init__(self, http, key: str, fpcalc: str | None):
        self.http, self.key, self.fpcalc, self.why = http, (key or "").strip(), fpcalc, ""

    @property
    def available(self) -> bool:
        return bool(self.key and self.fpcalc and not self.why)

    def lookup(self, path: Path, duration: float = 0):
        from .online import Match
        if not self.available:
            return None
        js = self.http.post_json(self.URL, {"client": self.key, "duration": int(round(duration)), "fingerprint": chromaprint(self.fpcalc, path),
                                            "meta": "recordings releasegroups sources compress", "format": "json"}, any_code=True)
        if not js or js.get("status") != "ok":
            e = (js or {}).get("error") or {}
            if e.get("code") in (4, 6):
                self.why = "AcoustID refuse cette clé."
            return None
        best = None
        for res in js.get("results") or []:
            if float(res.get("score") or 0) < 0.8:
                continue
            for rec in res.get("recordings") or []:
                if not rec.get("title") or not rec.get("artists"):
                    continue
                gap = abs(float(rec.get("duration") or duration) - duration) if duration else 0
                rank = (-round(float(res["score"]), 1), gap > 7, -int(rec.get("sources") or 0))
                if best is None or rank < best[0]:
                    best = (rank, res, rec)
        if best is None:
            return None
        _r, res, rec = best
        m = Match("AcoustID", title=rec["title"], artist="".join(a.get("name", "") + a.get("joinphrase", "") for a in rec["artists"]).strip(),
                  duration=float(rec.get("duration") or 0), score=float(res["score"]))
        m.ids["mb_recording"] = rec.get("id")
        groups = sorted(rec.get("releasegroups") or [], key=lambda g: (g.get("type") != "Album", bool(g.get("secondarytypes"))))
        if groups:
            m.album = groups[0].get("title", "")
            m.ids["mb_releasegroup"] = groups[0].get("id")
        return m


class AudD:
    """Reconnaissance commerciale (300 essais offerts, puis payante) : seulement avec ta clé, et seulement quand rien
    d'autre n'a marché. Reçoit 12 secondes du morceau, rien d'autre."""
    URL = "https://api.audd.io/"
    PER_RUN = 100                 # au plus par lancement du logiciel, pour ne pas vider ton crédit sans le savoir

    def __init__(self, http, token: str, deezer):
        self.http, self.token, self.deezer, self.why, self.used = http, (token or "").strip(), deezer, "", 0

    @property
    def available(self) -> bool:
        return bool(self.token and not self.why and self.used < self.PER_RUN)

    def lookup(self, path: Path, duration: float = 0):
        y, sr = analysis.decode(Path(path))
        for part in (0.4, 0.68):                              # au milieu, puis plus loin
            if not self.available:
                return None
            a = int(max(0, min(len(y) - 12 * sr, part * len(y))))
            m, went = self.ask(y[a:a + 12 * sr], sr)
            if m is not None or not went:
                return m
        return None

    def ask(self, y: np.ndarray, sr: int) -> tuple:
        """(le morceau de ces quelques secondes, ou None ; la question est-elle passée ?). Compte pour un essai."""
        from .online import Match
        self.used += 1
        js = self.http.post_json(self.URL, {"api_token": self.token, "return": "deezer"}, files={"file": ("extrait.wav", wav(y, sr), "audio/wav")}, any_code=True)
        if not js:
            return None, False
        if js.get("status") == "error":
            e = js.get("error") or {}
            if e.get("error_code") in (900, 901, 902):
                self.why = "AudD refuse cette clé." if e.get("error_code") == 900 else "Ton crédit AudD est épuisé."
            else:
                log_error("AudD", RuntimeError(str(e)[:200]))
            return None, False
        r = js.get("result")
        if not (isinstance(r, dict) and r.get("title")):
            return None, True
        d = r.get("deezer")
        if isinstance(d, dict) and d.get("id") and d.get("title"):
            m = self.deezer._from_item(d, 1.0)
            m.found_by = "AudD"
            return m, True
        return Match("AudD", title=str(r["title"]), artist=str(r.get("artist") or ""), album=str(r.get("album") or ""), label=str(r.get("label") or ""),
                     year=str(r.get("release_date") or "")[:4], score=1.0, link=str(r.get("song_link") or "")), True


def wav(y: np.ndarray, sr: int) -> bytes:
    import io
    import wave
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
    return b.getvalue()
