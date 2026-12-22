#!/usr/bin/env bash
# Install only the Linux x86_64 editor and matching single-threaded Web templates.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .tools
cd .tools
base=https://github.com/godotengine/godot-builds/releases/download/4.4.1-stable
templates=share/godot/export_templates/4.4.1.stable
mkdir -p "$templates"
download_checked() {
  local file="$1" hash="$2"
  if [[ ! -e "$file" ]]; then
    curl --fail --location --retry 3 "$base/$file" -o "$file.part"
    mv "$file.part" "$file"
  fi
  printf '%s  %s\n' "$hash" "$file" | sha512sum --check -
}
if [[ ! -x godot ]]; then
  editor=Godot_v4.4.1-stable_linux.x86_64.zip
  download_checked "$editor" ef4e76880a514257175544952c61191106fdef3095b909bafed9fcbeb230c3e5533920a0f3012882dd4bbde83028a67549825794e2d2c3cf76eba7918b71370e
  unzip -p "$editor" Godot_v4.4.1-stable_linux.x86_64 > godot.tmp
  chmod 755 godot.tmp
  mv godot.tmp godot
fi
if [[ ! -s "$templates/web_nothreads_release.zip" ]]; then
  bundle=Godot_v4.4.1-stable_export_templates.tpz
  download_checked "$bundle" 8f461c7d6e91a0fbabfc95b1e4ca70ff1732c6f2920956a16b086ec2a85b5f7e238baf4dbce60dcc5630fae3bcb9a1fa2ae2027b92cb495c02d082705715e441
  unzip -jo "$bundle" 'templates/web_nothreads_*.zip' -d "$templates"
fi
./godot --version
