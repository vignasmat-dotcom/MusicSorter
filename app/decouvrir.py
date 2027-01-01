"""Découvrir : ce qui ressemble à un morceau, les classements par style et les labels que tu suis."""
from __future__ import annotations

import json
import threading
import time
from collections import Counter
from functools import lru_cache
from pathlib import Path

from core import artists as A, classements, labels, listes, oreille, voisins
from core.errlog import log_error
from core.genres import norm_genre
from core.library import Library
from core.model import ST_ERROR
from core.pipeline import learn_ear


@lru_cache(maxsize=1)
def _known_labels() -> dict[str, list[str]]:
    """Les labels connus de chaque style, avec leur vrai nom."""
    try:
        d = json.loads((Path(voisins.__file__).parent / "connaissances.json").read_text(encoding="utf-8")).get("labels") or {}
    except (OSError, ValueError):
        return {}
    out = {}
    for style, names in d.items():
        seen, L = set(), []
        for n in (x.strip() for x in str(names).split(";")):
            k = labels.key(n)
            if k and k not in seen:
                seen.add(k)
                L.append(n)
        short = {"".join(w[0] for w in labels.key(n).split()) for n in L if " " in labels.key(n)}
        out[style] = [n for n in L if labels.key(n) not in short]              # (« ASOT » et « A State Of Trance » : une fois suffit)
    return out


