# usage: blender -b --factory-startup --python build_lighthouse.py -- --config lighthouse-build.json --sources <dir>
#        --layers <prep_layers.py output> --sky <sky-bake.exr> --output <dir> [--samples N] [--screen-samples N]
#        [--shell-lightmap 2048] [--props-lightmap 1024] [--quick]
import argparse
import fnmatch
import json
import math
import struct
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

MAGIC = 0x5448474C
TO_GODOT = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)

def parse():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--sources", required=True)
    p.add_argument("--layers", required=True)
    p.add_argument("--sky", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--samples", type=int, default=256)
    p.add_argument("--screen-samples", type=int, default=96)
    p.add_argument("--shell-lightmap", type=int, default=2048)
    p.add_argument("--props-lightmap", type=int, default=1024)
    p.add_argument("--screen-scale", type=float, default=0.5)
    p.add_argument("--quick", action="store_true")
    p.add_argument("--blend", help="also save the scene as a .blend for inspection")
    return p.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

def log(tag, payload):
    print(tag + " " + json.dumps(payload), flush=True)

def polar(r, phi_deg, z):
    a = math.radians(phi_deg)
    return (r * math.sin(a), r * math.cos(a), z)

def inside(phi, interval):
    a, b = interval
    return (phi - a) % 360.0 < (b - a) % 360.0

class Shell:
    def __init__(self):
        self.verts, self.faces, self.uvs, self.mats = [], [], [], []

    def quad(self, points, uvs, mat):
        base = len(self.verts)
        self.verts.extend(points)
        self.faces.append(tuple(range(base, base + len(points))))
        self.uvs.append(uvs)
        self.mats.append(mat)

    def build(self, name, materials):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.verts, [], self.faces)
        layer = mesh.uv_layers.new(name="UVMap")
        for poly, uvs in zip(mesh.polygons, self.uvs):
            for loop, uv in zip(poly.loop_indices, uvs):
                layer.data[loop].uv = uv
        for mat in materials:
            mesh.materials.append(mat)
        order = {int(m.name[1:]): i for i, m in enumerate(materials)}
        for poly, mat in zip(mesh.polygons, self.mats):
            poly.material_index = order[mat]
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
        bm.to_mesh(mesh)
        bm.free()
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=math.radians(30.0))
        return obj

