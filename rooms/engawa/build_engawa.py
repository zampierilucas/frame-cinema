# usage: blender -b --factory-startup --python build_engawa.py -- --sources <dir> --textures <dir> --sky <sky-bake.exr> --output <dir> [--json engawa.json] [--quick] [--render-seat]
import argparse
import json
import math
import random
import struct
import sys
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

MESH_MAGIC = 0x57474E45
KINDS = ["tatami", "hinoki", "cedar", "plaster", "paper", "gravel", "moss", "rock", "lantern", "glass"]
# Runtime look of each kind (applied to the texture in the shader and to the bake albedo).
LOOK = {
    "tatami": {"tint": [1.0, 1.0, 1.0], "desaturate": 0.0},
    "hinoki": {"tint": [0.92, 0.9, 0.88], "desaturate": 0.15},
    "cedar": {"tint": [0.62, 0.62, 0.64], "desaturate": 0.45},
    "plaster": {"tint": [1.0, 1.0, 1.0], "desaturate": 0.1},
    "paper": {"color": [0.62, 0.6, 0.55]},
    "gravel": {"tint": [0.95, 0.97, 1.0], "desaturate": 0.55},
    "moss": {"tint": [1.0, 1.0, 1.0], "desaturate": 0.0},
    "rock": {"tint": [1.0, 1.0, 1.0], "desaturate": 0.1},
    "lantern": {"tint": [1.0, 1.0, 1.0], "desaturate": 0.0},
}
# Lightmap texel density relative to the house (1.0).
DENSITY = {"house": 1.0, "near": 1.0, "garden": 0.55, "far": 0.35}

# Layout in Godot room space (x right, y up, z towards the viewer's back). The seat is (0, 1.65, 0).
TATAMI_Y = 0.47
ENGAWA_Y = 0.45
THRESHOLD_Z = -0.35
EDGE_Z = -1.25
ROOM_X = 2.7
ROOM_BACK = 3.3
CEILING_Y = 2.87
KAMOI_Y = 2.27
POST_Z = -1.19
POST_HALF = 0.06
POSTS_X = [-6.75, -4.05, -1.35, 1.35, 4.05, 6.75]
BEAM_Y = (2.70, 2.94)
EAVE_SLOPE = 0.25
TIP_Z = -2.10
FASCIA = (2.68, 2.88)
GARDEN_X = 8.0
WALL_Z = -12.0
WALL_H = 2.1
RAKE_START_Z = -2.35
LANTERN_AT = (-1.25, ENGAWA_Y, -0.85)
LANTERN_YAW = 25.0
# Tatami 12-mat layout on a 0.9 m grid (6 x 4 cells), no four corners meeting.
TATAMI = [(0, 0, "V"), (1, 0, "H"), (3, 0, "H"), (5, 0, "V"), (1, 1, "V"), (2, 1, "H"), (4, 1, "V"),
          (0, 2, "V"), (2, 2, "H"), (5, 2, "V"), (1, 3, "H"), (3, 3, "H")]
# Rocks: template, position (x, z), yaw degrees, scale (x, y, z), sink (fraction of height below ground), island
ROCKS = [
    ("rock04", (3.6, -4.9), 35.0, (0.72, 0.72, 0.8), 0.22),
    ("rock03", (4.55, -4.0), 160.0, (0.5, 0.5, 0.55), 0.25),
    ("rock06", (2.85, -5.75), 80.0, (0.36, 0.36, 0.26), 0.3),
    ("rock01", (-4.4, -6.75), -20.0, (0.62, 0.62, 0.7), 0.22),
    ("rock05", (-3.3, -5.5), 110.0, (0.48, 0.48, 0.36), 0.3),
    ("rock02", (-1.05, -3.45), 15.0, (0.3, 0.3, 0.17), 0.3),
]
STEP_STONE = ("rock03", (-0.15, -1.68), 95.0, (0.33, 0.29, 0.16), 0.0, 0.21)
# Moss islands: centre (x, z), radii, yaw degrees, height; rake rings use the same ellipses.
ISLANDS = [
    ((3.75, -4.75), (1.85, 1.3), 20.0, 0.16),
    ((-3.95, -6.25), (1.7, 1.2), -15.0, 0.15),
    ((0.0, -11.35), (8.6, 0.8), 0.0, 0.2),
    ((-7.35, -6.6), (0.75, 5.2), 0.0, 0.18),
    ((7.35, -6.6), (0.75, 5.2), 0.0, 0.18),
]
RINGS = [((-1.05, -3.45), (0.62, 0.55), 15.0)]
# Cloud-pruned pines: base (x, z), height, lean (x, z), pads (height fraction, offset x, offset z, radius x, radius z, thickness)
PINES = [
    ((-5.7, -9.6), 4.3, (0.5, 0.2), [(0.42, -1.0, 0.2, 0.95, 0.75, 0.42), (0.58, 0.9, -0.1, 0.85, 0.7, 0.4), (0.76, -0.55, 0.25, 0.8, 0.65, 0.38), (0.97, 0.15, 0.0, 0.75, 0.62, 0.42)]),
    ((6.7, -7.9), 3.6, (-0.4, 0.3), [(0.45, 0.7, 0.2, 0.8, 0.65, 0.36), (0.66, -0.75, 0.1, 0.75, 0.6, 0.34), (0.95, 0.0, 0.0, 0.7, 0.58, 0.38)]),
]
SHRUBS = [((-6.3, -10.55), (1.0, 0.8), 10.0, 0.85), ((-5.05, -11.05), (0.75, 0.6), -20.0, 0.6),
          ((6.15, -10.7), (1.1, 0.85), -15.0, 0.9), ((7.15, -9.6), (0.7, 0.6), 30.0, 0.6),
          ((7.05, -2.6), (0.8, 0.7), 0.0, 0.7), ((-7.05, -3.0), (0.75, 0.65), 0.0, 0.65)]

