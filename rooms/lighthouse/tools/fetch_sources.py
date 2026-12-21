#!/usr/bin/env python3
# usage: fetch_sources.py <out dir>
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

API = "https://api.polyhaven.com/files/"
AGENT = {"User-Agent": "frame-cinema-room-build/1.0"}
SKY = ("kloppenheim_02_puresky", "8k")
MODELS = {
    "vintage_radio_transceiver": ["Diffuse", "nor_gl", "AO", "accessories_diff", "accessories_nor_gl", "accessories_ao"],
    "wooden_military_crate": ["Diffuse", "nor_gl", "AO"],
    "metal_stool_02": ["Diffuse", "nor_gl", "AO", "Alpha"],
    "lifebuoy": ["Diffuse", "nor_gl", "AO"],
    "vintage_telephone_wall_clock": ["Diffuse", "nor_gl", "AO", "Alpha"],
    "industrial_caged_sconce": ["Diffuse", "nor_gl", "AO", "emissive"],
}
TEXTURES = {
    "old_wooden_floor_02": ["Diffuse", "nor_gl", "AO"],
    "painted_plaster_wall": ["Diffuse", "nor_gl", "AO"],
    "roof_planks": ["Diffuse", "nor_gl", "AO"],
    "rough_pine_door": ["Diffuse", "nor_gl", "AO"],
}
RES = "2k"

def get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT)) as response:
        return json.load(response)

def fetch(url, md5, path):
    if path.exists() and hashlib.md5(path.read_bytes()).hexdigest() == md5:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".part")
    digest = hashlib.md5()
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT)) as response, open(part, "wb") as out:
        while chunk := response.read(1 << 20):
            digest.update(chunk)
            out.write(chunk)
    if digest.hexdigest() != md5:
        part.unlink()
        raise SystemExit(f"MD5 mismatch for {url}")
    part.rename(path)
    print("FETCHED", path, flush=True)

def main():
    out = Path(sys.argv[1])
    name, res = SKY
    files = get_json(API + name)
    entry = files["hdri"][res]["exr"]
    fetch(entry["url"], entry["md5"], out / name / Path(entry["url"]).name)
    for name, maps in {**MODELS, **TEXTURES}.items():
        files = get_json(API + name)
        if name in MODELS:
            gltf = files["gltf"][RES]["gltf"]
            fetch(gltf["url"], gltf["md5"], out / name / Path(gltf["url"]).name)
            for include, info in gltf["include"].items():
                if include.endswith(".bin"):
                    fetch(info["url"], info["md5"], out / name / include)
        for key in maps:
            entry = files[key][RES]["exr"]
            fetch(entry["url"], entry["md5"], out / name / Path(entry["url"]).name)
    print("SOURCES_OK", out)

main()
