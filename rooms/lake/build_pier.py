# usage: blender -b --factory-startup --python build_pier.py -- --gltf <modular_wooden_pier_1k.gltf> --sky <sky-bake.exr> --output <dir> [--json lake.json]
import argparse
import json
import math
import struct
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

SECTIONS = {"end": "section_01", "span_a": "section_02", "span_b": "section_03"}
LAKE_MAGIC = 0x4c414b45

def parse():
    p = argparse.ArgumentParser()
    p.add_argument("--gltf", required=True)
    p.add_argument("--sky", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--json")
    p.add_argument("--samples", type=int, default=384)
    p.add_argument("--lightmap", type=int, default=1024)
    p.add_argument("--end-ratio", type=float, default=0.4)
    p.add_argument("--span-ratio", type=float, default=0.3)
    p.add_argument("--deck-top", type=float, default=0.45)
    p.add_argument("--water", type=float, default=-0.25)
    p.add_argument("--end-z", type=float, default=-1.1)
    p.add_argument("--pairs", type=int, default=5, help="span pairs behind the end, the first in place")
    p.add_argument("--smooth-angle", type=float, default=40.0)
    p.add_argument("--albedo", default="0.0868,0.0694,0.0491")
    p.add_argument("--world-test", action="store_true", help="render the world as an equirect and stop")
    return p.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

def log(tag, payload):
    print(tag + " " + json.dumps(payload), flush=True)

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
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 0
    scene.cycles.transparent_max_bounces = 0
    scene.view_settings.view_transform = "Standard"

def world_test(args):
    scene = bpy.context.scene
    configure_cycles(scene, 1)
    set_world(scene, args.sky)
    cam_data = bpy.data.cameras.new("Pano")
    cam_data.type = "PANO"
    cam_data.panorama_type = "EQUIRECTANGULAR"
    cam = bpy.data.objects.new("Pano", cam_data)
    scene.collection.objects.link(cam)
    cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = 1024, 512
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.filepath = str(Path(args.output) / "world-test.exr")
    bpy.ops.render.render(write_still=True)
    log("LAKE_WORLD_TEST", {"path": scene.render.filepath})

def deck_top_of(obj):
    mesh = obj.data
    planks = [i for i, m in enumerate(mesh.materials) if m and "planks" in m.name]
    heights = []
    for poly in mesh.polygons:
        if poly.material_index in planks and poly.normal.z > 0.95:
            heights.append((obj.matrix_world @ poly.center).z)
    return float(np.percentile(heights, 90))

def cut_below(obj, z):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
    bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0.0, 0.0, z), plane_no=(0.0, 0.0, 1.0), clear_inner=True)
    bm.to_mesh(obj.data)
    bm.free()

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

def renormal(obj, angle):
    mesh = obj.data
    if mesh.has_custom_normals:
        with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj]):
            bpy.ops.mesh.customdata_custom_splitnormals_clear()
    mesh.shade_smooth()
    mesh.set_sharp_from_angle(angle=math.radians(angle))