def parse():
    p = argparse.ArgumentParser()
    p.add_argument("--sources", required=True)
    p.add_argument("--textures", required=True)
    p.add_argument("--sky", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--json")
    p.add_argument("--samples", type=int, default=768)
    p.add_argument("--lamp-samples", type=int, default=384)
    p.add_argument("--lightmap", type=int, default=2048)
    p.add_argument("--lamp-power", type=float, default=1.0)
    p.add_argument("--quick", action="store_true")
    p.add_argument("--no-bake", action="store_true")
    p.add_argument("--render-seat", action="store_true")
    return p.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

def log(tag, payload):
    print(tag + " " + json.dumps(payload), flush=True)

def B(p):
    return Vector((p[0], -p[2], p[1]))

def eave_y(z):
    return BEAM_Y[1] + 0.06 + (z - POST_Z) * EAVE_SLOPE

class Part:
    def __init__(self, name, kind, density, smooth=False):
        self.name, self.kind, self.density, self.smooth = name, kind, density, smooth
        self.verts, self.faces = [], []

    def face(self, points, uvs, normal=None):
        pts = [Vector(p) for p in points]
        if normal is not None:
            n = (pts[1] - pts[0]).cross(pts[2] - pts[0])
            if n.length > 0 and n.dot(Vector(normal)) < 0:
                pts.reverse()
                uvs = list(reversed(uvs))
        base = len(self.verts)
        self.verts += [tuple(p) for p in pts]
        self.faces.append((tuple(range(base, base + len(pts))), [tuple(uv) for uv in uvs]))

def tile_uv(p, axis, tile, grain=None, grain_in_u=True, offset=(0.0, 0.0)):
    # (u, v_image) for a point on a face whose normal is along `axis`; v_image grows downwards.
    plane = [a for a in range(3) if a != axis]
    def coord(a):
        return -p[1] if a == 1 else p[a]
    if grain is not None and grain in plane:
        other = plane[0] if plane[1] == grain else plane[1]
        g, o = coord(grain), coord(other)
        u, v = (g, o) if grain_in_u else (o, g)
    else:
        u, v = coord(plane[0]), coord(plane[1])
        if axis != 1 and plane[0] == 1:
            u, v = v, u
    return (u / tile + offset[0], v / tile + offset[1])

def box(part, mn, mx, tile, grain=None, grain_in_u=True, skip=(), offset=(0.0, 0.0)):
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    faces = {
        "+x": ([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], (1, 0, 0), 0),
        "-x": ([(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], (-1, 0, 0), 0),
        "+y": ([(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)], (0, 1, 0), 1),
        "-y": ([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], (0, -1, 0), 1),
        "+z": ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], (0, 0, 1), 2),
        "-z": ([(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)], (0, 0, -1), 2),
    }
    for key, (pts, normal, axis) in faces.items():
        if key in skip:
            continue
        part.face(pts, [tile_uv(p, axis, tile, grain, grain_in_u, offset) for p in pts], normal)

def quad(part, pts, normal, tile, grain=None, grain_in_u=True, offset=(0.0, 0.0)):
    axis = max(range(3), key=lambda a: abs(normal[a]))
    part.face(pts, [tile_uv(p, axis, tile, grain, grain_in_u, offset) for p in pts], normal)

def rnd_offset(rng):
    return (rng.random(), rng.random())

