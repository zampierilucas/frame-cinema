#!/usr/bin/env python3
# usage: prep_textures.py <dir with the Poly Haven 2k EXRs> <out dir>
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

SNOW_MEAN = 0.78
DECK_SATURATION = 0.5
SNOW_RELIEF = 0.75


def read_exr(path: Path, channels: str) -> np.ndarray:
    size = subprocess.run(["magick", "identify", "-format", "%w %h", str(path)], check=True,
                          capture_output=True, text=True).stdout.split()
    raw = subprocess.run(["magick", str(path), "-depth", "32", "-define", "quantum:format=floating-point",
                          f"{channels.lower()}:-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(int(size[1]), int(size[0]), len(channels)).astype(np.float64)


def to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def to_srgb(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(np.maximum(c, 0.0), 1 / 2.4) - 0.055)


def blur_wrap(image: np.ndarray, sigma: float) -> np.ndarray:
    h, w = image.shape[:2]
    fy = np.fft.fftfreq(h)[:, None]
    fx = np.fft.fftfreq(w)[None, :]
    kernel = np.exp(-2.0 * (np.pi * sigma) ** 2 * (fx * fx + fy * fy))
    return np.stack([np.real(np.fft.ifft2(np.fft.fft2(image[..., c]) * kernel)) for c in range(image.shape[2])], axis=-1)


def save_srgb(path: Path, linear: np.ndarray) -> None:
    Image.fromarray(np.round(np.clip(to_srgb(np.clip(linear, 0, 1)), 0, 1) * 255).astype(np.uint8)).save(path)


def save_normal(path: Path, encoded: np.ndarray, strength: float = 1.0) -> None:
    xy = encoded[..., :2] * 2.0 - 1.0
    xy = (xy - xy.reshape(-1, 2).mean(0)) * strength
    xy /= np.maximum(1.0, np.linalg.norm(xy, axis=-1, keepdims=True) / 0.95)
    z = np.sqrt(np.maximum(1.0 - (xy * xy).sum(-1, keepdims=True), 0.0))
    normal = np.concatenate([xy, z], axis=-1) * 0.5 + 0.5
    Image.fromarray(np.round(np.clip(normal, 0, 1) * 255).astype(np.uint8)).save(path)


def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    report = {}
    deck = to_linear(np.clip(read_exr(src / "wood_floor_deck_diff_2k.exr", "RGB"), 0, 1))
    deck *= np.clip(read_exr(src / "wood_floor_deck_ao_2k.exr", "R"), 0, 1)
    luminance = deck @ np.array([0.2126, 0.7152, 0.0722])
    deck = luminance[..., None] + (deck - luminance[..., None]) * DECK_SATURATION
    save_srgb(out / "deck-albedo.png", deck)
    save_normal(out / "deck-normal.png", read_exr(src / "wood_floor_deck_nor_gl_2k.exr", "RGB"))
    report["deck"] = {"mean_linear_albedo": [round(float(v), 5) for v in deck.reshape(-1, 3).mean(0)]}
    snow = to_linear(np.clip(read_exr(src / "snow_02_diff_2k.exr", "RGB"), 0, 1))
    snow = np.maximum(snow, blur_wrap(snow, 12.0) * 0.95)
    source_mean = snow.reshape(-1, 3).mean(0)
    snow *= SNOW_MEAN / float(source_mean.mean())
    save_srgb(out / "snow-albedo.png", snow)
    save_normal(out / "snow-normal.png", read_exr(src / "snow_02_nor_gl_2k.exr", "RGB"), SNOW_RELIEF)
    report["snow"] = {"source_mean_linear": [round(float(v), 5) for v in source_mean],
                      "mean_linear_albedo": [round(float(v), 5) for v in snow.reshape(-1, 3).mean(0)]}
    print("SNOWPORCH_TEXTURES " + json.dumps(report))


if __name__ == "__main__":
    main()
