#!/usr/bin/env python3
# usage: prep_sky.py --input <8K exr> --roll <columns> --bake <sky-bake.exr> [--json openair.json]
import argparse
import json
import math
import subprocess

import numpy as np

parser = argparse.ArgumentParser()
parser.add_argument("--input", required=True)
parser.add_argument("--roll", type=int, required=True)
parser.add_argument("--bake", required=True)
parser.add_argument("--bake-width", type=int, default=2048)
parser.add_argument("--json")
args = parser.parse_args()


def read_exr(path):
    width, height = (int(v) for v in subprocess.run(["magick", "identify", "-format", "%w %h", path], check=True,
                                                    capture_output=True, text=True).stdout.split())
    raw = subprocess.run(["magick", path, "-depth", "32", "-define", "quantum:format=floating-point", "rgb:-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(height, width, 3)


def write_exr(path, image):
    height, width, _ = image.shape
    subprocess.run(["magick", "-size", f"{width}x{height}", "-depth", "32", "-define", "quantum:format=floating-point",
                    "rgb:-", "-define", "exr:color-type=RGB", path], input=image.astype(np.float32).tobytes(), check=True)


def direction(u, v):
    azimuth = (u - 0.5) * 2.0 * math.pi
    elevation = 0.5 * math.pi - v * math.pi
    return np.stack([np.sin(azimuth) * np.cos(elevation), np.sin(elevation) * np.ones_like(azimuth),
                     -np.cos(azimuth) * np.cos(elevation)], axis=-1)


pano = np.roll(read_exr(args.input), args.roll, axis=1)
height, width, _ = pano.shape
assert width == 2 * height and width % args.bake_width == 0
factor = width // args.bake_width
bake = pano.reshape(height // factor, factor, width // factor, factor, 3).mean(axis=(1, 3), dtype=np.float64)
write_exr(args.bake, bake)

luminance = pano @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
row, column = np.unravel_index(int(np.argmax(luminance)), luminance.shape)
moon = direction(np.array((column + 0.5) / width), np.array((row + 0.5) / height)).tolist()

bh, bw, _ = bake.shape
vs = (np.arange(bh) + 0.5) / bh
us = (np.arange(bw) + 0.5) / bw
uu, vv = np.meshgrid(us, vs)
dirs = direction(uu, vv)
solid = (2.0 * math.pi / bw) * (math.pi / bh) * np.sin(vv * math.pi)
upper = dirs[..., 1] > 0.0
ambient = {}
for name, axis in {"+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0), "+z": (0, 0, 1), "-z": (0, 0, -1)}.items():
    weight = np.maximum(dirs @ np.array(axis, dtype=np.float64), 0.0) * solid * upper
    ambient[name] = [round(float(c), 6) for c in (bake * weight[..., None]).sum(axis=(0, 1)) / math.pi]

info = {"source_width": width, "roll_columns": args.roll % width, "roll_turns": (args.roll % width) / width,
        "moon_direction": [round(c, 5) for c in moon],
        "moon_azimuth_deg": round(math.degrees(math.atan2(moon[0], -moon[2])), 2),
        "moon_elevation_deg": round(math.degrees(math.asin(moon[1])), 2),
        "upper_mean": [round(float(c), 6) for c in bake[: bh // 2].reshape(-1, 3).mean(axis=0)],
        "ambient": ambient}
if args.json:
    with open(args.json) as handle:
        metadata = json.load(handle)
    metadata["sky"] = info
    with open(args.json, "w") as handle:
        json.dump(metadata, handle, indent=2)
        handle.write("\n")
print("OPENAIR_SKY", json.dumps(info))