def build_house(parts, rng):
    tatami, hinoki, cedar = parts["tatami"], parts["hinoki"], parts["cedar"]
    plaster, paper = parts["plaster"], parts["paper"]
    # Tatami mats, each mapped to one of the two mats in the 1.8 m texture.
    for i, (cx, cz, orient) in enumerate(TATAMI):
        x0 = -ROOM_X + cx * 0.9
        z0 = THRESHOLD_Z + 0.05 + cz * 0.9
        w, d = (1.8, 0.9) if orient == "H" else (0.9, 1.8)
        x1, z1 = x0 + w, z0 + d
        half = 0.5 * (i % 2)
        flip = rng.random() < 0.5
        pts = [(x0, TATAMI_Y, z0), (x0, TATAMI_Y, z1), (x1, TATAMI_Y, z1), (x1, TATAMI_Y, z0)]
        uvs = []
        for (x, _, z) in pts:
            along, across = ((x - x0) / 1.8, (z - z0) / 0.9) if orient == "H" else ((z - z0) / 1.8, (x - x0) / 0.9)
            if flip:
                along = 1.0 - along
            uvs.append((along, half + 0.5 * across))
        tatami.face(pts, uvs, (0, 1, 0))
    # Sill and lintel across the whole front, and the plaster above the lintel up to the eave boards.
    box(hinoki, (-GARDEN_X, ENGAWA_Y - 0.05, THRESHOLD_Z - 0.05), (GARDEN_X, TATAMI_Y, THRESHOLD_Z + 0.05), 1.89, grain=0, skip=("-y",))
    box(cedar, (-GARDEN_X, KAMOI_Y, THRESHOLD_Z - 0.05), (GARDEN_X, KAMOI_Y + 0.06, THRESHOLD_Z + 0.05), 1.13, grain=0, grain_in_u=False)
    top = eave_y(THRESHOLD_Z - 0.05) + 0.02
    box(plaster, (-GARDEN_X, KAMOI_Y + 0.06, THRESHOLD_Z - 0.05), (GARDEN_X, top, THRESHOLD_Z + 0.05), 2.0, skip=("-y",))
    # Engawa boards and their edge; the underfloor is closed for the bake.
    quad(hinoki, [(-GARDEN_X, ENGAWA_Y, EDGE_Z), (-GARDEN_X, ENGAWA_Y, THRESHOLD_Z - 0.05), (GARDEN_X, ENGAWA_Y, THRESHOLD_Z - 0.05), (GARDEN_X, ENGAWA_Y, EDGE_Z)], (0, 1, 0), 1.89, grain=0)
    box(cedar, (-GARDEN_X, 0.30, EDGE_Z), (GARDEN_X, ENGAWA_Y - 0.002, EDGE_Z + 0.1), 1.13, grain=0, grain_in_u=False, skip=("+y", "+z"))
    quad(plaster, [(-GARDEN_X, 0.0, EDGE_Z + 0.12), (-GARDEN_X, 0.30, EDGE_Z + 0.12), (GARDEN_X, 0.30, EDGE_Z + 0.12), (GARDEN_X, 0.0, EDGE_Z + 0.12)], (0, 0, -1), 2.0)
    # Posts, beam, rafters, eave boards and fascia.
    for x in POSTS_X:
        box(cedar, (x - POST_HALF, ENGAWA_Y, POST_Z - POST_HALF), (x + POST_HALF, BEAM_Y[0], POST_Z + POST_HALF), 1.13, grain=1, grain_in_u=False, skip=("+y", "-y"), offset=rnd_offset(rng))
    for x in (-ROOM_X, ROOM_X):
        box(cedar, (x - POST_HALF, TATAMI_Y, THRESHOLD_Z - POST_HALF), (x + POST_HALF, top, THRESHOLD_Z + POST_HALF), 1.13, grain=1, grain_in_u=False, skip=("+y", "-y"), offset=rnd_offset(rng))
    box(cedar, (-GARDEN_X - 0.3, BEAM_Y[0], POST_Z - 0.075), (GARDEN_X + 0.3, BEAM_Y[1], POST_Z + 0.075), 1.13, grain=0, grain_in_u=False, skip=("+y",))
    z_house, z_tip = THRESHOLD_Z - 0.05, TIP_Z
    quad(cedar, [(-GARDEN_X - 0.4, eave_y(z_house), z_house), (GARDEN_X + 0.4, eave_y(z_house), z_house), (GARDEN_X + 0.4, eave_y(z_tip), z_tip), (-GARDEN_X - 0.4, eave_y(z_tip), z_tip)], (0, -1, -EAVE_SLOPE), 1.13, grain=0, grain_in_u=False)
    quad(cedar, [(-GARDEN_X - 0.4, eave_y(z_house) + 0.03, z_house), (GARDEN_X + 0.4, eave_y(z_house) + 0.03, z_house), (GARDEN_X + 0.4, eave_y(z_tip) + 0.03, z_tip), (-GARDEN_X - 0.4, eave_y(z_tip) + 0.03, z_tip)], (0, 1, EAVE_SLOPE), 1.13, grain=0, grain_in_u=False)
    x = -GARDEN_X - 0.3
    while x <= GARDEN_X + 0.31:
        w = 0.0225
        a, b = z_house, z_tip - 0.005
        ya, yb = eave_y(a), eave_y(b)
        bottom = [(x - w, ya - 0.06, a), (x + w, ya - 0.06, a), (x + w, yb - 0.06, b), (x - w, yb - 0.06, b)]
        quad(cedar, bottom, (0, -1, -EAVE_SLOPE), 1.13, grain=2, grain_in_u=False, offset=rnd_offset(rng))
        for s in (-1, 1):
            xs = x + s * w
            quad(cedar, [(xs, ya - 0.06, a), (xs, ya, a), (xs, yb, b), (xs, yb - 0.06, b)], (s, 0, 0), 1.13, grain=2, grain_in_u=False)
        quad(cedar, [(x - w, yb - 0.06, b), (x + w, yb - 0.06, b), (x + w, yb, b), (x - w, yb, b)], (0, 0, -1), 1.13)
        x += 0.36
    box(cedar, (-GARDEN_X - 0.45, FASCIA[0], TIP_Z - 0.03), (GARDEN_X + 0.45, FASCIA[1], TIP_Z), 1.13, grain=0, grain_in_u=False)
    # Engawa ends.
    for s in (-1, 1):
        x0, x1 = (GARDEN_X, GARDEN_X + 0.2) if s > 0 else (-GARDEN_X - 0.2, -GARDEN_X)
        box(plaster, (x0, 0.0, EDGE_Z - 0.2), (x1, eave_y(THRESHOLD_Z) + 0.04, THRESHOLD_Z), 2.0, skip=("-y", "+y", "+x" if s > 0 else "-x"))
    # The room: side walls, nageshi, posts, back wall with fusuma, ceiling with battens.
    for s in (-1, 1):
        xin = s * ROOM_X
        x0, x1 = (xin, xin + 0.1) if s > 0 else (xin - 0.1, xin)
        box(plaster, (x0, TATAMI_Y, THRESHOLD_Z + 0.05), (x1, CEILING_Y + 0.02, ROOM_BACK + 0.1), 2.0, skip=("-y", "+y", "+x" if s > 0 else "-x"))
        face = xin - s * 0.02
        box(cedar, (min(xin, face), KAMOI_Y, THRESHOLD_Z + 0.05), (max(xin, face), KAMOI_Y + 0.09, ROOM_BACK), 1.13, grain=2, grain_in_u=False, skip=("+x",) if s > 0 else ("-x",))
        for z in (1.5, ROOM_BACK - POST_HALF):
            box(cedar, (xin - POST_HALF, TATAMI_Y, z - POST_HALF), (xin + POST_HALF, CEILING_Y, z + POST_HALF), 1.13, grain=1, grain_in_u=False, skip=("+y", "-y"), offset=rnd_offset(rng))
    box(plaster, (-ROOM_X, TATAMI_Y, ROOM_BACK), (ROOM_X, CEILING_Y + 0.02, ROOM_BACK + 0.1), 2.0, skip=("-y", "+y", "+z"))
    for i in range(4):
        fx0 = -ROOM_X + i * 1.35
        fusuma(cedar, paper, fx0, fx0 + 1.35, ROOM_BACK - 0.02 - 0.025 * (i % 2), TATAMI_Y, KAMOI_Y)
    box(cedar, (-ROOM_X, KAMOI_Y, ROOM_BACK - 0.08), (ROOM_X, KAMOI_Y + 0.06, ROOM_BACK), 1.13, grain=0, grain_in_u=False)
    quad(cedar, [(-ROOM_X - 0.05, CEILING_Y, THRESHOLD_Z - 0.05), (ROOM_X + 0.05, CEILING_Y, THRESHOLD_Z - 0.05), (ROOM_X + 0.05, CEILING_Y, ROOM_BACK + 0.05), (-ROOM_X - 0.05, CEILING_Y, ROOM_BACK + 0.05)], (0, -1, 0), 1.13, grain=0, grain_in_u=False)
    x = -ROOM_X + 0.45
    while x < ROOM_X - 0.1:
        box(cedar, (x - 0.0175, CEILING_Y - 0.03, THRESHOLD_Z + 0.05), (x + 0.0175, CEILING_Y - 0.001, ROOM_BACK), 1.13, grain=2, grain_in_u=False, skip=("+y",))
        x += 0.45
    # Shoji: open pairs beside the opening, closed panels in front of the neighbouring rooms.
    for s in (-1, 1):
        for track in range(2):
            a, b = sorted((s * 1.35 - s * 0.03 * track, s * ROOM_X - s * 0.03 * track))
            shoji(cedar, paper, a, b, THRESHOLD_Z - 0.015 + 0.03 * track, both=True)
        for i in range(4):
            a = ROOM_X + i * (GARDEN_X - ROOM_X) / 4.0
            b = a + (GARDEN_X - ROOM_X) / 4.0
            lo, hi = sorted((s * a, s * b))
            shoji(cedar, paper, lo, hi, THRESHOLD_Z - 0.015 + 0.03 * (i % 2), both=False)

