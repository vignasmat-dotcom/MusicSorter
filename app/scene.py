"""Scène : l'enregistrement de ce qui sort des platines, et l'historique de tes sets."""
from __future__ import annotations

import shutil
import threading
import time
from collections import Counter
from pathlib import Path

from core import sets, waves
from core.config import data_dir
from core.errlog import log_error
from core.marks import key_of
from core.textutil import safe_component


class Scene:
    def _setup_scene(self) -> None:
        self._tape: sets.Tape | None = None
        self._tape_lock = threading.RLock()

    # ==================================================================================
    # Enregistrer
    # ==================================================================================
    def api_rec_start(self, rate: int) -> dict:
        from .studio import UserError
        with self._tape_lock:
            if self._tape is not None:                                     # la page a été relancée en plein enregistrement
                self._keep_tape(self._tape)
            try:
                if shutil.disk_usage(data_dir()).free < 400_000_000:
                    raise UserError("Il ne reste presque plus de place sur ton disque : libère un peu d'espace pour enregistrer.")
            except OSError:
                pass
            try:
                self._tape = sets.Tape(rate)
            except (sets.NoTape, OSError) as e:
                raise UserError(f"Je ne peux pas enregistrer : {e}") from e
            return {"id": self._tape.id}

    def rec_feed(self, id: str, n: int, raw: bytes, t: float = 0.0) -> bool:                  # noqa: A002
        """Un paquet de son venu des platines. Faux : l'enregistrement est arrêté (disque plein, ou déjà fini)."""
        tape = self._tape
        if tape is None or tape.id != id:
            return False
        tape.feed(n, raw, t)
        return not tape.broken

    def api_rec_stop(self, id: str, drop: bool = False) -> dict:                              # noqa: A002
        from .studio import UserError
        with self._tape_lock:
            tape = self._tape
            if tape is None or tape.id != id:
                raise UserError("Cet enregistrement est déjà fini.")
            self._tape = None
            if drop:
                tape.drop()
                return {}
            x = self._keep_tape(tape)
            if x is None:
                raise UserError("Aucun son n'est sorti des platines : rien à garder.")
            return {**self._set_full(x), "rec": tape.id}

    def _keep_tape(self, tape: sets.Tape) -> dict | None:
        """Ferme un enregistrement, le range, et l'attache à son set."""
        if self._tape is tape:
            self._tape = None
        sec = tape.close()
        if sec < 3:
            tape.drop()
            return None
        waves.save("mix-" + tape.id, tape.cols.wave())
        return self._file_mix(tape.id, tape.file, tape.t, sec, tape.note)

    def _file_mix(self, id: str, src: Path, t: float, sec: float, note: Path) -> dict:        # noqa: A002
        f = sets.put_away(src, sets.places(self.s.dest_dir), time.strftime("Mix %Y-%m-%d %Hh%M", time.localtime(t)))
        store = sets.get()
        with sets._lock:
            x = store.at(t)
            r = {"id": id, "f": str(f), "t": round(t, 1), "d": round(sec, 1)}
            x["recs"] = [y for y in x.get("recs") or [] if y["id"] != id] + [r]
            x["t"], x["u"] = min(x["t"], r["t"]), max(x["u"], round(t + sec, 1))
            store.save()
        sets.stamp(x, r, x.get("name") or "")
        note.unlink(missing_ok=True)
        self.emit("sets")
        return x

    def rescue_tapes(self) -> None:
        """Au démarrage : les mix coupés par une panne de courant sont remis d'aplomb et rangés."""
        try:
            for d in sets.left_over():
                if self._tape is not None and self._tape.file == d["file"]:
                    continue
                x = self._file_mix(d["file"].stem, d["file"], d["t"], d["d"], d["note"])
                self.toast(f"Ton mix s'était arrêté en route : je l'ai récupéré ({sets.clock(d['d'])}). Il est dans « Mes sets ».", "ok", goto={"page": "outils", "arg": {"view": "sets", "id": x["id"]}})
        except Exception as e:                                                                # noqa: BLE001
            log_error("Enregistrement à récupérer", e)

    def _close_scene(self) -> None:
        with self._tape_lock:
            if self._tape is not None:
                self._keep_tape(self._tape)

    # ==================================================================================
    # Tes sets
    # ==================================================================================
    def _set_finder(self):
        """(morceau d'un set) -> ton fichier d'aujourd'hui, même renommé ou rangé ailleurs."""
        every = [t for t in self.tracks + self.lib if not t.is_video]         # (le même dans les deux : celui de la bibliothèque)
        by_path = {str(t.path): t for t in every}
        by_key: dict = {}

        def find(i: dict):
            t = by_path.get(i.get("p") or "")
            if t is not None and key_of(t.artist, t.title) == i["k"]:
                return t
            if not by_key:
                for y in every:
                    by_key[key_of(y.artist, y.title)] = y
            return by_key.get(i["k"]) or t
        return find

    def _set_brief(self, x: dict, find) -> dict:
        items = x["items"]
        bpm = sorted(i["bpm"] for i in items if i.get("bpm"))
        mine = [t for t in (find(i) for i in items) if t is not None]
        return {"id": x["id"], "title": x.get("name") or "", "t": x["t"], "u": x["u"], "n": len(items), "bpm": [bpm[len(bpm) // 20], bpm[-1 - len(bpm) // 20]] if bpm else [],
                "styles": [g for g, _ in Counter(i["g"] for i in items if i.get("g")).most_common(3)], "covers": [t.uid for t in mine[:5]],
                "recs": [self._rec_json(x, r, False) for r in x.get("recs") or []]}

    def _rec_json(self, x: dict, r: dict, full: bool = True) -> dict:
        f = Path(r["f"])
        try:
            size = f.stat().st_size
        except OSError:
            size = 0
        out = {"id": r["id"], "file": f.stem, "path": str(f), "t": r["t"], "d": r["d"], "size": size, "n": 0}
        rows = sets.heard_in(x, r)
        out["n"] = len(rows)
        if full:
            out["rows"] = [{"at": round(s, 1), "i": x["items"].index(i)} for s, i in rows]
        return out

    def _set_full(self, x: dict) -> dict:
        find = self._set_finder()
        items = []
        for i in x["items"]:
            t = find(i)
            items.append({"uid": t.uid if t is not None else 0, "title": i["b"], "artist": i["a"], "t": i["t"], "e": i["e"], "s": i["s"], "bpm": i.get("bpm") or 0, "cam": i.get("cam") or "", "g": i.get("g") or ""})
        return {**self._set_brief(x, find), "items": items, "recs": [self._rec_json(x, r) for r in x.get("recs") or []]}

    def api_sets(self) -> dict:
        find, store = self._set_finder(), sets.get()
        keep = [x for x in reversed(store.items) if len(x["items"]) > 1 or x.get("recs")]
        most = Counter(i["k"] for x in keep for i in {y["k"]: y for y in x["items"]}.values())
        top = most.most_common(1)[0] if most else ("", 0)
        fav = next((i for x in keep for i in x["items"] if i["k"] == top[0]), None) if top[1] > 1 else None
        t = find(fav) if fav else None
        return {"items": [self._set_brief(x, find) for x in keep], "fav": {"uid": t.uid if t is not None else 0, "title": fav["b"], "artist": fav["a"], "n": top[1]} if fav else None}

    def _set(self, id: str) -> dict:                                                          # noqa: A002
        from .studio import UserError
        x = sets.get().get(id)
        if x is None:
            raise UserError("Ce set n'est plus là.")
        return x

    def api_sets_one(self, id: str) -> dict:                                                  # noqa: A002
        return self._set_full(self._set(id))

    def api_sets_note(self, items: list) -> dict:
        """Ce que les platines viennent de passer : [[uid, début, fin, secondes]…]."""
        x = None
        for uid, t, e, s in items or []:
            y = self.by_uid.get(int(uid))
            if y is None or not (y.title or y.path):
                continue
            x = sets.get().note(float(t), float(e), float(s), y.artist or "", y.title or Path(y.path).stem, p=str(y.path), bpm=round(y.bpm or 0, 1), cam=y.camelot or "", g=y.genre or "")
        if x is not None:
            self.emit("sets")
        return {"id": x["id"] if x else ""}

    def api_sets_now(self) -> dict:
        """Ce qui est déjà passé dans le set en cours."""
        x = sets.get().around(time.time())
        find = self._set_finder() if x else None
        return {"uids": [t.uid for t in (find(i) for i in x["items"]) if t is not None] if x else []}

    def api_sets_edit(self, id: str, name: str | None = None, drop: float | None = None) -> dict:   # noqa: A002
        """Renommer (le MP3 suit), ou enlever un morceau de la tracklist (`drop` : son heure)."""
        from .studio import UserError
        x, store = self._set(id), sets.get()
        with sets._lock:
            if drop is not None:
                x["items"] = [i for i in x["items"] if abs(i["t"] - drop) > 0.05]
            if name is not None:
                x["name"] = name.strip()[:120]
                for r in x.get("recs") or []:
                    f = Path(r["f"])
                    if not f.exists() or not safe_component(x["name"]):
                        continue
                    new = sets.free_name(f.parent, x["name"], f.suffix, but=f)
                    if new == f:
                        continue
                    try:
                        f.rename(new)
                    except OSError as e:
                        raise UserError("Windows garde ce fichier ouvert : arrête sa lecture, puis réessaie.") from e
                    try:
                        f.with_suffix(".txt").rename(new.with_suffix(".txt"))
                    except OSError:
                        pass
                    r["f"] = str(new)
            store.save()
        for r in x.get("recs") or []:
            if Path(r["f"]).exists():
                sets.stamp(x, r, x["name"])
        return self._set_full(x)

    def api_sets_delete(self, id: str, files: bool = False, rec: str = "") -> dict:           # noqa: A002
        """Oublie un set (ou un seul de ses enregistrements). `files` : efface aussi les MP3."""
        x, store = self._set(id), sets.get()
        with sets._lock:
            gone = [r for r in x.get("recs") or [] if not rec or r["id"] == rec]
            if files:
                for r in gone:
                    for f in (Path(r["f"]), Path(r["f"]).with_suffix(".txt")):
                        try:
                            f.unlink(missing_ok=True)
                        except OSError as e:
                            log_error("Mix à effacer", e)
            x["recs"] = [r for r in x.get("recs") or [] if r not in gone]
            if not rec:
                store.items.remove(x)
            store.save()
        return {}

    def _rec_of(self, id: str) -> dict | None:                                                # noqa: A002
        return next((r for x in sets.get().items for r in x.get("recs") or [] if r["id"] == id), None)

    def mix_file(self, id: str) -> Path | None:                                               # noqa: A002
        r = self._rec_of(id)
        return Path(r["f"]) if r and Path(r["f"]).is_file() else None

    def mix_wave(self, id: str) -> bytes | None:                                              # noqa: A002
        """L'onde d'un mix : notée pendant l'enregistrement, sinon relue dans le fichier."""
        raw, f = waves.load("mix-" + id), self.mix_file(id)
        if raw is None and f is not None:
            raw = sets.wave_of(f, lambda: self.closing)
            waves.save("mix-" + id, raw)
        return raw
