#!/bin/sh
# Install only the pinned Apple Silicon binary in this checkout.
set -eu
if [ "$(uname -s)/$(uname -m)" != Darwin/arm64 ] || [ "$ESP_EMU_PATH" != "$PWD/.tools/esp-emu" ]; then
    echo "Please set ESP_EMU_PATH to a working esp-emu executable." >&2
    exit 1
fi

name=esp-emu-1.6.0-aarch64-apple-darwin
url="https://github.com/espressif/esp-emulator/releases/download/v1.6.0/$name.tar.gz"
sha=9d5e3af3ce4b54642f6a4a45957fcae6d0e5628513eaeb01bb72ffd9062169dc
mkdir -p .tools
tmp=$(mktemp -d .tools/install.XXXXXXXX)
trap 'rm -f "$tmp/emu.tar.gz" "$tmp/esp-emu"; rmdir "$tmp"' EXIT
curl -fSL --proto '=https' --retry 2 "$url" -o "$tmp/emu.tar.gz"
echo "$sha  $tmp/emu.tar.gz" | shasum -a 256 -c -
tar -xOf "$tmp/emu.tar.gz" "$name/esp-emu" > "$tmp/esp-emu"
chmod 755 "$tmp/esp-emu"
mv "$tmp/esp-emu" "$ESP_EMU_PATH"
