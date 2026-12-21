#!/usr/bin/env python3
# usage: prep_textures.py <downloads dir> <asset> <res> <out dir> <name>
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
    src, asset, res, out, name = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4]), sys.argv[5]
    out.mkdir(parents=True, exist_ok=True)
    diff = np.clip(read_exr(src / f"{asset}_diff_{res}.exr", "RGB"), 0.0, 1.0)
    ao = np.clip(read_exr(src / f"{asset}_ao_{res}.exr", "R"), 0.0, 1.0)
    nor = np.clip(read_exr(src / f"{asset}_nor_gl_{res}.exr", "RGB"), 0.0, 1.0)
    albedo = to_linear(diff) * ao
    Image.fromarray(np.round(np.clip(to_srgb(albedo), 0, 1) * 255).astype(np.uint8)).save(out / f"{name}-albedo.png")
    Image.fromarray(np.round(nor * 255).astype(np.uint8)).save(out / f"{name}-normal.png")
    print("OPENAIR_TEXTURE", json.dumps({name: {"mean_linear_albedo": [round(float(albedo[..., i].mean()), 5) for i in range(3)],
                                               "size": [int(diff.shape[1]), int(diff.shape[0])]}}))


if __name__ == "__main__":
    main()
