#!/usr/bin/env bash
set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
B="${GODOT_WORKDIR:-$HOME/src/godot-fdm}"
GODOT=4.7.2-stable
SDK=aarch64-godot-linux-gnu_sdk-buildroot
SDK_TAG=godot-2026.05.x-1
ACCESSKIT=0.22.3
SCONS=4.10.1
GITHUB=https://github.com/godotengine

case "${1:-}" in
    -p) PREPARE=1 ;;
    "") PREPARE=0 ;;
    *) echo "usage: $0 [-p prepare only]" >&2; exit 2 ;;
esac

download() {
    local file=dl/$1 sha=$2 url=$3
    if ! sha256sum --check --status 2> /dev/null <<< "$sha  $file"; then
        echo "download $1"
        curl --fail --location --output "$file.part" "$url"
        if ! sha256sum --check --status <<< "$sha  $file.part"; then
            echo "$file.part does not match its SHA-256" >&2
            exit 1
        fi
        mv -f "$file.part" "$file"
    fi
}

unpack() {
    local target=$1
    shift
    rm -rf "$target.new"
    mkdir -p "$target.new"
    "$@"
    mv -T "$target.new" "$target"
}

mkdir -p "$B/dl"
cd "$B"
B=$PWD

if [ ! -d godot ]; then
    download "godot-$GODOT.tar.xz" a18ce0ccec3ecc40b0dd6c4f5132ca934e9fb7c2979717940ff32aee1eb35481 \
        "$GITHUB/godot/releases/download/$GODOT/godot-$GODOT.tar.xz"
    unpack godot tar -xf "dl/godot-$GODOT.tar.xz" -C godot.new --strip-components=1
fi
if [ ! -d "$SDK" ]; then
    download "$SDK.tar.bz2" 2550952e511548d636fadce1ef09c7017a123f077918dac2a838975f4a2a43c3 \
        "$GITHUB/buildroot/releases/download/$SDK_TAG/$SDK.tar.bz2"
    unpack "$SDK" tar -xf "dl/$SDK.tar.bz2" -C "$SDK.new" --strip-components=1
fi
"$SDK/relocate-sdk.sh"
if [ ! -d accesskit/accesskit-c ]; then
    download "accesskit-c-$ACCESSKIT.zip" 41b30b1382d03b225b6f7e8721269a32557a68065804f3797bdffc34a3273498 \
        "$GITHUB/godot-accesskit-c-static/releases/download/$ACCESSKIT/accesskit-c-$ACCESSKIT.zip"
    rm -rf accesskit
    unpack accesskit python3 -m zipfile -e "dl/accesskit-c-$ACCESSKIT.zip" accesskit.new
    mv -T "accesskit/accesskit-c-$ACCESSKIT" accesskit/accesskit-c
fi
if [ ! -x venv/bin/scons ]; then
    python3 -m venv venv
    venv/bin/pip install --quiet --disable-pip-version-check "scons==$SCONS"
fi

for p in "$HERE"/*.patch; do
    if patch -d godot -p1 --reverse --force --dry-run --fuzz=0 --silent < "$p" > /dev/null; then
        echo "${p##*/} already applied"
    elif patch -d godot -p1 --forward --dry-run --fuzz=0 < "$p"; then
        patch -d godot -p1 --forward --fuzz=0 --silent < "$p"
        echo "${p##*/} applied"
    else
        echo "${p##*/} does not apply to $B/godot" >&2
        exit 1
    fi
done
[ "$PREPARE" = 0 ] || exit 0

export PATH="$B/$SDK/bin:$PATH" BUILD_NAME=fdm
cd godot
nice -n 19 ../venv/bin/scons -j"$(nproc)" platform=linuxbsd arch=arm64 target=editor production=yes \
    accesskit_sdk_path="$B/accesskit/accesskit-c" warnings=no progress=no redirect_build_objects=no
sha256sum "$PWD/bin/godot.linuxbsd.editor.arm64"
