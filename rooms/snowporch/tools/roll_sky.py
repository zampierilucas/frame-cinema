#!/usr/bin/env python3
# usage: roll_sky.py --input <kloppenheim_02_puresky_8k.exr> --output <rolled.exr> [--preview <1k.exr>] [--moon-azimuth -155]
# Azimuth 0 is the screen, positive to the right.
import argparse
import json
import subprocess

import numpy as np

parser = argparse.ArgumentParser()
parser.add_argument("--input", required=True)
parser.add_argument("--output", required=True)
parser.add_argument("--preview")
parser.add_argument("--moon-azimuth", type=float, default=-155.0)
args = parser.parse_args()

width, height = (int(v) for v in subprocess.run(["magick", "identify", "-format", "%w %h", args.input], check=True,
                                                capture_output=True, text=True).stdout.split())
assert width == 2 * height
raw = subprocess.run(["magick", args.input, "-depth", "32", "-define", "quantum:format=floating-point", "rgb:-"],
                     check=True, capture_output=True).stdout
sky = np.frombuffer(raw, dtype=np.float32).reshape(height, width, 3)
lum = sky[: height // 2] @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
row, column = np.unravel_index(int(np.argmax(lum)), lum.shape)
moon_u = (column + 0.5) / width
target_u = args.moon_azimuth / 360.0 + 0.5
roll = int(round((target_u - moon_u) * width)) % width
sky = np.roll(sky, roll, axis=1)
np.clip(sky, 0.0, 65000.0, out=sky)


def write(path, image):
    h, w, _ = image.shape
    subprocess.run(["magick", "-size", f"{w}x{h}", "-depth", "32", "-define", "quantum:format=floating-point", "rgb:-",
                    "-define", "exr:color-type=RGB", path], input=np.ascontiguousarray(image).tobytes(), check=True)


write(args.output, sky)
if args.preview:
    small = sky.reshape(height // 8, 8, width // 8, 8, 3).mean(axis=(1, 3))
    write(args.preview, small.astype(np.float32))
info = {"source_width": width, "roll_columns": roll, "moon_elevation": round(90.0 - (row + 0.5) / height * 180.0, 3),
        "moon_azimuth": round(((column + roll + 0.5) / width - 0.5) * 360.0, 3), "moon_peak": float(lum[row, column])}
print("SNOWPORCH_SKY_ROLL " + json.dumps(info))
