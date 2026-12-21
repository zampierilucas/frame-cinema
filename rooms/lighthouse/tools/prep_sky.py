#!/usr/bin/env python3
# usage: prep_sky.py <8K equirect exr> <out dir> --moon-azimuth <deg, + to the right of the screen> [--json lighthouse.json]
import argparse
import json
import math
import os
from pathlib import Path

os.environ["OPENCV_IO_ENABLE_OPENEXR"] = "1"
import cv2
import numpy as np

parser = argparse.ArgumentParser()
parser.add_argument("source")
parser.add_argument("out")
parser.add_argument("--moon-azimuth", type=float, required=True)
parser.add_argument("--bake-width", type=int, default=2048)
parser.add_argument("--json")
args = parser.parse_args()

image = cv2.imread(args.source, cv2.IMREAD_UNCHANGED)
assert image is not None and image.shape[1] == 2 * image.shape[0], args.source
sky = np.ascontiguousarray(image[..., :3][..., ::-1]).astype(np.float32)
height, width = sky.shape[:2]
lum = sky @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
upper = lum[: height // 2]
peak_y, peak_x = np.unravel_index(int(np.argmax(upper)), upper.shape)
box = upper[max(peak_y - 32, 0): peak_y + 33, :]
xs = (np.arange(width) - peak_x + width // 2) % width - width // 2 + peak_x
ys = np.arange(max(peak_y - 32, 0), max(peak_y - 32, 0) + box.shape[0])
weights = np.where(box > 0.05 * upper[peak_y, peak_x], box, 0.0)
moon_x = float((weights * xs[None, :]).sum() / weights.sum())
moon_y = float((weights * ys[:, None]).sum() / weights.sum())
moon_u = (moon_x + 0.5) / width
moon_v = (moon_y + 0.5) / height
cy, cx = int(round(moon_y)), int(round(moon_x)) % width
reach = int(math.ceil(2.0 * height / 180.0))
rows = np.arange(cy - reach, cy + reach + 1)
cols = np.arange(cx - reach, cx + reach + 1) % width
patch = sky[rows][:, cols].astype(np.float64)
patch_lum = patch @ np.array([0.2126, 0.7152, 0.0722])
yy, xx = np.meshgrid(rows - moon_y, (np.arange(cx - reach, cx + reach + 1) - moon_x), indexing="ij")
dist = np.hypot(yy, xx) * 180.0 / height
ring = (dist > 1.0) & (dist < 2.0)
background = np.median(patch[ring], axis=0)
disc = (dist < 1.0) & (patch_lum > 0.01 * upper[peak_y, peak_x])
theta = (rows + 0.5) / height * math.pi
solid = (np.sin(theta) * (2.0 * math.pi / width) * (math.pi / height))[:, None] * np.ones((1, len(cols)))
moon_irradiance = ((patch - background) * (solid * disc)[..., None]).sum(axis=(0, 1))
target_u = 0.5 + args.moon_azimuth / 360.0
roll = int(round((target_u - moon_u) * width)) % width
rolled = np.roll(sky, roll, axis=1)
bake = cv2.resize(rolled, (args.bake_width, args.bake_width // 2), interpolation=cv2.INTER_AREA)
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
assert cv2.imwrite(str(out / "sky-bake.exr"), bake[..., ::-1].astype(np.float32), [cv2.IMWRITE_EXR_TYPE, cv2.IMWRITE_EXR_TYPE_FLOAT])
info = {
    "source_width": width,
    "roll_columns": roll,
    "moon_azimuth": args.moon_azimuth,
    "moon_elevation": round(90.0 - moon_v * 180.0, 3),
    "moon_peak": round(float(upper[peak_y, peak_x]), 1),
    "moon_irradiance": [round(float(v), 6) for v in moon_irradiance],
    "moon_disc_pixels": int(disc.sum()),
    "bake_width": args.bake_width,
    "bake_mean": [round(float(v), 5) for v in bake.reshape(-1, 3).mean(0)],
}
print("LIGHTHOUSE_SKY", json.dumps(info))
if args.json:
    path = Path(args.json)
    metadata = json.loads(path.read_text()) if path.exists() else {}
    metadata["sky"] = info
    path.write_text(json.dumps(metadata, indent=2) + "\n")
