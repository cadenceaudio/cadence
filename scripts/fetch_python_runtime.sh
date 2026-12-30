#!/usr/bin/env bash
# Fetches a relocatable CPython (astral-sh/python-build-standalone, "install_only" build) into
# mac_companion/python_runtime/ so build_app.sh can embed it. After that the app needs no Homebrew.
#   scripts/fetch_python_runtime.sh            fetch (or refresh) the pinned 3.12 arm64 runtime
#   scripts/fetch_python_runtime.sh --remove   delete the cached runtime
# The first fetch records the archive's SHA-256 in scripts/python_runtime.lock; later fetches must match it.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
DEST="mac_companion/python_runtime"
LOCK="scripts/python_runtime.lock"
SERIES="${PY_SERIES:-3.12}"
if [ "${1:-}" = "--remove" ]; then rm -rf "$DEST"; echo "Removed $DEST"; exit 0; fi

command -v curl >/dev/null && command -v shasum >/dev/null || { echo "curl and shasum are required"; exit 1; }
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT

if [ -f "$LOCK" ]; then
  read -r URL SHA < "$LOCK"
else
  echo "Looking up the latest CPython $SERIES arm64 build..."
  URL="$(curl -fsSL https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest \
    | SERIES="$SERIES" python3 -c "
import json, os, re, sys
pat = re.compile(r'^cpython-' + re.escape(os.environ['SERIES']) + r'\.\d+\+\d+-aarch64-apple-darwin-install_only\.tar\.gz$')
rows = [(tuple(int(n) for n in re.findall(r'\\d+', a['name'])[:4]), a['browser_download_url'])
        for a in json.load(sys.stdin)['assets'] if pat.match(a['name'])]
print(max(rows)[1] if rows else '')")"
  [ -n "$URL" ] || { echo "No matching runtime asset found."; exit 1; }
  SHA=""
fi

echo "Downloading $URL"
curl -fL --progress-bar -o "$WORK/py.tar.gz" "$URL"
GOT="$(shasum -a 256 "$WORK/py.tar.gz" | awk '{print $1}')"
if [ -n "$SHA" ] && [ "$GOT" != "$SHA" ]; then echo "SHA-256 mismatch (expected $SHA, got $GOT). Aborting."; exit 1; fi
[ -n "$SHA" ] || { echo "$URL $GOT" > "$LOCK"; echo "Recorded checksum in $LOCK"; }

tar -xzf "$WORK/py.tar.gz" -C "$WORK"
rm -rf "$DEST"; mv "$WORK/python" "$DEST"
# Trim what the engine never uses (tests, docs, GUI toolkits, bytecode, headers).
find "$DEST" -name "__pycache__" -type d -prune -exec rm -rf {} + 2>/dev/null || true
rm -rf "$DEST/lib/python$SERIES/test" "$DEST/lib/python$SERIES/idlelib" "$DEST/lib/python$SERIES/tkinter" \
       "$DEST/lib/python$SERIES/turtledemo" "$DEST/lib/python$SERIES/ensurepip" "$DEST/share" "$DEST/include" 2>/dev/null || true

"$DEST/bin/python3" -I -c "import ssl, sqlite3, json, http.server, hashlib; print('Runtime OK:', __import__('sys').version.split()[0], ssl.OPENSSL_VERSION, 'sqlite', sqlite3.sqlite_version)"
echo "Size: $(du -sh "$DEST" | awk '{print $1}'). Next: mac_companion/build_app.sh"
