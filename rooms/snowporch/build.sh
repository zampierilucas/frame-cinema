#!/bin/sh
# usage: rooms/snowporch/build.sh [GODOT=<godot binary>]   (needs blender, magick, curl, python3 with numpy and Pillow)
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
GODOT=${GODOT:-$HOME/.local/opt/godot-4.7.2/Godot_v4.7.2-stable_linux.x86_64}
SRC=$ROOT/.local/src
WORK=$ROOT/.local/work
TOOLS=$ROOT/rooms/snowporch/tools
PH=https://dl.polyhaven.org/file/ph-assets
IDLE="chrt -i 0 nice -n 19 ionice -c3"

fetch() {
	if [ ! -s "$2" ]; then
		curl -fL --retry 3 -o "$2.part" "$1"
		mv "$2.part" "$2"
	fi
}

mkdir -p "$SRC/tex" "$SRC/sky" "$WORK/sky"
for name in wood_floor_deck_diff wood_floor_deck_ao wood_floor_deck_nor_gl; do
	fetch "$PH/Textures/exr/2k/wood_floor_deck/${name}_2k.exr" "$SRC/tex/${name}_2k.exr"
done
for name in snow_02_diff snow_02_nor_gl; do
	fetch "$PH/Textures/exr/2k/snow_02/${name}_2k.exr" "$SRC/tex/${name}_2k.exr"
done
if [ ! -s "$WORK/sky/sky-rolled.exr" ]; then
	fetch "$PH/HDRIs/exr/8k/kloppenheim_02_puresky_8k.exr" "$SRC/sky/kloppenheim_02_puresky_8k.exr"
	$IDLE python3 -I "$TOOLS/roll_sky.py" --input "$SRC/sky/kloppenheim_02_puresky_8k.exr" --output "$WORK/sky/sky-rolled.exr"
fi
$IDLE python3 -I "$TOOLS/prep_textures.py" "$SRC/tex" "$WORK/tex"
env -u DISPLAY -u WAYLAND_DISPLAY $IDLE blender -b --factory-startup --python "$ROOT/rooms/snowporch/build_snowporch.py" -- \
	--sky "$WORK/sky/sky-rolled.exr" --textures "$WORK/tex" --output "$WORK/blender"
$IDLE python3 -I "$TOOLS/compose_sky.py" --sky "$WORK/sky/sky-rolled.exr" --terrain "$WORK/blender/pano-terrain.exr" \
	--distance "$WORK/blender/pano-distance.exr" --rows 1592,2776 --out "$WORK/sky" --json "$WORK/sky/sky.json"
$IDLE python3 -I "$TOOLS/assemble.py" --build "$WORK/blender" --sky "$WORK/sky" --textures "$WORK/tex" --app "$ROOT/app" --godot "$GODOT"
