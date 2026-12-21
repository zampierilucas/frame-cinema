#!/usr/bin/env bash
set -euo pipefail
B="${CHROMIUM_WORKDIR:-$HOME/src/chromium-v4l2}"
SRC="$B/src"
OUT="${OUT:-out/V4L2}"
BASE="${BASE:-.var/app/com.google.Chrome/data/frame-cinema-chromium}"
UNIT="${UNIT:-chromium-v4l2-build}"
SUB=WidevineCdm
MODE=deploy
usage() {
    echo "usage: $0 [-n] <ssh-host> | -l" >&2
    exit 2
}
case "${1:-}" in
    -n) MODE=dry; shift ;;
    -l) MODE=list; shift ;;
esac
HOST=${1:-}
case "$HOST" in -*) usage ;; esac
[ $# -le 1 ] || usage
[ "$MODE" = list ] || [ -n "$HOST" ] || usage

cd "$SRC"
O="$SRC/$OUT"
STRIP="$SRC/third_party/llvm-build/Release+Asserts/bin/llvm-strip"
GN="$SRC/buildtools/linux64/gn"

if systemctl --user is-active --quiet "$UNIT" || pgrep -f -- "siso ninja .*-C $OUT( |\$)" > /dev/null; then
    echo "a build of $OUT is running; refusing to deploy" >&2
    exit 1
fi
[ -x "$O/chrome" ] || { echo "$O/chrome not built" >&2; exit 1; }

VERSION="${VERSION:-$(sed -n 's/^#define CHROME_VERSION_STRING "\(.*\)"$/\1/p' "$O/gen/chrome/common/chrome_version.h")}"
[[ $VERSION =~ ^[A-Za-z0-9._+-]+$ ]] || { echo "bad version '$VERSION'" >&2; exit 1; }

elf=(chrome chrome_crashpad_handler)
opt_elf=(libEGL.so libGLESv2.so libvulkan.so.1 libvk_swiftshader.so lib/libc++.so
         libqt5_shim.so libqt6_shim.so liboptimization_guide_internal.so
         libLiteRtWebGpuAccelerator.so)
res=(resources.pak icudtl.dat)
opt_res=(vk_swiftshader_icd.json default_apps WidevineCdm)
if [ -f "$O/chrome_100_percent.pak" ]; then
    res+=(chrome_100_percent.pak chrome_200_percent.pak)
else
    res+=(theme_resources_100_percent.pak ui_resources_100_percent.pak)
fi
if [ -f "$O/v8_context_snapshot.bin" ]; then
    res+=(v8_context_snapshot.bin)
else
    res+=(snapshot_blob.bin)
fi
if [ -f "$O/MEIPreload/manifest.json" ]; then
    res+=(MEIPreload/manifest.json MEIPreload/preloaded_data.pb)
fi
for f in "$O"/locales/*.pak; do
    res+=("locales/${f##*/}")
done

if grep -Eq '^[[:space:]]*is_component_build[[:space:]]*=[[:space:]]*true' "$O/args.gn"; then
    while IFS= read -r p; do
        case "$p" in ../*) continue ;; esac
        p=${p#./}
        case "$p" in *.so|*.so.[0-9]*) ;; *) continue ;; esac
        case "$p" in libVkLayer_khronos_validation.so|libVkICD_mock_icd.so) continue ;; esac
        opt_elf+=("$p")
    done < <("$GN" desc "$OUT" //chrome:chrome runtime_deps)
fi

declare -A seen=()
files_elf=() files_res=()
for f in "${elf[@]}"; do
    [ -e "$O/$f" ] || { echo "missing required $f" >&2; exit 1; }
    seen[$f]=1; files_elf+=("$f")
done
for f in "${opt_elf[@]}"; do
    [ -e "$O/$f" ] && [ -z "${seen[$f]:-}" ] || continue
    seen[$f]=1; files_elf+=("$f")
done
for f in "${res[@]}"; do
    [ -e "$O/$f" ] || { echo "missing required $f" >&2; exit 1; }
    seen[$f]=1; files_res+=("$f")
done
for f in "${opt_res[@]}"; do
    [ -e "$O/$f" ] && [ -z "${seen[$f]:-}" ] || continue
    seen[$f]=1; files_res+=("$f")
done

if [ "$MODE" = list ]; then
    printf '%s\n' "${files_elf[@]}" "${files_res[@]}"
    exit 0
fi

STAGE="$B/deploy-stage/${OUT##*/}"
mkdir -p "$STAGE"
find "$STAGE" -type l -delete
for f in "${files_elf[@]}"; do
    s="$O/$f" d="$STAGE/$f"
    mkdir -p "${d%/*}"
    if [ ! -f "$d" ] || [ "$s" -nt "$d" ] || [ "$d" -nt "$s" ]; then
        nice -n19 ionice -c3 "$STRIP" --strip-debug --strip-unneeded -o "$d.tmp" "$s"
        chmod --reference="$s" "$d.tmp"
        touch -r "$s" "$d.tmp"
        mv -f "$d.tmp" "$d"
    fi
