#!/usr/bin/env bash
# Lanceur MusicSorter pour Linux et macOS
cd "$(dirname "$0")" || exit 1

if [ ! -f .venv/.installe-v7 ]; then
    echo "Installation / mise à jour de MusicSorter…"
    [ -x .venv/bin/python ] || python3 -m venv .venv || { echo "Debian/Ubuntu : sudo apt install python3-venv"; exit 1; }
    req="$(mktemp)"
    grep -viE "pywebview|imageio" requirements.txt > "$req"
    if ! .venv/bin/python -m pip install --disable-pip-version-check --prefer-binary -r "$req"; then
        if ! .venv/bin/python -c "import mutagen, requests, PIL, numpy, soundfile" 2>/dev/null; then
            echo "L'installation a échoué (voir les messages ci-dessus)."
            exit 1
        fi
    fi
    if [ "$(uname)" = "Darwin" ]; then
        .venv/bin/python -m pip install --disable-pip-version-check --prefer-binary "pywebview>=5.3" \
            || echo "(fenêtre non installée : MusicSorter s'ouvrira dans Chrome, Edge ou ton navigateur)"
    fi
    .venv/bin/python -m pip install --disable-pip-version-check --prefer-binary "imageio-ffmpeg>=0.5" \
        || echo "(conversion en MP3 non installée : MusicSorter marche quand même)"
    touch .venv/.installe-v7
fi

exec .venv/bin/python musicsorter.py "$@"
