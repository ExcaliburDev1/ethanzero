#!/bin/bash
# Build an EthanZero update for your update server.
#   ./make-release.sh 1.1.0 https://example.com/ethanzero "Faster menus"
#   ./make-release.sh 1.6.0            (uses the GitHub repo, then: git add -A; git commit; git push)
# Then upload the files from release/ to that address.
set -euo pipefail
VER="${1:?version, e.g. 1.1.0}"; BASE="${2:-}"; BASE="${BASE:-https://raw.githubusercontent.com/ExcaliburDev1/ethanzero/main/release}"; NOTES="${3:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$HERE/release"; mkdir -p "$OUT"
echo "$VER" > "$HERE/launcher/VERSION"
TAR="ethanzero-$VER.tar.gz"
tar -C "$HERE/launcher" --exclude='__pycache__' -czf "$OUT/$TAR" .
for old in "$OUT"/ethanzero-*.tar.gz; do [ "$old" = "$OUT/$TAR" ] || rm -f "$old"; done 2>/dev/null || true
cp "$HERE/launcher/store.json" "$OUT/store.json"
SUM=$(sha256sum "$OUT/$TAR" | cut -d' ' -f1)
python3 -c 'import json,sys; print(json.dumps({"version":sys.argv[1],"url":sys.argv[2],"sha256":sys.argv[3],"notes":sys.argv[4]},indent=2))' \
  "$VER" "${BASE%/}/$TAR" "$SUM" "$NOTES" > "$OUT/manifest.json"
echo "Built $OUT/$TAR and $OUT/manifest.json"
echo "Upload release/ to $BASE/ (for GitHub: git add -A && git commit && git push)"