done
for f in "${files_res[@]}"; do
    d="$STAGE/$f"
    mkdir -p "${d%/*}"
    ln -sfn "$O/$f" "$d"
done
while IFS= read -r -d '' f; do
    rel=${f#"$STAGE"/}
    [ -n "${seen[$rel]:-}" ] || rm -f "$f"
done < <(find "$STAGE" -type f -print0)
find "$STAGE" -mindepth 1 -type d -empty -delete
echo "version $VERSION, staged $(du -shL "$STAGE" | cut -f1) in $STAGE"

prepare=:
[ "$MODE" = dry ] || prepare="mkdir -p '$BASE/$VERSION'"
pre=$(ssh "$HOST" "$prepare &&
    if command -v rsync > /dev/null; then echo rsync=1; else echo rsync=0; fi
    if command -v zstd > /dev/null; then echo zstd=1; else echo zstd=0; fi
    echo prev=\$(readlink '$BASE/current' 2> /dev/null)")
remote_rsync=$(sed -n 's/^rsync=//p' <<< "$pre")
remote_zstd=$(sed -n 's/^zstd=//p' <<< "$pre")
prev=$(sed -n 's/^prev=//p' <<< "$pre")
prev=${prev%/}
prev=${prev##*/}
echo "headset: rsync=$remote_rsync zstd=$remote_zstd current=${prev:-none}"

if [ "$remote_rsync" = 1 ]; then
    opts=(-a --copy-links --delete-delay --delay-updates --compress --info=stats1)
    if [ -n "$prev" ] && [ "$prev" != "$VERSION" ]; then
        opts+=("--link-dest=../../$prev/$SUB")
    fi
    [ "$MODE" = dry ] && opts+=(--dry-run --itemize-changes)
    rsync "${opts[@]}" "$STAGE/" "$HOST:$BASE/$VERSION/$SUB/"
else
    if [ "$MODE" = dry ]; then
        echo "no rsync on $HOST; a real run would stream a full tar of $STAGE"
        exit 0
    fi
    unpack="rm -rf '$BASE/$VERSION.new' && mkdir -p '$BASE/$VERSION.new/$SUB' &&"
    if [ "$remote_zstd" = 1 ] && command -v zstd > /dev/null; then
        tar -C "$STAGE" -chf - . | zstd -T0 -3 -q |
            ssh "$HOST" "$unpack zstd -dcq | tar -C '$BASE/$VERSION.new/$SUB' -xf - &&
                rm -rf '$BASE/$VERSION' && mv '$BASE/$VERSION.new' '$BASE/$VERSION'"
    else
        tar -C "$STAGE" -chf - . |
            ssh -C "$HOST" "$unpack tar -C '$BASE/$VERSION.new/$SUB' -xf - &&
                rm -rf '$BASE/$VERSION' && mv '$BASE/$VERSION.new' '$BASE/$VERSION'"
    fi
fi

[ "$MODE" = dry ] && exit 0
ssh "$HOST" "cd '$BASE' && ln -sfn '$VERSION' current.new && mv -Tf current.new current && echo \"current -> \$(readlink current)\""
