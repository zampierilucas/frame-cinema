from pathlib import Path
import argparse, hashlib, importlib.util, json, math, shutil, struct, sys, time
import bpy
import bmesh
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REVISION = '2026-11-22-v1'
MESH_MAGIC = 0x4E524353
LAYER_SIZE = 2048
LIGHT_RES = {'shell': 2048, 'seats': 2048, 'fixtures': 512}
SCREEN_RES = {'shell': 512, 'seats': 1024, 'fixtures': 128}


def log(tag, payload):
    print(tag + ' ' + json.dumps(payload), flush=True)


def select(obj):
    if bpy.context.object is not None and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def rel_root(path):
    return Path(path).name


def load_params(args):
    data = json.loads((HERE / 'bake-params.json').read_text())
    bake = dict(data['bake'])
    for key in list(bake):
        value = getattr(args, key, None)
        if value is not None:
            bake[key] = float(value)
    return data, bake


def srgb_encode(linear):
    linear = np.clip(linear, 0.0, 1.0)
    return np.where(linear <= .0031308, linear * 12.92, 1.055 * np.power(linear, 1 / 2.4) - .055)


def srgb_decode(encoded):
    return np.where(encoded <= .04045, encoded / 12.92, np.power((encoded + .055) / 1.055, 2.4))


def load_source(path, size):
    image = bpy.data.images.load(str(path), check_existing=False)
    image.colorspace_settings.name = 'Non-Color'
    if tuple(image.size) != (size, size):
        image.scale(size, size)
    w, h = image.size
    buf = np.empty(w * h * image.channels, dtype=np.float32)
    image.pixels.foreach_get(buf)
    pixels = np.flipud(buf.reshape(h, w, image.channels))
    bpy.data.images.remove(image)
    return pixels


def prepare_layers(layers, sources, out):
    folder = out / 'layers'
    folder.mkdir(exist_ok=True)
    means = {}
    for name, layer in layers.items():
        started = time.monotonic()
        albedo = load_source(sources / layer['albedo'], LAYER_SIZE)[..., :3]
        linear = albedo if layer.get('albedo_space', 'linear') == 'linear' else srgb_decode(albedo)
        ao = load_source(sources / layer['ao'], LAYER_SIZE)[..., 0]
        normal = load_source(sources / layer['normal'], LAYER_SIZE)[..., :2]
        rgba = np.concatenate([srgb_encode(linear), np.clip(ao, 0, 1)[..., None]], axis=2)
        (folder / f'{name}-albedo.rgba8').write_bytes(np.round(rgba * 255).astype(np.uint8).tobytes())
        (folder / f'{name}-normal.rg8').write_bytes(np.round(np.clip(normal, 0, 1) * 255).astype(np.uint8).tobytes())
        means[name] = [round(float(v), 5) for v in linear.reshape(-1, 3).mean(axis=0)]
        means[name + ':ao'] = round(float(np.clip(ao, 0, 1).mean()), 5)
        log('SCREENING_LAYER', {'layer': name, 'size': LAYER_SIZE, 'mean_linear_albedo': means[name],
                                'mean_ao': means[name + ':ao'], 'seconds': round(time.monotonic() - started, 1)})
    (folder / 'means.json').write_text(json.dumps(means, indent=1))
    return means


def material_colour(spec, means):
    tint = np.array(spec.get('tint', [1, 1, 1]), dtype=np.float64)
    layer = spec.get('layer')
    if not layer:
        return tint
    mean = np.array(means[layer], dtype=np.float64)
    lum = float(mean @ np.array([.2126, .7152, .0722]))
    desat = float(spec.get('desaturate', 0.0))
    return (mean * (1 - desat) + lum * desat) * tint


def runtime_materials():
    return [m for m in bpy.data.materials if m.get('runtime_material')]


