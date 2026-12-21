#!/usr/bin/env python3
# usage: compose_sky.py --sky <sky-rolled.exr> --terrain <pano-terrain.exr> --distance <pano-distance.exr>
#        --rows <first,last> --out <dir> [--json snowporch.json] [--haze-km 24] [--preview <png>]
import argparse
import json
import math
import subprocess
from pathlib import Path

import numpy as np

parser = argparse.ArgumentParser()
parser.add_argument("--sky", required=True)
parser.add_argument("--terrain", required=True)
parser.add_argument("--distance", required=True)
parser.add_argument("--rows", required=True)
parser.add_argument("--out", required=True)
parser.add_argument("--json")
parser.add_argument("--haze-km", type=float, default=24.0)
parser.add_argument("--haze-gain", type=float, default=0.85)
parser.add_argument("--cap-degrees", type=float, default=30.0)
parser.add_argument("--cap-size", type=int, default=1536)
parser.add_argument("--preview")
args = parser.parse_args()


def size_of(path):
    return tuple(int(v) for v in subprocess.run(["magick", "identify", "-format", "%w %h", path], check=True,
                                                capture_output=True, text=True).stdout.split())


def read(path, channels):
    w, h = size_of(path)
    raw = subprocess.run(["magick", path, "-depth", "32", "-define", "quantum:format=floating-point", f"{channels.lower()}:-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(h, w, len(channels))


sky = read(args.sky, "RGB").copy()
height, width, _ = sky.shape
row0, row1 = (int(v) for v in args.rows.split(","))
terrain = read(args.terrain, "RGBA").astype(np.float64)
distance = read(args.distance, "RGBA").astype(np.float64)
assert terrain.shape[:2] == (row1 - row0, width), (terrain.shape, row0, row1, width)
alpha = np.clip(terrain[..., 3:4], 0.0, 1.0)
km = distance[..., 0:1] / np.maximum(distance[..., 3:4], 1e-6)

horizon_rows = slice(int(height * (90.0 - 2.5) / 180.0), int(height * (90.0 - 0.5) / 180.0))
kernel = 129
smooth = np.empty((width, 3))
row = sky[horizon_rows].astype(np.float64).mean(axis=0)
padded = np.concatenate([row[-kernel:], row, row[:kernel]])
csum = np.cumsum(np.concatenate([np.zeros((1, 3)), padded]), axis=0)
for c in range(3):
    smooth[:, c] = (csum[kernel + kernel // 2 + 1:kernel + kernel // 2 + 1 + width, c] - csum[kernel - kernel // 2:kernel - kernel // 2 + width, c]) / kernel
haze = smooth[None, :, :] * args.haze_gain
transmit = np.exp(-km / args.haze_km)
lit = terrain[..., :3] * transmit + haze * alpha * (1.0 - transmit)
band = lit + sky[row0:row1].astype(np.float64) * (1.0 - alpha)
sky[row0:row1] = band.astype(np.float32)
bottom = band[-1]
sky[row1:] = bottom[None, :, :].astype(np.float32)
np.clip(sky, 0.0, 65000.0, out=sky)
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
sky.tofile(out / "sky.raw")

cap_tan = math.tan(math.radians(args.cap_degrees))
reach = math.degrees(math.atan(cap_tan * math.sqrt(2.0))) + 1.0
rows = min(height, int(math.ceil(height * reach / 180.0)) + 2)
pano = sky[:rows].astype(np.float64)
texel = 2.0 * cap_tan / args.cap_size
theta = (np.arange(rows) + 0.5) * math.pi / height
box = np.clip(np.rint(texel * np.cos(theta) / (2.0 * math.pi / width * np.sin(theta))), 1, width).astype(int)
padded = np.concatenate([pano, pano], axis=1)
total = np.concatenate([np.zeros((rows, 1, 3)), np.cumsum(padded, axis=1)], axis=1)
filtered = np.empty_like(pano)
for r in range(rows):
    k = box[r]
    start = (np.arange(width) - k // 2) % width
    filtered[r] = (total[r, start + k] - total[r, start]) / k
centres = (np.arange(args.cap_size) + 0.5) / args.cap_size * 2.0 - 1.0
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
cap.astype(np.float32).tofile(out / "sky-cap.raw")

info = {
    "sky": {"width": width, "height": height, "band_rows": [row0, row1], "haze_km": args.haze_km, "haze_gain": args.haze_gain,
            "terrain_coverage": round(float(alpha.mean()), 4)},
    "cap": {"degrees": args.cap_degrees, "size": args.cap_size, "mean": [round(float(c), 5) for c in cap.mean(axis=(0, 1))]},
}
if args.json:
    path = Path(args.json)
    metadata = json.loads(path.read_text()) if path.exists() else {}
    metadata.update(info)
    path.write_text(json.dumps(metadata, indent=2) + "\n")
if args.preview:
    from PIL import Image
    keep = (height // 2 + height // 6) // 4 * 4
    small = sky[:keep].reshape(keep // 4, 4, width // 4, 4, 3).mean(axis=(1, 3)) * 0.6
    small = small / (1.0 + small)
    small = np.where(small <= 0.0031308, small * 12.92, 1.055 * np.power(np.maximum(small, 0), 1 / 2.4) - 0.055)
    Image.fromarray(np.clip(small * 255 + 0.5, 0, 255).astype(np.uint8)).save(args.preview)
print("SNOWPORCH_SKY " + json.dumps(info))
