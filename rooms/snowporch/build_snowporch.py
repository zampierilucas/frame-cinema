# usage: blender -b --factory-startup --python build_snowporch.py -- --sky <sky-rolled.exr> --textures <dir> --output <dir>
#        [--stages porch,snow,pano,export] [--world-test]
# Godot (x, y, z) = Blender (x, z, -y).
import argparse
import json
import math
import os
import struct
import sys
import time
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import terrain  # noqa: E402

MAGIC = 0x534E4F57
EYE = 1.65
TILE_WOOD = 1.8
TILE_SNOW = 2.0
DECK_TOP = 0.40
NEAR_AZIMUTH = 115.0
NEAR_R0 = 1.8
NEAR_LIGHT_R = 150.0
NEAR_R1 = 520.0
FAR_R0 = 514.0
FAR_R1 = 26000.0
PANO_ROWS = (1592, 2776)
GODOT_TO_BLENDER = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], dtype=np.float64)


def parse():
    p = argparse.ArgumentParser()
    p.add_argument("--sky", required=True)
    p.add_argument("--textures", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--stages", default="porch,snow,pano,export")
    p.add_argument("--world-test", action="store_true")
    p.add_argument("--porch-map", type=int, default=2048)
    p.add_argument("--snow-map", type=int, default=2048)
    p.add_argument("--porch-samples", type=int, default=256)
    p.add_argument("--snow-samples", type=int, default=192)
    p.add_argument("--pano-samples", type=int, default=96)
    p.add_argument("--pano-width", type=int, default=8192)
    p.add_argument("--far-columns", type=int, default=6000)
    p.add_argument("--near-columns", type=int, default=384)
    p.add_argument("--near-ratio", type=float, default=0.022)
    p.add_argument("--wood-albedo", default="0.1018,0.04373,0.0296")
    p.add_argument("--snow-albedo", default="0.7726,0.7724,0.7950")
    p.add_argument("--rock-albedo", default="0.085,0.080,0.074")
    return p.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])


def log(tag, payload):
    print(tag + " " + json.dumps(payload), flush=True)


def triple(text):
    return tuple(float(v) for v in text.split(","))


# ---------------------------------------------------------------- geometry helpers (Godot coordinates)

