"""Spotify : recherche officielle, avec ta clé personnelle (compte Premium). Ses règles interdisent d'enregistrer
ses infos : rien n'est gardé sur le disque, ni écrit dans un fichier. Un résultat Spotify sert à reconnaître et à
écouter ; quand tu le choisis, les infos du même morceau sont prises sur Deezer ou Apple Music."""
from __future__ import annotations

import base64
import re
import threading
import time
from collections import OrderedDict

from . import identity
from .textutil import clean_title

TOKEN_URL, SEARCH_URL = "https://accounts.spotify.com/api/token", "https://api.spotify.com/v1/search"
FRESH, KEEP = 600, 40                     # réponses gardées en mémoire : dix minutes, quarante recherches


class Spotify:
    def __init__(self, http, client_id: str = "", secret: str = "", market: str = "FR"):
        self.http, self.id, self.secret = http, (client_id or "").strip(), (secret or "").strip()
        self.market = market if re.fullmatch(r"[A-Z]{2}", market or "") else "FR"
        self.lock = threading.Lock()
        self.token, self.until, self.off_until, self.why = "", 0.0, 0.0, ""
        self.seen: OrderedDict[str, tuple[float, list[dict]]] = OrderedDict()

    @property
    def ready(self) -> bool:
        """Une clé est enregistrée."""
        return bool(self.id and self.secret)

    @property
    def available(self) -> bool:
        return self.ready and time.monotonic() >= self.off_until

    # ------------------------------------------------------------------ accès
    def _rest(self, why: str, sec: float) -> None:
        self.why, self.off_until = why, time.monotonic() + sec

    def _bearer(self) -> str:
        """Jeton d'une heure, demandé avec ta clé."""
        with self.lock:
            if self.token and time.monotonic() < self.until:
                return self.token
            basic = base64.b64encode(f"{self.id}:{self.secret}".encode()).decode()
            r = self.http._request("POST", TOKEN_URL, data={"grant_type": "client_credentials"}, headers={"Authorization": f"Basic {basic}"}, _tries=1)
            js = _json(r)
            if r is None:
                self.why = "Spotify ne répond pas. Vérifie ta connexion internet."
            elif r.status_code == 200 and js.get("access_token"):
                self.token, self.until = str(js["access_token"]), time.monotonic() + max(60, int(js.get("expires_in") or 3600) - 60)
                self.why = ""
                return self.token
            elif js.get("error") in ("invalid_client", "invalid_request") or r.status_code in (400, 401):
                self._rest("Spotify refuse cette clé. Recopie le Client ID et le Client secret.", 3600)
            else:
                self._rest(f"Spotify refuse l'accès pour l'instant (erreur {r.status_code}).", 900)
            return ""

    def check(self) -> str:
        """Essaie la clé pour de vrai. "" : tout va bien, sinon la raison."""
        self.off_until, self.token, self.why = 0.0, "", ""
        self.seen.clear()
        if not self.ready:
            return "Il manque le Client ID ou le Client secret."
        self.tracks("Daft Punk One More Time")
        return self.why

    def tracks(self, q: str) -> list[dict]:
        q = " ".join((q or "").split())[:150]
        if not q or not self.available:
            return []
        key, now = q.lower(), time.monotonic()
        hit = self.seen.get(key)
        if hit and now - hit[0] < FRESH:
            return hit[1]
        for _ in range(2):
            token = self._bearer()
            if not token:
                return []
            r = self.http._request("GET", SEARCH_URL, params={"q": q, "type": "track", "limit": 10, "market": self.market},
                                   headers={"Authorization": f"Bearer {token}"}, _tries=1)
            if r is None:
                self.why = "Spotify ne répond pas. Vérifie ta connexion internet."
                return []
            if r.status_code == 401:                                       # jeton périmé : un neuf, une fois
                self.token = ""
                continue
            if r.status_code == 429:
                self._rest("Trop de recherches Spotify d'affilée, petite pause.", _after(r))
                return []
            if r.status_code == 403:
                self._rest("Spotify refuse : le compte qui a créé la clé doit être Premium.", 900)
                return []
            if r.status_code != 200:
                self._rest(f"Spotify a répondu une erreur ({r.status_code}).", 60)
                return []
            self.why = ""
            items = _json(r).get("tracks")
            out = [x for x in map(_track, (items or {}).get("items") or []) if x] if isinstance(items, dict) else []
            self.seen[key] = (now, out)
            while len(self.seen) > KEEP:
                self.seen.popitem(last=False)
            return out
        self._rest("Spotify refuse cette clé. Recopie le Client ID et le Client secret.", 900)
        return []

    # ------------------------------------------------------------------ résultats
    @staticmethod
    def match(x: dict, sc: float, same: bool):
        from .online import Match
        m = Match("Spotify", title=x["title"], artist=x["artist"], album=x["album"], year=x["year"], duration=x["dur"], score=sc)
        m.approx, m.detailed, m.isrc = not same, True, x["isrc"]
        m.ids, m.thumb, m.link, m.preview = {"spotify": x["id"]}, x["thumb"], x["link"], f"sp:{x['id']}"
        return m

    def candidates(self, artist: str, title: str, duration: float) -> list:
        from .online import ACCEPT, match_fit
        words = " ".join(re.sub(r"[()|·#]|[][]", " ", identity._POOL.sub("", clean_title(title))).split())
        base, out = identity.version(title)["base"], {}
        for q in dict.fromkeys(f"{artist} {x}".strip() for x in (words, base) if x):      # puis sans le nom de la version
            for x in self.tracks(q):
                sc, same = match_fit(artist, title, duration, x["artist"], x["title"], x["dur"])
                if sc >= 0.35 and x["id"] not in out:
                    out[x["id"]] = self.match(x, sc, same)
            if any(not m.approx and m.score >= ACCEPT for m in out.values()):
                break
        return sorted(out.values(), key=lambda m: (m.approx, -m.score))[:10]

    def anything(self, q: str, duration: float = 0) -> list:
        return [self.match(x, 0.6 - 0.02 * i, True) for i, x in enumerate(self.tracks(re.sub(r"\s+[-–—]\s+", " ", q)))]


def _json(r) -> dict:
    try:
        js = r.json() if r is not None else {}
    except ValueError:
        return {}
    return js if isinstance(js, dict) else {}


def _after(r) -> float:
    try:
        return max(30.0, min(3600.0, float(r.headers.get("Retry-After") or 60)))
    except (TypeError, ValueError):
        return 60.0


def _track(it) -> dict | None:
    """Le strict utile d'un morceau."""
    if not isinstance(it, dict) or not re.fullmatch(r"[A-Za-z0-9]{22}", str(it.get("id") or "")):
        return None
    al = it.get("album") if isinstance(it.get("album"), dict) else {}
    pics = sorted((p for p in al.get("images") or [] if isinstance(p, dict) and str(p.get("url") or "").startswith("https://")), key=lambda p: p.get("width") or 0)
    ids = it.get("external_ids") if isinstance(it.get("external_ids"), dict) else {}
    return {"id": it["id"], "title": str(it.get("name") or ""), "album": str(al.get("name") or ""), "year": str(al.get("release_date") or "")[:4],
            "artist": ", ".join(str(a.get("name")) for a in it.get("artists") or [] if isinstance(a, dict) and a.get("name")),
            "dur": round(float(it.get("duration_ms") or 0) / 1000, 1), "isrc": str(ids.get("isrc") or "").upper(),
            "thumb": next((p["url"] for p in pics if (p.get("width") or 0) >= 200), pics[-1]["url"] if pics else ""),
            "link": f"https://open.spotify.com/track/{it['id']}"}
