#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
REPLACE=0
output=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --replace)
      REPLACE=1
      shift
      ;;
    *)
      if [[ -z "$output" ]]; then
        output="$1"
      else
        echo "Unexpected argument: $1" >&2
        exit 1
      fi
      shift
      ;;
  esac
done
output="${output:-$HOME/Applications/Byte.app}"
if [[ "$output" != /* || "$output" != *.app ]]; then
  echo "Specify an absolute .app path" >&2
  exit 1
fi
if [[ $REPLACE -eq 0 && -e "$output" ]]; then
  echo "Specify an unused absolute .app path (or pass --replace)" >&2
  exit 1
fi
node -e 'const [major, minor]=process.versions.node.split(".").map(Number);if(major!==24||minor<15)throw Error("Requires Node 24.15+ within major 24")'
node --test desktop.test.mjs
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
app="$tmp/Byte.app"
bin="$app/Contents/MacOS"
res="$app/Contents/Resources"
mkdir -p "$bin" "$res/apps/byte-desktop/ui" "$res/apps/byte-workbench" "$tmp/Byte.iconset"
cp Info.plist "$app/Contents/"
cp host.mjs server.mjs "$res/apps/byte-desktop/"
cp -R ui/. "$res/apps/byte-desktop/ui/"
cp -R ../byte-workbench/lib "$res/apps/byte-workbench/"
cp ../../LICENSE "$res/"
# Include runtime modules and skill definitions only. Never copy a package cache or project data.
(cd ../..; find skills -type f \( -name '*.mjs' -o -name '*.py' -o -name 'SKILL.md' \) ! -path '*/node_modules/*' -print0 | tar --null -T - -cf -) | tar -xf - -C "$res"
lipo "$(command -v node)" -thin arm64 -output "$bin/node"
chmod 755 "$bin/node"
codesign --force --sign - "$bin/node"
swift icon.swift "$tmp/Byte.iconset"
iconutil -c icns -o "$res/Byte.icns" "$tmp/Byte.iconset"
swiftc -parse-as-library -swift-version 5 -target arm64-apple-macosx14.0 -O Byte.swift -o "$bin/Byte"
plutil -lint "$app/Contents/Info.plist"

# Stamp deterministic build fingerprint so update_check.py can detect drift accurately.
REPO_ROOT="$(cd ../.. && pwd)"
APP_VERSION="$(plutil -extract CFBundleShortVersionString raw -o - "$app/Contents/Info.plist" 2>/dev/null || echo "")"
TREE_HASH="$(python3 "$REPO_ROOT/skills/byte-evolve/scripts/update_check.py" tree-hash --repo "$REPO_ROOT")"
BUILT_COMMIT="$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null || echo "")"
python3 - "$res/.byte-app-build.json" "$APP_VERSION" "$REPO_ROOT" "$BUILT_COMMIT" "$TREE_HASH" <<'PY'
import json, sys
from datetime import datetime, timezone
from pathlib import Path

dest, version, repo, commit, tree_hash = sys.argv[1:6]
record = {
    "schema": 1,
    "appVersion": version,
    "sourceRepo": repo,
    "builtCommit": commit,
    "desktopTreeSha256": tree_hash,
    "builtAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
}
Path(dest).write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY

codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"

parent="$(dirname "$output")"
mkdir -p "$parent"
if [[ $REPLACE -eq 1 && -e "$output" ]]; then
  staged="$parent/.Byte.new.$$.app"
  backup="$parent/.Byte.prev.$$.app"
  mv "$app" "$staged"
  mv "$output" "$backup"
  if mv "$staged" "$output"; then
    rm -rf "$backup"
  else
    mv "$backup" "$output"
    rm -rf "$staged"
    echo "Atomic replace failed; rolled back previous app bundle." >&2
    exit 1
  fi
else
  mv "$app" "$output"
fi
echo "$output"
