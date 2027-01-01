"""Les autres langues de l'interface (app/ui/langues/en.json, nl.json).

Tout est écrit en français dans le code ; un dictionnaire par langue dit comment chaque phrase s'affiche ailleurs.

    python outils/langues.py manque              les phrases du logiciel qui n'ont pas encore de traduction
    python outils/langues.py ajoute fichier.txt  range des traductions : une par ligne, « français|anglais|néerlandais »

Dans ce fichier, « {0} » tient la place de ce qui change. « 3 fichier(s) » donne les deux formes d'un coup, au
singulier et au pluriel ; « bestand[~en] » ou « [y~ies] » font pareil dans la traduction."""

from __future__ import annotations

import ast
import itertools
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
UI, DICO = HERE / "app" / "ui", HERE / "app" / "ui" / "langues"
LANGS = ("en", "nl")
_MARK = re.compile(r"\((s|x|es)\)|\[([^\[\]~]*)~([^\[\]]*)\]")
_HOLE = re.compile(r"\{(\d+)\}")


def flat(s: str) -> str:
    """Comme dans langue.js : apostrophes droites, espaces simples."""
    return re.sub("[\u00a0\u202f]", " ", re.sub("[’‘]", "'", s)).strip()


def forms(fr: str, to: list[str]) -> list[tuple[str, list[str]]]:
    """« {0} fichier(s) » : la phrase au singulier et au pluriel. Chaque (s) suit le nombre qui le précède
    (à défaut, celui qui le suit), comme `accord` côté moteur."""
    if not _MARK.search(fr):
        return [(fr, to)]

    def ruler(text: str, at: int) -> str:
        holes = [(m.start(), m.group(1)) for m in _HOLE.finditer(text)]
        before = [n for p, n in holes if p < at]
        return before[-1] if before else (holes[0][1] if holes else "")

    who = sorted({ruler(fr, m.start()) for m in _MARK.finditer(fr)})
    out = []
    for many in itertools.product((False, True), repeat=len(who)):
        n = dict(zip(who, many))

        def bend(text: str) -> str:
            def one(m):
                plural = n.get(ruler(text, m.start()), True)
                return (m.group(1) if plural else "") if m.group(1) else (m.group(3) if plural else m.group(2))
            return _MARK.sub(one, text)
        out.append((bend(fr), [bend(t) for t in to]))
    return out