def shoji(cedar, paper, x0, x1, z, both):
    y0, y1 = TATAMI_Y, KAMOI_Y
    quad(paper, [(x0, y0, z), (x0, y1, z), (x1, y1, z), (x1, y0, z)], (0, 0, -1), 1.0)
    if both:
        quad(paper, [(x0, y0, z + 0.001), (x0, y1, z + 0.001), (x1, y1, z + 0.001), (x1, y0, z + 0.001)], (0, 0, 1), 1.0)
    f, d = 0.03, 0.03
    zf0, zf1 = z - 0.004, z + d
    for (a, b) in ((x0, x0 + f), (x1 - f, x1)):
        box(cedar, (a, y0, zf0), (b, y1, zf1), 1.13, grain=1, grain_in_u=False, skip=("+y", "-y"))
    for (a, b) in ((y0, y0 + 0.12), (y1 - f, y1)):
        box(cedar, (x0 + f, a, zf0), (x1 - f, b, zf1), 1.13, grain=0, grain_in_u=False, skip=("+x", "-x"))
    k = 0.012
    for i in range(1, 4):
        xc = x0 + f + (x1 - x0 - 2 * f) * i / 4.0
        box(cedar, (xc - k / 2, y0 + 0.12, z + 0.001), (xc + k / 2, y1 - f, z + 0.02), 1.13, grain=1, grain_in_u=False, skip=("+y", "-y", "-z"))
    for i in range(1, 8):
        yc = y0 + 0.12 + (y1 - f - y0 - 0.12) * i / 8.0
        box(cedar, (x0 + f, yc - k / 2, z + 0.001), (x1 - f, yc + k / 2, z + 0.02), 1.13, grain=0, grain_in_u=False, skip=("+x", "-x", "-z"))

def fusuma(cedar, paper, x0, x1, z, y0, y1):
    quad(paper, [(x0, y0, z), (x0, y1, z), (x1, y1, z), (x1, y0, z)], (0, 0, -1), 1.0)
    f = 0.022
    for (a, b) in ((x0, x0 + f), (x1 - f, x1)):
        box(cedar, (a, y0, z - 0.02), (b, y1, z), 1.13, grain=1, grain_in_u=False, skip=("+y", "-y", "+z"))
    for (a, b) in ((y0, y0 + f), (y1 - f, y1)):
        box(cedar, (x0 + f, a, z - 0.02), (x1 - f, b, z), 1.13, grain=0, grain_in_u=False, skip=("+x", "-x", "+z"))

def build_garden(parts):
    gravel, plaster, cedar = parts["gravel"], parts["garden_plaster"], parts["garden_cedar"]
    quad(gravel, [(-GARDEN_X, 0.0, WALL_Z), (-GARDEN_X, 0.0, EDGE_Z + 0.12), (GARDEN_X, 0.0, EDGE_Z + 0.12), (GARDEN_X, 0.0, WALL_Z)], (0, 1, 0), 2.25)
    t = 0.4
    walls = [((-GARDEN_X - t, 0.0, WALL_Z - t), (GARDEN_X + t, WALL_H, WALL_Z), ("-z",)),
             ((GARDEN_X, 0.0, WALL_Z), (GARDEN_X + t, WALL_H, EDGE_Z - 0.2), ("+x", "-z")),
             ((-GARDEN_X - t, 0.0, WALL_Z), (-GARDEN_X, WALL_H, EDGE_Z - 0.2), ("-x", "-z"))]
    for mn, mx, hidden in walls:
        box(plaster, mn, mx, 2.0, skip=("-y", "+y") + hidden)
    # Wooden caps: a shallow gable along each wall.
    o = 0.16
    caps = [("x", (-GARDEN_X - t - o, GARDEN_X + t + o), WALL_Z - t / 2), ("z", (WALL_Z - t - o, EDGE_Z - 0.2), GARDEN_X + t / 2), ("z", (WALL_Z - t - o, EDGE_Z - 0.2), -GARDEN_X - t / 2)]
    for axis, (a, b), c in caps:
        half = t / 2 + o
        y0, y1 = WALL_H, WALL_H + 0.22
        eave = WALL_H - 0.02
        if axis == "x":
            for s in (-1, 1):
                quad(cedar, [(a, eave, c + s * half), (b, eave, c + s * half), (b, y1, c), (a, y1, c)], (0, 1, s * 0.6), 1.13, grain=0, grain_in_u=False)
                quad(cedar, [(a, eave, c + s * half), (b, eave, c + s * half), (b, y0, c + s * t / 2), (a, y0, c + s * t / 2)], (0, -1, 0), 1.13, grain=0, grain_in_u=False)
            for x in (a, b):
                quad(cedar, [(x, eave, c - half), (x, eave, c + half), (x, y1, c)], (1 if x == b else -1, 0, 0), 1.13)
        else:
            for s in (-1, 1):
                quad(cedar, [(c + s * half, eave, a), (c + s * half, eave, b), (c, y1, b), (c, y1, a)], (s * 0.6, 1, 0), 1.13, grain=2, grain_in_u=False)
                quad(cedar, [(c + s * half, eave, a), (c + s * half, eave, b), (c + s * t / 2, y0, b), (c + s * t / 2, y0, a)], (0, -1, 0), 1.13, grain=2, grain_in_u=False)
            quad(cedar, [(c - half, eave, b), (c + half, eave, b), (c, y1, b)], (0, 0, 1), 1.13)