def set_pass(scene, mode, materials, means, bake):
    for obj in scene.objects:
        if obj.type == 'LIGHT':
            obj.hide_render = mode == 'screen'
        elif obj.get('bake_helper'):
            obj.hide_render = mode != 'screen'
    for mat in runtime_materials():
        spec = materials[mat['runtime_material']]
        colour = np.maximum(material_colour(spec, means), .004)
        if mode == 'screen':
            colour = np.full(3, max(float(colour @ np.array([.2126, .7152, .0722])), .004))
        nodes = mat.node_tree.nodes
        nodes['SR diffuse'].inputs['Color'].default_value = (*colour.tolist(), 1)
        nodes['SR emission'].inputs['Strength'].default_value = 0.0


def apply_light_gains(scene, bake):
    for obj in scene.objects:
        if obj.type != 'LIGHT':
            continue
        if 'authored_watts' not in obj:
            obj['authored_watts'] = obj.data.energy
        kind = str(obj.get('light_kind', ''))
        obj.data.energy = float(obj['authored_watts']) * float(bake.get(kind, 1.0))


def configure_cycles(scene, samples):
    scene.render.engine = 'CYCLES'
    prefs = bpy.context.preferences.addons['cycles'].preferences
    try:
        prefs.compute_device_type = 'NONE'
    except TypeError:
        pass
    scene.cycles.device = 'CPU'
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 0
    scene.cycles.transmission_bounces = 0
    scene.cycles.sample_clamp_indirect = 1.0
    scene.render.threads_mode = 'AUTO'
    scene.view_settings.view_transform = 'Standard'


def pack_margin(resolution):
    return max(4.0, min(8.0, resolution / 256.0)) / resolution


def join_group(name, members, resolution):
    scene = bpy.context.scene
    for obj in members:
        if obj.data.users > 1:
            obj.data = obj.data.copy()
    bpy.ops.object.select_all(action='DESELECT')
    for obj in members:
        obj.select_set(True)
        mesh = obj.data
        while mesh.uv_layers:
            mesh.uv_layers.remove(mesh.uv_layers[0])
        mesh.uv_layers.new(name='Lightmap')
        scale = mesh.attributes.get('sr_lightmap_scale') or mesh.attributes.new('sr_lightmap_scale', 'FLOAT', 'FACE')
        scale.data.foreach_set('value', [float(obj.get('lightmap_scale', 1.0))] * len(mesh.polygons))
    bpy.context.view_layer.objects.active = members[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.object.join()
    obj = bpy.context.object
    obj.name = name
    assert np.allclose(np.array(obj.matrix_world), np.eye(4), atol=1e-9), 'Joined %s is not at identity' % name
    for slot in obj.material_slots:
        copy = slot.material.copy()
        copy['runtime_material'] = slot.material['runtime_material']
        slot.material = copy
    factors = np.ones(len(obj.data.polygons), dtype=np.float32)
    obj.data.attributes['sr_lightmap_scale'].data.foreach_get('value', factors)
    scene.tool_settings.use_uv_select_sync = True
    scene.tool_settings.mesh_select_mode = (False, False, True)
    select(obj)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    started = time.monotonic()
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=.002, area_weight=.5, correct_aspect=True,
                             scale_to_bounds=False)
    bpy.ops.uv.average_islands_scale()
    bm = bmesh.from_edit_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    uv = bm.loops.layers.uv.active
    for face in bm.faces:
        f = float(factors[face.index])
        if abs(f - 1.0) > 1e-6:
            loops = [loop[uv] for loop in face.loops]
            cx = sum(l.uv.x for l in loops) / len(loops)
            cy = sum(l.uv.y for l in loops) / len(loops)
            for l in loops:
                l.uv.x, l.uv.y = cx + (l.uv.x - cx) * f, cy + (l.uv.y - cy) * f
    bmesh.update_edit_mesh(obj.data)
    margin = pack_margin(resolution)
    try:
        bpy.ops.uv.pack_islands(rotate=True, margin_method='FRACTION', margin=margin, shape_method='CONCAVE')
    except TypeError:
        bpy.ops.uv.pack_islands(rotate=True, margin_method='FRACTION', margin=margin)
    bpy.ops.object.mode_set(mode='OBJECT')
    obj.data.attributes.remove(obj.data.attributes['sr_lightmap_scale'])
    info = uv_metrics(obj, resolution)
    info.update({'uv_pack_margin': round(margin, 5), 'members': len(members), 'uv_seconds': round(time.monotonic() - started, 1)})
    log('SCREENING_GROUP_READY', dict(info, part=name))
    return obj, info