def load(lang: str) -> dict[str, str]:
    try:
        return json.loads((DICO / f"{lang}.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def save(lang: str, d: dict[str, str]) -> None:
    DICO.mkdir(parents=True, exist_ok=True)
    (DICO / f"{lang}.json").write_text(json.dumps(d, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")


def add(lines: list[str]) -> list[str]:
    """Ajoute ou remplace des traductions. Renvoie ce qui cloche."""
    books, odd = [load(x) for x in LANGS], []
    for line in lines:
        line = line.rstrip("\n")
        if not line.strip() or line.startswith("#"):
            continue
        p = [x.replace("\\n", "\n") for x in line.split("|")]
        if len(p) != 1 + len(LANGS):
            odd.append("à trois colonnes : " + line[:80])
            continue
        for fr, to in forms(p[0], p[1:]):
            for book, t in zip(books, to):
                if sorted(set(_HOLE.findall(fr))) != sorted(set(_HOLE.findall(t))):
                    odd.append(f"« {{0}} » oublié ou en trop : {fr[:60]} → {t[:60]}")
                book[flat(fr)] = t
    for lang, book in zip(LANGS, books):
        save(lang, book)
    return odd


# --------------------------------------------------------------------------- les phrases du logiciel

def js_strings(src: str) -> list[str]:
    """Les chaînes d'un fichier JavaScript ; dans un gabarit, ce qui change devient {0}, {1}…"""
    out: list[str] = []
    n = len(src)

    def template(i: int) -> int:
        text, k = "", 0
        while i < n and src[i] != "`":
            if src[i] == "\\":
                text += {"n": "\n", "t": "\t"}.get(src[i + 1], src[i + 1])
                i += 2
            elif src.startswith("${", i):
                text += f"{{{k}}}"
                k += 1
                i = code(i + 2, True)
            else:
                text += src[i]
                i += 1
        out.append(text)
        return i + 1

    def code(i: int, inner: bool) -> int:
        nonlocal last
        depth = 0
        while i < n:
            c = src[i]
            if src.startswith("//", i):
                i = src.find("\n", i)
                if i < 0:
                    return n
            elif src.startswith("/*", i):
                i = src.find("*/", i) + 2
            elif c in "\"'":
                text, i = "", i + 1
                while src[i] != c:
                    if src[i] == "\\":
                        if src[i + 1] == "u":
                            text += chr(int(src[i + 2:i + 6], 16))
                            i += 6
                            continue
                        text += {"n": "\n", "t": "\t"}.get(src[i + 1], src[i + 1])
                        i += 2
                    else:
                        text += src[i]
                        i += 1
                out.append(text)
                i, last = i + 1, '"'
            elif c == "`":
                i, last = template(i + 1), '"'
            elif c == "/" and (last in "(,=:[!&|?{};+-*%~^<>" or re.search(r"\b(return|typeof|case|in|of)\s*$", src[max(0, i - 9):i])):
                i += 1
                box = False
                while src[i] != "/" or box:                              # une expression régulière
                    box = (src[i] == "[" or box) and src[i] != "]"
                    i += 2 if src[i] == "\\" else 1
                i, last = i + 1, '"'
            else:
                if c == "{":
                    depth += 1
                elif c == "}":
                    if inner and not depth:
                        return i + 1
                    depth -= 1
                if not c.isspace():
                    last = c
                i += 1
        return i

    last = ";"
    code(0, False)
    return out


_CODE = re.compile(r"^(?:[#\[@&]|\.[a-zA-Z]|(?:div|span|button|input|select|label|dialog|form|header|footer|section|link|body|table|img|svg|kbd|small|em|h\d|b|p|i|a|ul|li)(?:[.#\[ >:,]|$))"
                   r"|https?:|\dpx|rem\b|rgba?\(|oklch\(|var\(|-gradient|url\(|=>|/\{|^/|\{\d\}/|[a-z]+=\{|\(\{|deg\)|cubic-bezier|scale|translate|rotate|brightness|precision highp|^attribute |^<svg|^M[\d. ]|[a-z][A-Z][a-z]+$|^X-|^[A-Z][a-z]+-[A-Z]|^Key[A-Z]$|^[a-z]+(?: [a-z]+[A-Z]?[a-z]*){12,}")
_WORDS = re.compile(r"[A-Za-zÀ-ÿœŒ’']{2,}")


def looks_said(s: str) -> bool:
    """Une phrase de l'interface, ou un nom de classe, un évènement, un morceau de style ?"""
    s = flat(s)
    if not _WORDS.search(s) or _CODE.search(s):
        return False
    return bool(re.search("[À-ÿœŒ«»…]", s) or re.match(r"[A-Z][a-zà-ÿ]", s) or re.search(r"[a-zà-ÿ]{2,}[ '][a-zà-ÿ]{2,}", s))


_SAYS = {"UserError", "toast", "Refused", "MixError", "MajError", "Trouble"}


def py_strings(src: str) -> list[str]:
    """Ce que le moteur dit à l'écran : erreurs, bulles et noms des tâches."""
    out = []

    def text(n) -> list[str]:
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            return [n.value]
        if isinstance(n, ast.JoinedStr):
            k, s = 0, ""
            for v in n.values:
                if isinstance(v, ast.Constant):
                    s += v.value
                else:
                    s += f"{{{k}}}"
                    k += 1
            return [s]
        if isinstance(n, ast.IfExp):
            return text(n.body) + text(n.orelse)
        if isinstance(n, ast.BoolOp):
            return [x for v in n.values for x in text(v)]
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            return text(n.left) + text(n.right)
        return []

    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Call):
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name in _SAYS and node.args:
                out += text(node.args[0])
            elif name == "start" and len(node.args) >= 3:
                out += text(node.args[1])
        elif isinstance(node, ast.FunctionDef) and node.name == "job":              # ce que dit une tâche quand elle a fini
            for r in ast.walk(node):
                if isinstance(r, ast.Return) and r.value is not None:
                    out += text(r.value)
    return [s for s in out if re.search("[A-Za-zÀ-ÿ]{2}", s)]


# Ce qui s'écrit pareil partout : noms de marques, touches, réglages gravés sur le matériel.
SAME = set(filter(None, (x.strip() for x in """
Spotify, Apple Music, Audius, Deezer, Discogs, Last.fm, YouTube, SoundCloud, Beatport, Juno, Tidal, Songkick, Ticketmaster, MusicBrainz, AcoustID, AudD, Shazam, WiZ, MusicSorter,
Fader, Gain, Slip, Transport, Impact, Claps, Laser, Flanger, Phaser, Dub, Drop, Extended, Original, Radio Edit, Remix, Mashup, Live, Acapella, Client ID, Client secret, Create app, Web API,
Enter, Tab, Escape, Home, End, Delete, Backspace, Files, Content-Type, Avicii, Fisher, Armin van Buuren, Space, Shift, Control,
MusicSorter {0}, Pad {0}, Pad {0}{1}, Roll 1, Roll 1/2, Roll 1/4, Roll 1/8, Aé0, wide small, Language · Taal, Langue · Taal, Langue · Language, Français, English, Nederlands,
Do, Ré, Mi, Fa, Sol, La, Si, La♭, Mi♭, Si♭, Fa♯, Ré♭
""".replace("\n", ",").split(","))))


def said() -> dict[str, set[str]]:
    """Toutes les phrases de l'interface, et les fichiers où elles sont."""
    out: dict[str, set[str]] = {}
    for p in sorted((UI / "js").rglob("*.js")):
        for s in js_strings(p.read_text(encoding="utf-8")):
            if looks_said(s):
                out.setdefault(flat(s), set()).add(p.name)
    for d in ("app", "core"):
        for p in sorted((HERE / d).glob("*.py")):
            for s in py_strings(p.read_text(encoding="utf-8")):
                out.setdefault(flat(s), set()).add(p.name)
    return out


def spelled(s: str) -> list[str]:
    """Les formes à trouver dans le dictionnaire : « {1} » collé à un mot est la marque du pluriel."""
    tail = re.compile(r"(?<=[a-zà-ÿ])\{\d+\}(?![a-zà-ÿ{«])")
    return [x for f, _ in forms(s, []) for x in ({f} if not tail.search(f) else {tail.sub("", f), tail.sub("s", f)})]


def missing(lang: str) -> dict[str, set[str]]:
    book = load(lang)
    sys.path.insert(0, str(HERE))
    from core.genres import GenreMapper                                  # les styles gardent leur nom
    m = GenreMapper()
    styles = {*m.family, *m.family.values(), *m.canonical_names}
    return {s: f for s, f in said().items() if s not in SAME and s not in styles and s not in book and any(x not in book for x in spelled(s))}


def main() -> int:
    if len(sys.argv) > 2 and sys.argv[1] == "ajoute":
        odd = [x for f in sys.argv[2:] for x in add(Path(f).read_text(encoding="utf-8").splitlines())]
        print("\n".join(odd) or "Rangé.")
        return bool(odd)
    n = 0
    for s, f in missing(LANGS[0]).items():
        print(f"{', '.join(sorted(f))} | {s!r}")
        n += 1
    print(f"{n} phrase(s) sans traduction.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
