"""Qui joue près de chez toi : les demandes de la page."""
from __future__ import annotations

from collections import Counter

from core import artists as A, concerts, news


class Sorties:
    _agenda = None

    def agenda(self) -> concerts.Agenda:
        if self._agenda is None:
            self._agenda = concerts.Agenda(self.http())
        return self._agenda

    def _town(self) -> list:
        t = self.s.concert_town
        return t if isinstance(t, list) and len(t) == 5 else []

    def _my_artists(self) -> list[tuple[str, int]]:
        """Tes artistes, avec le nombre de morceaux que tu as de chacun."""
        rows = self.rows() or [{"artist": t.artist} for t in self.tracks if t.artist]
        have = Counter(k for r in rows for k in {A.key(n) for n in A.split(r.get("artist") or "")})
        return [(n, have[A.key(n)]) for n, _w in news.library_artists(rows, 400) if have[A.key(n)]]

    def api_concerts(self) -> dict:
        town = self._town()
        return {"town": town, "km": self.s.concert_km, "key": bool(self.s.ticketmaster_key), "artists": [n for n, _ in self._my_artists()[:12]], **self.agenda().cached(town, self.s.concert_km)}

    def api_concerts_towns(self, q: str) -> dict:
        from .studio import UserError
        self.http().wake()
        try:
            return {"items": concerts.towns(self.http(), q, self.s.lang if self.s.lang in ("fr", "en", "nl") else "fr")}
        except ConnectionError as e:
            raise UserError("Impossible de chercher la ville : es-tu connecté à internet ?") from e

    def api_concerts_check(self) -> dict:
        from .studio import UserError
        town, radius, key = self._town(), int(self.s.concert_km), self.s.ticketmaster_key
        if not town:
            raise UserError("Choisis d'abord ta ville.")
        if not key:
            raise UserError("Il manque ta clé Ticketmaster (gratuite).")
        self.http().wake()

        def job(job):
            known = {x["id"] for x in self.agenda().cached(town, radius)["items"]}
            try:
                items = self.agenda().check(key, town, radius, self._my_artists(), lambda i, n: self.progress(job, i, n), job.stop)
            except (concerts.Refused, ConnectionError) as e:
                raise UserError(str(e)) from e
            self.emit("concerts")
            new = [x for x in items if x["mine"] and x["id"] not in known]
            return f"{len(new)} date(s) de tes artistes" if new else f"{len(items)} date(s) près de {town[0]}"
        self.start("concerts", f"Qui joue près de {town[0]}", job)
        return {}

    def api_concerts_seen(self, ids: list) -> dict:
        self.agenda().seen(ids)
        return {}
