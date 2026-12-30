"""Le petit programme qui sépare un morceau en voix, batterie, basse et mélodie. Il tourne à part : l'annuler ou un pilote
graphique qui plante ne touchent pas l'application.

    python separateur.py '{"src": …, "out": …, "model": …, "engine": …, "kinds": […], "fmt": "flac"}'

Il écrit son avancée sur la sortie, une ligne JSON à la fois. Réseau « HT Demucs » de Meta AI (licence MIT), exporté en ONNX
par le projet Mixxx : 7,8 s de son à la fois, les morceaux de 7,8 s se chevauchent d'un quart et se fondent l'un dans l'autre."""
import json
import os
import sys
import threading
import time

SR, LONG = 44100, 343980                                     # une fenêtre : 7,8 s
HOP = LONG * 3 // 4
STEMS = ("batterie", "basse", "melodie", "voix")             # l'ordre dans lequel le réseau les rend
ALL = ("voix", "instrumental", "batterie", "basse", "melodie")


def say(**k) -> None:
    sys.stdout.write(json.dumps(k) + "\n")
    sys.stdout.flush()


def leash() -> None:
    """Si l'application se ferme, ce programme s'arrête aussi."""
    def wait():
        try:
            while sys.stdin.buffer.read(1):
                pass
        except (OSError, ValueError, AttributeError):
            pass
        os._exit(3)
    threading.Thread(target=wait, daemon=True).start()


