#!/usr/bin/env python3
# usage: [GODOT=<godot>] install_lighthouse.py --work <work dir> --bake <bake dir> --sources <sources dir> [--skip-sky]
import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
GODOT = os.environ.get("GODOT", str(Path.home() / ".local/opt/godot-4.7.2/Godot_v4.7.2-stable_linux.x86_64"))

parser = argparse.ArgumentParser()
parser.add_argument("--work", required=True)
parser.add_argument("--bake", required=True)
parser.add_argument("--sources", required=True)
parser.add_argument("--skip-sky", action="store_true")
args = parser.parse_args()
work, bake, sources = Path(args.work).resolve(), Path(args.bake).resolve(), Path(args.sources).resolve()
app = ROOT / "app" / "lighthouse"
config = json.loads((HERE.parent / "lighthouse-build.json").read_text())
sky = json.loads((work / "sky.json").read_text())

def godot(*job):
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS")}
    command = ["chrt", "-i", "0", GODOT, "--headless", "--xr-mode", "off", "--path", str(ROOT / "app"),
               "--script", str(HERE / "pack_lighthouse.gd"), "--", *job]
    result = subprocess.run(command, env=env, capture_output=True, text=True)
    for line in result.stdout.splitlines():
        if line.startswith("LIGHTHOUSE_"):
            print(line, flush=True)
    if result.returncode != 0 or "SCRIPT ERROR" in result.stderr or "Assertion failed" in result.stderr:
        raise SystemExit(result.stderr[-4000:])

subprocess.run(["python3", "-I", str(HERE / "write_metadata.py"), "--config", str(HERE.parent / "lighthouse-build.json"),
                "--work", str(work), "--bake", str(bake), "--tuning", str(HERE.parent / "tuning.json"),
                "--out", str(app / "lighthouse.json")], check=True)
if not args.skip_sky:
    godot("sky", "input=" + str(sources / "kloppenheim_02_puresky/kloppenheim_02_puresky_8k.exr"),
          "roll=%d" % sky["sky"]["roll_columns"], "output=" + str(app / "sky.res"))
godot("light", "input=" + str(work / "sky-cap.exr"), "output=" + str(app / "sky-cap.res"))
for part in ("shell", "props"):
    for kind in ("lighting", "screen"):
        godot("light", "input=" + str(bake / f"{part}-{kind}.exr"), "output=" + str(app / f"{part}-{kind}.res"))
    shutil.copyfile(bake / f"{part}.bin", app / f"{part}.bin")
for group in ("shell_layers", "prop_layers"):
    for layer in config[group]:
        name = layer["name"]
        godot("layer", "albedo=" + str(work / "layers" / f"{name}-albedo.png"), "normal=" + str(work / "layers" / f"{name}-normal.png"),
              "out=" + str(app), "name=" + name)
print("LIGHTHOUSE_INSTALLED", app)