def uv_metrics(obj, resolution):
    mesh = obj.data
    mesh.calc_loop_triangles()
    uv = np.empty(len(mesh.loops) * 2)
    mesh.uv_layers.active.data.foreach_get('uv', uv)
    uv = uv.reshape(-1, 2)
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get('co', co)
    co = co.reshape(-1, 3)
    tl = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int64)
    mesh.loop_triangles.foreach_get('loops', tl)
    tv = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int64)
    mesh.loop_triangles.foreach_get('vertices', tv)
    tl, tv = tl.reshape(-1, 3), tv.reshape(-1, 3)
    a, b, c = uv[tl[:, 0]], uv[tl[:, 1]], uv[tl[:, 2]]
    e, f = b - a, c - a
    uv_area = float(np.abs(e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0]).sum() * .5)
    p, q, r = co[tv[:, 0]], co[tv[:, 1]], co[tv[:, 2]]
    area = float(np.linalg.norm(np.cross(q - p, r - p), axis=1).sum() * .5)
    return {'uv_coverage': round(uv_area, 4), 'surface_m2': round(area, 2),
            'texels_per_m': round(math.sqrt(uv_area * resolution * resolution / max(area, 1e-9)), 1)}


def tiling_frames(face_normals, positions):
    axis = np.argmax(np.abs(face_normals), axis=1)
    sign = np.where(face_normals[np.arange(len(axis)), axis] >= 0, 1.0, -1.0)
    n = len(axis)
    tangent = np.zeros((n, 3))
    up = np.zeros((n, 3))
    hz = axis == 2
    tangent[hz] = (1, 0, 0)
    up[hz] = (0, 1, 0)
    wx = axis == 0
    tangent[wx] = np.stack([np.zeros(wx.sum()), sign[wx], np.zeros(wx.sum())], axis=1)
    up[wx] = (0, 0, 1)
    wy = axis == 1
    tangent[wy] = np.stack([-sign[wy], np.zeros(wy.sum()), np.zeros(wy.sum())], axis=1)
    up[wy] = (0, 0, 1)
    u = np.einsum('tcj,tj->tc', positions, tangent)
    v = -np.einsum('tcj,tj->tc', positions, up)
    return np.stack([u, v], axis=2), tangent, up


