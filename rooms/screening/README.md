# Screening Room

A private cinema, 7 m wide and 9.6 m deep inside: four stepped tiers, a velvet
sofa in the front pit and three rows of recliners, dark wood wall panels, warm
wall sconces, a wine velvet proscenium and black velvet masking that follows the
screen width. It uses room index 13 and the folder `app/screening/`.

Only light is baked, at 84-147 texels per metre in each part's own atlas. Colour,
AO and relief come from tiling 2K maps at real scale (velvet 0.28 m, wood panels
2.8 m, carpet 0.6 m). The film lights the room from a second baked map: the
picture's left, middle and right thirds, tinted each frame by Cinema's edge
colours (`set_screen_spill`).

## Tools

| File | What it does |
|---|---|
| `build_interior.py` | Generates the room, seats, curtains, sconces and bake lights in Blender |
| `build_runtime.py` | Prepares the tiling maps, bakes lamp light and screen light per part in Cycles on the CPU, and exports the meshes and `screening.json` |
| `bake-params.json` | Light gains, texture sources and tile sizes, material tints and runtime values |
| `pack_textures.gd` | Packs the bake into BC6H, BC7 and BC5 Godot images |
| `stage_preview.py`, `preview.gd` | Render the room off-screen, and with `--install` copy a bake into `app/screening/`, write its `package.json` and the menu picture |

## Sources

Download into `.local/screening-sources/`:

| Folder | Files | Source |
|---|---|---|
| `velour_velvet/` | `velour_velvet_{diff,nor_gl,ao}_2k.exr` | https://dl.polyhaven.org/file/ph-assets/Textures/exr/2k/velour_velvet/ (CC0, https://polyhaven.com/a/velour_velvet) |
| `dark_paneled_wood/` | `dark_paneled_wood_{diff,nor_gl,ao}_2k.exr` | https://dl.polyhaven.org/file/ph-assets/Textures/exr/2k/dark_paneled_wood/ (CC0, https://polyhaven.com/a/dark_paneled_wood) |
| `carpet012/maps/` | `Carpet012_2K-PNG_{Color,NormalGL,AmbientOcclusion}.png` | `Carpet012_2K-PNG.zip` from https://ambientcg.com/get?file=Carpet012_2K-PNG.zip (CC0 1.0, https://ambientcg.com/view?id=Carpet012) |
| `spruit_sunrise/` | `spruit_sunrise.jpg` (preview screen picture only) | https://dl.polyhaven.org/file/ph-assets/HDRIs/extra/Tonemapped%20JPG/spruit_sunrise.jpg (CC0) |

## Rebuilding

From the repository root:

```sh
B="env -u DISPLAY -u WAYLAND_DISPLAY chrt -i 0 nice -n 19 ionice -c3 blender -b --factory-startup"

# The room as an editable Blender file (optional)
$B --python rooms/screening/build_interior.py -- --output .local/screening-work/screening-interior.blend

# Bake and export (CPU)
$B --python rooms/screening/build_runtime.py -- --output .local/screening-bake --samples 256 --screen-samples 128

# Preview renders in .local/screening-preview/stage; app/ is untouched
python3 rooms/screening/stage_preview.py --bake .local/screening-bake

# Install into app/screening, write package.json and app/environments/screening_room-thumb.png
python3 rooms/screening/stage_preview.py --bake .local/screening-bake --install
```

`--quick` bakes at a quarter of the resolution with 32 samples. `--relight-from
<bake>` re-bakes only the lamp light of an existing bake into a new folder. Light
gains can be overridden on the command line (`--sconce-up`, `--sconce-down`,
`--step`, `--curtain`, `--sconce-glass-emit`, `--sconce-inner-emit`,
`--step-led-emit`).

`stage_preview.py` runs Godot from `~/.local/opt/godot-4.7.2/` unless `GODOT` is
set: headless for packing, and under `xvfb-run` with lavapipe for renders.
`SCREENING_PREVIEW_SHOTS` limits the renders to a comma list of shot names.
