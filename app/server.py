"""Petit serveur local : il ne répond qu'à cet ordinateur (127.0.0.1) et qu'à la fenêtre de
MusicSorter, reconnue par un jeton secret tiré à chaque lancement."""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import queue
import re
import secrets
import socket
import struct
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import numpy as np

from core import fond
from core.config import data_dir
from core.errlog import log_error
from core.langue import say, valid
from core.library import Away

from .studio import Studio, UserError

UI = Path(__file__).resolve().parent / "ui"
COOKIE = "musicsorter"
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/svg+xml", ".svg")


# ======================================================================================
# Sons : tout est servi en WAV, avec un placement exact à l'échantillon
# ======================================================================================
def wav_header(frames: int, sr: int, channels: int = 2) -> bytes:
    size = min(frames * channels * 2, 0xFFFFFFFF - 36)
    return (b"RIFF" + struct.pack("<I", 36 + size) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, channels, sr, sr * channels * 2, channels * 2, 16)
            + b"data" + struct.pack("<I", size))


class FileSound:
    """Fichier audio lu par tranches ; il est refermé entre deux tranches, pour pouvoir être déplacé
    ou renommé pendant l'écoute (Windows bloque les fichiers ouverts)."""

    def __init__(self, path):
        import soundfile as sf
        self.path = str(path)
        try:
            with sf.SoundFile(self.path) as f:
                self.sr, self.frames = f.samplerate, f.frames
        except Exception:                                 # M4A… : copie WAV provisoire
            from core.mixer import playable
            self.path = playable(self.path)
            with sf.SoundFile(self.path) as f:
                self.sr, self.frames = f.samplerate, f.frames

    def read(self, a: int, b: int) -> bytes:
        import soundfile as sf
        with sf.SoundFile(self.path) as f:
            if a:
                f.seek(a)
            y = f.read(b - a, dtype="int16", always_2d=True)
        y = np.repeat(y, 2, axis=1) if y.shape[1] == 1 else y[:, :2]
        raw = y.astype("<i2").tobytes()
        return raw + b"\0" * ((b - a) * 4 - len(raw))      # fichier plus court qu'annoncé : du silence


class MixSound:
    def __init__(self, mix):
        from core.mixer import SR
        self.mix, self.sr, self.frames = mix, SR, mix.length

    def read(self, a: int, b: int) -> bytes:
        return (self.mix.read(a, b) * 32767).astype("<i2").tobytes()


class ArraySound:
    def __init__(self, y, sr):
        self.y, self.sr, self.frames, self.channels = y, sr, len(y), y.shape[1]

    def read(self, a: int, b: int) -> bytes:
        y = self.y[a:b]
        return (y if y.dtype == np.int16 else (np.clip(y, -1, 1) * 32767)).astype("<i2").tobytes()


# ======================================================================================
# WebSocket : événements envoyés à l'interface
# ======================================================================================
class Client:
    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.q: queue.Queue = queue.Queue()
        self.alive = True

    def send_loop(self) -> None:
        while self.alive:
            msg = self.q.get()
            if msg is None:
                break
            try:
                self.sock.sendall(frame(msg))
            except OSError:
                self.alive = False

    def close(self) -> None:
        self.alive = False
        self.q.put(None)


def frame(data: bytes, op: int = 1) -> bytes:
    n = len(data)
    head = bytes([0x80 | op])
    if n < 126:
        return head + bytes([n]) + data
    if n < 65536:
        return head + bytes([126]) + struct.pack(">H", n) + data
    return head + bytes([127]) + struct.pack(">Q", n) + data


