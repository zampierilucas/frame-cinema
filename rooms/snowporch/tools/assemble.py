#!/usr/bin/env python3
# usage: assemble.py --build <blender output dir> --sky <compose_sky output dir> --textures <prep_textures output dir>
#        --app <worktree>/app --godot <godot binary> [--only json]
import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path


REVISION = "snow-porch-v1"
SOURCES = ["https://polyhaven.com/a/snow_02", "https://polyhaven.com/a/wood_floor_deck",
           "https://polyhaven.com/a/kloppenheim_02_puresky"]
TUNING = {
    "exposure": 0.15,
    "tint": [0.92, 0.97, 1.08],
    "agx_contrast": 1.25,
    "far_blend": [55.0, 105.0],
    "snow_relief": 0.5,
    "wood_relief": 0.7,
    "wood_gain": 7.0,
    "wood_spill_gain": 0.4,
    "snow_spill_gain": 0.3,
}
HERE = Path(__file__).resolve().parent


def run_godot(godot, args):
    with tempfile.TemporaryDirectory() as project:
        (Path(project) / "project.godot").write_text('config_version=5\n\n[application]\nconfig/name="snowporch-pack"\n')
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS")}
        cmd = ["chrt", "-i", "0", godot, "--headless", "--xr-mode", "off", "--path", project,
               "--script", str(HERE / "pack_snowporch.gd"), "--"] + args
        result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=3600)
        lines = [line for line in result.stdout.splitlines() if line.startswith("SNOWPORCH_PACK")]
        errors = [line for line in (result.stdout + result.stderr).splitlines() if "ERROR" in line]
        if not lines or errors:
            raise SystemExit("pack failed: " + " ".join(args) + "\n" + "\n".join(errors[:10]))
        print(lines[-1], flush=True)


def bin_stats(path):
    data = path.read_bytes()
    magic, surfaces = struct.unpack_from("<II", data, 0)
    offset = 8
    triangles = 0
    for _ in range(surfaces):
        _, count, indices = struct.unpack_from("<III", data, offset)
        offset += 12 + count * 40 + indices * 4
        triangles += indices // 3
    assert offset == len(data)
    return surfaces, triangles


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--build", required=True)
    p.add_argument("--sky", required=True)
    p.add_argument("--textures", required=True)
    p.add_argument("--app", required=True)
    p.add_argument("--godot", required=True)
    p.add_argument("--sky-size", default="8192x4096")
    p.add_argument("--cap-size", type=int, default=1536)
    p.add_argument("--only", default="")
    args = p.parse_args()
    build, sky, textures = Path(args.build), Path(args.sky), Path(args.textures)
    room = Path(args.app) / "snowporch"
    room.mkdir(parents=True, exist_ok=True)
    if args.only != "json":
        sw, sh = args.sky_size.split("x")
        run_godot(args.godot, ["hdr", f"input={sky / 'sky.raw'}", f"width={sw}", f"height={sh}", f"output={room / 'sky.res'}"])
        run_godot(args.godot, ["hdr", f"input={sky / 'sky-cap.raw'}", f"width={args.cap_size}", f"height={args.cap_size}",
                               f"output={room / 'sky-cap.res'}"])
        info = json.loads((build / "build.json").read_text())
        for name, key in (("porch-lighting", "porch_bake"), ("snow-lighting", "snow_bake")):
            w, h = info[key]["width"], info[key]["height"]
            run_godot(args.godot, ["hdr", f"input={build / (name + '.raw')}", f"width={w}", f"height={h}", f"output={room / (name + '.res')}"])
        for name in ("deck", "snow"):
            run_godot(args.godot, ["albedo", f"input={textures / (name + '-albedo.png')}", f"output={room / (name + '-albedo.res')}"])
            run_godot(args.godot, ["normal", f"input={textures / (name + '-normal.png')}", f"output={room / (name + '-normal.res')}"])
        for name in ("porch.bin", "snow.bin"):
            shutil.copyfile(build / name, room / name)
    info = json.loads((build / "build.json").read_text())
    for entry in info.values():
        if isinstance(entry, dict):
            entry.pop("path", None)
    composed = json.loads((sky / "sky.json").read_text())
    metadata = {"schema": 1, "revision": REVISION, "tuning": TUNING, "cap": composed["cap"], "sky": composed["sky"],
                "build": info}
    (room / "snowporch.json").write_text(json.dumps(metadata, indent=2) + "\n")
    triangles = 0
    draw_calls = 1
    for name in ("porch.bin", "snow.bin"):
        surfaces, count = bin_stats(room / name)
        draw_calls += surfaces
        triangles += count
    files = {}
    for path in sorted(room.iterdir()):
        if path.is_file() and path.name != "package.json" and not path.name.endswith(".uid"):
            data = path.read_bytes()
            files[path.name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    package = {
        "schema": 1,
        "revision": REVISION,
        "name": "Snow Porch",
        "license": "CC0-1.0",
        "verified": "2026-11-22",
        "sources": SOURCES,
        "triangles": triangles,
        "draw_calls": draw_calls,
        "texture_bytes": sum(entry["bytes"] for name, entry in files.items() if name.endswith(".res")),
        "files": files,
    }
    (room / "package.json").write_text(json.dumps(package, indent=2) + "\n")
    print("SNOWPORCH_PACKAGE " + json.dumps({"files": len(files), "triangles": triangles, "draw_calls": draw_calls,
                                             "texture_bytes": package["texture_bytes"]}))


if __name__ == "__main__":
    main()
