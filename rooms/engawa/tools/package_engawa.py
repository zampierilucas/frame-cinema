#!/usr/bin/env python3
# usage: package_engawa.py <app/engawa> --tuning rooms/engawa/tuning.json --triangles <n> --draw-calls <n>
import argparse
import hashlib
import json
from pathlib import Path

SOURCES = [
    "https://polyhaven.com/a/tatami_mat",
    "https://polyhaven.com/a/hinoki_planks",
    "https://polyhaven.com/a/japanese_cedar_planks",
    "https://polyhaven.com/a/gravel_floor",
    "https://polyhaven.com/a/clay_plaster",
    "https://polyhaven.com/a/rock_moss_set_01",
    "https://polyhaven.com/a/wooden_lantern_01",
    "https://polyhaven.com/a/kloppenheim_07_puresky",
    "https://ambientcg.com/view?id=Moss002",
]

parser = argparse.ArgumentParser()
parser.add_argument("root")
parser.add_argument("--tuning", required=True)
parser.add_argument("--triangles", type=int, required=True)
parser.add_argument("--draw-calls", type=int, required=True)
args = parser.parse_args()
root = Path(args.root)
meta_path = root / "engawa.json"
metadata = json.loads(meta_path.read_text())
tuning = json.loads(Path(args.tuning).read_text())
metadata["schema"] = 1
metadata["revision"] = tuning.pop("revision")
metadata["tuning"] = tuning
meta_path.write_text(json.dumps(metadata, indent=2) + "\n")
files = {}
for path in sorted(root.iterdir()):
    if path.is_file() and path.name != "package.json" and not path.name.endswith(".uid"):
        data = path.read_bytes()
        files[path.name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
package = {
    "schema": 1,
    "revision": metadata["revision"],
    "name": "Engawa Garden",
    "license": "CC0-1.0",
    "verified": "2026-11-22",
    "sources": SOURCES,
    "triangles": args.triangles,
    "draw_calls": args.draw_calls,
    "texture_bytes": sum(entry["bytes"] for name, entry in files.items() if name.endswith(".res")),
    "files": files,
}
(root / "package.json").write_text(json.dumps(package, indent=2) + "\n")
print("ENGAWA_PACKAGE", len(files), "files", package["texture_bytes"], "texture bytes")