def dome(part, centre, radii, yaw, height, tile, rings=10, segments=48, shrub=False):
    cx, cz = centre
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    def point(rho, theta):
        lx, lz = radii[0] * rho * math.cos(theta), radii[1] * rho * math.sin(theta)
        x, z = cx + lx * c - lz * s, cz + lx * s + lz * c
        if shrub:
            y = height * math.sqrt(max(1.0 - rho * rho, 0.0)) ** 0.8 - 0.04 + 0.03 * math.sin(3 * theta + rho * 4)
        else:
            y = height * max(1.0 - rho * rho, 0.0) ** 1.5 * (1.0 + 0.12 * math.sin(5 * theta + 1.7 * cx)) - 0.025 + (0.02 if rho < 1 else 0.0)
            y = max(y, -0.03)
        return (x, y, z)
    rhos = [1.06] + [1.0 - (i / rings) ** 1.4 for i in range(rings)]
    grid = [[point(r, 2 * math.pi * j / segments) for j in range(segments)] for r in rhos]
    for i in range(len(rhos) - 1):
        for j in range(segments):
            k = (j + 1) % segments
            pts = [grid[i][j], grid[i][k], grid[i + 1][k], grid[i + 1][j]]
            n = (Vector(pts[1]) - Vector(pts[0])).cross(Vector(pts[2]) - Vector(pts[0]))
            if shrub:
                axis = max(range(3), key=lambda a: abs(n[a]))
                uvs = [tile_uv(p, axis, tile) for p in pts]
            else:
                uvs = [(p[0] / tile, p[2] / tile) for p in pts]
            fc = sum((Vector(q) for q in pts), Vector()) / 4.0
            part.face(pts, uvs, tuple(fc - Vector((cx, -0.5 * height, cz))))
    top = point(0.0, 0.0)
    for j in range(segments):
        k = (j + 1) % segments
        pts = [grid[-1][j], grid[-1][k], top]
        part.face(pts, [(p[0] / tile, p[2] / tile) for p in pts], (0, 1, 0))

def tube(part, path, radii, sides, tile, rng):
    rings = []
    for i, (centre, r) in enumerate(zip(path, radii)):
        nxt = path[min(i + 1, len(path) - 1)]
        prv = path[max(i - 1, 0)]
        axis = (Vector(nxt) - Vector(prv)).normalized()
        side = axis.cross(Vector((0, 0, 1))).normalized() if abs(axis.z) < 0.99 else Vector((1, 0, 0))
        up = side.cross(axis).normalized()
        rings.append([Vector(centre) + r * (math.cos(a) * side + math.sin(a) * up) for a in (2 * math.pi * k / sides for k in range(sides))])
    off = rng.random()
    for i in range(len(rings) - 1):
        for k in range(sides):
            j = (k + 1) % sides
            pts = [rings[i][k], rings[i][j], rings[i + 1][j], rings[i + 1][k]]
            uvs = [(off + (k + (q in (1, 2))) / sides * 0.35, -((i + (q >= 2)) * 0.3) / tile) for q in range(4)]
            centre = Vector(path[i])
            fc = sum(pts, Vector()) / 4.0
            part.face([tuple(p) for p in pts], uvs, tuple(fc - centre))

def pine(trunk, pads, base, height, lean, pad_specs, rng):
    bx, bz = base
    steps = 7
    path, radii = [], []
    for i in range(steps + 1):
        t = i / steps
        bend = math.sin(t * math.pi * 1.3) * 0.6 + t * t
        path.append((bx + lean[0] * bend, -0.05 + height * t, bz + lean[1] * bend))
        radii.append(0.16 * (1.0 - 0.7 * t) + 0.015)
    tube(trunk, path, radii, 8, 1.13, rng)
    for frac, ox, oz, rx, rz, thick in pad_specs:
        y = -0.05 + height * frac
        t = frac
        bend = math.sin(t * math.pi * 1.3) * 0.6 + t * t
        tx, tz = bx + lean[0] * bend, bz + lean[1] * bend
        cx, cz = tx + ox, tz + oz
        if abs(ox) + abs(oz) > 0.2:
            branch = [(tx, y - 0.25, tz), (0.5 * (tx + cx), y - 0.12, 0.5 * (tz + cz)), (cx, y - 0.05, cz)]
            tube(trunk, branch, [0.06, 0.045, 0.03], 6, 1.13, rng)
        yaw = rng.random() * 360.0
        lens(pads, (cx, y, cz), (rx * 0.78, rz * 0.78), thick, yaw, 1.4)
        for k in range(3):
            a = math.radians(yaw + 120.0 * k + rng.uniform(-25.0, 25.0))
            d = rng.uniform(0.4, 0.55)
            sx, sz = cx + d * rx * math.cos(a), cz + d * rz * math.sin(a)
            lens(pads, (sx, y - rng.uniform(0.02, 0.09), sz), (rx * rng.uniform(0.45, 0.6), rz * rng.uniform(0.45, 0.6)), thick * rng.uniform(0.7, 0.9), rng.random() * 360.0, 1.4, rings=4, segments=16)

def lens(part, centre, radii, thick, yaw, tile, rings=6, segments=24):
    cx, cy, cz = centre
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    def point(lat, theta):
        rho = math.cos(lat)
        h = math.sin(lat)
        wob = 1.0 + 0.1 * math.sin(3 * theta + 2.0 * cx) + 0.06 * math.sin(7 * theta + cz)
        lx, lz = radii[0] * rho * math.cos(theta) * wob, radii[1] * rho * math.sin(theta) * wob
        y = cy + (h * thick * 0.62 if h > 0 else h * thick * 0.38)
        return (cx + lx * c - lz * s, y, cz + lx * s + lz * c)
    lats = [-math.pi / 2 + math.pi * i / (2 * rings) for i in range(2 * rings + 1)]
    grid = [[point(lat, 2 * math.pi * j / segments) for j in range(segments)] for lat in lats]
    for i in range(len(lats) - 1):
        for j in range(segments):
            k = (j + 1) % segments
            pts = [grid[i][j], grid[i][k], grid[i + 1][k], grid[i + 1][j]]
            n = (Vector(pts[1]) - Vector(pts[0])).cross(Vector(pts[2]) - Vector(pts[0]))
            if n.length < 1e-9:
                n = (Vector(pts[2]) - Vector(pts[0])).cross(Vector(pts[3]) - Vector(pts[0]))
            axis = max(range(3), key=lambda a: abs(n[a]))
            fc = sum((Vector(q) for q in pts), Vector()) / 4.0
            part.face(pts, [tile_uv(p, axis, tile) for p in pts], tuple(fc - Vector(centre)))

def import_gltf(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path), merge_vertices=True)
    return [o for o in bpy.data.objects if o not in before]

def apply_transform(obj):
    obj.data.transform(obj.matrix_world)
    obj.matrix_world = Matrix.Identity(4)

