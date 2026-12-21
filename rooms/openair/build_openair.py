# usage: blender -b --factory-startup --python build_openair.py -- --sky <sky-bake.exr> --output <dir> [--json openair.json]
#        [--lawn-albedo r,g,b] [--wood-albedo r,g,b] [--samples N] [--foliage-samples N]
import argparse
import json
import math
import struct
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector, noise

MAGIC = 0x4f50454e
LAWN, WOOD, CANVAS, STRUCTURE, FOLIAGE = range(5)
KIND_NAMES = ["lawn", "wood", "canvas", "structure", "foliage"]
FLAG_UV, FLAG_UV2, FLAG_COLOR = 1, 2, 4
SCREEN_Z = -4.5


def parse():
    p = argparse.ArgumentParser()
    p.add_argument("--sky", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--json")
    p.add_argument("--samples", type=int, default=512)
    p.add_argument("--foliage-samples", type=int, default=128)
    p.add_argument("--lawn-map", type=int, default=2048)
    p.add_argument("--props-map", type=int, default=2048)
    p.add_argument("--lawn-y", type=float, default=0.3)
    p.add_argument("--lawn-radius", type=float, default=27.0)
    p.add_argument("--lawn-extent", type=float, default=27.0)
    p.add_argument("--moon-gap", default="98,152")
    p.add_argument("--lawn-albedo", default="0.2436,0.1794,0.0808")
    p.add_argument("--wood-albedo", default="0.3935,0.2834,0.1962")
    p.add_argument("--structure-albedo", default="0.028,0.028,0.03")
    p.add_argument("--crown-albedo", default="0.06,0.085,0.045")
    p.add_argument("--trunk-albedo", default="0.06,0.048,0.036")
    p.add_argument("--seed", type=int, default=11)
    return p.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])


def log(tag, payload):
    print(tag + " " + json.dumps(payload), flush=True)


def vec3(text):
    return tuple(float(v) for v in text.split(","))


def unit(v):
    v = np.asarray(v, dtype=np.float64)
    return v / np.linalg.norm(v)


class Part:
    def __init__(self):
        self.verts = []
        self.faces = []
        self.uvs = []
        self.smooth = []
        self.material = []

    def vertex(self, p):
        self.verts.append(tuple(float(c) for c in p))
        return len(self.verts) - 1

    def face(self, indices, uvs=None, smooth=False, material=0):
        self.faces.append(tuple(indices))
        self.uvs.append(list(uvs) if uvs is not None else [(0.0, 0.0)] * len(indices))
        self.smooth.append(smooth)
        self.material.append(material)


def quad(part, corners, outward, uvs, material=0):
    a, b, c = (np.asarray(x, dtype=np.float64) for x in corners[:3])
    if np.dot(np.cross(b - a, c - b), outward) < 0.0:
        corners = corners[::-1]
        uvs = uvs[::-1]
    part.face([part.vertex(x) for x in corners], uvs, False, material)


def bar(part, p0, p1, side, width, thick, tile=1.0, material=0):
    p0 = np.asarray(p0, dtype=np.float64)
    p1 = np.asarray(p1, dtype=np.float64)
    length = float(np.linalg.norm(p1 - p0))
    a = (p1 - p0) / length
    s = np.asarray(side, dtype=np.float64)
    s = unit(s - a * np.dot(s, a))
    n = np.cross(a, s)
    hw, ht = 0.5 * width, 0.5 * thick

    def c(end, j, k):
        return (p0 if end == 0 else p1) + s * j * hw + n * k * ht

    along = length / tile
    for j0, k0, j1, k1, out, span in ((-1, 1, 1, 1, n, width), (1, -1, -1, -1, -n, width),
                                      (1, 1, 1, -1, s, thick), (-1, -1, -1, 1, -s, thick)):
        quad(part, [c(0, j0, k0), c(0, j1, k1), c(1, j1, k1), c(1, j0, k0)], out,
             [(0.0, 0.0), (span / tile, 0.0), (span / tile, along), (0.0, along)], material)
    for end, out in ((0, -a), (1, a)):
        quad(part, [c(end, -1, -1), c(end, 1, -1), c(end, 1, 1), c(end, -1, 1)], out,
             [(0.0, 0.0), (width / tile, 0.0), (width / tile, thick / tile), (0.0, thick / tile)], material)