def read(src: str):
    """Le morceau en stéréo à 44,1 kHz : tableau (2, échantillons)."""
    import numpy as np
    try:
        import soundfile as sf
        y, sr = sf.read(src, dtype="float32", always_2d=True)
        y = y.T
    except Exception:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from core.media import ffmpeg_exe
        import subprocess
        raw = subprocess.run([ffmpeg_exe(), "-v", "error", "-nostdin", "-i", src, "-vn", "-f", "f32le", "-ac", "2", "-ar", str(SR), "pipe:1"],
                             capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0).stdout
        y, sr = np.frombuffer(raw[:len(raw) // 8 * 8], "<f4").reshape(-1, 2).T, SR
    y = np.ascontiguousarray(np.repeat(y, 2, 0) if len(y) == 1 else y[:2])
    if sr != SR:                                             # (tout le morceau d'un coup, dans les fréquences : rien n'est perdu)
        n, m = y.shape[1], int(round(y.shape[1] * SR / sr))
        S = np.fft.rfft(y, axis=1)
        k = m // 2 + 1
        S = S[:, :k] if S.shape[1] >= k else np.pad(S, ((0, 0), (0, k - S.shape[1])))
        y = (np.fft.irfft(S, m, axis=1) * (m / n)).astype(np.float32)
    return y


class Net:
    """Le réseau, sur la carte graphique si elle répond juste, sinon sur le processeur."""

    def __init__(self, model: str, device: str):
        import numpy as np
        import onnxruntime as ort
        self.np, self.ort, self.model = np, ort, model
        ort.disable_telemetry_events()                       # (rien n'est envoyé à Microsoft)
        have = ort.get_available_providers()
        self.name = "carte graphique" if device != "cpu" and "DmlExecutionProvider" in have else "processeur"
        self.sess = self._open(self.name)
        if self.name == "carte graphique" and "DmlExecutionProvider" not in self.sess.get_providers():
            self.cpu()                                       # pas de carte utilisable : il est repassé tout seul au processeur

    def _open(self, name: str):
        o = self.ort.SessionOptions()
        o.log_severity_level = 3
        if name == "carte graphique":
            o.enable_mem_pattern, o.execution_mode = False, self.ort.ExecutionMode.ORT_SEQUENTIAL      # (exigé par DirectML)
            return self.ort.InferenceSession(self.model, o, providers=["DmlExecutionProvider", "CPUExecutionProvider"])
        o.enable_cpu_mem_arena = o.enable_mem_pattern = False       # aussi rapide, avec 1 Go de mémoire en moins
        return self.ort.InferenceSession(self.model, o, providers=["CPUExecutionProvider"])

    def cpu(self) -> None:
        self.sess, self.name = None, "processeur"
        self.sess = self._open(self.name)

    def run(self, x):
        return self.sess.run(None, {self.sess.get_inputs()[0].name: x[None]})[0][0]

    def warm(self, x) -> None:
        """Premier essai de la carte graphique : les quatre pistes additionnées doivent redonner le morceau, et elle doit aller
        plus vite que le processeur. Sinon, c'est lui qui travaille."""
        if self.name == "processeur":
            return
        say(device=self.name)                                # (si elle fait tout planter, l'application saura que c'est elle)
        try:
            y = self.run(x)
            gap = float(self.np.abs(y.sum(0) - x).mean()) / max(1e-6, float(self.np.abs(x).mean()))
            if self.np.isfinite(y).all() and gap < 0.5:
                t = time.time()
                self.run(x)
                took = time.time() - t
                if took < 2.5:
                    return
                self.sess = None                             # petite carte intégrée : le processeur fait peut-être mieux
                self.sess, t = self._open("processeur"), time.time()
                self.run(x)
                if time.time() - t > took:
                    self.sess = None
                    self.sess = self._open(self.name)
                    return
                self.name = "processeur"
                say(slow=True, device=self.name)
                return
        except Exception as e:                               # noqa: BLE001 (pilote trop vieux, mémoire insuffisante…)
            say(note=f"{type(e).__name__} : {str(e)[:200]}")
        self.cpu()


class Out:
    """Les fichiers de sortie, écrits au fur et à mesure."""

    def __init__(self, folder: str, names: dict, kinds: list, fmt: str):
        import soundfile as sf
        os.makedirs(folder, exist_ok=True)
        opt = {"mp3": dict(format="MP3", subtype="MPEG_LAYER_III", bitrate_mode="CONSTANT", compression_level=0.0), "wav": dict(format="WAV", subtype="PCM_16")}
        self.paths = {k: os.path.join(folder, names[k]) for k in kinds}
        self.files = {k: sf.SoundFile(p + ".part", "w", SR, 2, **opt.get(fmt, dict(format="FLAC", subtype="PCM_16"))) for k, p in self.paths.items()}

    def write(self, parts, mix) -> None:
        """`parts` : (4 pistes, 2 canaux, n), `mix` : le morceau d'origine au même endroit."""
        for k, f in self.files.items():
            y = mix - parts[3] if k == "instrumental" else parts[STEMS.index(k)]
            f.write(y.T.clip(-1, 1))

    def close(self, ok: bool) -> None:
        for k, f in self.files.items():
            f.close()
            if ok:
                os.replace(self.paths[k] + ".part", self.paths[k])
            else:
                try:
                    os.remove(self.paths[k] + ".part")
                except OSError:
                    pass


def main(a: dict) -> None:
    say(step="ouvre", pct=0)
    sys.path.insert(0, a["engine"]) if a.get("engine") else None
    if os.name == "nt" and a.get("engine"):
        for d in (a["engine"], os.path.join(a["engine"], "onnxruntime", "capi")):
            if os.path.isdir(d):
                os.add_dll_directory(d)
    import numpy as np
    mix = read(a["src"])
    n = mix.shape[1]
    if n < SR:
        raise ValueError("ce morceau est trop court")
    ref = mix.mean(0)
    mean, std = float(ref.mean()), float(ref.std()) or 1.0
    del ref
    net = Net(a["model"], a.get("device", "auto"))
    up = np.arange(1, LONG // 2 + 1, dtype=np.float32)
    w = np.concatenate([up, up[::-1]]) / (LONG // 2)
    starts = list(range(0, max(1, n - (LONG - HOP)), HOP))

    def piece(s: int):
        x = np.zeros((2, LONG), np.float32)
        e = min(n, s + LONG)
        x[:, :e - s] = (mix[:, s:e] - mean) / std
        return x
    net.warm(piece(starts[len(starts) // 2]))
    say(step="separe", pct=0, device=net.name, total=len(starts))
    out = Out(a["out"], a["names"], a["kinds"], a.get("fmt", "flac"))
    try:
        acc, tot, t0 = np.zeros((4, 2, LONG), np.float32), np.zeros(LONG, np.float32), time.time()
        for i, s in enumerate(starts):
            x = piece(s)
            y = net.run(x)
            if not np.isfinite(y).all():
                if net.name == "processeur":
                    raise ValueError("le calcul a échoué")
                net.cpu()
                say(step="separe", device=net.name)
                y = net.run(x)
            acc += y * w
            tot += w
            last = i == len(starts) - 1
            k = min(n - s, LONG) if last else HOP                    # ce qui ne changera plus
            part = acc[:, :, :k] / tot[:k] * std + mean / 4
            out.write(part, mix[:, s:s + k])
            acc = np.concatenate([acc[:, :, HOP:], np.zeros((4, 2, HOP), np.float32)], 2)
            tot = np.concatenate([tot[HOP:], np.zeros(HOP, np.float32)])
            say(pct=round((i + 1) / len(starts), 4), left=round((time.time() - t0) / (i + 1) * (len(starts) - i - 1), 1))
        out.close(True)
    except BaseException:
        out.close(False)
        raise
    say(done=True, device=net.name, seconds=round(time.time() - t0, 1), dur=round(n / SR, 3))


if __name__ == "__main__":
    leash()
    try:
        main(json.loads(sys.argv[1]))
    except BaseException as e:                               # noqa: BLE001
        say(error=f"{type(e).__name__} : {e}"[:400])
        os._exit(1)
    os._exit(0)
