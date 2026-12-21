#!/usr/bin/env python3
# usage: prep_layers.py <sources dir> <out dir> <lighthouse-build.json>
import json
import os
import sys
from pathlib import Path

os.environ["OPENCV_IO_ENABLE_OPENEXR"] = "1"
import cv2
import numpy as np

def read(path: Path, channels: int) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    assert image is not None, path
    if image.ndim == 2:
        image = image[..., None]
    image = image[..., :3][..., ::-1] if image.shape[2] >= 3 else image
    return np.ascontiguousarray(image[..., :channels]).astype(np.float32)

def to_linear(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)

def to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)

def fit(image: np.ndarray, size: int) -> np.ndarray:
    if image.shape[0] == size and image.shape[1] == size:
        return image
    resized = cv2.resize(image, (size, size), interpolation=cv2.INTER_AREA)
    return resized if resized.ndim == 3 else resized[..., None]

def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    config = json.loads(Path(sys.argv[3]).read_text())
    out.mkdir(parents=True, exist_ok=True)
    report = {}
    for group in ("shell_layers", "prop_layers"):
        for layer in config[group]:
            name, size = layer["name"], int(layer["size"])
            diff = fit(to_linear(read(src / layer["albedo"], 3)), size)
            ao = fit(np.clip(read(src / layer["ao"], 1), 0.0, 1.0), size)
            normal = fit(np.clip(read(src / layer["normal"], 3), 0.0, 1.0), size)
            albedo = diff * (1.0 - float(layer.get("ao_strength", 1.0)) * (1.0 - ao))
            rgb = np.round(to_srgb(albedo) * 255.0).astype(np.uint8)
            cv2.imwrite(str(out / f"{name}-albedo.png"), rgb[..., ::-1])
            cv2.imwrite(str(out / f"{name}-normal.png"), np.round(normal * 255.0).astype(np.uint8)[..., ::-1])
            report[name] = {"size": size, "mean_linear_albedo": [round(float(v), 5) for v in albedo.reshape(-1, 3).mean(0)]}
            print("LIGHTHOUSE_LAYER", name, json.dumps(report[name]), flush=True)
    (out / "layers.json").write_text(json.dumps(report, indent=2) + "\n")

if __name__ == "__main__":
    main()