def triangle_count(obj):
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)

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
    bpy.ops.uv.smart_project(angle_limit=math.radians(60.0), island_margin=0.0, area_weight=0.0,
                             correct_aspect=True, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(rotate=True, margin=0.006)
    bpy.ops.object.mode_set(mode="OBJECT")

def bake_materials(objects, image, albedo):
    made = {}
    for obj in objects:
        for slot in obj.material_slots:
            kind = "poles" if slot.material and "poles" in slot.material.name else "planks"
            if kind not in made:
                mat = bpy.data.materials.new("bake_" + kind)
                mat.use_nodes = True
                nodes = mat.node_tree.nodes
                bsdf = nodes.get("Principled BSDF")
                bsdf.inputs["Base Color"].default_value = (*albedo, 1.0)
                bsdf.inputs["Roughness"].default_value = 0.85
                target = nodes.new("ShaderNodeTexImage")
                target.image = image
                target.select = True
                nodes.active = target
                made[kind] = mat
            slot.material = made[kind]

def add_water(scene, z):
    mesh = bpy.data.meshes.new("Water")
    s = 3000.0
    mesh.from_pydata([(-s, -s, z), (s, -s, z), (s, s, z), (-s, s, z)], [], [(0, 1, 2, 3)])
    obj = bpy.data.objects.new("Water", mesh)
    scene.collection.objects.link(obj)
    mat = bpy.data.materials.new("Water")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.0
    bsdf.inputs["IOR"].default_value = 1.333
    mesh.materials.append(mat)
    return obj

def section_records(obj):
    mesh = obj.data
    mesh.calc_loop_triangles()
    convert = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)
    n_tris = len(mesh.loop_triangles)
    tri_loops = np.empty(n_tris * 3, dtype=np.int64)
    mesh.loop_triangles.foreach_get("loops", tri_loops)
    tri_mat = np.empty(n_tris, dtype=np.int64)
    mesh.loop_triangles.foreach_get("material_index", tri_mat)
    n_loops = len(mesh.loops)
    vidx = np.empty(n_loops, dtype=np.int64)
    mesh.loops.foreach_get("vertex_index", vidx)
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", co)
    normals = np.empty(n_loops * 3)
    mesh.corner_normals.foreach_get("vector", normals)
    uv = np.empty(n_loops * 2)
    mesh.uv_layers["UVMap"].data.foreach_get("uv", uv)
    uv2 = np.empty(n_loops * 2)
    mesh.uv_layers["lightmap"].data.foreach_get("uv", uv2)
    positions = co.reshape(-1, 3)[vidx] @ convert.T
    normals = normals.reshape(-1, 3) @ convert.T
    normals /= np.maximum(np.linalg.norm(normals, axis=1)[:, None], 1e-9)
    uv = uv.reshape(-1, 2)
    uv[:, 1] = 1.0 - uv[:, 1]
    uv2 = uv2.reshape(-1, 2)
    uv2[:, 1] = 1.0 - uv2[:, 1]
    records = np.concatenate([positions, normals, uv, uv2], axis=1)
    kinds = np.array([1 if m and "poles" in m.name else 0 for m in mesh.materials])
    out = {}
    for kind in (0, 1):
        tris = np.nonzero(kinds[tri_mat] == kind)[0]
        out[kind] = records[tri_loops.reshape(-1, 3)[tris].reshape(-1)]
    return out