def box(part, center, size, yaw=0.0, material=0):
    center = np.asarray(center, dtype=np.float64)
    right = np.array([math.cos(yaw), 0.0, -math.sin(yaw)])
    up = np.array([0.0, 1.0, 0.0])
    bar(part, center - up * size[1] * 0.5, center + up * size[1] * 0.5, right, size[0], size[2], 1.0, material)


def grid(part, points, uvs, smooth=True, material=0, flip=False):
    rows, cols = len(points), len(points[0])
    index = [[part.vertex(points[i][j]) for j in range(cols)] for i in range(rows)]
    for i in range(rows - 1):
        for j in range(cols - 1):
            ids = [index[i][j], index[i][j + 1], index[i + 1][j + 1], index[i + 1][j]]
            uv = [uvs[i][j], uvs[i][j + 1], uvs[i + 1][j + 1], uvs[i + 1][j]]
            if flip:
                ids, uv = ids[::-1], uv[::-1]
            part.face(ids, uv, smooth, material)
    return index


def build_lawn(args):
    part = Part()
    radii = [0.0, 0.6, 1.2, 1.8, 2.5, 3.3, 4.2, 5.2, 6.4, 7.8, 9.4, 11.2, 13.2, 15.4, 17.8, 20.4, 23.2, args.lawn_radius]
    segments = 128
    centre = part.vertex((0.0, args.lawn_y, 0.0))
    rings = []
    for r in radii[1:]:
        rings.append([part.vertex((r * math.sin(2 * math.pi * k / segments), args.lawn_y, -r * math.cos(2 * math.pi * k / segments)))
                      for k in range(segments)])
    for k in range(segments):
        part.face([centre, rings[0][(k + 1) % segments], rings[0][k]], None, True)
    for a, b in zip(rings[:-1], rings[1:]):
        for k in range(segments):
            n = (k + 1) % segments
            part.face([a[k], a[n], b[n], b[k]], None, True)
    for f, face in enumerate(part.faces):
        part.uvs[f] = [lawn_uv(part.verts[i], args.lawn_extent) for i in face]
        verts = [np.asarray(part.verts[i]) for i in face]
        if np.cross(verts[1] - verts[0], verts[2] - verts[1])[1] < 0.0:
            part.faces[f] = face[::-1]
            part.uvs[f] = part.uvs[f][::-1]
    return part


def lawn_uv(p, extent):
    return ((p[0] + extent) / (2.0 * extent), 1.0 - (p[2] + extent) / (2.0 * extent))


