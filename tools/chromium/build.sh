#!/usr/bin/env bash
set -euo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
B="${CHROMIUM_WORKDIR:-$HOME/src/chromium-v4l2}"
TAG="${TAG:-158.0.8127.36}"
OUT="${OUT:-out/V4L2}"
TARGET="${TARGET:-chrome}"
IS_COMPONENT="${IS_COMPONENT:-false}"
CC_WRAPPER="${CC_WRAPPER:-}"
EXTRA_ARGS="${EXTRA_ARGS:-}"
mkdir -p "$B"
cd "$B"
[ -d depot_tools ] || git clone --depth 1 https://chromium.googlesource.com/chromium/tools/depot_tools.git
export PATH="$B/depot_tools:$PATH"

export CCACHE_DIR="${CCACHE_DIR:-$HOME/.cache/ccache-chromium}"
export CCACHE_MAXSIZE="${CCACHE_MAXSIZE:-20G}"
export CCACHE_DEPEND=1
export CCACHE_COMPILERCHECK=content
export CCACHE_SLOPPINESS=include_file_mtime,include_file_ctime,time_macros

replace_if_changed() {
    local dst=$1 tmp
    tmp=$(mktemp "$dst.XXXXXX")
    cat > "$tmp"
    chmod 644 "$tmp"
    if [ -f "$dst" ] && cmp -s "$tmp" "$dst"; then
        rm -f "$tmp"
        return 1
    fi
    mv -f "$tmp" "$dst"
}

src_at_tag() {
    local want
    want=$(git -C src rev-parse -q --verify "refs/tags/$TAG^{commit}") || return 1
    git -C src merge-base --is-ancestor "$want" HEAD
}

patch_applied() {
    git -C src apply --reverse --check "$1" 2> /dev/null
}

apply_patches() {
    local p
    for p in "$HERE"/*.patch; do
        if patch_applied "$p"; then
            echo "${p##*/} already applied"
        elif git -C src apply --check "$p"; then
            git -C src apply "$p"
            echo "${p##*/} applied"
        else
            echo "${p##*/} does not apply to $B/src at $TAG" >&2
            exit 1
        fi
    done
}

revert_patches() {
    local p
    for p in "$HERE"/*.patch; do
        if patch_applied "$p"; then
            git -C src apply --reverse "$p"
        fi
    done
}

prefetch_git_deps() {
    local json n
    for _ in 1 2 3; do
        json=$(mktemp)
        gclient revinfo --ignore-dep-type cipd --ignore-dep-type gcs --output-json "$json" > /dev/null
        n=$(python3 - "$B" "$json" <<'PY'
import json, os, re, subprocess, sys

root, path = sys.argv[1], sys.argv[2]
changed = 0
for name, info in sorted(json.load(open(path)).items()):
    rev = info.get("rev") or ""
    d = os.path.join(root, name)
    if name == "src" or not re.fullmatch(r"[0-9a-f]{40}", rev):
        continue
    if not os.path.isdir(os.path.join(d, ".git")):
        continue
    git = ["git", "-C", d]
    if subprocess.run(git + ["cat-file", "-e", rev + "^{commit}"], capture_output=True).returncode:
        print(f"prefetch {name} @ {rev[:12]}", file=sys.stderr)
        subprocess.run(git + ["fetch", "-q", "--no-tags", "--depth=1", "origin", rev],
                       check=True, stdout=sys.stderr)
        changed += 1
    if os.path.isfile(os.path.join(d, "DEPS")):
        head = subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if head != rev:
            subprocess.run(git + ["checkout", "-q", "--detach", rev], check=True, stdout=sys.stderr)
            changed += 1
print(changed)
PY
)
        rm -f "$json"
        [ "$n" = 0 ] && break
    done
}

replace_if_changed .gclient <<EOF || true
solutions = [{
  "name": "src",
  "url": "https://chromium.googlesource.com/chromium/src.git@refs/tags/$TAG",
  "managed": False,
  "custom_deps": {},
  "custom_vars": {"checkout_pgo_profiles": False},
}]
target_os = ["linux"]
target_cpus = ["arm64"]
EOF

synced=0
if ! { [ -f ".synced-$TAG" ] && src_at_tag; }; then
    echo "$(date +%T) sync to $TAG"
    if [ ! -e src/.git ]; then
        git init --quiet src
        git -C src remote add origin https://chromium.googlesource.com/chromium/src.git
    fi
    if ! src_at_tag; then
        git -C src fetch --no-tags --depth=1 origin "+refs/tags/$TAG:refs/tags/$TAG"
        if git -C src rev-parse -q --verify HEAD > /dev/null && [ -z "$(git -C src tag --points-at HEAD)" ]; then
            echo "src HEAD carries local commits; rebase them onto refs/tags/$TAG and rerun" >&2
            exit 1
        fi
        revert_patches
        git -C src checkout --quiet --detach "refs/tags/$TAG"
    fi
    prefetch_git_deps
    gclient sync --no-history -D
    rm -f .synced-*
    touch ".synced-$TAG"
    synced=1
fi

apply_patches

cd src
if [ "$synced" = 1 ] || [ ! -f build/linux/debian_bullseye_arm64-sysroot/.stamp ]; then
    python3 build/linux/sysroot_scripts/install-sysroot.py --arch=arm64
fi

mkdir -p "$OUT"
args_changed=0
if {
    cat <<EOF
target_os = "linux"
target_cpu = "arm64"
is_debug = false
is_official_build = false
is_component_build = $IS_COMPONENT
symbol_level = 0
blink_symbol_level = 0
v8_symbol_level = 0
dcheck_always_on = false
chrome_pgo_phase = 0
proprietary_codecs = true
ffmpeg_branding = "Chrome"
use_v4l2_codec = true
use_vaapi = false
enable_widevine = false
use_qt5 = false
use_qt6 = false
treat_warnings_as_errors = false
use_remoteexec = false
EOF
    [ -z "$CC_WRAPPER" ] || printf 'cc_wrapper = "%s"\n' "$CC_WRAPPER"
    [ -z "$EXTRA_ARGS" ] || printf '%s\n' "$EXTRA_ARGS"
} | replace_if_changed "$OUT/args.gn"; then
    args_changed=1
fi

if [ "$args_changed" = 1 ] || [ ! -f "$OUT/build.ninja" ]; then
    echo "$(date +%T) gn gen"
    gn gen "$OUT"
fi

echo "$(date +%T) build"
autoninja -C "$OUT" --batch=false "$TARGET"
echo "$(date +%T) done"
df -h --output=avail "$B" | tail -1
