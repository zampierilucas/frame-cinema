#!/usr/bin/env python3
# usage: combine_light.py --sky light-sky.exr --lamp light-lamp.exr --lamp-gain <g> --output lighting.exr [--downsample 2]
import argparse
import json
import subprocess

import numpy as np

def read(path):
    w, h = (int(v) for v in subprocess.run(["magick", "identify", "-format", "%w %h", path], check=True, capture_output=True, text=True).stdout.split())
    raw = subprocess.run(["magick", path, "-depth", "32", "-define", "quantum:format=floating-point", "rgb:-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(h, w, 3).astype(np.float64)

def fill(light, covered):
    levels = []
    v = light * covered[..., None]
    w = covered.astype(np.float64)
    while min(w.shape) > 1:
        levels.append((v, w))
        h, x = w.shape[0] // 2, w.shape[1] // 2
        v = v[: h * 2, : x * 2].reshape(h, 2, x, 2, 3).sum(axis=(1, 3))
        w = w[: h * 2, : x * 2].reshape(h, 2, x, 2).sum(axis=(1, 3))
    out = v / np.maximum(w, 1e-12)[..., None]
    for v, w in reversed(levels):
        up = np.repeat(np.repeat(out, 2, axis=0), 2, axis=1)[: w.shape[0], : w.shape[1]]
        out = np.where(w[..., None] > 0, v / np.maximum(w, 1e-12)[..., None], up)
    return out

parser = argparse.ArgumentParser()
parser.add_argument("--sky", required=True)
parser.add_argument("--lamp", required=True)
parser.add_argument("--lamp-gain", type=float, required=True)
parser.add_argument("--output", required=True)
parser.add_argument("--downsample", type=int, default=1)
args = parser.parse_args()
sky, lamp = read(args.sky), read(args.lamp)
covered = (sky.max(axis=2) > 0) | (lamp.max(axis=2) > 0)
light = fill(sky + lamp * args.lamp_gain, covered)
k = args.downsample
if k > 1:
    h, w = light.shape[0] // k, light.shape[1] // k
    light = light[: h * k, : w * k].reshape(h, k, w, k, 3).mean(axis=(1, 3))
light = np.clip(light, 0.0, 60000.0).astype(np.float32)
subprocess.run(["magick", "-size", f"{light.shape[1]}x{light.shape[0]}", "-depth", "32", "-define", "quantum:format=floating-point",
                "rgb:-", "-define", "exr:color-type=RGB", "-compress", "zip", args.output], input=light.tobytes(), check=True)
print("ENGAWA_LIGHT", json.dumps({"size": [int(light.shape[1]), int(light.shape[0])], "coverage": round(float(covered.mean()), 4),
                                   "mean": light.reshape(-1, 3).mean(axis=0).round(5).tolist(), "p99": np.percentile(light.max(axis=2), 99).round(4).item()}))