def chair(wood, canvas, place, yaw, palette):
    rot = np.array([[math.cos(yaw), 0.0, math.sin(yaw)], [0.0, 1.0, 0.0], [-math.sin(yaw), 0.0, math.cos(yaw)]])
    origin = np.asarray(place, dtype=np.float64)

    def w(p):
        return origin + rot @ np.asarray(p, dtype=np.float64)

    back_foot, back_top = np.array([0.0, 0.0, -0.50]), np.array([0.0, 1.02, 0.42])
    seat_foot, seat_front = np.array([0.0, 0.0, 0.62]), np.array([0.0, 0.44, -0.62])
    for side in (-1.0, 1.0):
        for foot, top, x in ((back_foot, back_top, 0.300), (seat_foot, seat_front, 0.263)):
            p0, p1 = foot + [side * x, 0.0, 0.0], top + [side * x, 0.0, 0.0]
            axis = unit(p1 - p0)
            profile = np.cross(np.array([1.0, 0.0, 0.0]), axis)
            bar(wood, w(p0), w(p1), rot @ profile, 0.046, 0.022, 1.0)

    def crossbar(centre, half, size):
        centre = np.asarray(centre, dtype=np.float64)
        bar(wood, w(centre - [half, 0.0, 0.0]), w(centre + [half, 0.0, 0.0]), rot @ np.array([0.0, 1.0, 0.0]), size, size, 1.0)

    crossbar(back_top + [0.0, 0.0, 0.0], 0.316, 0.032)
    crossbar(seat_front, 0.279, 0.032)
    crossbar(back_foot + (back_top - back_foot) * 0.12, 0.290, 0.026)
    crossbar(seat_foot + (seat_front - seat_foot) * 0.10, 0.254, 0.026)

    start = seat_front + np.array([0.0, 0.016, 0.0])
    end = back_top + np.array([0.0, 0.0, -0.016])
    control = np.array([0.0, 0.0, -0.05])
    nu, nv, half = 6, 16, 0.25
    centres = []
    for j in range(nv + 1):
        t = j / nv
        centres.append((1 - t) ** 2 * start + 2 * t * (1 - t) * control + t * t * end)
    points = []
    for j in range(nv + 1):
        t = j / nv
        row = []
        for i in range(nu + 1):
            s = -half + 2.0 * half * i / nu
            droop = 0.014 * (1.0 - (s / half) ** 2) * math.sin(math.pi * t)
            row.append(centres[j] + np.array([s, -droop, 0.0]))
        points.append(row)
    normals = []
    for j in range(nv + 1):
        row = []
        for i in range(nu + 1):
            du = points[j][min(i + 1, nu)] - points[j][max(i - 1, 0)]
            dv = points[min(j + 1, nv)][i] - points[max(j - 1, 0)][i]
            n = unit(np.cross(dv, du))
            row.append(n)
        normals.append(row)
    if normals[nv // 2][nu // 2][1] < 0.0:
        normals = [[-n for n in row] for row in normals]
    uvs = [[(palette + i / nu, j / nv) for i in range(nu + 1)] for j in range(nv + 1)]
    for sign in (1.0, -1.0):
        sheet = [[w(points[j][i] + normals[j][i] * 0.0015 * sign) for i in range(nu + 1)] for j in range(nv + 1)]
        first = len(canvas.faces)
        grid(canvas, sheet, uvs, True)
        for f in range(first, len(canvas.faces)):
            verts = [np.asarray(canvas.verts[k]) for k in canvas.faces[f]]
            facing = np.cross(verts[1] - verts[0], verts[2] - verts[1])
            want = rot @ normals[nv // 2][nu // 2] * sign
            if np.dot(facing, want) < 0.0:
                canvas.faces[f] = canvas.faces[f][::-1]
                canvas.uvs[f] = canvas.uvs[f][::-1]


CHAIRS = [((1.55, 0.05), 0), ((-1.62, 0.22), 1), ((-0.92, 2.25), 2), ((1.08, 2.12), 0), ((-3.25, 1.05), 2)]


def build_chairs(args, rng):
    wood, canvas = Part(), Part()
    placed = []
    for (x, z), palette in CHAIRS:
        to_screen = np.array([0.0 - x, SCREEN_Z - z])
        yaw = math.atan2(-to_screen[0], -to_screen[1]) + math.radians(rng.uniform(-6.0, 6.0))
        chair(wood, canvas, (x, args.lawn_y, z), yaw, palette)
        placed.append({"x": x, "z": z, "yaw_deg": round(math.degrees(yaw), 2), "palette": palette})
    return wood, canvas, placed


FRAME = {"inner_half_width": 2.76, "inner_bottom": 0.54, "inner_top": 3.66, "side": 0.22, "top": 0.26, "bottom": 0.17,
         "front_z": -4.53, "back_z": -4.60, "post_x": 3.06, "post_size": 0.12, "post_top": 4.08}


def build_structure(args):
    part = Part()
    f = FRAME
    zc = 0.5 * (f["front_z"] + f["back_z"])
    depth = f["front_z"] - f["back_z"]
    hw, bot, top = f["inner_half_width"], f["inner_bottom"], f["inner_top"]
    outer = hw + f["side"]
    for sx in (-1.0, 1.0):
        box(part, (sx * (hw + 0.5 * f["side"]), 0.5 * (bot - f["bottom"] + top + f["top"]), zc),
            (f["side"], top + f["top"] - (bot - f["bottom"]), depth))
    box(part, (0.0, top + 0.5 * f["top"], zc), (2.0 * hw, f["top"], depth))
    box(part, (0.0, bot - 0.5 * f["bottom"], zc), (2.0 * hw, f["bottom"], depth))
    px, ps = f["post_x"], f["post_size"]
    for sx in (-1.0, 1.0):
        x = sx * px
        box(part, (x, 0.5 * (args.lawn_y + f["post_top"]), zc - 0.01), (ps, f["post_top"] - args.lawn_y, ps))
        bar(part, (x, args.lawn_y + 0.04, -3.85), (x, args.lawn_y + 0.04, -6.15), (1.0, 0.0, 0.0), 0.10, 0.08)
        bar(part, (x, 2.55, zc - 0.07), (x, args.lawn_y + 0.06, -6.05), (1.0, 0.0, 0.0), 0.08, 0.06)
        bar(part, (x, 1.05, zc - 0.07), (x, args.lawn_y + 0.06, -3.95), (1.0, 0.0, 0.0), 0.07, 0.05)
        bar(part, (sx * (outer - 0.01), 1.6, zc - 0.03), (x - sx * 0.06, 1.6, zc - 0.03), (0.0, 1.0, 0.0), 0.08, 0.05)
        bar(part, (sx * (outer - 0.01), 3.2, zc - 0.03), (x - sx * 0.06, 3.2, zc - 0.03), (0.0, 1.0, 0.0), 0.08, 0.05)
        box(part, (sx * 3.78, args.lawn_y + 0.43, -4.25), (0.56, 0.86, 0.44), sx * math.radians(-14.0))
        box(part, (sx * 3.78, args.lawn_y + 0.03, -4.25), (0.62, 0.06, 0.50), sx * math.radians(-14.0))
    bar(part, (-px - 0.07, f["post_top"] - 0.05, zc - 0.01), (px + 0.07, f["post_top"] - 0.05, zc - 0.01), (0.0, 1.0, 0.0), 0.10, 0.12)
    return part


def icosphere(subdivisions):
    t = (1.0 + 5 ** 0.5) / 2.0
    verts = [unit(v) for v in [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
                               (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]]
    faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
             (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    for _ in range(subdivisions):
        cache = {}

        def mid(a, b):
            key = (min(a, b), max(a, b))
            if key not in cache:
                verts.append(unit(verts[a] + verts[b]))
                cache[key] = len(verts) - 1
            return cache[key]

        faces = [g for a, b, c in faces for g in ((a, mid(a, b), mid(c, a)), (b, mid(b, c), mid(a, b)),
                                                   (c, mid(c, a), mid(b, c)), (mid(a, b), mid(b, c), mid(c, a)))]
    return np.array(verts), faces


SPHERES = {k: icosphere(k) for k in (1, 2, 3)}


def fbm(p, scale, octaves=3):
    total, amp = 0.0, 1.0
    for _ in range(octaves):
        total += amp * noise.noise(Vector((p[0] * scale, p[1] * scale, p[2] * scale)))
        scale *= 2.03
        amp *= 0.5
    return total


def blob(part, centre, radius, subdivisions, squash=1.0, material=0):
    verts, faces = SPHERES[subdivisions]
    centre = np.asarray(centre, dtype=np.float64)
    ids = []
    for v in verts:
        p = centre + v * radius * np.array([1.0, squash, 1.0])
        bump = 1.0 + 0.2 * fbm(p, 0.55 / max(radius, 0.5) * 2.0, 3)
        ids.append(part.vertex(centre + (p - centre) * bump))
    for a, b, c in faces:
        part.face([ids[a], ids[b], ids[c]], None, True, material)


def cylinder(part, p0, p1, r0, r1, sides, material=1):
    ring0, ring1 = [], []
    for k in range(sides):
        a = 2 * math.pi * k / sides
        d = np.array([math.cos(a), 0.0, math.sin(a)])
        ring0.append(part.vertex(np.asarray(p0) + d * r0))
        ring1.append(part.vertex(np.asarray(p1) + d * r1))
    for k in range(sides):
        n = (k + 1) % sides
        part.face([ring0[k], ring1[k], ring1[n], ring0[n]], None, True, material)


def cone(part, base, height, radius, sides, material=0):
    base = np.asarray(base, dtype=np.float64)
    apex = part.vertex(base + [0.0, height, 0.0])
    centre = part.vertex(base + [0.0, height * 0.12, 0.0])
    rim = []
    for k in range(sides):
        a = 2 * math.pi * k / sides
        p = base + np.array([math.cos(a), 0.0, math.sin(a)]) * radius
        jag = 1.0 + 0.18 * fbm(p, 0.7, 2)
        rim.append(part.vertex(base + (p - base) * jag + [0.0, -0.25 * radius * (jag - 1.0), 0.0]))
    for k in range(sides):
        n = (k + 1) % sides
        part.face([apex, rim[n], rim[k]], None, True, material)
        part.face([centre, rim[k], rim[n]], None, True, material)


def deciduous(part, base, height, crown, rng, subdivisions):
    base = np.asarray(base, dtype=np.float64)
    cylinder(part, base - [0.0, 0.3, 0.0], base + [0.0, height * 0.62, 0.0], crown * 0.09, crown * 0.05, 6)
    centre = base + np.array([0.0, height - crown * 0.95, 0.0])
    count = int(rng.integers(3, 6))
    blob(part, centre, crown * rng.uniform(0.72, 0.82), subdivisions, rng.uniform(0.8, 0.95))
    for k in range(count):
        a = 2 * math.pi * (k + rng.uniform(-0.25, 0.25)) / count
        off = np.array([math.cos(a) * crown * 0.48, rng.uniform(-0.3, 0.25) * crown, math.sin(a) * crown * 0.48])
        blob(part, centre + off, crown * rng.uniform(0.5, 0.66), subdivisions, rng.uniform(0.8, 1.0))


def conifer(part, base, height, rng):
    base = np.asarray(base, dtype=np.float64)
    width = height * rng.uniform(0.2, 0.26)
    cylinder(part, base - [0.0, 0.3, 0.0], base + [0.0, height * 0.35, 0.0], width * 0.12, width * 0.08, 6)
    tiers = 4
    for t in range(tiers):
        y = height * (0.18 + 0.2 * t)
        r = width * (1.0 - 0.2 * t)
        cone(part, base + [0.0, y, 0.0], height - y if t == tiers - 1 else height * 0.42, r, 11)


def hedge_radius(phi):
    return 21.0 + 1.3 * math.sin(3 * phi + 1.0) + 0.7 * math.sin(7 * phi + 2.3) + 0.35 * math.sin(13 * phi + 0.4)


def build_hedge(args, part):
    columns = 720
    profile = [(-0.85, -0.12), (-0.86, 0.9), (-0.7, 1.75), (-0.45, 2.2), (0.0, 2.38), (0.45, 2.25), (0.75, 1.6), (0.9, -0.12)]
    points = []
    for c in range(columns + 1):
        phi = 2 * math.pi * (c % columns) / columns
        radius = hedge_radius(phi)
        height = 1.0 + 0.1 * math.sin(5 * phi + 0.6) + 0.06 * math.sin(17 * phi)
        out = np.array([math.sin(phi), 0.0, -math.cos(phi)])
        row = []
        for k, (dr, y) in enumerate(profile):
            p = out * (radius + dr) + np.array([0.0, args.lawn_y + max(y, 0.0) * height + min(y, 0.0), 0.0])
            if 0 < k < len(profile) - 1:
                n = out * dr + np.array([0.0, y - 1.2, 0.0])
                p = p + unit(n) * 0.22 * fbm(p, 0.45, 3)
            row.append(p)
        points.append(row)
    rows = [[points[c][k] for c in range(columns + 1)] for k in range(len(profile))]
    index = [[part.vertex(rows[k][c]) for c in range(columns)] for k in range(len(profile))]
    for k in range(len(profile) - 1):
        for c in range(columns):
            n = (c + 1) % columns
            part.face([index[k][c], index[k][n], index[k + 1][n], index[k + 1][c]], None, True, 0)


def in_gap(azimuth, gap):
    return gap[0] <= azimuth <= gap[1]


def build_trees(args, part, rng):
    gap = vec3(args.moon_gap + ",0")[:2]
    trees = []
    for x, z, height, crown in ((-12.6, -6.4, 13.5, 4.6), (-10.4, 10.6, 12.0, 4.2)):
        deciduous(part, (x, args.lawn_y, z), height, crown, rng, 3)
        trees.append({"x": x, "z": z, "height": height, "kind": "feature"})
    attempts = 0
    while len(trees) < 64 and attempts < 6000:
        attempts += 1
        phi = rng.uniform(0.0, 2 * math.pi)
        azimuth = math.degrees(phi) if math.degrees(phi) <= 180.0 else math.degrees(phi) - 360.0
        radius = rng.uniform(hedge_radius(phi) + 3.0, 46.0)
        tall = rng.uniform(7.0, 15.5)
        if in_gap(azimuth, gap):
            radius = rng.uniform(48.0, 58.0)
            tall = min(tall, (radius * math.tan(math.radians(9.0))) + 1.35)
        x, z = radius * math.sin(phi), -radius * math.cos(phi)
        if any((x - t["x"]) ** 2 + (z - t["z"]) ** 2 < (0.42 * (tall + t["height"])) ** 2 for t in trees):
            continue
        if rng.uniform() < 0.3:
            conifer(part, (x, args.lawn_y, z), tall * 1.1, rng)
            kind = "conifer"
        else:
            deciduous(part, (x, args.lawn_y, z), tall, tall * rng.uniform(0.28, 0.36), rng, 2)
            kind = "deciduous"
        trees.append({"x": round(x, 2), "z": round(z, 2), "height": round(tall, 2), "kind": kind})
    return trees


def to_blender(p):
    return (p[0], -p[2], p[1])


def make_object(scene, name, part, materials):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([to_blender(v) for v in part.verts], [], part.faces)
    uv = mesh.uv_layers.new(name="UVMap")
    flat = [c for face in part.uvs for c in face]
    uv.data.foreach_set("uv", np.array(flat, dtype=np.float32).reshape(-1))
    mesh.polygons.foreach_set("use_smooth", np.array(part.smooth, dtype=bool))
    mesh.polygons.foreach_set("material_index", np.array(part.material, dtype=np.int32))
    for material in materials:
        mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def bake_material(name, albedo, image=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*albedo, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.95
    if image is not None:
        target = nodes.new("ShaderNodeTexImage")
        target.image = image
        target.select = True
        nodes.active = target
    return mat


def set_world(scene, sky_path):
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
    output = nodes.new("ShaderNodeOutputWorld")
    links.new(coords.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], env.inputs["Vector"])
    links.new(env.outputs["Color"], background.inputs["Color"])
    links.new(background.outputs["Background"], output.inputs["Surface"])


def configure_cycles(scene, samples):
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "NONE"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 1
    scene.cycles.transmission_bounces = 0
    scene.cycles.transparent_max_bounces = 0
    scene.view_settings.view_transform = "Standard"


def select(objects):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]


def lightmap_uvs(objects):
    for obj in objects:
        layer = obj.data.uv_layers.new(name="lightmap")
        obj.data.uv_layers.active = layer
    select(objects)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(50.0), island_margin=0.0, area_weight=0.0,
                             correct_aspect=True, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(rotate=True, margin=0.004)
    bpy.ops.object.mode_set(mode="OBJECT")
    for obj in objects:
        obj.data.uv_layers["UVMap"].active = True


def bake_image(scene, objects, image, samples, path):
    scene.cycles.samples = samples
    select(objects)
    scene.render.bake.use_pass_direct = True
    scene.render.bake.use_pass_indirect = True
    scene.render.bake.use_pass_color = False
    scene.render.bake.margin = 8
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, margin=8, use_clear=True,
                        uv_layer="lightmap", target="IMAGE_TEXTURES")
    image.filepath_raw = str(path)
    image.file_format = "OPEN_EXR"
    image.save()
    pixels = np.empty(image.size[0] * image.size[1] * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    lit = pixels.reshape(-1, 4)[:, :3]
    covered = lit.max(axis=1) > 0.0
    return {"mean": lit[covered].mean(axis=0).round(5).tolist(), "coverage": round(float(covered.mean()), 4)}


def bake_vertex_colors(scene, obj, samples):
    attribute = obj.data.color_attributes.new(name="light", type="FLOAT_COLOR", domain="POINT")
    obj.data.color_attributes.active_color = attribute
    obj.data.color_attributes.render_color_index = obj.data.color_attributes.active_color_index
    scene.cycles.samples = samples
    select([obj])
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT", "COLOR"}, target="VERTEX_COLORS")
    colors = np.empty(len(obj.data.vertices) * 4, dtype=np.float32)
    obj.data.color_attributes["light"].data.foreach_get("color", colors)
    return colors.reshape(-1, 4)[:, :3]


CONVERT = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)


def records(obj, flags, point_colors=None):
    mesh = obj.data
    mesh.calc_loop_triangles()
    tris = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int64)
    mesh.loop_triangles.foreach_get("loops", tris)
    loops = len(mesh.loops)
    vidx = np.empty(loops, dtype=np.int64)
    mesh.loops.foreach_get("vertex_index", vidx)
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", co)
    normals = np.empty(loops * 3)
    mesh.corner_normals.foreach_get("vector", normals)
    columns = [co.reshape(-1, 3)[vidx] @ CONVERT.T]
    normals = normals.reshape(-1, 3) @ CONVERT.T
    columns.append(normals / np.maximum(np.linalg.norm(normals, axis=1)[:, None], 1e-9))
    for flag, layer in ((FLAG_UV, "UVMap"), (FLAG_UV2, "lightmap")):
        if flags & flag:
            uv = np.empty(loops * 2)
            mesh.uv_layers[layer].data.foreach_get("uv", uv)
            uv = uv.reshape(-1, 2)
            uv[:, 1] = 1.0 - uv[:, 1]
            columns.append(uv)
    if flags & FLAG_COLOR:
        columns.append(point_colors[vidx])
    return np.concatenate(columns, axis=1)[tris]


def export(surfaces, path):
    stats = {}
    with open(path, "wb") as f:
        f.write(struct.pack("<II", MAGIC, len(surfaces)))
        for kind, flags, rec in surfaces:
            width = rec.shape[1]
            rec = rec.astype("<f4").reshape(-1, 3, width)
            pts = rec[:, :, :3].astype(np.float64)
            keep = np.linalg.norm(np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0]), axis=1) > 1e-9
            rec = rec[keep].reshape(-1, width)
            compact, inverse = np.unique(rec, axis=0, return_inverse=True)
            indices = inverse.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1).astype("<u4")
            f.write(struct.pack("<IIII", kind, flags, len(compact), len(indices)))
            blocks = [compact[:, 0:3], compact[:, 3:6]]
            column = 6
            for flag, size in ((FLAG_UV, 2), (FLAG_UV2, 2)):
                if flags & flag:
                    blocks.append(compact[:, column:column + size])
                    column += size
            if flags & FLAG_COLOR:
                blocks.append(compact[:, column:column + 2])
                blocks.append(np.column_stack([compact[:, column + 2], np.zeros(len(compact))]))
            for block in blocks:
                f.write(np.ascontiguousarray(block, dtype="<f4").tobytes())
            f.write(indices.tobytes())
            stats[KIND_NAMES[kind]] = {"vertices": int(len(compact)), "triangles": int(len(indices) // 3)}
    return stats


def main():
    args = parse()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure_cycles(scene, args.samples)
    set_world(scene, args.sky)

    lawn_image = bpy.data.images.new("lawn-lighting", args.lawn_map, args.lawn_map, alpha=False, float_buffer=True)
    props_image = bpy.data.images.new("props-lighting", args.props_map, args.props_map, alpha=False, float_buffer=True)
    for image in (lawn_image, props_image):
        image.colorspace_settings.name = "Linear Rec.709"

    lawn = make_object(scene, "lawn", build_lawn(args), [bake_material("lawn", vec3(args.lawn_albedo), lawn_image)])
    lawn.data.uv_layers["UVMap"].name = "lightmap"

    wood_part, canvas_part, chairs = build_chairs(args, rng)
    canvas_albedo = (0.16, 0.15, 0.13)
    wood = make_object(scene, "wood", wood_part, [bake_material("wood", vec3(args.wood_albedo), props_image)])
    canvas = make_object(scene, "canvas", canvas_part, [bake_material("canvas", canvas_albedo, props_image)])
    structure = make_object(scene, "structure", build_structure(args), [bake_material("structure", vec3(args.structure_albedo), props_image)])

    foliage_part = Part()
    build_hedge(args, foliage_part)
    trees = build_trees(args, foliage_part, rng)
    foliage = make_object(scene, "foliage", foliage_part, [bake_material("crown", vec3(args.crown_albedo)), bake_material("trunk", vec3(args.trunk_albedo))])

    ground = Part()
    r = 70.0
    ring = [ground.vertex((r * math.sin(2 * math.pi * k / 48), args.lawn_y - 0.02, -r * math.cos(2 * math.pi * k / 48))) for k in range(48)]
    ground.face(ring[::-1], None, False)
    make_object(scene, "bake_ground", ground, [bake_material("ground", vec3(args.lawn_albedo))])

    lightmap_uvs([wood, canvas, structure])
    for obj in (wood, canvas, structure):
        obj.data.uv_layers.active = obj.data.uv_layers["lightmap"]
    lawn.data.uv_layers.active = lawn.data.uv_layers["lightmap"]

    stats = {"chairs": chairs, "trees": len(trees)}
    stats["lawn_bake"] = bake_image(scene, [lawn], lawn_image, args.samples, out / "lawn-lighting.exr")
    log("OPENAIR_BAKE", {"lawn": stats["lawn_bake"]})
    stats["props_bake"] = bake_image(scene, [wood, canvas, structure], props_image, args.samples, out / "props-lighting.exr")
    log("OPENAIR_BAKE", {"props": stats["props_bake"]})
    colors = bake_vertex_colors(scene, foliage, args.foliage_samples)
    stats["foliage_mean"] = colors.mean(axis=0).round(5).tolist()
    log("OPENAIR_BAKE", {"foliage": stats["foliage_mean"]})

    surfaces = [(LAWN, 0, records(lawn, 0)),
                (WOOD, FLAG_UV | FLAG_UV2, records(wood, FLAG_UV | FLAG_UV2)),
                (CANVAS, FLAG_UV | FLAG_UV2, records(canvas, FLAG_UV | FLAG_UV2)),
                (STRUCTURE, FLAG_UV2, records(structure, FLAG_UV2)),
                (FOLIAGE, FLAG_COLOR, records(foliage, FLAG_COLOR, colors))]
    stats["export"] = export(surfaces, out / "openair.bin")
    log("OPENAIR_EXPORT", stats["export"])
    info = {"lawn_y": args.lawn_y, "lawn_radius": args.lawn_radius, "lawn_extent": args.lawn_extent, "lawn_map": args.lawn_map,
            "props_map": args.props_map, "samples": args.samples, "foliage_samples": args.foliage_samples,
            "blender": bpy.app.version_string, "seed": args.seed, "moon_gap_deg": vec3(args.moon_gap + ",0")[:2],
            "frame": FRAME, **stats, "tree_list": trees}
    if args.json:
        path = Path(args.json)
        metadata = json.loads(path.read_text()) if path.exists() else {}
        metadata["scene"] = info
        path.write_text(json.dumps(metadata, indent=2) + "\n")
    log("OPENAIR_DONE", {"triangles": sum(v["triangles"] for v in stats["export"].values())})


main()