class Builder:
    def __init__(self):
        self.positions = []
        self.normals = []
        self.uvs = []

    def quad(self, corners, normal, grain):
        corners = [np.asarray(c, dtype=np.float64) for c in corners]
        normal = np.asarray(normal, dtype=np.float64)
        normal /= np.linalg.norm(normal)
        winding = np.cross(corners[1] - corners[0], corners[2] - corners[0])
        if np.linalg.norm(winding) < 1e-12:
            winding = np.cross(corners[2] - corners[0], corners[-1] - corners[0])
        if np.dot(winding, normal) < 0.0:
            corners = corners[::-1]
        g = np.asarray(grain, dtype=np.float64)
        g = g - normal * np.dot(g, normal)
        if np.linalg.norm(g) < 1e-6:
            g = np.cross(normal, [0.0, 1.0, 0.0] if abs(normal[1]) < 0.9 else [1.0, 0.0, 0.0])
        g /= np.linalg.norm(g)
        b = np.cross(normal, g)
        for a, c, d in ((0, 1, 2), (0, 2, 3)) if len(corners) == 4 else ((0, 1, 2),):
            for k in (a, c, d):
                p = corners[k]
                self.positions.append(p)
                self.normals.append(normal)
                self.uvs.append((np.dot(p, g) / TILE_WOOD, np.dot(p, b) / TILE_WOOD))

    def hexa(self, p, grain, skip=()):
        # p: 8 corners, bottom 0-3 counter-clockwise seen from above, top 4-7 above them.
        p = [np.asarray(v, dtype=np.float64) for v in p]
        centre = sum(p) / 8.0
        faces = {"bottom": (0, 3, 2, 1), "top": (4, 5, 6, 7), "s0": (0, 1, 5, 4), "s1": (1, 2, 6, 5),
                 "s2": (2, 3, 7, 6), "s3": (3, 0, 4, 7)}
        for name, idx in faces.items():
            if name in skip:
                continue
            q = [p[i] for i in idx]
            n = np.cross(q[1] - q[0], q[2] - q[0])
            if np.linalg.norm(n) < 1e-9:
                n = np.cross(q[2] - q[0], q[3] - q[0])
            n /= np.linalg.norm(n)
            if np.dot(n, sum(q) / 4.0 - centre) < 0.0:
                q = q[::-1]
                n = -n
            self.quad(q, n, grain)

    def box(self, x0, x1, y0, y1, z0, z1, grain=None, skip=()):
        if grain is None:
            sizes = (x1 - x0, y1 - y0, z1 - z0)
            grain = [(1, 0, 0), (0, 1, 0), (0, 0, 1)][int(np.argmax(sizes))]
        self.hexa([(x0, y0, z1), (x1, y0, z1), (x1, y0, z0), (x0, y0, z0),
                   (x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (x0, y1, z0)], grain, skip)

    def arrays(self):
        return (np.array(self.positions), np.array(self.normals), np.array(self.uvs))


WALL_Z = 1.10
WALL_HALF = 4.6
EAVE_Y = 3.0
PITCH = math.radians(30.0)
RIDGE_Y = EAVE_Y + WALL_HALF * math.tan(PITCH)
ROOF_FRONT = 0.45
ROOF_BACK = 9.6
ROOF_SIDE = 5.3
ROOF_THICK = 0.22
HUT_BACK = 9.0
RAIL_Z = -2.15
RAIL_TOP = 1.05
POSTS_X = (-3.53, -1.18, 1.18, 3.53)
SIDE_X = 3.53


def roof_under(x):
    return RIDGE_Y + 0.04 - abs(x) * math.tan(PITCH)


def build_porch():
    visible = Builder()
    hidden = Builder()
    # Deck and fascia boards.
    visible.box(-3.60, 3.60, DECK_TOP - 0.06, DECK_TOP, -2.24, WALL_Z, grain=(1, 0, 0), skip=("bottom",))
    visible.box(-3.64, 3.64, -0.70, DECK_TOP, -2.28, -2.24, grain=(1, 0, 0), skip=("bottom",))
    for sign in (-1, 1):
        visible.box(*sorted((sign * 3.60, sign * 3.64)), -0.70, DECK_TOP, -2.24, WALL_Z, grain=(0, 0, 1), skip=("bottom",))
    # Front railing: posts, rails and boards with gaps.
    for x in POSTS_X:
        visible.box(x - 0.055, x + 0.055, DECK_TOP, RAIL_TOP - 0.02, RAIL_Z - 0.055, RAIL_Z + 0.055, grain=(0, 1, 0), skip=("bottom",))
    visible.box(-3.60, 3.60, RAIL_TOP - 0.05, RAIL_TOP, RAIL_Z - 0.075, RAIL_Z + 0.075, grain=(1, 0, 0))
    visible.box(-3.48, 3.48, DECK_TOP + 0.07, DECK_TOP + 0.13, RAIL_Z - 0.03, RAIL_Z + 0.03, grain=(1, 0, 0))
    def boards(start, end, along, fixed, posts):
        pitch = 0.15
        count = int((end - start) / pitch)
        offset = start + 0.5 * ((end - start) - (count - 1) * pitch)
        for i in range(count):
            c = offset + i * pitch
            if any(abs(c - p) < 0.11 for p in posts):
                continue
            if along == "x":
                visible.box(c - 0.05, c + 0.05, DECK_TOP + 0.13, RAIL_TOP - 0.05, fixed - 0.013, fixed + 0.013, grain=(0, 1, 0))
            else:
                visible.box(fixed - 0.013, fixed + 0.013, DECK_TOP + 0.13, RAIL_TOP - 0.05, c - 0.05, c + 0.05, grain=(0, 1, 0))
    boards(-3.46, 3.46, "x", RAIL_Z, POSTS_X)
    side_posts = (RAIL_Z, -0.62, WALL_Z - 0.06)
    for sign in (-1, 1):
        x = sign * SIDE_X
        for z in side_posts[1:]:
            visible.box(x - 0.055, x + 0.055, DECK_TOP, RAIL_TOP - 0.02, z - 0.055, z + 0.055, grain=(0, 1, 0), skip=("bottom",))
        visible.box(x - 0.075, x + 0.075, RAIL_TOP - 0.05, RAIL_TOP, RAIL_Z + 0.075, WALL_Z, grain=(0, 0, 1))
        visible.box(x - 0.03, x + 0.03, DECK_TOP + 0.07, DECK_TOP + 0.13, RAIL_Z + 0.055, WALL_Z, grain=(0, 0, 1))
        boards(RAIL_Z + 0.08, WALL_Z - 0.04, "z", x, side_posts)
    # Gable wall with door and shuttered window, side walls, roof soffit, bargeboards and purlins.
    front = (0.0, 0.0, -1.0)
    visible.quad([(-WALL_HALF, -0.7, WALL_Z), (WALL_HALF, -0.7, WALL_Z), (WALL_HALF, EAVE_Y, WALL_Z), (-WALL_HALF, EAVE_Y, WALL_Z)], front, (0, 1, 0))
    visible.quad([(-WALL_HALF, EAVE_Y, WALL_Z), (WALL_HALF, EAVE_Y, WALL_Z), (0.0, RIDGE_Y, WALL_Z)], front, (0, 1, 0))
    visible.box(0.88, 1.98, DECK_TOP, 2.44, WALL_Z - 0.05, WALL_Z, grain=(0, 1, 0), skip=("s0", "bottom"))
    visible.box(0.98, 1.88, DECK_TOP, 2.34, WALL_Z - 0.07, WALL_Z - 0.05, grain=(0, 1, 0), skip=("s0", "bottom"))
    visible.box(-2.80, -1.30, 1.10, 2.30, WALL_Z - 0.05, WALL_Z, grain=(1, 0, 0), skip=("s0",))
    for x0, x1 in ((-2.72, -2.06), (-2.04, -1.38)):
        visible.box(x0, x1, 1.18, 2.22, WALL_Z - 0.08, WALL_Z - 0.05, grain=(0, 1, 0), skip=("s0",))
    visible.box(-2.90, -1.20, 1.04, 1.10, WALL_Z - 0.12, WALL_Z, grain=(1, 0, 0), skip=("s0",))
    for sign in (-1, 1):
        visible.box(*sorted((sign * WALL_HALF, sign * (WALL_HALF + 0.2))), -0.7, EAVE_Y, WALL_Z, HUT_BACK, grain=(0, 1, 0), skip=("bottom",))
    rise = ROOF_THICK / math.cos(PITCH)
    for sign in (-1, 1):
        up = np.array((sign * math.sin(PITCH), math.cos(PITCH), 0.0))
        out = np.array((sign * 1.0, 0.0, 0.0))
        y_in, y_out = roof_under(0.0), roof_under(ROOF_SIDE)
        x_out = sign * ROOF_SIDE
        l0, l1, l2, l3 = (np.array(v) for v in ((0.0, y_in, ROOF_FRONT), (x_out, y_out, ROOF_FRONT), (x_out, y_out, ROOF_BACK), (0.0, y_in, ROOF_BACK)))
        u0, u1, u2, u3 = (v + np.array((0.0, rise, 0.0)) for v in (l0, l1, l2, l3))
        visible.quad([l0, l1, l2, l3], -up, (0, 0, 1))
        visible.quad([l0, l1, u1, u0], front, (1, 0, 0))
        visible.quad([l1, l2, u2, u1], out, (0, 0, 1))
        hidden.quad([u0, u1, u2, u3], up, (0, 0, 1))
        hidden.quad([l2, l3, u3, u2], (0, 0, 1), (1, 0, 0))
        a, b = 0.0, x_out
        ya, yb = roof_under(a) - 0.06, roof_under(b) - 0.06
        visible.hexa([(a, ya - 0.24, ROOF_FRONT - 0.04), (b, yb - 0.24, ROOF_FRONT - 0.04), (b, yb - 0.24, ROOF_FRONT),
                      (a, ya - 0.24, ROOF_FRONT), (a, ya + rise + 0.10, ROOF_FRONT - 0.04), (b, yb + rise + 0.10, ROOF_FRONT - 0.04),
                      (b, yb + rise + 0.10, ROOF_FRONT), (a, ya + rise + 0.10, ROOF_FRONT)], (b - a, yb - ya, 0.0))
    for x, w, h in ((0.0, 0.22, 0.30), (-2.4, 0.18, 0.24), (2.4, 0.18, 0.24), (-4.7, 0.18, 0.24), (4.7, 0.18, 0.24)):
        top = roof_under(abs(x) + w / 2) + 0.02
        visible.box(x - w / 2, x + w / 2, top - h, top, ROOF_FRONT - 0.12, WALL_Z, grain=(0, 0, 1))
    # Closed hut volume behind the wall.
    hidden.box(-WALL_HALF, WALL_HALF, -0.7, EAVE_Y, WALL_Z + 0.2, HUT_BACK, grain=(0, 1, 0))
    hidden.box(-WALL_HALF, WALL_HALF, -0.7, EAVE_Y, HUT_BACK, HUT_BACK + 0.2, grain=(0, 1, 0))
    hidden.quad([(-WALL_HALF, EAVE_Y, HUT_BACK + 0.2), (WALL_HALF, EAVE_Y, HUT_BACK + 0.2), (0.0, RIDGE_Y, HUT_BACK + 0.2)], (0, 0, 1), (0, 1, 0))
    return visible.arrays(), hidden.arrays()


def godot_to_blender(points):
    return points @ GODOT_TO_BLENDER.T


def mesh_from_triangles(name, positions, normals, uvs):
    """positions etc. in Godot coordinates, three per triangle, front faces counter-clockwise seen from outside."""
    mesh = bpy.data.meshes.new(name)
    co = godot_to_blender(positions).astype(np.float32)
    n = len(co)
    mesh.vertices.add(n)
    mesh.vertices.foreach_set("co", co.ravel())
    mesh.loops.add(n)
    mesh.loops.foreach_set("vertex_index", np.arange(n, dtype=np.int32))
    mesh.polygons.add(n // 3)
    mesh.polygons.foreach_set("loop_start", np.arange(0, n, 3, dtype=np.int32))
    mesh.polygons.foreach_set("loop_total", np.full(n // 3, 3, dtype=np.int32))
    mesh.update(calc_edges=True)
    layer = mesh.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", np.asarray(uvs, dtype=np.float32).ravel())
    mesh.validate()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def mesh_from_grid(name, xyz_godot, quads, uv2=None, smooth=True):
    mesh = bpy.data.meshes.new(name)
    co = godot_to_blender(xyz_godot).astype(np.float32)
    mesh.vertices.add(len(co))
    mesh.vertices.foreach_set("co", co.ravel())
    mesh.loops.add(quads.size)
    mesh.loops.foreach_set("vertex_index", quads.astype(np.int32).ravel())
    mesh.polygons.add(len(quads))
    mesh.polygons.foreach_set("loop_start", np.arange(0, quads.size, 4, dtype=np.int32))
    mesh.polygons.foreach_set("loop_total", np.full(len(quads), 4, dtype=np.int32))
    mesh.update(calc_edges=True)
    if smooth:
        mesh.shade_smooth()
    if uv2 is not None:
        layer = mesh.uv_layers.new(name="lightmap")
        layer.data.foreach_set("uv", uv2[quads.ravel()].astype(np.float32).ravel())
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def polar_grid(azimuths_deg, radii, closed=False):
    az = np.radians(np.asarray(azimuths_deg))
    r = np.asarray(radii)
    A, R = np.meshgrid(az, r, indexing="ij")
    x = R * np.sin(A)
    f = R * np.cos(A)
    y = np.empty_like(x)
    for i in range(0, x.shape[0], 64):
        y[i:i + 64] = terrain.height(x[i:i + 64], f[i:i + 64])
    xyz = np.stack([x, y, -f], axis=-1).reshape(-1, 3)
    nc, nr = len(az), len(r)
    idx = np.arange(nc * nr).reshape(nc, nr)
    cols = nc if closed else nc - 1
    a = idx[:cols, :-1]
    b = idx[(np.arange(cols) + 1) % nc][:, :-1]
    c = idx[(np.arange(cols) + 1) % nc][:, 1:]
    d = idx[:cols, 1:]
    quads = np.stack([a, b, c, d], axis=-1).reshape(-1, 4)
    return xyz, quads, A.ravel(), R.ravel()


def far_radii():
    radii = [FAR_R0]
    while radii[-1] < FAR_R1:
        r = radii[-1]
        cap = 15.0 if r < 14000.0 else 35.0
        radii.append(r + min(0.012 * r, cap))
    return np.array(radii)


def near_radii(ratio):
    inner = int(math.ceil(math.log(NEAR_LIGHT_R / NEAR_R0) / ratio))
    q = (NEAR_LIGHT_R / NEAR_R0) ** (1.0 / inner)
    outer = int(math.ceil(math.log(NEAR_R1 / NEAR_LIGHT_R) / math.log(q)))
    radii = NEAR_R0 * q ** np.arange(inner + outer + 1)
    return radii, inner


def build_terrain(args):
    t0 = time.time()
    columns = args.near_columns
    azimuths = np.linspace(-NEAR_AZIMUTH, NEAR_AZIMUTH, columns + 1)
    radii, inner = near_radii(args.near_ratio)
    near = {}
    for part, rows in (("inner", radii[: inner + 1]), ("outer", radii[inner:])):
        xyz, quads, A, R = polar_grid(azimuths, rows)
        u = (np.degrees(A) + NEAR_AZIMUTH) / (2.0 * NEAR_AZIMUTH)
        v = np.log(R / NEAR_R0) / math.log(NEAR_LIGHT_R / NEAR_R0)
        uv2 = np.stack([u, 1.0 - v], axis=-1)
        near[part] = mesh_from_grid("snow_" + part, xyz, quads, uv2)
    back_az = np.linspace(NEAR_AZIMUTH, 360.0 - NEAR_AZIMUTH, 66)
    back_r = NEAR_R0 * (NEAR_R1 / NEAR_R0) ** np.linspace(0.0, 1.0, 90)
    xyz, quads, _, _ = polar_grid(back_az, back_r)
    back = mesh_from_grid("snow_back", xyz, quads)
    far_az = (np.arange(args.far_columns) + 0.5) / args.far_columns * 360.0 - 180.0
    xyz, quads, _, _ = polar_grid(far_az, far_radii(), closed=True)
    far = mesh_from_grid("terrain_far", xyz, quads)
    log("SNOWPORCH_TERRAIN", {"seconds": round(time.time() - t0, 1), "near_rows": int(len(radii)), "near_inner_rows": inner,
                              "near_columns": columns, "far_vertices": int(len(xyz)), "far_quads": int(len(quads))})
    return near, back, far


# ---------------------------------------------------------------- scene, materials, world

def configure_cycles(scene, samples):
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "NONE"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 0
    scene.cycles.transmission_bounces = 0
    scene.cycles.transparent_max_bounces = 0
    scene.cycles.volume_bounces = 0
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.cycles.sample_clamp_indirect = 4.0
    scene.render.threads_mode = "AUTO"
    scene.view_settings.view_transform = "Standard"


def set_world(scene, sky_path):
    world = bpy.data.worlds.new("NightSky")
    scene.world = world
    world.use_nodes = True
    world.cycles.sampling_method = "MANUAL"
    world.cycles.sample_map_resolution = 4096
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    coords = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.vector_type = "VECTOR"
    mapping.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(-90.0))
    env = nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(sky_path)
    env.image.colorspace_settings.name = "Linear Rec.709"
    env.interpolation = "Linear"
    background = nodes.new("ShaderNodeBackground")
    output = nodes.new("ShaderNodeOutputWorld")
    links.new(coords.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], env.inputs["Vector"])
    links.new(env.outputs["Color"], background.inputs["Color"])
    links.new(background.outputs["Background"], output.inputs["Surface"])


def principled(name, color, roughness=1.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Specular IOR Level"].default_value = 0.0
    return mat, bsdf


def terrain_material(args):
    mat, bsdf = principled("terrain", triple(args.snow_albedo))
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    coords = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.0 / TILE_SNOW, 1.0 / TILE_SNOW, 1.0)
    links.new(coords.outputs["Object"], mapping.inputs["Vector"])
    albedo = nodes.new("ShaderNodeTexImage")
    albedo.image = bpy.data.images.load(os.path.join(args.textures, "snow-albedo.png"))
    albedo.image.colorspace_settings.name = "sRGB"
    links.new(mapping.outputs["Vector"], albedo.inputs["Vector"])
    geometry = nodes.new("ShaderNodeNewGeometry")
    split = nodes.new("ShaderNodeSeparateXYZ")
    links.new(geometry.outputs["Normal"], split.inputs["Vector"])
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.012
    noise.inputs["Detail"].default_value = 6.0
    links.new(coords.outputs["Object"], noise.inputs["Vector"])
    breakup = nodes.new("ShaderNodeMath")
    breakup.operation = "MULTIPLY_ADD"
    breakup.inputs[1].default_value = 0.16
    breakup.inputs[2].default_value = -0.08
    links.new(noise.outputs["Fac"], breakup.inputs[0])
    slope = nodes.new("ShaderNodeMath")
    slope.operation = "ADD"
    links.new(split.outputs["Z"], slope.inputs[0])
    links.new(breakup.outputs["Value"], slope.inputs[1])
    rock = nodes.new("ShaderNodeMapRange")
    rock.inputs["From Min"].default_value = 0.74
    rock.inputs["From Max"].default_value = 0.62
    rock.interpolation_type = "SMOOTHSTEP"
    links.new(slope.outputs["Value"], rock.inputs["Value"])
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    links.new(rock.outputs["Result"], mix.inputs["Factor"])
    socket = {s.identifier: s for s in mix.inputs}
    links.new(albedo.outputs["Color"], socket["A_Color"])
    socket["B_Color"].default_value = (*triple(args.rock_albedo), 1.0)
    links.new(next(s for s in mix.outputs if s.identifier == "Result_Color"), bsdf.inputs["Base Color"])
    return mat


def bake_target(mat, image):
    nodes = mat.node_tree.nodes
    target = nodes.new("ShaderNodeTexImage")
    target.image = image
    target.select = True
    nodes.active = target


def float_image(name, w, h):
    image = bpy.data.images.new(name, w, h, alpha=False, float_buffer=True)
    image.colorspace_settings.name = "Linear Rec.709"
    return image


def assign(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def lightmap_uvs(obj):
    layer = obj.data.uv_layers.new(name="lightmap")
    obj.data.uv_layers.active = layer
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(50.0), island_margin=0.0, area_weight=0.0,
                             correct_aspect=True, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(rotate=True, margin=0.004)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.data.uv_layers.active = obj.data.uv_layers["UVMap"]


def bake(scene, obj, image, samples, path):
    t0 = time.time()
    scene.cycles.samples = samples
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    scene.render.bake.use_pass_direct = True
    scene.render.bake.use_pass_indirect = True
    scene.render.bake.use_pass_color = False
    scene.render.bake.margin = 8
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, margin=8, use_clear=True,
                        uv_layer="lightmap", target="IMAGE_TEXTURES")
    w, h = image.size
    pixels = np.empty(w * h * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    np.ascontiguousarray(pixels.reshape(h, w, 4)[::-1, :, :3]).tofile(path)
    lit = pixels.reshape(-1, 4)[:, :3]
    covered = lit.max(axis=1) > 0.0
    info = {"path": str(path), "width": w, "height": h, "seconds": round(time.time() - t0, 1), "samples": samples,
            "mean": lit[covered].mean(axis=0).round(5).tolist(), "coverage": round(float(covered.mean()), 4)}
    log("SNOWPORCH_BAKE", info)
    return info


def pano_camera(scene, width, rows):
    cam_data = bpy.data.cameras.new("Pano")
    cam_data.type = "PANO"
    cam_data.panorama_type = "EQUIRECTANGULAR"
    height = width // 2
    cam_data.latitude_max = math.radians(90.0 - rows[0] * 180.0 / height)
    cam_data.latitude_min = math.radians(90.0 - rows[1] * 180.0 / height)
    cam_data.longitude_min = -math.pi
    cam_data.longitude_max = math.pi
    cam_data.clip_start = 0.05
    cam_data.clip_end = 100000.0
    cam = bpy.data.objects.new("Pano", cam_data)
    scene.collection.objects.link(cam)
    cam.location = (0.0, 0.0, EYE)
    cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    scene.camera = cam
    scene.render.resolution_x = width
    scene.render.resolution_y = rows[1] - rows[0]
    scene.render.resolution_percentage = 100
    return cam


def world_test(args):
    scene = bpy.context.scene
    configure_cycles(scene, 4)
    set_world(scene, args.sky)
    pano_camera(scene, 1024, (0, 512))
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_depth = "32"
    scene.render.filepath = str(Path(args.output) / "world-test.exr")
    bpy.ops.render.render(write_still=True)
    log("SNOWPORCH_WORLD_TEST", {"path": scene.render.filepath})


def render_pano(scene, args, out, hidden_objects):
    t0 = time.time()
    width = args.pano_width
    rows = tuple(int(round(r * width / 8192)) for r in PANO_ROWS)
    pano_camera(scene, width, rows)
    for obj in hidden_objects:
        obj.visible_camera = False
    scene.render.film_transparent = True
    scene.cycles.samples = args.pano_samples
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "32"
    scene.render.filepath = str(out / "pano-terrain.exr")
    bpy.ops.render.render(write_still=True)
    beauty = round(time.time() - t0, 1)
    distance = bpy.data.materials.new("distance")
    distance.use_nodes = True
    nodes, links = distance.node_tree.nodes, distance.node_tree.links
    nodes.clear()
    camera = nodes.new("ShaderNodeCameraData")
    scale = nodes.new("ShaderNodeMath")
    scale.operation = "MULTIPLY"
    scale.inputs[1].default_value = 0.001
    links.new(camera.outputs["View Distance"], scale.inputs[0])
    emission = nodes.new("ShaderNodeEmission")
    links.new(scale.outputs["Value"], emission.inputs["Color"])
    output = nodes.new("ShaderNodeOutputMaterial")
    links.new(emission.outputs["Emission"], output.inputs["Surface"])
    bpy.context.view_layer.material_override = distance
    saved_world = scene.world
    scene.world = None
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 0
    scene.render.filepath = str(out / "pano-distance.exr")
    bpy.ops.render.render(write_still=True)
    bpy.context.view_layer.material_override = None
    scene.world = saved_world
    info = {"width": width, "rows": list(rows), "samples": args.pano_samples, "beauty_seconds": beauty,
            "seconds": round(time.time() - t0, 1)}
    log("SNOWPORCH_PANO", info)
    return info


# ---------------------------------------------------------------- export

def records(obj, use_lightmap=True):
    mesh = obj.data
    mesh.calc_loop_triangles()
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
    to_godot = GODOT_TO_BLENDER
    positions = co.reshape(-1, 3)[vidx] @ to_godot
    normals = normals.reshape(-1, 3) @ to_godot
    normals /= np.maximum(np.linalg.norm(normals, axis=1)[:, None], 1e-9)
    if "UVMap" in mesh.uv_layers:
        uv = np.empty(n_loops * 2)
        mesh.uv_layers["UVMap"].data.foreach_get("uv", uv)
        uv = uv.reshape(-1, 2)
    else:
        uv = np.stack([positions[:, 0], positions[:, 2]], axis=-1) / TILE_SNOW
    uv2 = np.empty(n_loops * 2)
    mesh.uv_layers["lightmap"].data.foreach_get("uv", uv2)
    uv2 = uv2.reshape(-1, 2)
    uv2[:, 1] = 1.0 - uv2[:, 1]
    rec = np.concatenate([positions, normals, uv, uv2], axis=1)
    return rec[tri_loops]


def write_bin(path, surfaces):
    stats = []
    with open(path, "wb") as f:
        f.write(struct.pack("<II", MAGIC, len(surfaces)))
        for kind, rec in surfaces:
            rec = rec.astype("<f4").reshape(-1, 3, 10)
            pts = rec[:, :, :3].astype(np.float64)
            keep = np.linalg.norm(np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0]), axis=1) > 1e-10
            rec = rec[keep].reshape(-1, 10)
            compact, inverse = np.unique(rec, axis=0, return_inverse=True)
            indices = inverse.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1).astype("<u4")
            f.write(struct.pack("<III", kind, len(compact), len(indices)))
            for block in (compact[:, 0:3], compact[:, 3:6], compact[:, 6:8], compact[:, 8:10]):
                f.write(np.ascontiguousarray(block).tobytes())
            f.write(indices.tobytes())
            stats.append({"kind": kind, "vertices": int(len(compact)), "triangles": int(len(indices) // 3)})
    return stats


def main():
    args = parse()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if args.world_test:
        world_test(args)
        return
    stages = set(args.stages.split(","))
    scene = bpy.context.scene
    configure_cycles(scene, args.porch_samples)
    set_world(scene, args.sky)
    (vis_p, vis_n, vis_uv), (hid_p, hid_n, hid_uv) = build_porch()
    porch = mesh_from_triangles("porch", vis_p, vis_n, vis_uv)
    hut = mesh_from_triangles("hut_hidden", hid_p, hid_n, hid_uv)
    near, back, far = build_terrain(args)
    wood, _ = principled("wood", triple(args.wood_albedo), 0.8)
    snow_flat, _ = principled("snow_flat", triple(args.snow_albedo))
    textured = terrain_material(args)
    assign(porch, wood)
    assign(hut, wood)
    for obj in (near["inner"], near["outer"], back, far):
        assign(obj, snow_flat)
    lightmap_uvs(porch)
    report = {"blender": bpy.app.version_string, "eye": EYE, "deck_top": DECK_TOP, "rail_top": RAIL_TOP, "rail_z": RAIL_Z,
              "near": {"azimuth": NEAR_AZIMUTH, "r0": NEAR_R0, "light_r": NEAR_LIGHT_R, "r1": NEAR_R1,
                       "columns": args.near_columns, "ratio": args.near_ratio}}
    if "porch" in stages:
        image = float_image("porch-lighting", args.porch_map, args.porch_map)
        bake_target(wood, image)
        report["porch_bake"] = bake(scene, porch, image, args.porch_samples, out / "porch-lighting.raw")
    if "snow" in stages:
        image = float_image("snow-lighting", args.snow_map, args.snow_map)
        bake_target(snow_flat, image)
        report["snow_bake"] = bake(scene, near["inner"], image, args.snow_samples, out / "snow-lighting.raw")
    if "export" in stages:
        report["porch_export"] = write_bin(out / "porch.bin", [(0, records(porch))])
        snow = np.concatenate([records(near["inner"]), records(near["outer"])])
        report["snow_export"] = write_bin(out / "snow.bin", [(1, snow)])
    if "pano" in stages:
        for obj in (near["inner"], near["outer"], back, far):
            assign(obj, textured)
        report["pano"] = render_pano(scene, args, out, [porch, hut])
    path = out / "build.json"
    previous = json.loads(path.read_text()) if path.exists() else {}
    previous.update(report)
    path.write_text(json.dumps(previous, indent=2) + "\n")
    log("SNOWPORCH_DONE", {"stages": sorted(stages)})


main()
