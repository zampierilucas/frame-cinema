#!/usr/bin/env python3
# usage: fetch_sources.py <dir>   (downloads the CC0 sources into <dir>/<asset>/ and checks Poly Haven's md5s)
import hashlib
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

AGENT = {"User-Agent": "frame-cinema-room-build"}
TEXTURES = {
    "tatami_mat": "4k",
    "hinoki_planks": "4k",
    "japanese_cedar_planks": "2k",
    "gravel_floor": "2k",
    "clay_plaster": "2k",
}
MODELS = {
    "rock_moss_set_01": [("Diffuse", "4k"), ("nor_gl", "2k"), ("AO", "4k")],
    "wooden_lantern_01": [("Diffuse", "1k"), ("nor_gl", "1k"), ("AO", "1k")],
}
SKY = ("kloppenheim_07_puresky", "8k")
MOSS = ("Moss002", "https://ambientcg.com/get?file=Moss002_2K-PNG.zip")

def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=600) as response:
        return response.read()

def save(entry, path):
    if path.exists() and hashlib.md5(path.read_bytes()).hexdigest() == entry["md5"]:
        return
    data = get(entry["url"])
    if hashlib.md5(data).hexdigest() != entry["md5"]:
        sys.exit("md5 mismatch: " + entry["url"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    print("fetched", path)

def main():
    root = Path(sys.argv[1])
    for asset, res in TEXTURES.items():
        files = json.loads(get("https://api.polyhaven.com/files/" + asset))
        for key in ("Diffuse", "nor_gl", "AO"):
            entry = files[key][res]["exr"]
            save(entry, root / asset / entry["url"].rsplit("/", 1)[1])
    for asset, maps in MODELS.items():
        files = json.loads(get("https://api.polyhaven.com/files/" + asset))
        gltf = files["gltf"]["1k"]["gltf"]
        save(gltf, root / asset / gltf["url"].rsplit("/", 1)[1])
        for rel, entry in gltf["include"].items():
            save(entry, root / asset / rel)
        for key, res in maps:
            entry = files[key][res]["exr"]
            save(entry, root / asset / entry["url"].rsplit("/", 1)[1])
    files = json.loads(get("https://api.polyhaven.com/files/" + SKY[0]))
    entry = files["hdri"][SKY[1]]["exr"]
    save(entry, root / SKY[0] / entry["url"].rsplit("/", 1)[1])
    target = root / MOSS[0]
    if not (target / "Moss002_2K-PNG_Color.png").exists():
        with zipfile.ZipFile(io.BytesIO(get(MOSS[1]))) as archive:
            for name in archive.namelist():
                if name.endswith((".png", ".PNG")) and "/" not in name.strip("/"):
                    target.mkdir(parents=True, exist_ok=True)
                    (target / name).write_bytes(archive.read(name))
        print("fetched", target)

if __name__ == "__main__":
    main()
