#!/usr/bin/env python3
# usage: sky_cap.py --input <8K exr> --roll <columns> --output <cap.exr> [--json openair.json]
import argparse
import json
import math
import subprocess

import numpy as np

parser = argparse.ArgumentParser()
parser.add_argument("--input", required=True)
parser.add_argument("--roll", type=int, required=True)
parser.add_argument("--output", required=True)
parser.add_argument("--degrees", type=float, default=30.0)
parser.add_argument("--size", type=int, default=1536)
parser.add_argument("--json")
args = parser.parse_args()

width, height = (int(v) for v in subprocess.run(["magick", "identify", "-format", "%w %h", args.input], check=True, capture_output=True, text=True).stdout.split())
assert width == 2 * height
cap_tan = math.tan(math.radians(args.degrees))
reach = math.degrees(math.atan(cap_tan * math.sqrt(2.0))) + 1.0
rows = min(height, int(math.ceil(height * reach / 180.0)) + 2)
raw = subprocess.run(["magick", args.input, "-crop", f"{width}x{rows}+0+0", "+repage", "-depth", "32",
    "-define", "quantum:format=floating-point", "rgb:-"], check=True, capture_output=True).stdout
pano = np.roll(np.frombuffer(raw, dtype=np.float32).reshape(rows, width, 3), args.roll % width, axis=1).astype(np.float64)

texel = 2.0 * cap_tan / args.size
theta = (np.arange(rows) + 0.5) * math.pi / height
box = np.clip(np.rint(texel * np.cos(theta) / (2.0 * math.pi / width * np.sin(theta))), 1, width).astype(int)
padded = np.concatenate([pano, pano], axis=1)
total = np.concatenate([np.zeros((rows, 1, 3)), np.cumsum(padded, axis=1)], axis=1)
filtered = np.empty_like(pano)
for row in range(rows):
    k = box[row]
    start = (np.arange(width) - k // 2) % width
    filtered[row] = (total[row, start + k] - total[row, start]) / k

centres = (np.arange(args.size) + 0.5) / args.size * 2.0 - 1.0
a, b = np.meshgrid(centres * cap_tan, centres * cap_tan)
u = (np.arctan2(a, -b) / (2.0 * math.pi) + 0.5) * width - 0.5
v = np.arccos(1.0 / np.sqrt(1.0 + a * a + b * b)) / math.pi * height - 0.5
u0 = np.floor(u).astype(int)
v0 = np.clip(np.floor(v).astype(int), 0, rows - 2)
fu = (u - np.floor(u))[..., None]
fv = np.clip(v - v0, 0.0, 1.0)[..., None]
cu0 = u0 % width
cu1 = (u0 + 1) % width
cap = (filtered[v0, cu0] * (1 - fu) + filtered[v0, cu1] * fu) * (1 - fv) + (filtered[v0 + 1, cu0] * (1 - fu) + filtered[v0 + 1, cu1] * fu) * fv
subprocess.run(["magick", "-size", f"{args.size}x{args.size}", "-depth", "32", "-define", "quantum:format=floating-point",
    "rgb:-", "-define", "exr:color-type=RGB", args.output], input=cap.astype(np.float32).tobytes(), check=True)
info = {"degrees": args.degrees, "size": args.size, "roll_columns": args.roll % width, "mean": [round(float(c), 5) for c in cap.mean(axis=(0, 1))]}
if args.json:
    with open(args.json) as handle:
        metadata = json.load(handle)
    metadata["cap"] = info
    with open(args.json, "w") as handle:
        json.dump(metadata, handle, indent=2)
        handle.write("\n")
print("OPENAIR_CAP", json.dumps(info))
