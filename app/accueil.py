"""La page d'accueil : ce qui t'attend, les derniers arrivés, le dernier mix, et de quoi reprendre. Une seule demande."""
from __future__ import annotations

from core import ecoutes, sets
from core.errlog import log_error


class Accueil:
    def api_home(self) -> dict:
        lib = list(self.lib)
        plays = ecoutes.get()
        heard = [(plays.of(t.artist, t.title), t) for t in lib]
        last = max((x for x in heard if x[0][1] > 0), key=lambda x: x[0][1], default=None)
        fresh = sorted(lib, key=lambda t: getattr(t, "_added", "") or "", reverse=True)[:12]
        out = {"last": last[1].uid if last else 0, "fresh": [t.uid for t in fresh], "never": sum(1 for (n, at), _ in heard if not n and not at), "mix": None, "sets": 0}
        try:
            find, keep = self._set_finder(), [x for x in reversed(sets.get().items) if len(x["items"]) > 1 or x.get("recs")]
            out["sets"] = len(keep)
            best = next((x for x in keep if x.get("recs")), keep[0] if keep else None)
            out["mix"] = self._set_brief(best, find) if best else None
        except Exception as e:                                                # noqa: BLE001  (un historique abîmé n'empêche pas l'accueil)
            log_error("Accueil, dernier mix", e)
        return out

    def robe(self) -> dict:
        """Les couleurs de la dernière fois : la page s'ouvre déjà dedans, et la barre de titre aussi."""
        import re
        d = self.ui.get("robe")
        return {k: v for k, v in d.items() if re.fullmatch(r"--[tiw]-[a-z]{2,8}", str(k)) and re.fullmatch(r"#[0-9a-f]{6}", str(v))} if isinstance(d, dict) else {}
