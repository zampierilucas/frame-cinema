#!/usr/bin/env python3
# usage: write_metadata.py --config lighthouse-build.json --work <work dir> --bake <bake dir> --tuning tuning.json --out <app/lighthouse/lighthouse.json>
import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--config", required=True)
parser.add_argument("--work", required=True)
parser.add_argument("--bake", required=True)
parser.add_argument("--tuning", required=True)
parser.add_argument("--out", required=True)
args = parser.parse_args()

config = json.loads(Path(args.config).read_text())
work = Path(args.work)
bake = json.loads((Path(args.bake) / "bake.json").read_text())
sky = json.loads((work / "sky.json").read_text())
layers = json.loads((work / "layers" / "layers.json").read_text())
groups = {"shell": config["shell_layers"], "props": config["prop_layers"]}
materials = []
for entry in config["materials"]:
    layer = groups[entry["part"]][entry["layer"]]
    tile = float(layer.get("tile_m", 1.0))
    if entry["name"] == "wall":
        tile = float(bake["wall_tile_m"])
    glow = [c * float(entry.get("glow", 0.0)) for c in entry.get("emission", [0.0, 0.0, 0.0])]
    materials.append({"id": entry["id"], "name": entry["name"], "part": entry["part"], "layer": entry["layer"],
                      "tile_m": [tile, tile], "tint": entry["tint"], "relief": entry["relief"], "emission": glow})
metadata = {
    "schema": 1,
    "revision": json.loads(Path(args.tuning).read_text()).get("revision", "lighthouse-v1"),
    "tuning": json.loads(Path(args.tuning).read_text())["tuning"],
    "room": config["room"],
    "screen_bake": config["bake"]["screen"],
    "layers": {group: [layer["name"] for layer in entries] for group, entries in groups.items()},
    "layer_albedo": {name: info["mean_linear_albedo"] for name, info in layers.items()},
    "materials": materials,
    "parts": bake["parts"],
    "props": bake["props"],
    "glow": {"dial": bake["dial"], "sconce": bake["sconce"]},
    "bake": {"blender": bake["blender"], "samples": bake["samples"], "screen_samples": bake["screen_samples"]},
    "sky": sky["sky"],
    "cap": sky.get("cap", {}),
}
Path(args.out).write_text(json.dumps(metadata, indent=2) + "\n")
print("LIGHTHOUSE_METADATA", args.out)