def build_shell(room, materials):
    R, T = room["radius"], room["wall"]
    RO = R + T
    sill, lintel, top = room["sill"], room["lintel"], room["ceiling"]
    door = room["door"]
    door_half = math.degrees(door["width"] / 2.0 / R)
    door_iv = ((door["azimuth"] - door_half) % 360.0, (door["azimuth"] + door_half) % 360.0)
    RD = R + door["recess"]
    windows = [(a % 360.0, b % 360.0) for a, b in room["windows"]]
    seam = 180.0
    edges = {0.0}
    for a, b in windows + [door_iv]:
        edges.add(round(a, 6))
        edges.add(round(b, 6))
    step = room["column_degrees"]
    breaks = sorted(edges)
    columns = []
    for i, a in enumerate(breaks):
        b = breaks[i + 1] if i + 1 < len(breaks) else breaks[0] + 360.0
        n = max(1, int(math.ceil((b - a) / step)))
        for k in range(n):
            columns.append((a + (b - a) * k / n, a + (b - a) * (k + 1) / n))
    heights = sorted({0.0, door["height"], sill, lintel, top})
    s = Shell()
    def arc(r, phi):
        return r * math.radians((phi - seam) % 360.0)
    for pa, pb in columns:
        mid = 0.5 * (pa + pb)
        ua = arc(R, pa)
        ub = ua + R * math.radians(pb - pa)
        window = any(inside(mid, w) for w in windows)
        in_door = inside(mid, door_iv)
        for za, zb in zip(heights[:-1], heights[1:]):
            zm = 0.5 * (za + zb)
            if window and sill < zm < lintel:
                continue
            if in_door and zm < door["height"]:
                continue
            s.quad([polar(R, pa, za), polar(R, pb, za), polar(R, pb, zb), polar(R, pa, zb)],
                   [(ua, za), (ub, za), (ub, zb), (ua, zb)], 1)
        if window:
            for z, up in ((sill, True), (lintel, False)):
                pts = [polar(R, pa, z), polar(R, pb, z), polar(RO, pb, z), polar(RO, pa, z)]
                uvs = [(p[0], p[1]) for p in pts]
                if not up:
                    pts, uvs = [pts[0], pts[3], pts[2], pts[1]], [uvs[0], uvs[3], uvs[2], uvs[1]]
                s.quad(pts, uvs, 4)
        if in_door:
            ud = RD * math.radians(pa - door_iv[0]) if pa >= door_iv[0] else RD * math.radians(pa + 360.0 - door_iv[0])
            ue = ud + RD * math.radians(pb - pa)
            s.quad([polar(RD, pa, 0.0), polar(RD, pb, 0.0), polar(RD, pb, door["height"]), polar(RD, pa, door["height"])],
                   [(ud, 0.0), (ue, 0.0), (ue, door["height"]), (ud, door["height"])], 3)
            z = door["height"]
            pts = [polar(R, pa, z), polar(RD, pa, z), polar(RD, pb, z), polar(R, pb, z)]
            s.quad(pts, [(p[0], p[1]) for p in pts], 1)
            pts = [polar(R, pa, 0.0), polar(R, pb, 0.0), polar(RD, pb, 0.0), polar(RD, pa, 0.0)]
            s.quad(pts, [(p[0], p[1]) for p in pts], 0)
    def jamb(phi, r0, r1, z0, z1, left, mat):
        pts = [polar(r0, phi, z0), polar(r1, phi, z0), polar(r1, phi, z1), polar(r0, phi, z1)]
        uvs = [(r0, z0), (r1, z0), (r1, z1), (r0, z1)]
        if not left:
            pts, uvs = [pts[0], pts[3], pts[2], pts[1]], [uvs[0], uvs[3], uvs[2], uvs[1]]
        s.quad(pts, uvs, mat)
    for a, b in windows:
        jamb(a, R, RO, sill, lintel, True, 4)
        jamb(b, R, RO, sill, lintel, False, 4)
    jamb(door_iv[0], R, RD, 0.0, door["height"], True, 1)
    jamb(door_iv[1], R, RD, 0.0, door["height"], False, 1)
    rings = [R * k / 5.0 for k in range(1, 6)]
    for z, up, mat in ((0.0, True, 0), (top, False, 2)):
        for pa, pb in columns:
            fan = [(0.0, 0.0, z), polar(rings[0], pb, z), polar(rings[0], pa, z)]
            if not up:
                fan = [fan[0], fan[2], fan[1]]
            s.quad(fan, [(p[0], p[1]) for p in fan], mat)
            for r0, r1 in zip(rings[:-1], rings[1:]):
                pts = [polar(r0, pa, z), polar(r0, pb, z), polar(r1, pb, z), polar(r1, pa, z)]
                if not up:
                    pts = [pts[0], pts[3], pts[2], pts[1]]
                s.quad(pts, [(p[0], p[1]) for p in pts], mat)
    return s.build("Shell", materials)

def make_materials(config, layers_info):
    made = {}
    layer_names = {"shell": [l["name"] for l in config["shell_layers"]], "props": [l["name"] for l in config["prop_layers"]]}
    for entry in config["materials"]:
        mat = bpy.data.materials.new("m%02d" % entry["id"])
        mat.use_nodes = True
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        bsdf = nodes.get("Principled BSDF")
        layer = layer_names[entry["part"]][entry["layer"]]
        mean = layers_info[layer]["mean_linear_albedo"]
        tint = entry["tint"]
        bsdf.inputs["Base Color"].default_value = (mean[0] * tint[0], mean[1] * tint[1], mean[2] * tint[2], 1.0)
        bsdf.inputs["Roughness"].default_value = 0.85
        target = nodes.new("ShaderNodeTexImage")
        nodes.active = target
        target.select = True
        if "emission" in entry:
            out = nodes.get("Material Output")
            emit = nodes.new("ShaderNodeEmission")
            emit.inputs["Color"].default_value = (*entry["emission"], 1.0)
            emit.inputs["Strength"].default_value = entry["emission_strength"]
            clear = nodes.new("ShaderNodeBsdfTransparent")
            add = nodes.new("ShaderNodeAddShader")
            links.new(clear.outputs[0], add.inputs[0])
            links.new(emit.outputs[0], add.inputs[1])
            links.new(add.outputs[0], out.inputs["Surface"])
        made[entry["id"]] = mat
    return made