def decimate(obj, ratio):
    mod = obj.modifiers.new("Decimate", "DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = ratio
    mod.use_collapse_triangulate = True
    depsgraph = bpy.context.evaluated_depsgraph_get()
    new = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph))
    obj.modifiers.clear()
    old = obj.data
    obj.data = new
    bpy.data.meshes.remove(old)

def tri_count(obj):
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)

def build_rocks(sources, crop_v, rng, info):
    imported = import_gltf(Path(sources) / "rock_moss_set_01" / "rock_moss_set_01_1k.gltf")
    templates = {}
    for obj in imported:
        if obj.type != "MESH":
            continue
        apply_transform(obj)
        key = obj.name.split("_")[-1]
        templates[key] = obj
    placed = []
    def place(spec, name, ground_top=None):
        key, (x, z), yaw, scale = spec[0], spec[1], spec[2], spec[3]
        sink = spec[4]
        src = templates[key]
        obj = bpy.data.objects.new(name, src.data.copy())
        bpy.context.scene.collection.objects.link(obj)
        co = np.empty(len(obj.data.vertices) * 3)
        obj.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        centre = 0.5 * (co.min(0) + co.max(0))
        lo, hi = co[:, 2].min(), co[:, 2].max()
        height = (hi - lo) * scale[2]
        rot = Matrix.Rotation(math.radians(yaw), 4, "Z")
        mat = rot @ Matrix.Diagonal((scale[0], scale[1], scale[2], 1.0)) @ Matrix.Translation((-centre[0], -centre[1], -lo))
        if ground_top is not None:
            lift = ground_top - height
        else:
            lift = -sink * height
        obj.data.transform(Matrix.Translation(B((x, lift, z))) @ mat)
        before = tri_count(obj)
        decimate(obj, min(1.0, 3200.0 / before))
        obj.data.shade_smooth()
        placed.append(obj)
        bb = np.empty(len(obj.data.vertices) * 3)
        obj.data.vertices.foreach_get("co", bb)
        bb = bb.reshape(-1, 3)
        info.append({"name": name, "template": key, "x": x, "z": z, "top": round(float(bb[:, 2].max()), 3),
                     "radius": round(float(np.max(np.hypot(bb[:, 0] - x, bb[:, 1] + z))), 3), "triangles": tri_count(obj), "source_triangles": before})
        return obj
    for i, spec in enumerate(ROCKS):
        place(spec, f"rock_{i}")
    place(STEP_STONE, "rock_step", ground_top=STEP_STONE[5])
    for obj in imported:
        bpy.data.objects.remove(obj, do_unlink=True)
    # Crop the texture atlas's empty lower third (image v), as prep_textures.py does.
    for obj in placed:
        uv = obj.data.uv_layers["UVMap"].data
        arr = np.empty(len(uv) * 2)
        uv.foreach_get("uv", arr)
        arr = arr.reshape(-1, 2)
        vimg = 1.0 - arr[:, 1]
        assert vimg.max() <= crop_v + 1e-3, (obj.name, float(vimg.max()))
        arr[:, 1] = 1.0 - vimg / crop_v
        uv.foreach_set("uv", arr.reshape(-1))
    return placed

def build_lantern(sources, info):
    imported = import_gltf(Path(sources) / "wooden_lantern_01" / "wooden_lantern_01_1k.gltf")
    meshes = [o for o in imported if o.type == "MESH"]
    for obj in meshes:
        apply_transform(obj)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.join()
    body = bpy.context.view_layer.objects.active
    body.name = "lantern"
    lx, ly, lz = LANTERN_AT
    body.data.transform(Matrix.Translation(B((lx, ly + 0.011, lz))) @ Matrix.Rotation(math.radians(LANTERN_YAW), 4, "Z"))
    # Split the glass panes off: they glow at runtime and are left out of the bake.
    glass_index = [i for i, m in enumerate(body.data.materials) if m and "glass" in m.name]
    bm = bmesh.new()
    bm.from_mesh(body.data)
    glass_faces = [f for f in bm.faces if f.material_index in glass_index]
    gm = bmesh.new()
    uv_src = bm.loops.layers.uv["UVMap"]
    uv_dst = gm.loops.layers.uv.new("UVMap")
    vmap = {}
    for f in glass_faces:
        vs = []
        for v in f.verts:
            if v.index not in vmap:
                vmap[v.index] = gm.verts.new(v.co)
            vs.append(vmap[v.index])
        nf = gm.faces.new(vs)
        for l_new, l_old in zip(nf.loops, f.loops):
            l_new[uv_dst].uv = l_old[uv_src].uv
    bmesh.ops.delete(bm, geom=glass_faces, context="FACES")
    bm.to_mesh(body.data)
    bm.free()
    gmesh = bpy.data.meshes.new("glass")
    gm.to_mesh(gmesh)
    gm.free()
    glass = bpy.data.objects.new("glass", gmesh)
    bpy.context.scene.collection.objects.link(glass)
    body.data.materials.clear()
    body.data.shade_smooth()
    co = np.empty(len(gmesh.vertices) * 3)
    gmesh.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    centre = 0.5 * (co.min(0) + co.max(0))
    info.update({"triangles": tri_count(body), "glass_triangles": tri_count(glass), "glass_min": co.min(0).round(4).tolist(), "glass_max": co.max(0).round(4).tolist()})
    return body, glass, Vector(centre)

def make_object(part):
    mesh = bpy.data.meshes.new(part.name)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    verts = [bm.verts.new(B(p)) for p in part.verts]
    for idx, uvs in part.faces:
        f = bm.faces.new([verts[i] for i in idx])
        for loop, t in zip(f.loops, uvs):
            loop[uv].uv = (t[0], 1.0 - t[1])
    if part.smooth:
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bm.to_mesh(mesh)
    bm.free()
    if part.smooth:
        mesh.shade_smooth()
    else:
        mesh.shade_flat()
    obj = bpy.data.objects.new(part.name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj

def set_world(scene, sky_path, strength):
    world = bpy.data.worlds.new("NightSky")
    scene.world = world
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    coords = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.vector_type = "VECTOR"
    mapping.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(-90.0))
    env = nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(sky_path)
    env.image.colorspace_settings.name = "Linear Rec.709"
    background = nodes.new("ShaderNodeBackground")
    background.inputs["Strength"].default_value = strength
    output = nodes.new("ShaderNodeOutputWorld")
    links.new(coords.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], env.inputs["Vector"])
    links.new(env.outputs["Color"], background.inputs["Color"])
    links.new(background.outputs["Background"], output.inputs["Surface"])
    return background

