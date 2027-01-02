"""Vidéos et conversion en MP3 (ffmpeg : celui du PC, sinon celui fourni par imageio-ffmpeg)."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import threading
from functools import lru_cache
from pathlib import Path

VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".flv", ".wmv", ".mpg", ".mpeg",
                    ".3gp", ".ts", ".mts"}
QUALITIES = (320, 256, 192, 128)

_NOWINDOW = {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}


@lru_cache(maxsize=1)
def ffmpeg_exe() -> str | None:
    """Chemin de ffmpeg, ou None s'il n'y en a pas."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass
    return None


def available() -> bool:
    return ffmpeg_exe() is not None


def why_unavailable() -> str:
    return ("La conversion a besoin de ffmpeg. Relance « Lancer MusicSorter (Windows).bat » : il "
            "installe le composant « imageio-ffmpeg » (ou installe ffmpeg toi-même).")


_DUR = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_STREAM = re.compile(r"Stream #\d+:\d+.*?:\s*(Video|Audio):(.*)")


@lru_cache(maxsize=4096)
def _probe(path: str, mtime: float, size: int) -> dict:
    exe = ffmpeg_exe()
    info = {"video": False, "audio": False, "duration": 0.0, "ok": False}
    if not exe:
        return info
    try:
        out = subprocess.run([exe, "-hide_banner", "-nostdin", "-i", path], capture_output=True,
                             timeout=30, **_NOWINDOW).stderr.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return info
    m = _DUR.search(out)
    if m:
        h, mi, se = m.groups()
        info["duration"] = int(h) * 3600 + int(mi) * 60 + float(se)
    for kind, rest in _STREAM.findall(out):
        if kind == "Audio":
            info["audio"] = True
        elif "attached pic" not in rest and "(thumbnail)" not in rest:
            info["video"] = True                       # une pochette intégrée n'est pas une vidéo
    info["ok"] = bool(m) or info["audio"] or info["video"]
    return info


def probe(path: Path) -> dict:
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return {"video": False, "audio": False, "duration": 0.0, "ok": False}
    return dict(_probe(str(p), st.st_mtime, st.st_size))


def is_video(path: Path) -> bool:
    """Vrai pour un fichier qui contient une vraie image animée (un .mp4 « audio » n'en est pas un)."""
    p = Path(path)
    if p.suffix.lower() not in VIDEO_EXTENSIONS:
        return False
    info = probe(p)
    if info["ok"]:
        return info["video"]
    # Sans ffmpeg : un .mp4 sans piste vidéo connue de mutagen reste de l'audio (M4A renommé)
    if p.suffix.lower() in (".mp4", ".m4v"):
        try:
            from mutagen.mp4 import MP4
            MP4(str(p))
            data = p.open("rb").read(1 << 20)
            return b"vide" in data and b"soun" in data      # piste « vide » (vidéo) déclarée
        except Exception:
            return True
    return True


def mp3_target(src: Path, out_dir: Path | None = None) -> Path:
    """Nom du MP3 à créer (à côté de la vidéo, ou dans out_dir), sans écraser un fichier."""
    src = Path(src)
    folder = Path(out_dir) if out_dir else src.parent
    dst = folder / (src.stem + ".mp3")
    k = 2
    while dst.exists():
        dst = folder / f"{src.stem} ({k}).mp3"
        k += 1
    return dst


def convert_to_mp3(src: Path, dst: Path | None = None, bitrate: int = 320, progress=None,
                   cancel: threading.Event | None = None, best: bool = False) -> Path:
    """Extrait le son (vidéo ou audio) en MP3. progress(fraction 0..1) est appelé pendant la conversion.
    Les infos (titre, artiste…) du fichier d'origine sont recopiées. `best` : l'encodeur prend son temps."""
    exe = ffmpeg_exe()
    if not exe:
        raise RuntimeError(why_unavailable())
    src = Path(src)
    dst = Path(dst) if dst else mp3_target(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    total = probe(src).get("duration") or 0.0
    tmp = dst.with_name(dst.stem + ".part.mp3")
    cmd = [exe, "-hide_banner", "-nostdin", "-y", "-i", str(src), "-map", "0:a:0", "-vn", "-sn", "-dn",
           "-map_metadata", "0", "-c:a", "libmp3lame", "-b:a", f"{int(bitrate)}k", *(["-compression_level", "2"] if best else []), "-ar", "44100",
           "-id3v2_version", "3", "-write_xing", "1", "-progress", "pipe:1", "-nostats", str(tmp)]
    low = {"creationflags": 0x08000000 | 0x4000} if best and _NOWINDOW else _NOWINDOW           # (un gros lot laisse la priorité au son qui joue)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **low)
    err_lines: list[str] = []

    def read_err():
        for line in proc.stderr:
            err_lines.append(line.decode("utf-8", "replace").rstrip())
            del err_lines[:-30]
    th = threading.Thread(target=read_err, daemon=True)
    th.start()
    try:
        for raw in proc.stdout:
            if cancel is not None and cancel.is_set():
                proc.kill()
                break
            line = raw.decode("ascii", "replace").strip()
            if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                try:
                    us = int(line.split("=", 1)[1])
                except ValueError:
                    continue
                if total and progress:
                    progress(min(0.99, us / 1e6 / total))
        proc.wait(timeout=3600)
    finally:
        th.join(timeout=2)
        if not th.is_alive():                                 # (un gros lot : pas des centaines de tuyaux laissés ouverts)
            proc.stdout.close()
            proc.stderr.close()
    if cancel is not None and cancel.is_set():
        tmp.unlink(missing_ok=True)
        raise RuntimeError("conversion annulée")
    if proc.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 1024:
        tmp.unlink(missing_ok=True)
        detail = next((l for l in reversed(err_lines) if l.strip()), "erreur inconnue")
        if "matches no streams" in detail or "does not contain any stream" in detail:
            detail = "ce fichier ne contient pas de son"
        raise RuntimeError(f"conversion impossible : {detail}")
    tmp.replace(dst)
    if progress:
        progress(1.0)
    return dst
