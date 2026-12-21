#!/usr/bin/env python3
# usage: prep_textures.py <sources dir> <out dir>
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

# name: (folder, diffuse, normal, ao, crop rows of the diffuse/normal or None)
MATERIALS = {
    "tatami": ("tatami_mat", "tatami_mat_diff_4k.exr", "tatami_mat_nor_gl_4k.exr", "tatami_mat_ao_4k.exr", None),
    "hinoki": ("hinoki_planks", "hinoki_planks_diff_4k.exr", "hinoki_planks_nor_gl_4k.exr", "hinoki_planks_ao_4k.exr", None),
    "cedar": ("japanese_cedar_planks", "japanese_cedar_planks_diff_2k.exr", "japanese_cedar_planks_nor_gl_2k.exr", "japanese_cedar_planks_ao_2k.exr", None),
    "gravel": ("gravel_floor", "gravel_floor_diff_2k.exr", "gravel_floor_nor_gl_2k.exr", "gravel_floor_ao_2k.exr", None),
    "plaster": ("clay_plaster", "clay_plaster_diff_2k.exr", "clay_plaster_nor_gl_2k.exr", "clay_plaster_ao_2k.exr", None),
    "rock": ("rock_moss_set_01", "rock_moss_set_01_diff_4k.exr", "rock_moss_set_01_nor_gl_2k.exr", "rock_moss_set_01_ao_4k.exr", 2752 / 4096),
    "lantern": ("wooden_lantern_01", "wooden_lantern_01_diff_1k.exr", "wooden_lantern_01_nor_gl_1k.exr", "wooden_lantern_01_ao_1k.exr", None),
    "moss": ("Moss002", "Moss002_2K-PNG_Color.png", "Moss002_2K-PNG_NormalGL.png", "Moss002_2K-PNG_AmbientOcclusion.png", None),
}

def read(path: Path, channels: str) -> np.ndarray:
    size = subprocess.run(["magick", "identify", "-format", "%w %h\n", str(path)], check=True,
                          capture_output=True, text=True).stdout.split()
    w, h = int(size[0]), int(size[1])
    raw = subprocess.run(["magick", str(path), "-depth", "32", "-define", "quantum:format=floating-point",
                          f"{channels.lower()}:-"], check=True, capture_output=True).stdout
    data = np.frombuffer(raw, dtype=np.float32).reshape(h, w, len(channels))
    if path.suffix.lower() == ".png":
        data = data / max(float(data.max()), 1.0) if data.max() > 1.5 else data
    return data

def to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)

def to_srgb(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(np.maximum(c, 0.0), 1 / 2.4) - 0.055)

def crop(a: np.ndarray, fraction) -> np.ndarray:
    return a if fraction is None else a[: int(round(a.shape[0] * fraction))]

def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    report = {}
    for name, (folder, diff_name, nor_name, ao_name, fraction) in MATERIALS.items():
        diff = crop(np.clip(read(src / folder / diff_name, "RGB"), 0.0, 1.0), fraction)
        ao = np.clip(read(src / folder / ao_name, "R"), 0.0, 1.0)
        if ao.shape[:2] != diff.shape[:2] and fraction is not None:
            ao = crop(ao, fraction)
        if ao.shape[:2] != diff.shape[:2]:
            ao = np.asarray(Image.fromarray(ao[..., 0]).resize((diff.shape[1], diff.shape[0]), Image.BILINEAR))[..., None]
        nor = crop(np.clip(read(src / folder / nor_name, "RGB"), 0.0, 1.0), fraction)
        albedo = to_linear(diff) * ao
        Image.fromarray(np.round(np.clip(to_srgb(albedo), 0, 1) * 255).astype(np.uint8)).save(out / f"{name}-albedo.png")
        Image.fromarray(np.round(nor * 255).astype(np.uint8)).save(out / f"{name}-normal.png")
        used = albedo.max(axis=2) > 0.003
        report[name] = {"mean_linear_albedo": [round(float(albedo[..., i][used].mean()), 5) for i in range(3)],
                        "albedo_size": [int(diff.shape[1]), int(diff.shape[0])], "normal_size": [int(nor.shape[1]), int(nor.shape[0])],
                        "crop_v": fraction}
        print(name, json.dumps(report[name]), flush=True)
    (out / "textures.json").write_text(json.dumps(report, indent=2) + "\n")

if __name__ == "__main__":
    main()
