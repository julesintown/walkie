#!/usr/bin/env sh
# Installiert und startet den Walkie (Linux/macOS). Windows: Walkie.exe oder install.ps1.
#
# Ohne Git, ohne Adminrechte:
#
#   curl -fsSL https://raw.githubusercontent.com/julesintown/walkie/main/install.sh | sh
#
# Lädt dann den neuesten Stand nach ~/.local/share/walkie/app, merkt sich Stand und Dateiliste
# (.walkie-update.json, für das Selbst-Update beim Start) und richtet ihn ein – wie install.ps1.
# Ein zweiter Aufruf aktualisiert.
#
# Aus einem Git-Checkout (./install.sh) wird dieser Ordner eingerichtet, nichts geladen.
# Einrichten heißt: eigene Python-Umgebung, Pakete, Stimme, Spracherkennung, Befehl `walkie`.
# Fehlt ein passendes Python, holt bin/walkie es über uv.
set -e

here=$(cd "$(dirname "$0")" 2>/dev/null && pwd || true)
if [ -f "$0" ] && [ -f "$here/walkie.py" ] && [ -f "$here/bin/walkie" ]; then
  cd "$here"
  mkdir -p "$HOME/.local/bin" && ln -sf "$PWD/bin/walkie" "$HOME/.local/bin/walkie"
  exec sh bin/walkie setup "$@"
fi

repo=${WALKIE_REPO:-julesintown/walkie}
branch=${WALKIE_BRANCH:-main}
root=${WALKIE_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/walkie/app}

fetch() {  # fetch URL [Accept-Header] -> stdout
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL -A walkie-installer ${2:+-H "Accept: $2"} "$1"
  elif command -v wget >/dev/null 2>&1; then
    wget -qO- -U walkie-installer ${2:+--header="Accept: $2"} "$1"
  else
    echo "Walkie: curl oder wget wird gebraucht." >&2; exit 1
  fi
}

if [ -d "$root/.git" ]; then
  echo "Walkie: $root ist ein Git-Checkout. Dort mit git pull aktualisieren." >&2; exit 1
fi

echo "Walkie: neuesten Stand von GitHub holen ..."
sha=$(fetch "https://api.github.com/repos/$repo/commits/$branch" application/vnd.github.sha | tr -d '[:space:]')
case $sha in
  *[!0-9a-f]*|'') echo "Walkie: unerwartete Antwort von GitHub: $sha" >&2; exit 1 ;;
esac
[ ${#sha} -eq 40 ] || { echo "Walkie: unerwartete Antwort von GitHub: $sha" >&2; exit 1; }

tmp=$(mktemp -d "${TMPDIR:-/tmp}/walkie-install.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
fetch "https://codeload.github.com/$repo/tar.gz/$sha" | tar -xzf - -C "$tmp"
src=$(find "$tmp" -mindepth 2 -maxdepth 2 -name walkie.py -exec dirname {} \; | head -n 1)
[ -n "$src" ] || { echo "Walkie: Das Archiv enthält keinen Walkie." >&2; exit 1; }

# Walkie stoppen, falls er aus diesem Ordner läuft (seine Dateien werden gleich ersetzt)
[ -f "$root/bin/walkie" ] && sh "$root/bin/walkie" stop >/dev/null 2>&1 || true

(cd "$src" && find . -type f | sed 's|^\./||' | LC_ALL=C sort) > "$tmp/files"

# Dateien, die es im neuen Stand nicht mehr gibt, entfernen – nur aus der alten Liste
state="$root/.walkie-update.json"
if [ -f "$state" ]; then
  sed -n 's/^  *"\(.*\)",\{0,1\}$/\1/p' "$state" | while IFS= read -r f; do
    grep -qxF "$f" "$tmp/files" || rm -f "$root/$f"
  done
fi

mkdir -p "$root"
cp -R "$src/." "$root/"
{
  printf '{\n "repo": "%s",\n "branch": "%s",\n "sha": "%s",\n "files": [\n' "$repo" "$branch" "$sha"
  sed 's/\\/\\\\/g; s/"/\\"/g; s/^/  "/; s/$/",/; $ s/,$//' "$tmp/files"
  printf ' ]\n}\n'
} > "$state.tmp" && mv "$state.tmp" "$state"

# Befehl `walkie` als kleines Skript statt Symlink: das Selbst-Update ersetzt bin/walkie
# ohne Ausführungsrecht, über `sh` läuft es trotzdem
mkdir -p "$HOME/.local/bin"
rm -f "$HOME/.local/bin/walkie"
printf '#!/bin/sh\nexec sh "%s/bin/walkie" "$@"\n' "$root" > "$HOME/.local/bin/walkie"
chmod +x "$HOME/.local/bin/walkie"

echo "Walkie liegt in $root (Stand $(printf %.7s "$sha"))."
[ -n "$WALKIE_INSTALL_ONLY" ] && exit 0            # nur Dateien (Tests), nicht einrichten
echo "Einrichten ..."
case ${LC_ALL:-${LC_MESSAGES:-${LANG:-}}} in de*) lang=de ;; *) lang=en ;; esac
# stdin ist bei `curl | sh` die Pipe – für Rückfragen im Setup das Terminal nehmen
if [ -r /dev/tty ] && { true </dev/tty; } 2>/dev/null; then
  exec sh "$root/bin/walkie" setup --lang "$lang" "$@" </dev/tty
fi
exec sh "$root/bin/walkie" setup --lang "$lang" "$@"
