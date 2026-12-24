#!/bin/sh
# Installs or updates the integration in /config. Safe to run again.
set -eu

config="${1:-/config}"
target="$config/custom_components/solark"
backup="$config/solark-old-backup"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

echo "Downloading..."
curl -fsSL --max-time 120 -o "$work/new.tar.gz" \
  https://github.com/RICKxxROLLING/ha-solark-cloud/archive/refs/heads/main.tar.gz
tar xzf "$work/new.tar.gz" -C "$work"
new="$work/ha-solark-cloud-main/custom_components/solark"
test -s "$new/manifest.json"

# Keep the version that was there before this integration, once.
if [ -d "$target" ] && [ ! -e "$backup" ]; then
  cp -r "$target" "$backup"
fi

mkdir -p "$config/custom_components"
rm -rf "$target"
cp -r "$new" "$target"
echo "DONE. Installed: $(grep '"version"' "$target/manifest.json")"
if [ -f "$backup/manifest.json" ]; then
  echo "Old version kept in $backup: $(grep '"version"' "$backup/manifest.json")"
fi
echo "Now restart Home Assistant."