def configure_cycles(scene, samples):
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "NONE"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 5
    scene.cycles.glossy_bounces = 1
    scene.cycles.transmission_bounces = 0
    scene.cycles.transparent_max_bounces = 0
    scene.cycles.sample_clamp_indirect = 10.0
    scene.view_settings.view_transform = "Standard"

def bake_material(kind, albedo, image):
    mat = bpy.data.materials.new("bake_" + kind)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*albedo, 1.0)
    bsdf.inputs["Roughness"].default_value = 1.0
    target = nodes.new("ShaderNodeTexImage")
    target.image = image
    target.select = True
    nodes.active = target
    return mat

def look_albedo(kind, mean):
    look = LOOK.get(kind, {})
    if "color" in look:
        return tuple(look["color"])
    a = np.array(mean, dtype=np.float64)
    luma = float(a @ np.array([0.2126, 0.7152, 0.0722]))
    a = a + (luma - a) * look.get("desaturate", 0.0)
    return tuple((a * np.array(look.get("tint", [1, 1, 1]))).tolist())

def lightmap_uvs(objects):
    for obj in objects:
        layer = obj.data.uv_layers.new(name="lightmap")
        obj.data.uv_layers.active = layer
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(55.0), island_margin=0.0, area_weight=0.0, correct_aspect=True, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    for obj in objects:
        weight = obj["density"]
        uv = obj.data.uv_layers["lightmap"].data
        arr = np.empty(len(uv) * 2)
        uv.foreach_get("uv", arr)
        arr = arr.reshape(-1, 2) * weight
        uv.foreach_set("uv", arr.reshape(-1))
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(udim_source="CLOSEST_UDIM", rotate=True, rotate_method="ANY", scale=True, margin_method="FRACTION", margin=0.0035, shape_method="CONCAVE")
    bpy.ops.object.mode_set(mode="OBJECT")

def bake_pass(objects, scene, image, samples):
    scene.cycles.samples = samples
    for obj in objects:
        for slot in obj.material_slots:
            slot.material.node_tree.nodes.active.image = image
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    scene.render.bake.use_pass_direct = True
    scene.render.bake.use_pass_indirect = True
    scene.render.bake.use_pass_color = False
    scene.render.bake.margin = 0
    start = time.monotonic()
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, margin=0, use_clear=True, uv_layer="lightmap", target="IMAGE_TEXTURES")
    log("ENGAWA_BAKE_TIME", {"image": image.name, "samples": samples, "seconds": round(time.monotonic() - start, 1)})

def save_image(image, path):
    image.filepath_raw = str(path)
    image.file_format = "OPEN_EXR"
    image.save()

def records(obj, kind):
    mesh = obj.data
    mesh.calc_loop_triangles()
    convert = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)
    n_tris = len(mesh.loop_triangles)
    tri_loops = np.empty(n_tris * 3, dtype=np.int64)
    mesh.loop_triangles.foreach_get("loops", tri_loops)
    n_loops = len(mesh.loops)
    vidx = np.empty(n_loops, dtype=np.int64)
    mesh.loops.foreach_get("vertex_index", vidx)
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", co)
    normals = np.empty(n_loops * 3)
    mesh.corner_normals.foreach_get("vector", normals)
    uv = np.empty(n_loops * 2)
    mesh.uv_layers["UVMap"].data.foreach_get("uv", uv)
    uv2 = np.zeros(n_loops * 2)
    if "lightmap" in mesh.uv_layers:
        mesh.uv_layers["lightmap"].data.foreach_get("uv", uv2)
    positions = co.reshape(-1, 3)[vidx] @ convert.T
    normals = normals.reshape(-1, 3) @ convert.T
    normals /= np.maximum(np.linalg.norm(normals, axis=1)[:, None], 1e-9)
    uv = uv.reshape(-1, 2)
    uv[:, 1] = 1.0 - uv[:, 1]
    uv2 = uv2.reshape(-1, 2)
    uv2[:, 1] = 1.0 - uv2[:, 1]
    rec = np.concatenate([positions, normals, uv, uv2], axis=1)
    return rec[tri_loops]

