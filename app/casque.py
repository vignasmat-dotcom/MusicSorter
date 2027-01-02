"""L'égaliseur de ton casque : chercher son modèle, et recevoir sa correction. Le son est corrigé par l'interface (app/ui/js/sortie.js)."""
from __future__ import annotations

import threading

from core import casque


class Casque:
    _phones_lock = threading.Lock()

    def _phones_get(self):
        """De quoi télécharger le catalogue, ou None si la recherche en ligne est coupée."""
        if not self.s.online_lookup:
            return None

        def get(url: str) -> str:
            self.http().wake()
            raw = self.http().get_bytes(url, 4_000_000)
            if raw is None:
                raise ConnectionError("Le catalogue des casques ne répond pas.")
            return raw.decode("utf-8", "replace")
        return get

    def _phones_rows(self) -> tuple[list, str]:
        """(le catalogue entier s'il est là ou s'il vient d'arriver, pourquoi il n'y est pas)."""
        with self._phones_lock:
            try:
                rows = casque.index(self._phones_get())
            except ConnectionError:
                return casque.index(), "Pas d'internet : je cherche seulement dans les casques les plus courants."
        return rows, "" if rows else "La recherche en ligne est coupée (Réglages › Internet) : je cherche seulement dans les casques les plus courants."

    def api_phones(self, q: str = "") -> dict:
        """Sans rien chercher : les plus courants. Avec des mots : tout le catalogue (téléchargé une fois, 850 Ko)."""
        q = " ".join(str(q or "").split())[:80]
        if not q:
            return {"items": casque.popular(), "n": len(casque.pack()), "why": ""}
        rows, why = self._phones_rows()
        return {"items": casque.search(q, rows), "n": max(len(rows), len(casque.pack())), "why": why}

    def api_phones_get(self, name: str) -> dict:
        from .studio import UserError
        rows = [] if name in casque.pack() else self._phones_rows()[0]
        try:
            return casque.profile(name, rows, self._phones_get())
        except casque.NoProfile as e:
            raise UserError(str(e)) from e
        except ConnectionError as e:
            raise UserError("Pas d'internet : je ne peux pas aller chercher la correction de ce casque.") from e

    def api_phones_read(self, text: str) -> dict:
        """Un fichier « ParametricEQ », fait par AutoEq, Squiglink ou Equalizer APO."""
        from .studio import UserError
        bands = casque.parse(str(text or "")[:200_000])
        if not bands:
            raise UserError("Je ne reconnais pas ce fichier. Il me faut des lignes comme « Filter 1: ON PK Fc 105 Hz Gain 3.0 dB Q 0.70 ».")
        return {"bands": bands}