def set_targets(materials, ids, image):
    for i in ids:
        node = materials[i].node_tree.nodes.active
        node.image = image

def set_emission(materials, config, scale):
    for entry in config["materials"]:
        if "emission" in entry:
            for node in materials[entry["id"]].node_tree.nodes:
                if node.type == "EMISSION":
                    node.inputs["Strength"].default_value = entry["emission_strength"] * scale

def face_uv_centres(mesh):
    uv = np.empty(len(mesh.loops) * 2)
    mesh.uv_layers[0].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    starts = np.empty(len(mesh.polygons), dtype=np.int64)
    totals = np.empty(len(mesh.polygons), dtype=np.int64)
    mesh.polygons.foreach_get("loop_start", starts)
    mesh.polygons.foreach_get("loop_total", totals)
    return np.add.reduceat(uv, starts, axis=0) / totals[:, None]

def load_emissive(path):
    image = bpy.data.images.load(path)
    w, h = image.size
    pixels = np.empty(w * h * image.channels, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    pixels = pixels.reshape(h, w, image.channels)[..., :3].max(axis=2)
    bpy.data.images.remove(image)
    return pixels

def decimate(obj, ratio):
    if ratio >= 1.0:
        return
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

def renormal(obj, angle):
    mesh = obj.data
    if mesh.has_custom_normals:
        with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj]):
            bpy.ops.mesh.customdata_custom_splitnormals_clear()
    mesh.shade_smooth()
    mesh.set_sharp_from_angle(angle=math.radians(angle))

def tri_count(obj):
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)

def import_prop(spec, sources, materials, room):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(sources / spec["gltf"]), merge_vertices=True)
    new = [o for o in bpy.data.objects if o not in before]
    keep = []
    for obj in new:
        if obj.type == "MESH" and any(fnmatch.fnmatch(obj.name, pat) for pat in spec["objects"]):
            keep.append(obj)
    for obj in new:
        if obj not in keep:
            bpy.data.objects.remove(obj, do_unlink=True)
    assert keep, spec["name"]
    stats = {"source_triangles": 0}
    emissive = load_emissive(str(sources / spec["emissive_map"])) if "emissive_map" in spec else None
    for obj in keep:
        obj.data = obj.data.copy()
        obj.data.transform(obj.matrix_world)
        obj.matrix_world = Matrix.Identity(4)
        stats["source_triangles"] += tri_count(obj)
        mesh = obj.data
        slots = [m.name if m else "" for m in mesh.materials]
        index = np.empty(len(mesh.polygons), dtype=np.int64)
        mesh.polygons.foreach_get("material_index", index)
        ids = np.full(len(mesh.polygons), spec["material"], dtype=np.int64)
        for slot, mid in spec.get("material_by_slot", {}).items():
            for k, name in enumerate(slots):
                if name.startswith(slot) and not any(name.startswith(other) and len(other) > len(slot) for other in spec.get("material_by_slot", {})):
                    ids[index == k] = mid
        if obj.name in spec.get("material_by_object", {}):
            ids[:] = spec["material_by_object"][obj.name]
        drop = np.zeros(len(mesh.polygons), dtype=bool)
        for slot in spec.get("drop_slots", []):
            for k, name in enumerate(slots):
                if name.startswith(slot):
                    drop |= index == k
        if emissive is not None:
            centres = face_uv_centres(mesh)
            h, w = emissive.shape
            px = np.clip((centres[:, 0] * w).astype(int), 0, w - 1)
            py = np.clip((centres[:, 1] * h).astype(int), 0, h - 1)
            ids[emissive[py, px] > 0.25] = spec["emissive_material"]
        used = sorted(set(ids[~drop].tolist()))
        mesh.materials.clear()
        for mid in used:
            mesh.materials.append(materials[mid])
        lookup = {mid: k for k, mid in enumerate(used)}
        mesh.polygons.foreach_set("material_index", np.array([lookup.get(int(i), 0) for i in ids], dtype=np.int32))
        if drop.any():
            bm = bmesh.new()
            bm.from_mesh(mesh)
            bm.faces.ensure_lookup_table()
            bmesh.ops.delete(bm, geom=[bm.faces[i] for i in np.nonzero(drop)[0]], context="FACES")
            bm.to_mesh(mesh)
            bm.free()
        decimate(obj, spec["decimate"])
        renormal(obj, 40.0)
    if spec.get("recentre"):
        xs = np.concatenate([[v.co.x for v in obj.data.vertices] for obj in keep])
        shift = Matrix.Translation((-0.5 * (xs.min() + xs.max()), 0.0, 0.0))
        for obj in keep:
            obj.data.transform(shift)
    place = Matrix.Translation(polar(spec["radius"], spec["azimuth"], spec["height"])) @ Matrix.Rotation(math.radians(-spec["azimuth"] + spec["yaw"]), 4, "Z")
    for obj in keep:
        obj.data.transform(place)
    stats["triangles"] = sum(tri_count(o) for o in keep)
    log("LIGHTHOUSE_PROP", {spec["name"]: stats})
    return keep, place, stats