def export_pier(pieces, path):
    surfaces = []
    stats = {}
    for kind in (0, 1):
        parts = []
        for records, offset in pieces:
            rec = records[kind].copy()
            rec[:, 0:3] += offset
            parts.append(rec)
        rec = np.concatenate(parts).astype("<f4").reshape(-1, 3, 10)
        pts = rec[:, :, :3].astype(np.float64)
        nonzero = np.any(np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0]) != 0.0, axis=1)
        rec = rec[nonzero].reshape(-1, 10)
        compact, inverse = np.unique(rec, axis=0, return_inverse=True)
        indices = inverse.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1).astype("<u4")
        surfaces.append((kind, compact, indices))
        stats["poles" if kind else "planks"] = {"vertices": int(len(compact)), "triangles": int(len(indices) // 3)}
    with open(path, "wb") as f:
        f.write(struct.pack("<II", LAKE_MAGIC, len(surfaces)))
        for kind, compact, indices in surfaces:
            f.write(struct.pack("<III", kind, len(compact), len(indices)))
            for block in (compact[:, 0:3], compact[:, 3:6], compact[:, 6:8], compact[:, 8:10]):
                f.write(np.ascontiguousarray(block).tobytes())
            f.write(indices.tobytes())
    return stats

def main():
    args = parse()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if args.world_test:
        world_test(args)
        return
    scene = bpy.context.scene
    bpy.ops.import_scene.gltf(filepath=args.gltf, merge_vertices=True)
    keep = {}
    for obj in list(scene.objects):
        role = next((r for r, s in SECTIONS.items() if obj.name.endswith(s)), None)
        if role and obj.type == "MESH":
            keep[role] = obj
        else:
            bpy.data.objects.remove(obj, do_unlink=True)
    assert set(keep) == set(SECTIONS), keep.keys()
    period = 2.0 * abs(keep["span_a"].location.y - keep["span_b"].location.y)
    deck_model = deck_top_of(keep["end"])
    turn = Matrix.Rotation(math.pi, 4, "Z")
    corners = [turn @ keep["end"].matrix_world @ Vector(c) for c in keep["end"].bound_box]
    front = max(c.y for c in corners)
    centre_x = 0.5 * (min(c.x for c in corners) + max(c.x for c in corners))
    shift = Matrix.Translation((-centre_x, -args.end_z - front, args.deck_top - deck_model))
    place = shift @ turn
    stats = {}
    for role, obj in keep.items():
        obj.data.transform(place @ obj.matrix_world)
        obj.matrix_world = Matrix.Identity(4)
        before = triangle_count(obj)
        cut_below(obj, args.water - 0.05)
        cut = triangle_count(obj)
        decimate(obj, args.end_ratio if role == "end" else args.span_ratio)
        renormal(obj, args.smooth_angle)
        stats[role] = {"source_triangles": before, "above_water": cut, "decimated": triangle_count(obj)}
        log("LAKE_SECTION", {role: stats[role]})
    objects = [keep["end"], keep["span_a"], keep["span_b"]]
    lightmap_uvs(objects)
    configure_cycles(scene, args.samples)
    set_world(scene, args.sky)
    add_water(scene, args.water)
    image = bpy.data.images.new("pier-lighting", args.lightmap, args.lightmap, alpha=False, float_buffer=True)
    image.colorspace_settings.name = "Linear Rec.709"
    albedo = tuple(float(v) for v in args.albedo.split(","))
    bake_materials(objects, image, albedo)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    scene.render.bake.use_pass_direct = True
    scene.render.bake.use_pass_indirect = True
    scene.render.bake.use_pass_color = False
    scene.render.bake.margin = 8
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, margin=8, use_clear=True,
                        uv_layer="lightmap", target="IMAGE_TEXTURES")
    image.filepath_raw = str(out / "pier-lighting.exr")
    image.file_format = "OPEN_EXR"
    image.save()
    pixels = np.empty(args.lightmap * args.lightmap * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    lit = pixels.reshape(-1, 4)[:, :3]
    covered = lit.max(axis=1) > 0.0
    log("LAKE_LIGHTMAP", {"mean": lit[covered].mean(axis=0).round(5).tolist(), "coverage": float(covered.mean())})
    records = {role: section_records(obj) for role, obj in keep.items()}
    pieces = [(records["end"], np.zeros(3))]
    for k in range(args.pairs):
        offset = np.array([0.0, 0.0, period * k])
        pieces += [(records["span_a"], offset), (records["span_b"], offset)]
    exported = export_pier(pieces, out / "pier.bin")
    log("LAKE_EXPORT", exported)
    xs, zs = [], []
    for obj in objects:
        for v in obj.data.vertices:
            xs.append(v.co.x)
            zs.append(-v.co.y)
    info = {
        "deck_top": args.deck_top, "water_height": args.water, "end_z": args.end_z,
        "span_period": round(period, 5), "half_width": round(float(np.percentile(np.abs(xs), 99)), 4),
        "front_z": round(float(min(zs)), 4), "sections_back_z": round(float(max(zs)), 4),
        "samples": args.samples, "lightmap": args.lightmap, "blender": bpy.app.version_string,
        "lightmap_mean": lit[covered].mean(axis=0).round(5).tolist(), "sections": stats,
        "pairs": args.pairs, "back_z": round(float(max(zs)) + period * (args.pairs - 1), 4), "export": exported,
    }
    log("LAKE_PIER", info)
    if args.json:
        path = Path(args.json)
        metadata = json.loads(path.read_text()) if path.exists() else {}
        metadata["pier"] = info
        path.write_text(json.dumps(metadata, indent=2) + "\n")

main()
