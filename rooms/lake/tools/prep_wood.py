#!/usr/bin/env python3
# usage: prep_wood.py <downloads/pier> <out dir> [res]
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

def read_exr(path: Path, channels: str) -> np.ndarray:
    raw = subprocess.run(["magick", str(path), "-depth", "32", "-define", "quantum:format=floating-point",
                          f"{channels}:-"], check=True, capture_output=True).stdout
    size = subprocess.run(["magick", "identify", "-format", "%w %h", str(path)], check=True,
                          capture_output=True, text=True).stdout.split()
    w, h = int(size[0]), int(size[1])
    return np.frombuffer(raw, dtype=np.float32).reshape(h, w, len(channels))

def to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)

def to_srgb(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(np.maximum(c, 0.0), 1 / 2.4) - 0.055)

def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    res = sys.argv[3] if len(sys.argv) > 3 else "4k"
    out.mkdir(parents=True, exist_ok=True)
    report = {}
    for part in ("planks", "poles"):
        stem = f"modular_wooden_pier_{part}"
        diff = np.clip(read_exr(src / f"{stem}_diff_{res}.exr", "RGB"), 0.0, 1.0)
        ao = np.clip(read_exr(src / f"{stem}_ao_{res}.exr", "R"), 0.0, 1.0)
        nor = np.clip(read_exr(src / f"{stem}_nor_gl_{res}.exr", "RGB"), 0.0, 1.0)
        albedo = to_linear(diff) * ao
        Image.fromarray(np.round(np.clip(to_srgb(albedo), 0, 1) * 255).astype(np.uint8)).save(out / f"{part}-albedo.png")
        Image.fromarray(np.round(nor * 255).astype(np.uint8)).save(out / f"{part}-normal.png")
        used = ao[..., 0] > 0.05
        report[part] = {"mean_linear_albedo": [round(float(albedo[..., i][used].mean()), 5) for i in range(3)],
                        "size": [int(diff.shape[1]), int(diff.shape[0])]}
    print(json.dumps(report))

if __name__ == "__main__":
    main()