def join(objects, name):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.name = name
    return obj

def lightmap_uvs(obj, margin):
    layer = obj.data.uv_layers.new(name="lightmap")
    obj.data.uv_layers.active = layer
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(55.0), island_margin=0.0, area_weight=0.0,
                             correct_aspect=True, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(rotate=True, margin=margin)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.data.uv_layers.active = obj.data.uv_layers["UVMap"]

def set_world(scene, sky_path, strength=1.0):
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
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 0
    scene.cycles.transparent_max_bounces = 4
    scene.view_settings.view_transform = "Standard"

def add_sea(scene, z, roughness):
    mesh = bpy.data.meshes.new("Sea")
    s = 4000.0
    mesh.from_pydata([(-s, -s, z), (s, -s, z), (s, s, z), (-s, s, z)], [], [(0, 1, 2, 3)])
    obj = bpy.data.objects.new("Sea", mesh)
    scene.collection.objects.link(obj)
    mat = bpy.data.materials.new("Sea")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.004, 0.006, 0.008, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["IOR"].default_value = 1.333
    mesh.materials.append(mat)
    return obj

def add_point(scene, name, location, spec):
    data = bpy.data.lights.new(name, "POINT")
    data.energy = spec["watts"]
    data.shadow_soft_size = spec["radius"]
    data.color = spec["color"]
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    scene.collection.objects.link(obj)
    return obj

def add_screen_strips(scene, spec):
    cx, cy, cz = spec["center"]
    width = spec["width"]
    height = width * 9.0 / 16.0
    strips = []
    for k in range(3):
        x0 = cx - width / 2 + width * k / 3
        x1 = x0 + width / 3
        y = -cz
        z0, z1 = cy - height / 2, cy + height / 2
        mesh = bpy.data.meshes.new("Screen%d" % k)
        mesh.from_pydata([(x0, y, z0), (x0, y, z1), (x1, y, z1), (x1, y, z0)], [], [(0, 1, 2, 3)])
        obj = bpy.data.objects.new("Screen%d" % k, mesh)
        scene.collection.objects.link(obj)
        mat = bpy.data.materials.new("ScreenEmit%d" % k)
        mat.use_nodes = True
        nodes = mat.node_tree.nodes
        out = nodes.get("Material Output")
        emit = nodes.new("ShaderNodeEmission")
        emit.inputs["Strength"].default_value = 0.0
        mat.node_tree.links.new(emit.outputs[0], out.inputs["Surface"])
        mesh.materials.append(mat)
        strips.append((obj, emit))
    return strips

def bake(obj, image, margin):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, margin=margin, use_clear=True,
                        uv_layer="lightmap", target="IMAGE_TEXTURES")

def pixels_of(image):
    w, h = image.size
    data = np.empty(w * h * 4, dtype=np.float32)
    image.pixels.foreach_get(data)
    return data.reshape(h, w, 4)

def save_exr(rgb, path):
    h, w = rgb.shape[:2]
    image = bpy.data.images.new(path.stem, w, h, alpha=False, float_buffer=True)
    image.colorspace_settings.name = "Linear Rec.709"
    rgba = np.concatenate([rgb, np.ones((h, w, 1), dtype=np.float32)], axis=2)
    image.pixels.foreach_set(rgba.reshape(-1))
    image.filepath_raw = str(path)
    image.file_format = "OPEN_EXR"
    image.save()
    bpy.data.images.remove(image)

