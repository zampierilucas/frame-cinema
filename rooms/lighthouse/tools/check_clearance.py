#!/usr/bin/env python3
# usage: check_clearance.py app/lighthouse/shell.bin app/lighthouse/props.bin
import struct
import sys

import numpy as np

MAGIC = 0x5448474C
CENTER = np.array([0.0, 2.1, -4.5])
EYES = {"seat": (0.0, 1.65, 0.0), "lean_left": (-0.3, 1.7, -0.2), "lean_right": (0.3, 1.7, -0.2), "low": (0.0, 1.45, 0.0), "high": (0.0, 1.85, 0.0)}

def load(path):
    data = open(path, "rb").read()
    magic, count, index_count = struct.unpack_from("<III", data, 0)
    assert magic == MAGIC, path
    positions = np.frombuffer(data, np.float32, count * 3, 12).reshape(-1, 3).astype(np.float64)
    offset = 12 + count * 4 * (3 + 3 + 2 + 2 + 1)
    indices = np.frombuffer(data, np.uint32, index_count, offset).reshape(-1, 3)
    return positions[indices]

def hits(triangles, origin, targets):
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    e1, e2 = b - a, c - a
    blocked = []
    for target in targets:
        d = target - origin
        p = np.cross(d, e2)
        det = (e1 * p).sum(1)
        ok = np.abs(det) > 1e-12
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        s = origin - a
        u = (s * p).sum(1) * inv
        q = np.cross(s, e1)
        v = (q @ d) * inv
        t = (e2 * q).sum(1) * inv
        mask = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-4) & (t < 1.0)
        if mask.any():
            blocked.append(target)
    return blocked

triangles = np.concatenate([load(path) for path in sys.argv[1:]])
failures = 0
for width in (3.2, 4.2, 5.4):
    height = width * 9.0 / 16.0
    xs = np.linspace(-width / 2, width / 2, 49)
    ys = np.linspace(-height / 2, height / 2, 29)
    targets = [CENTER + np.array([x, y, 0.0]) for y in ys for x in xs]
    for name, eye in EYES.items():
        blocked = hits(triangles, np.array(eye), targets)
        failures += bool(blocked) and name == "seat"
        print("CLEARANCE width=%.1f eye=%s blocked=%d/%d" % (width, name, len(blocked), len(targets)))
sys.exit(1 if failures else 0)