def export(groups, path):
    stats = {}
    with open(path, "wb") as f:
        f.write(struct.pack("<II", MESH_MAGIC, len(groups)))
        for kind, rec in groups:
            rec = rec.astype("<f4").reshape(-1, 3, 10)
            pts = rec[:, :, :3].astype(np.float64)
            keep = np.linalg.norm(np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0]), axis=1) > 1e-10
            rec = rec[keep].reshape(-1, 10)
            compact, inverse = np.unique(rec, axis=0, return_inverse=True)
            indices = inverse.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1).astype("<u4")
            f.write(struct.pack("<III", KINDS.index(kind), len(compact), len(indices)))
            for block in (compact[:, 0:3], compact[:, 3:6], compact[:, 6:8], compact[:, 8:10]):
                f.write(np.ascontiguousarray(block).tobytes())
            f.write(indices.tobytes())
            lo, hi = compact[:, 0:3].min(0), compact[:, 0:3].max(0)
            stats[kind] = {"vertices": int(len(compact)), "triangles": int(len(indices) // 3), "min": lo.round(3).tolist(), "max": hi.round(3).tolist()}
    return stats

def render_seat(scene, out, samples):
    cam_data = bpy.data.cameras.new("Seat")
    cam_data.sensor_fit = "VERTICAL"
    cam_data.angle_y = math.radians(78.0)
    cam_data.clip_end = 1800.0
    cam = bpy.data.objects.new("Seat", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = 960, 600
    scene.render.image_settings.file_format = "PNG"
    scene.cycles.samples = samples
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = 2.0
    for name, yaw, pitch in (("front", 0.0, -8.0), ("side", 65.0, -8.0), ("back", 180.0, -8.0), ("up", 0.0, 25.0)):
        cam.location = B((0.0, 1.65, 0.0))
        cam.rotation_euler = (math.radians(90.0 + pitch), 0.0, math.radians(-yaw))
        scene.render.filepath = str(Path(out) / f"seat-{name}.png")
        bpy.ops.render.render(write_still=True)

def main():
    args = parse()
    if args.quick:
        args.samples, args.lamp_samples, args.lightmap = 48, 32, 512
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    tex = json.loads((Path(args.textures) / "textures.json").read_text())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    rng = random.Random(7)
    parts = {
        "tatami": Part("tatami", "tatami", DENSITY["house"]),
        "hinoki": Part("hinoki", "hinoki", DENSITY["near"]),
        "cedar": Part("cedar", "cedar", DENSITY["house"]),
        "plaster": Part("plaster", "plaster", DENSITY["house"]),
        "paper": Part("paper", "paper", DENSITY["house"]),
        "gravel": Part("gravel", "gravel", DENSITY["garden"]),
        "garden_plaster": Part("garden_plaster", "plaster", DENSITY["far"]),
        "garden_cedar": Part("garden_cedar", "cedar", DENSITY["far"]),
        "moss": Part("moss", "moss", DENSITY["garden"], smooth=True),
    }
    build_house(parts, rng)
    build_garden(parts)
    for centre, radii, yaw, height in ISLANDS:
        dome(parts["moss"], centre, radii, yaw, height, 0.6, rings=8, segments=56 if max(radii) > 3 else 40)
    for base, height, lean, pads in PINES:
        pine(parts["garden_cedar"], parts["moss"], base, height, lean, pads, rng)
    for centre, radii, yaw, height in SHRUBS:
        dome(parts["moss"], centre, radii, yaw, height, 1.6, rings=9, segments=32, shrub=True)
    objects = []
    for part in parts.values():
        obj = make_object(part)
        obj["kind"], obj["density"] = part.kind, part.density
        objects.append(obj)
    rock_info, lantern_info = [], {}
    for obj in build_rocks(args.sources, tex["rock"]["crop_v"], rng, rock_info):
        obj["kind"], obj["density"] = "rock", DENSITY["garden"]
        objects.append(obj)
    lantern, glass, glow_centre = build_lantern(args.sources, lantern_info)
    lantern["kind"], lantern["density"] = "lantern", 2.0
    objects.append(lantern)
    log("ENGAWA_ROCKS", rock_info)
    log("ENGAWA_LANTERN", lantern_info)
    lightmap_uvs(objects)
    configure_cycles(scene, args.samples)
    background = set_world(scene, args.sky, 1.0)
    light_data = bpy.data.lights.new("candle", "POINT")
    light_data.energy = args.lamp_power
    light_data.shadow_soft_size = 0.012
    light_data.color = (1.0, 0.56, 0.24)
    light = bpy.data.objects.new("candle", light_data)
    scene.collection.objects.link(light)
    candle = B((LANTERN_AT[0], LANTERN_AT[1] + 0.011 + 0.235, LANTERN_AT[2]))
    light.location = candle
    sky_image = bpy.data.images.new("light-sky", args.lightmap, args.lightmap, alpha=False, float_buffer=True)
    lamp_image = bpy.data.images.new("light-lamp", args.lightmap, args.lightmap, alpha=False, float_buffer=True)
    for img in (sky_image, lamp_image):
        img.colorspace_settings.name = "Linear Rec.709"
    mats = {}
    for obj in objects:
        kind = obj["kind"]
        if kind not in mats:
            mats[kind] = bake_material(kind, look_albedo(kind, tex.get(kind, {}).get("mean_linear_albedo", LOOK.get(kind, {}).get("color", [0.5] * 3))), sky_image)
        obj.data.materials.clear()
        obj.data.materials.append(mats[kind])
    glass.hide_render = True
    if args.render_seat:
        render_seat(scene, out, 64)
    stats = {}
    if not args.no_bake:
        light.hide_render = True
        background.inputs["Strength"].default_value = 1.0
        bake_pass(objects, scene, sky_image, args.samples)
        save_image(sky_image, out / "light-sky.exr")
        light.hide_render = False
        background.inputs["Strength"].default_value = 0.0
        bake_pass(objects, scene, lamp_image, args.lamp_samples)
        save_image(lamp_image, out / "light-lamp.exr")
        background.inputs["Strength"].default_value = 1.0
        for name, img in (("sky", sky_image), ("lamp", lamp_image)):
            px = np.empty(args.lightmap * args.lightmap * 4, dtype=np.float32)
            img.pixels.foreach_get(px)
            lit = px.reshape(-1, 4)[:, :3]
            covered = lit.max(axis=1) > 0.0
            stats[name] = {"mean": lit[covered].mean(axis=0).round(5).tolist(), "coverage": round(float(covered.mean()), 4)}
        log("ENGAWA_BAKE", stats)
    groups = {}
    for obj in objects + [glass]:
        kind = "glass" if obj == glass else obj["kind"]
        groups.setdefault(kind, []).append(records(obj, kind))
    exported = export([(k, np.concatenate(groups[k])) for k in KINDS if k in groups], out / "engawa.bin")
    log("ENGAWA_EXPORT", exported)
    gc = (glow_centre.x, glow_centre.z, -glow_centre.y)
    info = {
        "layout": {"tatami_y": TATAMI_Y, "engawa_y": ENGAWA_Y, "threshold_z": THRESHOLD_Z, "edge_z": EDGE_Z, "posts_x": POSTS_X,
                   "post_z": POST_Z, "post_half": POST_HALF, "beam_y": list(BEAM_Y), "tip_z": TIP_Z, "fascia": list(FASCIA),
                   "eave_y_tip": round(eave_y(TIP_Z), 4), "garden_x": GARDEN_X, "wall_z": WALL_Z, "wall_h": WALL_H},
        "rake": {"start_z": RAKE_START_Z,
                 "islands": [[c[0], c[1], r[0], r[1], y] for c, r, y, _ in ISLANDS] + [[c[0], c[1], r[0], r[1], y] for c, r, y in RINGS]},
        "lantern": {"glow_centre": [round(v, 4) for v in gc], "candle": [round(candle.x, 4), round(candle.z, 4), round(-candle.y, 4)], **lantern_info},
        "rocks": rock_info,
        "look": LOOK,
        "bake": {"samples": args.samples, "lamp_samples": args.lamp_samples, "lightmap": args.lightmap, "lamp_power": args.lamp_power,
                 "blender": bpy.app.version_string, "quick": args.quick, "stats": stats},
        "export": exported,
    }
    log("ENGAWA_INFO", {"layout": info["layout"], "lantern": info["lantern"]})
    if args.json:
        path = Path(args.json)
        metadata = json.loads(path.read_text()) if path.exists() else {}
        metadata.update(info)
        path.write_text(json.dumps(metadata, indent=2) + "\n")

main()
