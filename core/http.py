"""Client HTTP partagé : cache disque, limitation de débit par service, nouvelles tentatives."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
import zlib
from collections import deque
from urllib.parse import urlencode, urlparse

from .config import APP_NAME, VERSION, data_dir

# Débit maximum par service : (nombre de requêtes, par tranche de N secondes). Les rafales sont
# permises dans la limite annoncée par chaque service.
RATE_LIMITS = {
    "api.deezer.com": (45, 5.2),          # 50 requêtes / 5 s
    "itunes.apple.com": (18, 61.0),       # ~20 requêtes / minute
    "musicbrainz.org": (1, 1.05),         # 1 requête / seconde (règle MusicBrainz)
    "coverartarchive.org": (3, 1.0),
    "api.acoustid.org": (3, 1.05), "api.audd.io": (3, 1.0),
    "ws.audioscrobbler.com": (4, 1.0),
    "api.discogs.com": (55, 61.0),        # 60 requêtes / minute avec jeton
    "www.wikidata.org": (4, 1.0),
    "www.youtube.com": (4, 2.0),          # tranquille : deux recherches par seconde au plus
    "api.audius.co": (5, 1.0),
    "app.ticketmaster.com": (4, 1.05),    # 5 par seconde au plus
    "geocoding-api.open-meteo.com": (4, 1.0),
}
CACHE_TTL = 30 * 24 * 3600


class HttpCache:
    def __init__(self, path=None):
        self.path = str(path or (data_dir() / "cache.db"))
        self.lock = threading.Lock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        try:                                      # écritures rapides (cache local, sans risque)
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=NORMAL")
        except sqlite3.DatabaseError:
            pass
        with self.lock:
            self.conn.execute("CREATE TABLE IF NOT EXISTS http (k TEXT PRIMARY KEY, ts REAL, body TEXT)")
            self.conn.commit()

    def get(self, key: str):
        with self.lock:
            row = self.conn.execute("SELECT ts, body FROM http WHERE k=?", (key,)).fetchone()
        if row and time.time() - row[0] < CACHE_TTL:
            try:
                body = row[1]
                if isinstance(body, bytes):               # réponses compressées
                    body = zlib.decompress(body).decode("utf-8")
                return json.loads(body)
            except (ValueError, zlib.error):
                return None
        return None

    def put(self, key: str, value) -> None:
        try:
            body = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError):
            return
        if len(body) > 1500:
            body = zlib.compress(body.encode("utf-8"), 3)
        with self.lock:
            self.conn.execute("INSERT OR REPLACE INTO http VALUES (?,?,?)", (key, time.time(), body))
            self.conn.commit()

    def clear(self) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM http")
            self.conn.commit()

    def prune(self) -> int:
        """Retire les réponses périmées (à lancer de temps en temps, en arrière-plan)."""
        with self.lock:
            n = self.conn.execute("DELETE FROM http WHERE ts < ?", (time.time() - CACHE_TTL,)).rowcount
            self.conn.commit()
            if n > 500:
                self.conn.execute("VACUUM")
        return n

    def close(self) -> None:
        with self.lock:
            self.conn.close()


class Cancelled(Exception):
    """La recherche a été arrêtée par l'utilisateur."""