# ======================================================================================
class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 64

    def __init__(self, studio: Studio, port: int = 0):
        self.studio = studio
        self.token = secrets.token_urlsafe(24)
        self.clients: set[Client] = set()
        self.clock = threading.Lock()
        self.last_client = 0.0
        self.had_client = False
        self.bye = False                                 # la fenêtre a prévenu qu'elle se ferme
        self.sounds: dict[str, tuple] = {}
        super().__init__(("127.0.0.1", port), Handler)
        self.port = self.server_address[1]
        studio._emit = self.broadcast

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?k={self.token}"

    def broadcast(self, ev: dict) -> None:
        with self.clock:
            clients = list(self.clients)
        if not clients:
            return
        raw = json.dumps(ev, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")
        for c in clients:
            c.q.put(raw)

    def handle_error(self, request, client_address) -> None:
        import sys
        e = sys.exc_info()[1]
        if not isinstance(e, (ConnectionError, TimeoutError, OSError)):
            log_error("Serveur local", e)

    def file_sound(self, path: Path) -> FileSound:
        st = Path(path).stat()
        k, sig = str(path), (st.st_size, int(st.st_mtime))
        hit = self.sounds.get(k)
        if hit and hit[0] == sig:
            return hit[1]
        snd = FileSound(path)
        if len(self.sounds) > 200:
            self.sounds.clear()
        self.sounds[k] = (sig, snd)
        return snd


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "MusicSorter"
    sys_version = ""
    server: Server

    def log_message(self, *a) -> None:
        pass

    def setup(self) -> None:
        super().setup()
        try:
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass

    # ------------------------------------------------------------------ sécurité
    def _host_ok(self) -> bool:
        return self.headers.get("Host", "") in (f"127.0.0.1:{self.server.port}", f"localhost:{self.server.port}")

    def _origin_ok(self) -> bool:
        o = self.headers.get("Origin")
        return o is None or o in (f"http://127.0.0.1:{self.server.port}", f"http://localhost:{self.server.port}")

    def _token_ok(self) -> bool:
        m = re.search(rf"(?:^|;\s*){COOKIE}=([^;]+)", self.headers.get("Cookie", ""))
        given = m.group(1) if m else self.headers.get("X-Token", "")
        return secrets.compare_digest(given, self.server.token)

    # ------------------------------------------------------------------ réponses
    def _send(self, code: int, body: bytes = b"", ctype: str = "application/json; charset=utf-8", cache: str = "no-store", **headers) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, code: int = 200) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8"))

    # ------------------------------------------------------------------ GET
    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        self._streaming = False
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        path = unquote(u.path)
        if not self._host_ok():
            return self._send(403)
        if path == "/ping":
            return self._send(200, b"MusicSorter", "text/plain")
        if path == "/" and q.get("k"):
            if not secrets.compare_digest(q["k"], self.server.token):
                return self._send(403, "Jeton invalide : relance MusicSorter.".encode(), "text/plain; charset=utf-8")
            rest = "&".join(f"{k}={v}" for k, v in q.items() if k != "k")
            return self._send(302, Location="/" + (f"?{rest}" if rest else ""), Set_Cookie=f"{COOKIE}={self.server.token}; Path=/; HttpOnly; SameSite=Strict")
        if not self._token_ok():
            return self._send(403, "MusicSorter : ouvre l'application depuis son raccourci.".encode(), "text/plain; charset=utf-8")
        if path == "/ws":
            return self._websocket()
        try:
            parts = path.strip("/").split("/")
            if parts[0] == "cover" and len(parts) == 2:
                b = self.server.studio.cover_bytes(int(parts[1]), int(q.get("s") or 256), "pack" in q)
                return self._send(200, b, "image/jpeg", "private, max-age=31536000, immutable") if b else self._send(404)
            if path == "/fond":
                b = fond.view(int(q.get("b") or 0), int(q.get("w") or 1920))
                return self._send(200, b, "image/jpeg", "private, max-age=31536000, immutable") if b else self._send(404)
            if parts[0] == "wave" and len(parts) == 2:
                b = self.server.studio.wave_bytes(int(parts[1]), int(q.get("n") or 0))
                return self._send(200, b, "application/octet-stream") if b else self._send(404)
            if path == "/minis":                             # les petites ondes de tout un écran, à la suite
                out, n = [], max(8, min(int(q.get("n") or 240), 1000))
                for u in re.findall(r"-?\d+", q.get("u", ""))[:60]:
                    b = self.server.studio.wave_bytes(int(u), n) or b""
                    out.append(struct.pack("<I", len(b)) + b)
                return self._send(200, b"".join(out), "application/octet-stream")
            if parts[0] == "img":
                b = self.server.studio.remote_image(q.get("u", ""))
                return self._send(200, b, "image/jpeg", "private, max-age=2592000") if b else self._send(404)
            if parts[0] == "audio" and len(parts) == 2:
                p = self.server.studio.audio_path(int(parts[1].split(".")[0]))
                return self._sound(self.server.file_sound(p)) if p and p.exists() else self._send(404)
            if parts[0] == "pcm" and len(parts) == 2:
                return self._pcm(int(parts[1]), "pistes" in q)
            if parts[0] == "stems" and len(parts) == 2:
                snd = self.server.studio.stems_sound(int(parts[1].split(".")[0]))
                return self._sound(snd, 88200) if snd else self._send(404)
            if parts[0] == "set" and len(parts) == 2:        # un mix enregistré : le fichier tel quel, le navigateur lit le MP3 lui-même
                p = self.server.studio.mix_file(parts[1].split(".")[0])
                return self._file(p, "audio/mpeg") if p else self._send(404)
            if parts[0] == "lu" and len(parts) == 2:         # un mix dont on cherche la tracklist
                got = self.server.studio.tl_file(parts[1].split(".")[0])
                if got is None:
                    return self._send(404)
                return self._file(*got) if got[1] else self._sound(self.server.file_sound(got[0]))
            if parts[0] == "onde" and len(parts) == 3 and parts[1] == "lu":
                b = self.server.studio.tl_wave(parts[2])
                return self._send(200, b, "application/octet-stream", "private, max-age=86400") if b else self._send(404)
            if parts[0] == "onde" and len(parts) == 3 and parts[1] == "essai":
                b = self.server.studio.trial_wave(parts[2])
                return self._send(200, b, "application/octet-stream", "no-store") if b else self._send(404)
            if parts[0] == "onde" and len(parts) == 3 and parts[1] == "set":
                b = self.server.studio.mix_wave(parts[2])
                return self._send(200, b, "application/octet-stream", "private, max-age=86400") if b else self._send(404)
            if parts[0] == "onde" and len(parts) == 3 and parts[1] in ("deezer", "apple", "audius"):
                b = self.server.studio.excerpt_wave(parts[1], q.get("u", "") if parts[1] == "apple" else parts[2], q.get("a", ""), q.get("t", ""), float(q.get("d") or 0))
                return self._send(200, b, "application/octet-stream") if b else self._send(404)
            if parts[0] == "extrait" and len(parts) == 3 and parts[1] in ("deezer", "audius", "apple"):    # (Audius : le morceau entier)
                r = self.server.studio.excerpt(parts[1], q.get("u", "") if parts[1] == "apple" else parts[2], q.get("a", ""), q.get("t", ""), float(q.get("d") or 0))
                return self._bytes(*r) if r else self._send(404)
            if parts[0] == "mix" and len(parts) == 2:
                m = self.server.studio.heard("mixes", parts[1].split(".")[0])
                return self._sound(MixSound(m), 88200) if m else self._send(404)
            if parts[0] == "essai" and len(parts) == 2:      # l'atelier : un morceau réparé (avant et après côte à côte), un extended maison
                r = self.server.studio.heard("trials", parts[1].split(".")[0])
                return self._sound(ArraySound(*r), 88200) if r else self._send(404)
            if parts[0] == "render" and len(parts) == 2:
                r = self.server.studio.heard("renders", parts[1].split(".")[0])
                return self._sound(ArraySound(*r)) if r else self._send(404)
        except (ConnectionError, TimeoutError, BrokenPipeError):
            self.close_connection = True
            return None
        except Exception as e:
            self.close_connection = True
            if getattr(self, "_streaming", False) and "soundfile" in type(e).__module__:
                return None                                              # morceau rangé ailleurs pendant qu'on l'écoutait
            log_error(f"Lecture {path}", e)
            try:
                return self._send(500)
            except OSError:
                return None
        return self._static(path, q.get("vue", ""))

    # La fenêtre détachée des platines charge les mêmes fichiers sous « /m/ », sauf la table : là-bas, c'est un miroir sans son
    MIRROR = {"/js/dj/table.js": "/js/dj/miroir.js", "/js/dj/vrai.js": "/js/dj/table.js"}

    def _static(self, path: str, view: str = "") -> None:
        if path.startswith("/m/js/"):
            path = self.MIRROR.get(path[2:], path[2:])
        f = (UI / (path.strip("/") or "index.html")).resolve()
        if UI not in f.parents or not f.is_file():
            return self._send(404)
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if ctype.startswith("text/"):
            ctype += "; charset=utf-8"
        st = f.stat()
        look, tongue, page = "", "", f.name == "index.html"
        if page:                                         # la bonne ambiance dès la première image : pas d'éclair noir ou blanc
            s = self.server.studio.s
            look, robe = ("light" if s.theme_mode == "light" else "dark"), ";".join(f"{k}:{v}" for k, v in self.server.studio.robe().items())
            skin = re.sub(r"\W", "", s.skin) or "couleur"
            skin = "clair" if look == "light" and skin != "couleur" else skin
            look = f"{look}{skin}{zlib.crc32(robe.encode()):x}"
            view = "platines" if view == "platines" else ""
            tongue = valid(s.lang)
        tag = f'"{int(st.st_mtime)}-{st.st_size}{look}{view if page else ''}{tongue}"'
        if self.headers.get("If-None-Match") == tag:
            return self._send(304, ctype=ctype, cache="no-cache", ETag=tag)
        extra = {"ETag": tag}
        raw = f.read_bytes()
        if page:
            raw = raw.replace(b'data-theme="light" data-skin="couleur"', f'data-theme="{"light" if s.theme_mode == "light" else "dark"}" data-skin="{skin}" style="{robe}"'.encode()).replace(b'<html lang="fr"', f'<html lang="{tongue}"'.encode())
            if view:
                raw = raw.replace(b'src="/js/main.js"', b'src="/m/js/dj/fenetre.js"').replace(b"<title>MusicSorter</title>", f"<title>{say('Platines', tongue)} - MusicSorter</title>".encode()).replace(b'<html ', b'<html class="solo" ', 1)
            extra["Content_Security_Policy"] = ("default-src 'self'; img-src 'self' data: blob: https:; media-src 'self' blob: https:; "
                                                "style-src 'self' 'unsafe-inline'; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; font-src 'self'; frame-src https://www.youtube-nocookie.com https://open.spotify.com; frame-ancestors 'none'")
        return self._send(200, raw, ctype, "no-cache", **extra)

    def _bytes(self, data: bytes, ctype: str) -> None:
        """Petit son gardé en mémoire, avec reprise (Range)."""
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
        if not m or not (m.group(1) or m.group(2)):
            return self._send(200, data, ctype, Accept_Ranges="bytes")
        n = len(data)
        a = int(m.group(1)) if m.group(1) else max(0, n - int(m.group(2)))
        b = min(n - 1, int(m.group(2))) if m.group(1) and m.group(2) else n - 1
        if a > b:
            return self._send(416, Content_Range=f"bytes */{n}")
        return self._send(206, data[a:b + 1], ctype, Accept_Ranges="bytes", Content_Range=f"bytes {a}-{b}/{n}")

    def _file(self, path: Path, ctype: str, step: int = 262144) -> None:
        """Un long fichier, envoyé par tranches et refermé entre deux (il reste renommable pendant l'écoute)."""
        n = path.stat().st_size
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
        a, b, code, more = 0, n - 1, 200, {}
        if m and (m.group(1) or m.group(2)):
            a = int(m.group(1)) if m.group(1) else max(0, n - int(m.group(2)))
            b = min(n - 1, int(m.group(2))) if m.group(1) and m.group(2) else n - 1
            if a > b:
                return self._send(416, Content_Range=f"bytes */{n}")
            code, more = 206, {"Content-Range": f"bytes {a}-{b}/{n}"}
        self.send_response(code)
        for k, v in {"Content-Type": ctype, "Accept-Ranges": "bytes", "Content-Length": str(b - a + 1), "Cache-Control": "no-store", **more}.items():
            self.send_header(k, v)
        self.end_headers()
        self._streaming = True
        while a <= b and self.command != "HEAD":
            with open(path, "rb") as f:
                f.seek(a)
                raw = f.read(min(step, b - a + 1))
            if not raw:
                self.close_connection = True
                break
            self.wfile.write(raw)
            a += len(raw)

    def _pcm(self, uid: int, stems: bool) -> None:
        """Tout le son d'un morceau d'un trait, sans entête : les platines le gardent en mémoire. Envoyé au fur et à mesure du
        décodage (la vraie longueur d'un MP3 n'est connue qu'à la fin)."""
        import soundfile as sf
        if stems:
            snd = self.server.studio.stems_sound(uid)
            if snd is None:
                return self._send(404)
            files = [sf.SoundFile(p) for p in snd.paths]
        else:
            p = self.server.studio.audio_path(uid)
            if not p or not p.exists():
                return self._send(404)
            files = [sf.SoundFile(self.server.file_sound(p).path)]       # (M4A… : sa copie WAV)
        try:
            self.send_response(200)
            for k, v in {"Content-Type": "application/octet-stream", "Cache-Control": "no-store", "Transfer-Encoding": "chunked", "X-Rate": files[0].samplerate,
                         "X-Frames": max(f.frames for f in files), "X-Channels": 2 * len(files)}.items():
                self.send_header(k, str(v))
            self.end_headers()
            if self.command == "HEAD":
                return None
            self._streaming, step = True, 65536
            while True:
                ys = [f.read(step, dtype="int16", always_2d=True) for f in files]
                n = max(len(y) for y in ys)
                if not n:
                    break
                out = np.zeros((n, 2 * len(ys)), "<i2")
                for i, y in enumerate(ys):
                    out[:len(y), 2 * i:2 * i + 2] = np.repeat(y, 2, axis=1) if y.shape[1] == 1 else y[:, :2]
                raw = out.tobytes()
                self.wfile.write(b"%x\r\n" % len(raw) + raw + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")
        finally:
            for f in files:
                f.close()

    def _sound(self, snd, step: int = 176400) -> None:
        """Fichier WAV virtuel, avec reprise à n'importe quelle position (Range)."""
        wide = 2 * getattr(snd, "channels", 2)                          # octets par instant
        head = wav_header(snd.frames, snd.sr, wide // 2)
        total = 44 + snd.frames * wide
        a, b, code = 0, total - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
        if m and (m.group(1) or m.group(2)):
            code = 206
            if m.group(1):
                a = int(m.group(1))
                b = min(b, int(m.group(2))) if m.group(2) else b
            else:
                a = max(0, total - int(m.group(2)))
            if a > b:
                return self._send(416, Content_Range=f"bytes */{total}")
        self.send_response(code)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(b - a + 1))
        self.send_header("Cache-Control", "no-store")
        if code == 206:
            self.send_header("Content-Range", f"bytes {a}-{b}/{total}")
        self.end_headers()
        if self.command == "HEAD":
            return
        self._streaming = True
        pos, end = a, b + 1
        if pos < 44:
            self.wfile.write(head[pos:min(44, end)])
            pos = min(44, end)
        first = True
        while pos < end:
            fa = (pos - 44) // wide
            fb = min(snd.frames, fa + (step // 6 if first else step), -(-(end - 44) // wide))     # premier paquet court : départ immédiat
            raw = snd.read(fa, fb)
            off = pos - 44 - fa * wide
            raw = raw[off:off + end - pos]
            if not raw:
                break
            self.wfile.write(raw)
            pos += len(raw)
            first = False
        if pos < end:
            self.close_connection = True

    # ------------------------------------------------------------------ WebSocket
    def _websocket(self) -> None:
        key = self.headers.get("Sec-WebSocket-Key")
        if not key or not self._origin_ok():
            return self._send(400)
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.wfile.flush()
        c = Client(self.connection)
        srv = self.server
        with srv.clock:
            srv.clients.add(c)
            srv.had_client, srv.bye = True, False
        threading.Thread(target=c.send_loop, daemon=True).start()
        try:
            while c.alive:
                h = self.rfile.read(2)
                if len(h) < 2:
                    break
                op, n = h[0] & 15, h[1] & 127
                if n == 126:
                    n = struct.unpack(">H", self.rfile.read(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", self.rfile.read(8))[0]
                if n > 1 << 20:
                    break
                mask = self.rfile.read(4) if h[1] & 128 else b"\0" * 4
                body = bytes(x ^ mask[i % 4] for i, x in enumerate(self.rfile.read(n)))
                if op == 8:
                    break
                if op == 9:
                    self.connection.sendall(frame(body, 10))
                if op == 1 and body == b"bye":
                    srv.bye = True
        except (OSError, struct.error):
            pass
        finally:
            c.close()
            with srv.clock:
                srv.clients.discard(c)
                srv.last_client = time.time()
            self.close_connection = True

    # ------------------------------------------------------------------ POST
    def do_POST(self) -> None:
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        if not (self._host_ok() and self._origin_ok() and self._token_ok()) or n > 40_000_000:
            self.close_connection = True
            return self._send(403)
        body = self.rfile.read(n)
        if u.path == "/upload":                          # image déposée dans la fenêtre (pochette)
            name = re.sub(r"[^\w.\-]+", "_", parse_qs(u.query).get("name", ["image"])[0])[-60:]
            d = data_dir() / "depot"
            d.mkdir(exist_ok=True)
            f = d / f"{int(time.time())}-{name}"
            f.write_bytes(body)
            return self._json({"ok": True, "data": {"path": str(f)}})
        if u.path.startswith("/rec/"):                   # un paquet de son venu des platines
            q = parse_qs(u.query)
            try:
                return self._json({"ok": self.server.studio.rec_feed(u.path[5:], int(q["n"][0]), body, float(q.get("t", ["0"])[0]))})
            except (KeyError, ValueError):
                return self._send(400)
        if u.path.startswith("/ecoute/"):                # un paquet de son du micro
            return self._json({"ok": True, "data": self.server.studio.hear_feed(u.path[8:], body)})
        if not u.path.startswith("/api/"):
            return self._send(404)
        name = u.path[5:].replace(".", "_").replace("-", "_")
        fn = getattr(self.server.studio, "api_" + name, None) if re.fullmatch(r"[a-z_]+", name) else None
        if fn is None:
            return self._json({"ok": False, "error": f"Commande inconnue : {name}"}, 404)
        try:
            args = json.loads(body or b"{}") or {}
            return self._json({"ok": True, "data": fn(**args)})
        except (UserError, Away) as e:
            return self._json({"ok": False, "error": str(e)}, 200)
        except (ConnectionError, BrokenPipeError):
            self.close_connection = True
            return None
        except Exception as e:
            log_error(f"Commande {name}", e)
            return self._json({"ok": False, "error": f"{type(e).__name__} : {e}"}, 200)


def serve(studio: Studio, port: int = 0) -> Server:
    srv = Server(studio, port)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True, name="serveur").start()
    return srv
