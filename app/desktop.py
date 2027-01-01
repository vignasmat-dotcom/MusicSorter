"""La fenêtre de MusicSorter. Dans l'ordre : une vraie fenêtre Windows (pywebview, avec le moteur
WebView2 déjà présent dans Windows 10/11), sinon Edge ou Chrome en mode application (sans barre
d'adresse), sinon le navigateur habituel. L'interface est la même partout."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from core.config import APP_NAME, VERSION, data_dir
from core.errlog import log_error
from core.langue import say

WIN = sys.platform.startswith("win")
NO_WINDOW = {"creationflags": 0x08000000} if WIN else {}


def _geometry(name: str = "fenetre") -> dict:
    try:
        g = json.loads((data_dir() / f"{name}.json").read_text(encoding="utf-8"))
        if int(g["w"]) >= 700 and int(g["h"]) >= 500:
            return g
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


class Desktop:
    def __init__(self, studio, server):
        self.studio, self.server = studio, server
        self.window = None
        self.mini = None
        self.decks = None                                 # les platines dans leur propre fenêtre
        self._decks_full = False
        self.kind = "navigateur"
        self._proc: subprocess.Popen | None = None
        self.left = threading.Event()                     # on nous a demandé de fermer (mise à jour)
        self._full = False

    @property
    def native(self) -> bool:
        """Vraie fenêtre : les fichiers déposés donnent leur chemin complet."""
        return self.window is not None

    # ==================================================================================
    # Ouverture
    # ==================================================================================
    def run(self, prefer: str = "") -> None:
        """Ouvre la fenêtre et ne rend la main qu'à sa fermeture."""
        order = [prefer] if prefer else ["fenetre", "app", "navigateur"]
        memo = data_dir() / "fenetre-secours.txt"            # la vraie fenêtre n'a pas marché ici : Edge directement
        if not prefer and memo.exists():
            order = ["app", "fenetre", "navigateur"]
        for how in order:
            try:
                if how == "fenetre" and self._run_webview():
                    return
                if how == "app" and self._run_browser_app():
                    return
                if how == "navigateur":
                    self.kind = "navigateur"
                    webbrowser.open(self.server.url)
                    self._wait_clients(90)
                    return
            except Exception as e:
                log_error(f"Ouverture de la fenêtre ({how})", e)

    def _run_webview(self) -> bool:
        try:
            import webview
        except Exception:
            return False
        gui = None
        if WIN:
            try:                                           # net sur chaque écran (4K, 8K, plusieurs écrans)
                import ctypes
                ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            except Exception:
                pass
            try:
                from webview.platforms import winforms
                if not getattr(winforms, "is_chromium", False):
                    return False                           # WebView2 absent : mieux vaut Edge ou Chrome
                gui = "edgechromium"
            except Exception as e:
                log_error("pywebview", e)
                return False
        g = _geometry()
        opts = {"width": int(g.get("w", 1380)), "height": int(g.get("h", 880)), "min_size": (860, 580),
                "background_color": self.ground(), "text_select": True, "maximized": bool(g.get("max"))}
        if g.get("x") is not None and -50 < int(g["x"]) < 20000 and -50 < int(g.get("y", 0)) < 12000:
            opts.update(x=int(g["x"]), y=int(g["y"]))
        try:
            w = webview.create_window(APP_NAME, self.server.url, draggable=True, zoomable=False, **opts)
        except TypeError:                                  # version plus ancienne de pywebview
            w = webview.create_window(APP_NAME, self.server.url, **opts)
        self.window, self.kind = w, "fenetre"
        state = {"max": bool(g.get("max"))}

        def on_max():
            state["max"] = True

        def on_restore():
            state["max"] = False

        def on_closing():
            try:
                d = {"max": state["max"]}
                d.update({k: g[k] for k in ("w", "h", "x", "y") if k in g} if state["max"] else
                         {"w": w.width, "h": w.height, "x": w.x, "y": w.y})
                d.setdefault("w", 1380)
                d.setdefault("h", 880)
                (data_dir() / "fenetre.json").write_text(json.dumps(d), encoding="utf-8")
            except Exception:
                pass
            for other in (self.mini, self.decks):
                try:
                    if other is not None:
                        other.destroy()
                except Exception:
                    pass

        def on_loaded():
            self.theme(dark=self.studio.s.theme_mode != "light")
            try:
                from webview.dom import DOMEventHandler
                w.dom.document.events.drop += DOMEventHandler(self._on_drop, True, False)
            except Exception as e:
                log_error("Glisser-déposer", e)
        if hasattr(w.events, "before_show"):
            w.events.before_show += self._permissions
        w.events.maximized += on_max
        w.events.restored += on_restore
        w.events.closing += on_closing
        w.events.loaded += on_loaded
        kw = {"private_mode": False, "storage_path": str(data_dir() / "fenetre")}
        ok = [True]

        def watch():
            """La page ne s'affiche pas (moteur WebView2 abîmé…) : on passe à Edge tout seul."""
            t0 = time.time()
            while time.time() - t0 < 25:
                if self.server.had_client or self.window is None:
                    return
                time.sleep(0.3)
            ok[0] = False
            log_error("Fenêtre", RuntimeError("la page ne s'est pas ouverte, essai avec Edge ou Chrome"))
            try:
                (data_dir() / "fenetre-secours.txt").write_text("1", encoding="utf-8")
                w.destroy()
            except Exception:
                pass
        threading.Thread(target=watch, daemon=True).start()
        try:
            webview.start(gui=gui, icon=self._icon(), **kw) if gui else webview.start(**kw)
        except TypeError:
            webview.start(gui=gui) if gui else webview.start()
        self.window = None
        return ok[0]

    # Ce que la page a le droit de demander à Windows : les prises MIDI (contrôleurs DJ), le son lancé par un
    # contrôleur plutôt que par un clic, le nom des sorties son, que Windows cache derrière la permission du micro, et le
    # micro lui-même : il ne s'ouvre que dans « C'est quoi ce morceau ? », le temps que tu appuies. Rien n'est enregistré.
    RIGHTS = ("MidiSystemExclusiveMessages", "Autoplay", "UnknownPermission", "Microphone")

    def _permissions(self) -> None:
        """Répond à la place de WebView2 aux demandes de notre page, et d'elle seule."""
        w, origin = self.window, self.server.url.split("/?")[0].rstrip("/")
        if not WIN or w is None:
            return

        def ask(_sender, args):
            try:
                from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState as State
                if str(args.Uri).rstrip("/") == origin or str(args.Uri).startswith(origin + "/"):
                    if str(args.PermissionKind) in self.RIGHTS:
                        args.State = State.Allow
            except Exception as e:
                log_error("Autorisations", e)

        def ready(sender, args):
            if not args.IsSuccess:
                return
            sender.CoreWebView2.PermissionRequested += ask
            try:                                           # d'avance : la page n'a pas à ouvrir le micro pour lire les noms
                from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind as Kind
                from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState as State
                for k in self.RIGHTS:
                    if hasattr(Kind, k) and k != "UnknownPermission":
                        sender.CoreWebView2.Profile.SetPermissionStateAsync(getattr(Kind, k), origin, State.Allow)
            except Exception as e:
                log_error("Autorisations", e)
        try:
            w.native.browser.webview.CoreWebView2InitializationCompleted += ready
        except Exception as e:
            log_error("Autorisations", e)

    @staticmethod
    def _icon() -> str | None:
        p = Path(__file__).parent / "ui" / "icone.ico"
        return str(p) if p.exists() else None

    def _on_drop(self, e: dict) -> None:
        try:
            files = (e.get("dataTransfer") or {}).get("files") or []
            paths = [f.get("pywebviewFullPath") for f in files if f.get("pywebviewFullPath")]
            if paths:
                self.studio.emit("dropped", paths=paths)
        except Exception as ex:
            log_error("Glisser-déposer", ex)

    # ------------------------------------------------------------------ Edge / Chrome sans barre d'adresse
    @staticmethod
    def find_browser() -> str | None:
        names = []
        if WIN:
            for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
                if base:
                    names += [Path(base) / "Microsoft/Edge/Application/msedge.exe", Path(base) / "Google/Chrome/Application/chrome.exe",
                              Path(base) / "BraveSoftware/Brave-Browser/Application/brave.exe"]
            names.sort(key=lambda p: ("msedge" not in p.name, "chrome" not in p.name))
        elif sys.platform == "darwin":
            names = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                     Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
        for p in names:
            if p.exists():
                return str(p)
        for n in ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser", "chrome", "brave-browser"):
            p = shutil.which(n)
            if p:
                return p
        return None

    def _run_browser_app(self) -> bool:
        exe = self.find_browser()
        if not exe:
            return False
        g = _geometry()
        self.kind = "app"
        cmd = [exe, f"--app={self.server.url}", f"--user-data-dir={data_dir() / 'fenetre-app'}", "--no-first-run",
               "--no-default-browser-check", f"--window-size={g.get('w', 1380)},{g.get('h', 880)}", "--autoplay-policy=no-user-gesture-required",
               "--disable-features=Translate,msEdgeSidebarV2", "--disable-sync"]
        self._proc = subprocess.Popen(cmd + os.environ.get("MUSICSORTER_BROWSER_ARGS", "").split(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return self._wait_clients(40)

    def _wait_clients(self, first: float) -> bool:
        """Attend que la page s'ouvre, puis qu'elle soit fermée. False si elle ne s'ouvre jamais."""
        srv, t0 = self.server, time.time()
        while not srv.had_client:
            if self.left.is_set():
                return True
            if time.time() - t0 > first:
                return False
            time.sleep(0.2)
        while True:
            time.sleep(0.5)
            if self.left.is_set():
                return True
            if srv.clients:
                continue
            idle = time.time() - srv.last_client
            busy = bool(self.studio.jobs)                   # un rangement en cours se termine toujours
            closed = srv.bye or (self._proc is not None and self._proc.poll() is not None)
            if idle > (3600 if busy else 5 if closed else 90):   # sans au revoir : simple coupure (veille du PC…)
                return True

    # ==================================================================================
    # Boîtes de dialogue
    # ==================================================================================
    # Avant la parenthèse, Windows ne veut que des lettres, des chiffres et des espaces (dans toutes les langues).
    TYPES = {"image": ("Images (*.jpg;*.jpeg;*.png;*.webp;*.bmp)", "Tous les fichiers (*.*)"),
             "xml": ("Collection rekordbox (*.xml)", "Tous les fichiers (*.*)"),
             "csv": ("Tableau CSV (*.csv)",), "mp3": ("Mix MP3 (*.mp3)", "Mix WAV (*.wav)"), "m3u8": ("Playlist (*.m3u8)",),
             "videos": ("Vidéos (*.mp4;*.mkv;*.mov;*.avi;*.webm;*.m4v)", "Tous les fichiers (*.*)"),
             "mix": ("Mix ou vidéo (*.mp3;*.wav;*.flac;*.m4a;*.aif;*.aiff;*.ogg;*.opus;*.wma;*.mp4;*.mov;*.mkv;*.webm;*.m4v;*.3gp)", "Tous les fichiers (*.*)"),
             "maj": ("Mise à jour de MusicSorter (*.msmaj)",),
             "json": ("Fichier de WiZ (*.json;*.txt)", "Tous les fichiers (*.*)"),
             "liste": ("Playlist (*.csv;*.txt;*.tsv;*.m3u;*.m3u8)", "Tous les fichiers (*.*)"),
             "files": ("Musique (*.mp3;*.flac;*.wav;*.aif;*.aiff;*.m4a;*.ogg;*.opus)", "Tous les fichiers (*.*)")}

    def types(self, kind: str) -> tuple[str, ...]:
        """Les sortes de fichiers proposées, dans la langue de l'interface."""
        return tuple(say(t, self.studio.s.lang) for t in self.TYPES.get(kind, ("Tous les fichiers (*.*)",)))

    def pick(self, kind: str, title: str = "", initial: str = "", name: str = "") -> list[str]:
        save = kind in ("csv", "mp3", "m3u8")
        start = initial if initial and Path(initial).is_dir() else (str(Path(initial).parent) if initial else "")
        if self.window is not None:
            import webview
            D = getattr(webview, "FileDialog", None)
            kinds = {"folder": D.FOLDER if D else webview.FOLDER_DIALOG, "save": D.SAVE if D else webview.SAVE_DIALOG,
                     "open": D.OPEN if D else webview.OPEN_DIALOG}
            if kind == "folder":
                r = self.window.create_file_dialog(kinds["folder"], directory=start)
            elif save:
                r = self.window.create_file_dialog(kinds["save"], directory=start, save_filename=name, file_types=self.types(kind))
            else:
                r = self.window.create_file_dialog(kinds["open"], directory=start, allow_multiple=kind in ("files", "videos"),
                                                   file_types=self.types(kind))
            return [r] if isinstance(r, str) else list(r or [])
        return self._pick_tk(kind, title, start, name, save)

    def _pick_tk(self, kind: str, title: str, start: str, name: str, save: bool) -> list[str]:
        """Boîte de dialogue de Windows ouverte par un petit programme à part (mode Edge/Chrome)."""
        code = ("import sys, json, tkinter as tk\nfrom tkinter import filedialog as F\n"
                "k, title, start, name, save, types = json.loads(sys.argv[1])\n"
                "try:\n import ctypes; ctypes.windll.shcore.SetProcessDpiAwareness(1)\nexcept Exception: pass\n"
                "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True); r.update()\n"
                "o = dict(parent=r, initialdir=start or None, title=title or None)\n"
                "ft = [(a, b) for a, b in types]\n"
                "x = F.askdirectory(**o) if k == 'folder' else F.asksaveasfilename(initialfile=name, filetypes=ft, defaultextension='.' + k, **o) if save "
                "else F.askopenfilenames(filetypes=ft, **o)\n"
                "sys.stdout.buffer.write(json.dumps([x] if isinstance(x, str) else list(x)).encode('utf-8'))\n")
        types = [(t.split(" (")[0], t.split("(")[1].rstrip(")").replace(";", " ")) for t in self.types(kind)]
        exe = Path(os.environ.get("MUSICSORTER_PYTHON") or sys.executable)      # python.exe plutôt que pythonw.exe : il sait répondre
        if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
            exe = exe.with_name("python.exe")
        try:
            out = subprocess.run([str(exe), "-c", code, json.dumps([kind, title, start, name, save, types])], capture_output=True, timeout=900, **NO_WINDOW)
            return [p for p in json.loads(out.stdout or b"[]") if p]
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            log_error("Boîte de dialogue", e)
            return []

    # ==================================================================================
    # Fenêtre
    # ==================================================================================
    def focus(self) -> None:
        w = self.window
        if w is None:
            return
        try:
            w.restore()
            w.show()
            w.on_top = True
            time.sleep(0.1)
            w.on_top = False
        except Exception:
            pass

    def quit(self) -> None:
        """Ferme la fenêtre pour de bon (redémarrage, nouvel installateur)."""
        self.left.set()
        w = self.window
        if w is not None:
            try:
                w.destroy()
            except Exception as e:
                log_error("Fermeture de la fenêtre", e)
        if self._proc is not None:
            try:
                self._proc.terminate()
            except OSError:
                pass

    # Le fond de chaque ambiance (mêmes valeurs que dans app/ui/js/themes.js) : la fenêtre s'ouvre déjà dans la bonne couleur
    GROUND = {"studio": "#191b1e", "nuit": "#030817", "neon": "#06020f", "vinyle": "#0e0a07", "rouge": "#080102"}

    def ground(self) -> str:
        s = self.studio.s
        return "#e8ebee" if s.theme_mode == "light" else self.GROUND.get(s.skin, "#000000")

    def theme(self, dark: bool, bg: str = "") -> None:
        """Barre de titre assortie à l'interface (Windows 11)."""
        if not WIN or self.window is None:
            return
        for w in (self.window, self.decks):
            if w is not None:
                self._bar(w, dark, bg)

    def _bar(self, w, dark: bool, bg: str = "") -> None:
        bg = bg if re.fullmatch(r"#[0-9a-fA-F]{6}", bg or "") else self.ground()
        colour = int(bg[5:7] + bg[3:5] + bg[1:3], 16)                       # Windows range les couleurs à l'envers : bleu, vert, rouge
        try:
            import ctypes
            hwnd = int(w.native.Handle.ToInt64())
            dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
            for attr, value in ((20, int(dark)), (35, colour), (36, 0x00F7F4F1 if dark else 0x001A1511)):
                v = ctypes.c_int(value)
                dwm(ctypes.c_void_p(hwnd), attr, ctypes.byref(v), 4)
        except Exception:
            pass

    def fullscreen(self, on: bool) -> bool:
        """Plein écran de la vraie fenêtre. False : la page s'en occupe elle-même (Edge, Chrome)."""
        w = self.window
        if w is None:
            return False
        if on != self._full:
            try:
                w.toggle_fullscreen()
                self._full = on
            except Exception as e:
                log_error("Plein écran", e)
        return True

    def decks_window(self, action: str) -> bool:
        """Les platines dans leur propre fenêtre, sur le deuxième écran s'il y en a un. False : la page l'ouvre elle-même."""
        if self.window is None:
            return False
        d = self.decks
        if action == "platines-fin":
            if d is not None:
                d.destroy()
            return True
        if action == "platines-plein":
            if d is not None:
                d.toggle_fullscreen()
                self._decks_full = not self._decks_full
            return True
        if d is not None:                                  # déjà ouverte : on la met devant
            try:
                d.restore()
                d.show()
            except Exception:
                pass
            return True
        import webview
        g = _geometry("fenetre-platines")
        place = {"width": int(g.get("w", 1320)), "height": int(g.get("h", 820))}
        if g.get("x") is not None and -8000 < int(g["x"]) < 20000 and -8000 < int(g.get("y", 0)) < 12000 and self._visible(int(g["x"]), int(g["y"])):
            place.update(x=int(g["x"]), y=int(g["y"]))
        else:
            place.update(self._second_screen(place["width"], place["height"]))
        w = webview.create_window(f"{say('Platines', self.studio.s.lang)} - {APP_NAME}", self.server.url + "&vue=platines", min_size=(760, 520), background_color=self.ground(),
                                  zoomable=False, **place)
        self.decks, self._decks_full = w, False

        def closing():
            try:
                if not self._decks_full:
                    (data_dir() / "fenetre-platines.json").write_text(json.dumps({"w": w.width, "h": w.height, "x": w.x, "y": w.y}), encoding="utf-8")
            except Exception:
                pass

        def closed():
            self.decks = None
            self.studio.emit("relay", msg={"to": "main", "k": "bye"})

        def loaded():
            self._bar(w, self.studio.s.theme_mode != "light")
        w.events.closing += closing
        w.events.closed += closed
        w.events.loaded += loaded
        return True

    @staticmethod
    def _screens() -> list:
        try:
            import webview
            return list(webview.screens)
        except Exception:
            return []

    def _visible(self, x: int, y: int) -> bool:
        """L'endroit retenu existe encore ? (le deuxième écran a pu être débranché)"""
        L = self._screens()
        return not L or any(s.x - 40 <= x < s.x + s.width - 80 and s.y - 40 <= y < s.y + s.height - 80 for s in L)

    def _second_screen(self, w: int, h: int) -> dict:
        here = self.window
        try:
            for s in self._screens():
                if not (s.x <= here.x + 60 < s.x + s.width and s.y <= here.y + 60 < s.y + s.height):
                    return {"x": s.x + max(0, (s.width - w) // 2), "y": s.y + max(0, (s.height - h) // 3), "width": min(w, s.width), "height": min(h, s.height - 60)}
        except Exception:
            pass
        return {}

    def toggle_mini(self) -> bool:
        """Mini-lecteur toujours visible. False si l'interface doit l'ouvrir elle-même."""
        if self.window is None:
            return False
        import webview
        if self.mini is not None:
            try:
                self.mini.destroy()
            except Exception:
                pass
            self.mini = None
            return True
        kw = {"width": 460, "height": 132, "resizable": False, "frameless": True, "easy_drag": True, "on_top": True,
              "background_color": "#0a0b0d" if self.studio.s.theme_mode != "light" else "#f4f6f8"}
        m = webview.create_window(f"{APP_NAME} mini", self.server.url + "&mini=1", **kw)
        self.mini = m

        def closed():
            self.mini = None
        m.events.closed += closed
        return True


# ======================================================================================
# Lancement
# ======================================================================================
def _instance() -> dict | None:
    """Le MusicSorter déjà ouvert, s'il répond."""
    import urllib.request
    try:
        d = json.loads((data_dir() / "instance.json").read_text(encoding="utf-8"))
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with op.open(f"http://127.0.0.1:{int(d['port'])}/ping", timeout=0.6) as r:
            return d if r.read() == b"MusicSorter" else None
    except Exception:
        return None


def _tell(d: dict, name: str, **args) -> bool:
    import urllib.request
    try:
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(f"http://127.0.0.1:{int(d['port'])}/api/{name}", data=json.dumps(args).encode("utf-8"),
                                     headers={"X-Token": d["token"], "Content-Type": "application/json"})
        with op.open(req, timeout=3) as r:
            return bool(json.loads(r.read()).get("ok"))
    except Exception:
        return False


def already_running(open_file: str = "") -> bool:
    """Une fenêtre est déjà ouverte : on la met devant au lieu d'en ouvrir une seconde."""
    here = os.environ.get("MUSICSORTER_RACINE", "")
    while True:
        d = _instance()
        if d is None:
            return False
        if here and "root" not in d:                         # l'ancienne version (en dossier) : elle ne connaît pas l'installée
            import ctypes
            if ctypes.windll.user32.MessageBoxW(None, "Ton ancien MusicSorter (celui en dossier) est encore ouvert.\n\nFerme sa fenêtre, puis clique sur OK.",
                                                APP_NAME, 0x10041) != 1:
                return True
            time.sleep(1)
            continue
        if open_file:
            _tell(d, "update.open", path=open_file)
        return _tell(d, "focus")


def ask_quit(wait: float = 35) -> int:
    """« --quitter » : ferme proprement le MusicSorter ouvert (utilisé par l'installateur)."""
    d = _instance()
    if d is None or not _tell(d, "quit"):
        return 0
    end = time.monotonic() + wait
    while time.monotonic() < end and (_instance() is not None or (data_dir() / "instance.json").exists()):
        time.sleep(0.2)
    return 0


def main(prefer: str = "", port: int = 0, open_file: str = "") -> int:
    if already_running(open_file):
        return 0
    from .server import serve
    from .studio import Studio
    studio = Studio()
    studio._waking.clear()                                 # (la page attend que ton dernier travail soit rouvert)
    server = serve(studio, port)
    desk = Desktop(studio, server)
    studio.desktop = desk
    inst = data_dir() / "instance.json"
    try:
        inst.write_text(json.dumps({"port": server.port, "token": server.token, "pid": os.getpid(), "version": VERSION,
                                    "root": os.environ.get("MUSICSORTER_RACINE", "")}), encoding="utf-8")
    except OSError:
        pass

    def warm():
        studio.wake()
        studio.load_library()
        studio.catch_up()
        studio.rescue_tapes()
        studio.watch_disks()
        studio.watch_backup()
        time.sleep(4)
        studio.housekeeping()
        if studio.s.sync_dir:
            try:
                studio.api_sync()
            except Exception as e:
                log_error("Synchro au démarrage", e)
        if studio.s.news_auto:
            if studio.lib:
                try:
                    studio.api_news_check()
                except Exception:
                    pass
            studio.start_news()
    threading.Thread(target=warm, daemon=True).start()

    def settled():
        """Dès que la page s'est affichée : cette version marche. Puis les mises à jour."""
        while not server.had_client and not studio.closing:
            time.sleep(0.3)
        if studio.closing:
            return
        from core import majour
        majour.confirm()
        if open_file:
            time.sleep(1.5)                                # (la page finit de s'afficher)
            studio.api_update_open(open_file)
        studio.watch_updates()
    threading.Thread(target=settled, daemon=True).start()
    if prefer == "serveur":                                # sans fenêtre (essais, autre appareil du même PC)
        print(server.url, flush=True)
        try:
            desk.left.wait()
        except KeyboardInterrupt:
            pass
    else:
        desk.run(prefer)
    studio.close()
    try:
        inst.unlink()
    except OSError:
        pass
    server.shutdown()
    return 0
