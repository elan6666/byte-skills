#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
output="${1:-$HOME/Applications/Byte.app}"
[[ "$output" = /* && "$output" = *.app && ! -e "$output" ]] || { echo "Specify an unused absolute .app path"; exit 1; }
node -e 'const [major, minor]=process.versions.node.split(".").map(Number);if(major!==24||minor<15)throw Error("Requires Node 24.15+ within major 24")'
node --test desktop.test.mjs
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
app="$tmp/Byte.app"
bin="$app/Contents/MacOS"
res="$app/Contents/Resources"
root="$res/apps/byte-workbench"
public="$root/public"
mkdir -p "$bin" "$res/apps/byte-desktop" "$root" "$tmp/Byte.iconset"
cp Info.plist "$app/Contents/"
cp host.mjs "$res/apps/byte-desktop/"
cp -R ../byte-workbench/{public,lib,server.mjs} "$root/"
cp ../../LICENSE "$res/"
cp actions.mjs "$public/actions.js"
sed "s/actions.mjs/actions.js/" desktop.js > "$public/desktop.js"
cp desktop.css desk.js "$public/"
sed -i '' -e 's|</head>|<link rel="stylesheet" href="desktop.css" /></head>|' -e 's|<script type="module" src="app.js">|<script type="module" src="desktop.js"></script><script type="module" src="app.js">|' "$public/index.html"
# Include runtime modules and skill definitions only. Never copy a package cache or project data.
(cd ../..; find skills -type f \( -name '*.mjs' -o -name 'SKILL.md' \) ! -path '*/node_modules/*' -print0 | tar --null -T - -cf -) | tar -xf - -C "$res"
lipo "$(command -v node)" -thin arm64 -output "$bin/node"
chmod 755 "$bin/node"
codesign --force --sign - "$bin/node"
swift icon.swift "$tmp/Byte.iconset"
iconutil -c icns -o "$res/Byte.icns" "$tmp/Byte.iconset"
swiftc -parse-as-library -swift-version 5 -target arm64-apple-macosx14.0 -O Byte.swift -o "$bin/Byte"
plutil -lint "$app/Contents/Info.plist"
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
mkdir -p "$(dirname "$output")"
mv "$app" "$output"
echo "$output"
