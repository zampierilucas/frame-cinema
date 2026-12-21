#!/usr/bin/env python3
# usage: package_openair.py <app/openair> --triangles <room metrics triangles> --draw-calls <n>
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
package = {
    "schema": 1,
    "revision": json.loads((root / "openair.json").read_text())["revision"],
    "name": "Open-Air Cinema",
    "license": "CC0-1.0",
    "verified": "2026-11-22",
    "sources": ["https://polyhaven.com/a/kloppenheim_02_puresky", "https://polyhaven.com/a/leafy_grass",
                "https://polyhaven.com/a/ash_veneer"],
    "triangles": args.triangles,
    "draw_calls": args.draw_calls,
    "texture_bytes": sum(entry["bytes"] for name, entry in files.items() if name.endswith(".res")),
    "files": files,
}
(root / "package.json").write_text(json.dumps(package, indent=2) + "\n")
print("OPENAIR_PACKAGE", len(files), "files", package["texture_bytes"], "texture bytes")