def coverage_mean(rgb):
    covered = rgb.max(axis=2) > 0.0
    return rgb[covered].mean(axis=0).round(5).tolist(), float(covered.mean())

def export(obj, path):
    mesh = obj.data
    mesh.calc_loop_triangles()
    n = len(mesh.loop_triangles)
    tri_loops = np.empty(n * 3, dtype=np.int64)
    mesh.loop_triangles.foreach_get("loops", tri_loops)
    tri_mat = np.empty(n, dtype=np.int64)
    mesh.loop_triangles.foreach_get("material_index", tri_mat)
    vidx = np.empty(len(mesh.loops), dtype=np.int64)
    mesh.loops.foreach_get("vertex_index", vidx)
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", co)
    normals = np.empty(len(mesh.loops) * 3)
    mesh.corner_normals.foreach_get("vector", normals)
    uv = np.empty(len(mesh.loops) * 2)
    mesh.uv_layers["UVMap"].data.foreach_get("uv", uv)
    uv2 = np.empty(len(mesh.loops) * 2)
    mesh.uv_layers["lightmap"].data.foreach_get("uv", uv2)
    ids = np.array([int(m.name[1:]) for m in mesh.materials], dtype=np.float64)
    positions = co.reshape(-1, 3)[vidx] @ TO_GODOT.T
    normals = normals.reshape(-1, 3) @ TO_GODOT.T
    normals /= np.maximum(np.linalg.norm(normals, axis=1)[:, None], 1e-9)
    uv = uv.reshape(-1, 2)
    uv[:, 1] = 1.0 - uv[:, 1]
    uv2 = uv2.reshape(-1, 2)
    uv2[:, 1] = 1.0 - uv2[:, 1]
    loop_mat = np.zeros(len(mesh.loops))
    loop_mat[tri_loops] = np.repeat(ids[tri_mat], 3)
    records = np.concatenate([positions, normals, uv, uv2, loop_mat[:, None]], axis=1)[tri_loops].astype("<f4").reshape(-1, 3, 11)
    pts = records[:, :, :3].astype(np.float64)
    keep = np.any(np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0]) != 0.0, axis=1)
    records = records[keep].reshape(-1, 11)
    compact, inverse = np.unique(records, axis=0, return_inverse=True)
    indices = inverse.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1).astype("<u4")
    with open(path, "wb") as f:
        f.write(struct.pack("<III", MAGIC, len(compact), len(indices)))
        for block in (compact[:, 0:3], compact[:, 3:6], compact[:, 6:8], compact[:, 8:10], compact[:, 10:11]):
            f.write(np.ascontiguousarray(block).tobytes())
        f.write(indices.tobytes())
    lo, hi = compact[:, 0:3].min(axis=0), compact[:, 0:3].max(axis=0)
    return {"vertices": int(len(compact)), "triangles": int(len(indices) // 3), "aabb": [lo.round(4).tolist(), hi.round(4).tolist()]}

def main():
    args = parse()
    if args.quick:
        args.samples, args.screen_samples = 48, 24
        args.shell_lightmap //= 2
        args.props_lightmap //= 2
    config = json.loads(Path(args.config).read_text())
    layers_info = json.loads((Path(args.layers) / "layers.json").read_text())
    sources = Path(args.sources)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    room = config["room"]
    materials = make_materials(config, layers_info)
    shell_ids = [m["id"] for m in config["materials"] if m["part"] == "shell"]
    prop_ids = [m["id"] for m in config["materials"] if m["part"] == "props"]
    shell = build_shell(room, [materials[i] for i in shell_ids])
    log("LIGHTHOUSE_SHELL", {"triangles": tri_count(shell)})
    pieces, placements, prop_stats = [], {}, {}
    for spec in config["props"]:
        objs, place, stats = import_prop(spec, sources, materials, room)
        pieces += objs
        placements[spec["name"]] = (objs, place)
        prop_stats[spec["name"]] = stats
    dial = next(o for o in placements["radio"][0] if o.name.startswith("vintage_radio_transceiver_dial"))
    dial_centre = sum((v.co for v in dial.data.vertices), Vector()) / len(dial.data.vertices)
    radio_front = (placements["radio"][1].to_3x3() @ Vector((0.0, -1.0, 0.0))).normalized()
    sconce_objs = placements["sconce"][0]
    glass = []
    for obj in sconce_objs:
        m13 = [k for k, m in enumerate(obj.data.materials) if m and m.name == "m13"]
        for poly in obj.data.polygons:
            if poly.material_index in m13:
                glass.append(poly.center.copy())
    assert glass, "no emissive sconce faces"
    sconce_centre = sum(glass, Vector()) / len(glass)
    props = join(pieces, "Props")
    for obj in (shell, props):
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.mesh.quads_convert_to_tris()
        bpy.ops.object.mode_set(mode="OBJECT")
    lightmap_uvs(shell, 6.0 / args.shell_lightmap)
    lightmap_uvs(props, 6.0 / args.props_lightmap)
    configure_cycles(scene, args.samples)
    background = set_world(scene, args.sky)
    add_sea(scene, room["sea_level"], config["bake"]["sea_roughness"])
    lights = [add_point(scene, "DialLight", dial_centre + radio_front * config["bake"]["dial_light"]["ahead"], config["bake"]["dial_light"]),
              add_point(scene, "SconceLight", sconce_centre, config["bake"]["sconce_light"])]
    set_emission(materials, config, config["bake"]["emission_scale"])
    scene.render.bake.use_pass_direct = True
    scene.render.bake.use_pass_indirect = True
    scene.render.bake.use_pass_color = False
    if args.blend:
        bpy.ops.wm.save_as_mainfile(filepath=args.blend)
    results = {}
    for name, obj, ids, size in (("shell", shell, shell_ids, args.shell_lightmap), ("props", props, prop_ids, args.props_lightmap)):
        image = bpy.data.images.new(name + "-lighting", size, size, alpha=False, float_buffer=True)
        image.colorspace_settings.name = "Linear Rec.709"
        set_targets(materials, ids, image)
        bake(obj, image, 8)
        rgb = pixels_of(image)[..., :3].copy()
        save_exr(rgb, out / (name + "-lighting.exr"))
        mean, cover = coverage_mean(rgb)
        results[name] = {"lightmap": size, "lighting_mean": mean, "coverage": round(cover, 4)}
        log("LIGHTHOUSE_BAKE", {name: results[name]})
    background.inputs["Strength"].default_value = 0.0
    for light in lights:
        light.hide_render = True
    set_emission(materials, config, 0.0)
    strips = add_screen_strips(scene, config["bake"]["screen"])
    scene.cycles.samples = args.screen_samples
    for name, obj, ids, size in (("shell", shell, shell_ids, args.shell_lightmap), ("props", props, prop_ids, args.props_lightmap)):
        small = max(64, int(size * args.screen_scale))
        channels = []
        for k in range(3):
            for j, (_, emit) in enumerate(strips):
                emit.inputs["Strength"].default_value = 1.0 if j == k else 0.0
            image = bpy.data.images.new("%s-screen-%d" % (name, k), small, small, alpha=False, float_buffer=True)
            image.colorspace_settings.name = "Linear Rec.709"
            set_targets(materials, ids, image)
            bake(obj, image, 6)
            channels.append(pixels_of(image)[..., :3].mean(axis=2))
            bpy.data.images.remove(image)
        rgb = np.stack(channels, axis=2).astype(np.float32)
        save_exr(rgb, out / (name + "-screen.exr"))
        mean, _ = coverage_mean(rgb)
        results[name].update({"screen_map": small, "screen_mean": mean})
        log("LIGHTHOUSE_SCREEN", {name: results[name]})
    for strip, _ in strips:
        bpy.data.objects.remove(strip, do_unlink=True)
    results["shell"].update(export(shell, out / "shell.bin"))
    results["props"].update(export(props, out / "props.bin"))
    wall_tiles = round(2.0 * math.pi * room["radius"] / config["shell_layers"][1]["tile_m"])
    info = {
        "blender": bpy.app.version_string, "samples": args.samples, "screen_samples": args.screen_samples,
        "parts": results, "props": prop_stats, "wall_tile_m": round(2.0 * math.pi * room["radius"] / wall_tiles, 5),
        "dial": [dial_centre.x, dial_centre.z, -dial_centre.y],
        "sconce": [sconce_centre.x, sconce_centre.z, -sconce_centre.y],
    }
    (out / "bake.json").write_text(json.dumps(info, indent=2) + "\n")
    log("LIGHTHOUSE_DONE", {"output": str(out)})

main()