class HttpClient:
    OFFLINE_AFTER = 5            # échecs de connexion d'affilée avant de se considérer hors ligne
    OFFLINE_FOR = 25.0           # secondes sans réessayer (au lieu d'attendre à chaque morceau)
    _slots: dict[str, deque] = {}            # débit partagé par tous les clients du programme
    _glock = threading.Lock()

    def __init__(self, contact: str = "", cache: HttpCache | None = None, timeout: float = 15,
                 stop: threading.Event | None = None):
        import requests                                    # import tardif : démarrage plus rapide
        self._requests = requests
        self.session = requests.Session()
        from http.cookiejar import DefaultCookiePolicy
        self.session.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))     # aucun cookie gardé ni renvoyé
        adapter = requests.adapters.HTTPAdapter(pool_connections=12, pool_maxsize=24)
        self.session.mount("https://", adapter)
        contact = contact.strip() or "https://github.com"
        # MusicBrainz exige un User-Agent identifiable avec un moyen de contact
        self.session.headers["User-Agent"] = f"{APP_NAME}/{VERSION} ( {contact} )"
        self.session.headers["Accept-Language"] = "en-US,en;q=0.8"
        self.cache = cache
        self.timeout = timeout
        self.stop = stop
        self.fresh = False                                 # True : redemande tout aux sites (« Réanalyser »)
        self.urgent = False                                # True : tu attends devant l'écran, on passe devant l'analyse
        self._fails = 0
        self._offline_until = 0.0
        self.offline_reason = ""

    @property
    def offline(self) -> bool:
        return time.monotonic() < self._offline_until

    def wake(self) -> None:
        """Tu viens de cliquer : on essaie pour de vrai, même si internet manquait il y a dix secondes."""
        with self._glock:
            self._offline_until, self._fails = 0.0, 0

    def _sleep(self, sec: float) -> None:
        if sec <= 0:
            return
        if self.stop is not None:
            if self.stop.wait(sec):
                raise Cancelled()
        else:
            time.sleep(sec)

    def _wait(self, host: str) -> None:
        """Réserve un créneau : au plus n requêtes par tranche de `per` secondes, rafales permises."""
        rate = RATE_LIMITS.get(host)
        if not rate:
            return
        n, per = rate
        with self._glock:
            dq = self._slots.setdefault(host, deque(maxlen=n))
            now = time.monotonic()
            slot = now if len(dq) < n else max(now, dq[0] + per)
            dq.append(slot)
        self._sleep(slot - now)

    def _request(self, method: str, url: str, **kw):
        host, tries, now = urlparse(url).netloc, kw.pop("_tries", 3), kw.pop("_now", False) or self.urgent
        for attempt in range(tries):
            if self.offline or (self.stop is not None and self.stop.is_set()):
                return None
            try:
                if not now:                        # (un clic passe devant l'analyse, dans la marge laissée au débit)
                    self._wait(host)
                r = self.session.request(method, url, timeout=self.timeout, **kw)
            except Cancelled:
                return None
            except self._requests.RequestException as e:
                self.offline_reason = str(e)
                with self._glock:
                    self._fails += 1
                    if self._fails >= self.OFFLINE_AFTER:
                        self._offline_until = time.monotonic() + self.OFFLINE_FOR
                        self._fails = 0
                if attempt == tries - 1:
                    return None
                try:
                    self._sleep(0.8 * (attempt + 1))
                except Cancelled:
                    return None
                continue
            self._fails = 0
            if r.status_code in (429, 500, 502, 503, 504) and tries > 1:
                try:
                    wait = float(r.headers.get("Retry-After", 0) or 0)
                except ValueError:
                    wait = 0.0
                try:
                    self._sleep(min(wait or 2.0 * (attempt + 1), 20))
                except Cancelled:
                    return None
                continue
            return r
        return None

    def get_json(self, url: str, params: dict | None = None, use_cache: bool = True,
                 headers: dict | None = None, now: bool = False):
        return self.get_json_status(url, params, use_cache, headers, now)[1]

    def get_json_status(self, url: str, params: dict | None = None, use_cache: bool = True,
                        headers: dict | None = None, now: bool = False):
        """Comme get_json, mais renvoie aussi le code HTTP (0 = pas de réponse)."""
        key = url + ("?" + urlencode(sorted((params or {}).items())) if params else "")
        if use_cache and self.cache and not self.fresh:
            hit = self.cache.get(key)
            if isinstance(hit, dict):
                return 200, hit
        for attempt in range(3):
            r = self._request("GET", url, params=params, headers=headers, **({"_now": True} if now else {}))
            if r is None:
                return 0, None
            if r.status_code != 200:
                return r.status_code, None
            try:
                data = r.json()
            except ValueError:
                return r.status_code, None
            if not isinstance(data, dict):
                return r.status_code, None
            # Deezer renvoie 200 avec {"error": {"code": 4}} quand le quota est dépassé
            if isinstance(data, dict) and isinstance(data.get("error"), dict) \
                    and data["error"].get("code") == 4:
                try:
                    self._sleep(3)
                except Cancelled:
                    return 0, None
                continue
            if use_cache and self.cache:
                self.cache.put(key, data)
            return 200, data
        return 0, None

    def ask_json(self, url: str, body: dict, once: bool = False, now: bool = False) -> tuple[int, dict | None]:
        """Question posée en JSON. (code HTTP, réponse) ; `once` : sans insister si le site dit non."""
        r = self._request("POST", url, json=body, **({"_tries": 1} if once else {}), **({"_now": True} if now else {}))
        if r is None:
            return 0, None
        try:
            js = r.json() if r.status_code == 200 else None
        except ValueError:
            js = None
        return r.status_code, js if isinstance(js, dict) else None

    def post_json(self, url: str, data: dict, files: dict | None = None, any_code: bool = False):
        """`any_code` : rend aussi la réponse d'un refus (clé invalide, quota…)."""
        r = self._request("POST", url, data=data, **({"files": files} if files else {}))
        if r is None or r.status_code != 200 and not any_code:
            return None
        try:
            return r.json()
        except ValueError:
            return None

    def get_bytes(self, url: str, max_bytes: int = 15_000_000) -> bytes | None:
        r = self._request("GET", url, stream=True)
        if r is None or r.status_code != 200:
            return None
        chunks, size = [], 0
        try:
            for chunk in r.iter_content(65536):
                chunks.append(chunk)
                size += len(chunk)
                if size > max_bytes:
                    return None
        except self._requests.RequestException:
            return None
        return b"".join(chunks)


def url_hash(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:20]
