#!/usr/bin/env python3
# usage: package_lighthouse.py <app/lighthouse> --triangles <room metrics triangles> --draw-calls <n>
import argparse
import hashlib
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("root")
parser.add_argument("--triangles", type=int, required=True)
parser.add_argument("--draw-calls", type=int, required=True)
args = parser.parse_args()
root = Path(args.root)
files = {}
for path in sorted(root.iterdir()):
    if path.is_file() and path.name != "package.json" and not path.name.endswith(".uid"):
        data = path.read_bytes()
        files[path.name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
config = json.loads((Path(__file__).resolve().parents[1] / "lighthouse-build.json").read_text())
sources = ["https://polyhaven.com/a/kloppenheim_02_puresky"]
for layer in config["prop_layers"] + config["shell_layers"]:
    if layer["source"] not in sources:
        sources.append(layer["source"])
package = {
    "schema": 1,
    "revision": json.loads((root / "lighthouse.json").read_text())["revision"],
    "name": "Lighthouse",
    "license": "CC0-1.0",
    "verified": "2026-11-22",
    "sources": sources,
    "triangles": args.triangles,
    "draw_calls": args.draw_calls,
    "texture_bytes": sum(entry["bytes"] for name, entry in files.items() if name.endswith(".res")),
    "files": files,
}
(root / "package.json").write_text(json.dumps(package, indent=2) + "\n")
print("LIGHTHOUSE_PACKAGE", len(files), "files", package["texture_bytes"], "texture bytes")