class Decouvrir:
    def _setup_find(self) -> None:
        self._labels: labels.Labels | None = None
        self._labels_next: list[str] = []
        self._find_lock = threading.Lock()

    def label_news(self) -> labels.Labels:
        with self._find_lock:
            if self._labels is None:
                self._labels = labels.Labels(self.http())
            return self._labels

    def _have(self):
        """(artiste, titre) -> tu as déjà ce titre, dans n'importe quelle version ?"""
        ix = listes.Index(self._mine())
        return lambda a, t: ix.find({"a": a, "t": t})[0] != "non"

    def _top_styles(self) -> list[tuple[str, int]]:
        """Tes styles, des plus présents aux moins présents."""
        c = Counter(t.genre for t in self._mine() if t.genre and t.genre != self.s.unknown_genre and not self.mapper.is_generic(t.genre))
        return c.most_common()

    # ==================================================================================
    # Dans le même genre
    # ==================================================================================
    def _alike(self, t) -> dict:
        """Ceux de ta musique qui lui ressemblent, et combien n'ont pas encore été écoutés (rangés par une ancienne version)."""
        home = voisins.at_home(t, [x for x in self._mine() if x.status != ST_ERROR])
        return {"home": [{"uid": u, "near": n} for u, n in home], "heard": voisins.face(t.ear) is not None, "less": len(self._deaf(True)) if oreille.available() else 0}

    def api_voisins_home(self, uid: int) -> dict:
        return self._alike(self.get(uid))

    def api_voisins(self, uid: int) -> dict:
        """Ceux de ta musique qui lui ressemblent, tout de suite ; ceux que tu n'as pas arrivent ensuite, au fur et à mesure."""
        t = self.get(uid)
        if oreille.available() and learn_ear(t) and t in self.lib:
            with self.lock:
                Library(Path(self.s.dest_dir)).update(t.path, ear=t.ear)
        lib = [x for x in self._mine() if x.status != ST_ERROR]
        on = bool(self.s.online_lookup and t.artist and t.title)
        self._learn_sound(every=True)                                          # le reste de ta musique s'écoute derrière : la liste se complète
        if on:
            self.cancel("voisins", 3)
            self.seeker.deezer.http.wake()

            def job(job):
                last = [0.0]

                def tell(i, n, items):
                    if items is not None and (time.time() - last[0] > 0.4 or i == n):
                        last[0] = time.time()
                        self.emit("voisins", uid=uid, i=i, n=n, items=items[:40])
                    elif items is None and time.time() - last[0] > 0.4:
                        self.emit("voisins", uid=uid, i=i, n=n)
                style = t.genre if t.genre and not self.mapper.is_generic(t.genre) else ""
                try:
                    chart = self._chart(style, job.stop)["items"] if style else []
                except ConnectionError:
                    chart = []
                try:
                    items = voisins.search(t, self.seeker.deezer, lib, chart, self._have(), job.stop, tell)
                except ConnectionError as e:
                    self.emit("voisins", uid=uid, done=True, why=str(e))
                    return ""
                if not job.stop.is_set():
                    self.emit("voisins", uid=uid, items=items, done=True)
                return ""
            self.start("voisins", "Dans le même genre", job, silent=True)
        return {"title": t.title, "artist": t.artist, "online": on, **self._alike(t)}

    def api_voisins_stop(self) -> dict:
        self.cancel("voisins")
        return {}

    # ==================================================================================
    # Classements par style
    # ==================================================================================
    def _chart(self, style: str, stop=None, again: bool = False, tell=lambda i, n: None) -> dict:
        x = classements.load().get(style)
        if classements.fresh(x) and not again:
            return x
        m = self.mapper
        own = {norm_genre(w) for w in [style, *m.also.get(style, [])]}
        others = [w for s in m.canonical_names if s != style for w in {norm_genre(s), *map(norm_genre, m.also.get(s, []))} if w and w not in own]
        try:
            items = classements.build(style, classements.words(style, m.also), others, self.seeker.deezer, self.s.itunes_country or "", stop, tell)
        except ConnectionError:
            if x:
                return x                                                       # celui d'avant vaut mieux que rien
            raise
        if stop is not None and stop.is_set():
            return x or {"t": 0, "items": [], "was": {}}
        return classements.keep(style, items) if items or not x else x

    def _chart_json(self, style: str, x: dict) -> dict:
        ix, mv, rows = listes.Index(self._mine()), classements.moves(x), []
        for i, e in enumerate(x["items"]):
            st, ts = ix.find({"a": e["a"], "t": e["t"], "d": e["d"]})
            rows.append({"title": e["t"], "artist": e["a"], "dur": e["d"], "cover": e["c"], "preview": e["p"], "link": e["l"], "n": e.get("n") or 1, "st": st, "uids": [t.uid for t in ts[:3]],
                         "move": mv[i] if mv else 0, "new": bool(mv) and mv[i] is None})
        return {"style": style, "t": x.get("t") or 0, "items": rows}

    def api_charts(self) -> dict:
        d = classements.load()
        return {"mine": [{"style": s, "n": n} for s, n in self._top_styles()[:10]], "seen": sorted(d, key=lambda k: -float(d[k].get("t") or 0))[:12]}

    def api_chart(self, style: str, again: bool = False) -> dict:
        """Le classement d'un style. S'il est à refaire, l'ancien est montré en attendant (événement « chart » quand c'est prêt)."""
        from .studio import UserError
        if style not in self.mapper.canonical_names:
            raise UserError("Ce style n'existe pas.")
        x = classements.load().get(style)
        if classements.fresh(x) and not again:
            return self._chart_json(style, x)
        self.cancel("classement", 3)
        self.seeker.deezer.http.wake()

        def job(job):
            try:
                y = self._chart(style, job.stop, again, lambda i, n: self.progress(job, i, n))
            except ConnectionError as e:
                self.emit("chart", style=style, why=str(e))
                return ""
            if not job.stop.is_set():
                self.emit("chart", chart=self._chart_json(style, y), style=style)
            return ""
        self.start("classement", f"Classement {style}", job, silent=True)
        return {**(self._chart_json(style, x) if x else {"style": style, "t": 0, "items": []}), "busy": True}

    # ==================================================================================
    # Les labels que tu suis
    # ==================================================================================
    def _crew_of(self, name: str) -> list[str]:
        """Les artistes de ta bibliothèque sortis sur ce label."""
        c = Counter(n for t in self.lib if t.label and labels.same(name, t.label) for n in A.split(t.artist or "")[:2])
        return [n for n, _ in c.most_common(25)]

    def _label_ideas(self) -> list[dict]:
        """Ce que tu pourrais suivre : les labels de ta bibliothèque, puis ceux qui comptent dans tes styles."""
        on = {labels.key(n) for n in self.s.follow_labels}
        out = [{"name": x["name"], "n": x["n"]} for x in labels.of_library([{"label": t.label} for t in self._mine()]) if labels.key(x["name"]) not in on]
        have = on | {labels.key(x["name"]) for x in out}
        for style, _n in self._top_styles()[:6]:
            for n in [x for x in _known_labels().get(style, []) if labels.key(x) not in have][:5]:
                have.add(labels.key(n))
                out.append({"name": n, "n": 0, "style": style})
        return out

    def api_follow(self, days: int = 0) -> dict:
        f = list(self.s.follow_labels)
        return {"follow": f, "items": self.label_news().items(f, int(days or self.s.news_days)), "last": self.label_news().last(f), "ideas": self._label_ideas()[:60]}

    def api_follow_label(self, name: str, on: bool = True) -> dict:
        from .studio import UserError
        name = " ".join(str(name or "").split())[:60]
        k = labels.key(name)
        if not k:
            raise UserError("Écris le nom du label.")
        f = [x for x in self.s.follow_labels if labels.key(x) != k]
        if on:
            if len(f) >= labels.MOST:
                raise UserError(f"Tu suis déjà {labels.MOST} labels : enlèves-en un d'abord.")
            f.append(name)
        self.s.follow_labels = f
        self.s.save()
        self.emit("settings", settings=self.settings_json())
        if on and self.s.online_lookup:
            self._look_labels([name], False)
        return self.api_follow()

    def _look_labels(self, names: list[str], force: bool, quiet: bool = False) -> None:
        """`quiet` : personne n'a cliqué. On ne dit rien s'il n'y a pas d'internet, ni s'il n'y a rien de neuf."""
        if "labels" in self.jobs:                                              # le nouveau attend son tour, sans déranger
            self._labels_next = list(dict.fromkeys([*self._labels_next, *names]))
            return
        L, days = self.label_news(), int(self.s.news_days)
        if not quiet:
            L.http.wake()

        def job(job):
            from .studio import UserError
            had, todo, seen, hard = {x["id"] for x in L.items(names, days)}, names, list(names), force
            while todo and not job.stop.is_set():
                try:
                    L.check(todo, self._crew_of, job.stop, lambda i, n: self.progress(job, i, n), hard, lambda: self.emit("follow"))
                except ConnectionError as e:
                    if quiet:
                        return ""
                    raise UserError(str(e)) from e
                self.emit("follow")
                todo, self._labels_next, hard = self._labels_next, [], False
                seen += todo
            new = sum(1 for x in L.items(seen, days) if x["id"] not in had and not x["avenir"])
            return f"{new} sortie(s) chez tes labels" if new else "Rien de neuf chez tes labels." if force and not job.stop.is_set() else ""
        self.start("labels", "Sorties de tes labels", job)

    def api_follow_check(self, force: bool = True, quiet: bool = False) -> dict:
        from .studio import UserError
        if not self.s.follow_labels:
            raise UserError("Suis d'abord un label.")
        self._look_labels(list(self.s.follow_labels), bool(force), bool(quiet))
        return {}

    def api_follow_seen(self, ids: list) -> dict:
        self.label_news().seen(ids)
        return {}

    def start_news(self) -> None:
        """Au démarrage, si « Chercher les nouveautés à l'ouverture » est coché : les labels que tu suis."""
        try:
            if self.s.follow_labels:
                self._look_labels(list(self.s.follow_labels), False, True)
        except Exception as e:                                                                     # noqa: BLE001
            log_error("Labels au démarrage", e)