def export_mesh(obj, path, material_ids):
    select(obj)
    tri = obj.modifiers.new('Runtime n-gons', 'TRIANGULATE')
    tri.min_vertices = 5
    if hasattr(tri, 'keep_custom_normals'):
        tri.keep_custom_normals = True
    bpy.ops.object.modifier_apply(modifier=tri.name)
    mesh = obj.data
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    loops = np.empty(count * 3, dtype=np.int64)
    mesh.loop_triangles.foreach_get('loops', loops)
    verts = np.empty(count * 3, dtype=np.int64)
    mesh.loop_triangles.foreach_get('vertices', verts)
    polys = np.empty(count, dtype=np.int64)
    mesh.loop_triangles.foreach_get('polygon_index', polys)
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get('co', co)
    co = co.reshape(-1, 3)
    corner_normals = np.array([list(v.vector) for v in mesh.corner_normals])
    face_normals = np.empty(len(mesh.polygons) * 3)
    mesh.polygons.foreach_get('normal', face_normals)
    face_normals = face_normals.reshape(-1, 3)
    mat_index = np.empty(len(mesh.polygons), dtype=np.int64)
    mesh.polygons.foreach_get('material_index', mat_index)
    slot_ids = np.array([material_ids[slot.material['runtime_material']] for slot in obj.material_slots], dtype=np.float64)
    uv = np.empty(len(mesh.loops) * 2)
    mesh.uv_layers['Lightmap'].data.foreach_get('uv', uv)
    uv = uv.reshape(-1, 2)

    positions_b = co[verts].reshape(count, 3, 3)
    normals_b = corner_normals[loops]
    normals_b /= np.maximum(np.linalg.norm(normals_b, axis=1)[:, None], 1e-9)
    tiling_uv, tangent_dir, up_dir = tiling_frames(face_normals[polys], positions_b)
    t = np.repeat(tangent_dir, 3, axis=0)
    up = np.repeat(up_dir, 3, axis=0)
    tangents = t - normals_b * np.sum(t * normals_b, axis=1)[:, None]
    lengths = np.linalg.norm(tangents, axis=1)
    bad = lengths < 1e-4
    if bad.any():
        alt = np.cross(normals_b[bad], up[bad])
        tangents[bad] = alt
        lengths[bad] = np.maximum(np.linalg.norm(alt, axis=1), 1e-9)
    tangents /= lengths[:, None]
    w = np.where(np.sum(np.cross(normals_b, tangents) * up, axis=1) >= 0, 1.0, -1.0)
    convert = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)
    positions = positions_b.reshape(-1, 3) @ convert.T
    normals = normals_b @ convert.T
    tangents_g = tangents @ convert.T
    atlas = uv[loops].copy()
    atlas[:, 1] = 1 - atlas[:, 1]
    material = np.repeat(slot_ids[mat_index[polys]], 3)[:, None]
    records = np.concatenate([positions, normals, tangents_g, w[:, None], atlas, tiling_uv.reshape(-1, 2), material], axis=1).astype('<f4')
    assert np.isfinite(records).all()
    triangles = records.reshape(-1, 3, 15)
    pts = triangles[:, :, :3].astype(np.float64)
    nonzero = np.any(np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0]) != 0.0, axis=1)
    removed = int((~nonzero).sum())
    records = triangles[nonzero].reshape(-1, 15)
    compact, inverse = np.unique(records, axis=0, return_inverse=True)
    indices = inverse.reshape(-1, 3)[:, [0, 2, 1]].reshape(-1).astype('<u4')
    with path.open('wb') as f:
        f.write(struct.pack('<III', MESH_MAGIC, len(compact), len(indices)))
        for a in [compact[:, :3], compact[:, 3:6], compact[:, 6:10], compact[:, 10:12], compact[:, 12:14], compact[:, 14:15], indices]:
            f.write(np.ascontiguousarray(a).tobytes())
    used = sorted({int(v) for v in compact[:, 14]})
    return {'vertices': len(compact), 'triangles': len(indices) // 3, 'removed_zero_area_triangles': removed, 'material_ids': used,
            'bounds': [compact[:, :3].min(axis=0).tolist(), compact[:, :3].max(axis=0).tolist()]}


def bake(scene, obj, path, size, samples):
    select(obj)
    image = bpy.data.images.new(obj.name + ' bake', width=size, height=size, alpha=False, float_buffer=True)
    image.colorspace_settings.name = 'Non-Color'
    targets = []
    for mat in obj.data.materials:
        node = mat.node_tree.nodes.new('ShaderNodeTexImage')
        node.image = image
        mat.node_tree.nodes.active = node
        targets.append((mat, node))
    settings = scene.render.bake
    scene.cycles.samples = samples
    margin = 16 if size >= 2048 else (8 if size >= 1024 else 4)
    settings.use_selected_to_active = False
    settings.use_clear = True
    settings.margin = margin
    settings.use_pass_direct = True
    settings.use_pass_indirect = True
    settings.use_pass_color = False
    started = time.monotonic()
    try:
        bpy.ops.object.bake(type='DIFFUSE', pass_filter={'DIRECT', 'INDIRECT'}, margin=margin, use_clear=True,
                            uv_layer='Lightmap')
    finally:
        for mat, node in targets:
            mat.node_tree.nodes.remove(node)
    image.filepath_raw = str(path)
    image.file_format = 'OPEN_EXR'
    image.save()
    bpy.data.images.remove(image)
    seconds = round(time.monotonic() - started, 1)
    log('SCREENING_BAKED', {'file': path.name, 'size': size, 'samples': samples, 'seconds': seconds})
    return seconds


def bake_groups(objects):
    groups = {}
    for obj in objects:
        if obj.type != 'MESH' or obj.get('bake_helper'):
            continue
        groups.setdefault(str(obj.get('bake_group', 'shell')), []).append(obj)
    return groups


def sconce_records(source):
    def g(v):
        return [round(float(v[0]), 4), round(float(v[2]), 4), round(float(-v[1]), 4)]
    return [{'name': s['name'], 'c': g(s['c']), 'n': g(s['n']), 'u': g(s['u']), 'size': [round(x, 4) for x in s['size']]}
            for s in source.SCONCES]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--sources', type=Path, default=ROOT / '.local/screening-sources',
                        help='Folder holding the downloaded texture sets (see bake-params.json "layers")')
    parser.add_argument('--samples', type=int, default=256)
    parser.add_argument('--screen-samples', type=int, default=128)
    parser.add_argument('--quick', action='store_true', help='Quarter-resolution maps and few samples, for look-dev')
    parser.add_argument('--only-build', action='store_true')
    parser.add_argument('--relight-from', type=Path, help='Re-bake only the lighting maps of an existing bake folder (same geometry)')
    parser.add_argument('--skip-layers', action='store_true', help='Reuse layers/ prepared in --relight-from')
    parser.add_argument('--interior', type=Path, default=HERE / 'build_interior.py')
    for key in ('sconce_up', 'sconce_down', 'step', 'curtain', 'sconce_glass_emit', 'sconce_inner_emit', 'step_led_emit'):
        parser.add_argument('--' + key.replace('_', '-'), dest=key, type=float, default=None)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    started_all = time.monotonic()
    out = args.output.resolve()
    out.relative_to(ROOT.resolve())
    out.mkdir(parents=True, exist_ok=True)
    params, gains = load_params(args)
    materials = params['materials']
    material_ids = {name: int(spec['id']) for name, spec in materials.items()}
    layers = params['layers']
    log('SCREENING_PARAMS', {'bake': gains})
    relight = args.relight_from.resolve() if args.relight_from else None
    if relight is not None:
        assert relight != out, '--relight-from must write into a new --output folder'
        for name in ['screening-bake.blend', 'screening.json'] + [p.name for p in relight.glob('*.bin')] + [p.name for p in relight.glob('*-screen.exr')]:
            shutil.copyfile(relight / name, out / name)
        shutil.copytree(relight / 'layers', out / 'layers', dirs_exist_ok=True)
        means = json.loads((out / 'layers/means.json').read_text())
    elif args.skip_layers:
        raise SystemExit('--skip-layers needs --relight-from')
    else:
        means = prepare_layers(layers, args.sources.resolve(), out)
    source = None
    if relight is not None:
        bpy.ops.wm.open_mainfile(filepath=str(out / 'screening-bake.blend'))
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        spec = importlib.util.spec_from_file_location('screening_interior', args.interior.resolve())
        source = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(source)
        source.build_interior()
        source.build_lights()
    scene = bpy.context.scene
    samples = 32 if args.quick else args.samples
    screen_samples = 32 if args.quick else args.screen_samples
    configure_cycles(scene, samples)
    apply_light_gains(scene, gains)
    if relight is None:
        bpy.ops.wm.save_as_mainfile(filepath=str(out / 'screening-source.blend'))
    if args.only_build:
        print('SCREENING_SOURCE_READY', flush=True)
        return
    groups = bake_groups(list(scene.objects))
    merged = []
    prep = {}
    if relight is not None:
        for name, members in groups.items():
            assert len(members) == 1, 'Relight expects one joined mesh per bake group'
            merged.append(members[0])
    else:
        for name in sorted(groups):
            res = LIGHT_RES.get(name, 1024) // (4 if args.quick else 1)
            obj, info = join_group(name, groups[name], res)
            prep[name] = info
            merged.append(obj)
        bpy.ops.wm.save_as_mainfile(filepath=str(out / 'screening-bake.blend'))
    previous = json.loads((out / 'screening.json').read_text()) if relight is not None else {}
    old_parts = {p['name']: p for p in previous.get('parts', [])}
    timings = {}
    parts = []
    for obj in merged:
        name = obj.name
        if relight is not None:
            meta = dict(old_parts[name])
        else:
            meta = export_mesh(obj, out / (name + '.bin'), material_ids)
            meta.update(name=name, resolution=LIGHT_RES.get(name, 1024) // (4 if args.quick else 1),
                        screen_resolution=SCREEN_RES.get(name, 512) // (4 if args.quick else 1), **prep[name])
        parts.append(meta)
    for mode in (['lighting'] if relight is not None else ['lighting', 'screen']):
        set_pass(scene, mode, materials, means, gains)
        for obj, meta in zip(merged, parts):
            size = meta['resolution'] if mode == 'lighting' else meta['screen_resolution']
            timings[obj.name + '-' + mode] = bake(scene, obj, out / f'{obj.name}-{mode}.exr', size,
                                                  samples if mode == 'lighting' else screen_samples)
    set_pass(scene, 'lighting', materials, means, gains)
    table = []
    layer_names = list(layers)
    for name, spec in sorted(materials.items(), key=lambda item: item[1]['id']):
        layer = spec.get('layer')
        tile = layers[layer]['tile_m'] if layer else [1.0, 1.0]
        table.append({'name': name, 'id': int(spec['id']), 'layer': layer_names.index(layer) if layer else -1,
                      'tile_m': tile, 'tint': spec.get('tint', [1, 1, 1]), 'desaturate': float(spec.get('desaturate', 0.0)),
                      'ao': float(spec.get('ao', 0.0)), 'relief': float(spec.get('relief', 0.0)), 'sheen': float(spec.get('sheen', 0.0)),
                      'emission': [round(c * float(gains.get(name + '_emit', 1.0)), 5) for c in spec['emission']] if spec.get('emission') else [0, 0, 0],
                      'bake_colour': [round(float(c), 5) for c in material_colour(spec, means)]})
    manifest = {
        'schema': 1, 'name': 'Screening Room', 'revision': REVISION, 'source_eye_height_m': 1.65,
        'source_sha256': previous.get('source_sha256') if relight is not None else hashlib.sha256(args.interior.resolve().read_bytes()).hexdigest(),
        'blender': bpy.app.version_string, 'device': 'CPU', 'samples': samples, 'screen_samples': screen_samples if relight is None else previous.get('screen_samples'),
        'quick': bool(args.quick), 'parts': parts,
        'layers': [{'name': n, 'tile_m': layers[n]['tile_m'], 'source': layers[n]['source'], 'size': LAYER_SIZE,
                    'mean_albedo': means[n], 'mean_ao': means[n + ':ao']} for n in layer_names],
        'materials': table,
        'sconces': previous.get('sconces') if relight is not None else sconce_records(source),
        'screen_bake': previous.get('screen_bake') if relight is not None else {
            'width_m': source.BAKE_SCREEN_WIDTH, 'center': [0.0, source.SCREEN_Z, -source.SCREEN_Y],
            'channels': 'r, g, b = irradiance from the left, middle and right thirds at unit radiance'},
        'runtime': params.get('runtime', {}),
        'bake_params': dict(gains, params_file='bake-params.json', relit_from=rel_root(relight) if relight else None,
                            interior=rel_root(args.interior) if relight is None else previous.get('bake_params', {}).get('interior')),
        'layer_means': means,
    }
    manifest['triangles'] = sum(p['triangles'] for p in parts)
    manifest['vertices'] = sum(p['vertices'] for p in parts)
    manifest['timings'] = dict(timings, total=round(time.monotonic() - started_all, 1))
    (out / 'screening.json').write_text(json.dumps(manifest, indent=2))
    print('SCREENING_RUNTIME_READY ' + json.dumps({'triangles': manifest['triangles'], 'timings': manifest['timings']}), flush=True)


if __name__ == '__main__':
    main()
