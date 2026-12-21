from __future__ import annotations

import math
import bpy
import bmesh
from mathutils import Vector, Matrix, Euler

HALF_W = 3.5
REAR = -5.0
CEILING = 4.3
SCREEN_Y = 4.5
SCREEN_Z = 2.1
BAKE_SCREEN_WIDTH = 4.2

TIERS = ((-0.24, 3.85, 1.55), (0.12, 1.55, 1.00), (0.48, 1.00, -0.85), (0.84, -0.85, -2.35), (1.20, -2.35, REAR))
ROWS = ((0.00, 0.48, 1.05), (-1.50, 0.84, 1.05), (-3.00, 1.20, 1.05))
SOFA = (2.90, -0.24)
SEAT_X = (-1.8, -0.9, 0.0, 0.9, 1.8)
ARM_X = (-2.25, -1.35, -0.45, 0.45, 1.35, 2.25)
AISLE_X = 2.45

STAGE = (3.85, 4.60, 0.35)
PROSCENIUM = (4.30, 4.45, 2.85, 3.80)
SCREEN_SURFACE = (4.52, 2.75, 0.55, 3.65)
VELVET_SIDE_Y = 3.40
PANEL_TOP = 3.30
PANEL_X = HALF_W - .02
PILASTER_X = HALF_W - .08
SIDE_SCONCE_Y = (2.6, 0.0, -2.6)
BACK_SCONCE_X = (-1.2, 1.2)
SCONCE_Z = 2.55
BEAMS_Y = (1.9, -1.7)
DOOR = (-2.95, -2.0, 1.2, 3.22)

OBJECTS = []
MATS = {}
SCONCES = []
STEP_LIGHTS = []
LIGHTS = []
BLEND_PATH = None

MATERIAL_NAMES = ('black_matte', 'velvet_black', 'velvet_red', 'velvet_curtain', 'wood_panel', 'wood_trim', 'carpet', 'carpet_black',
                  'screen', 'bronze', 'sconce_glass', 'sconce_inner', 'step_led')


def v3(p):
    return Vector((float(p[0]), float(p[1]), float(p[2])))


def make_object(name, verts, faces, recalc=True, drop=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], faces)
    mesh.validate(clean_customdata=False)
    mesh.update()
    if recalc or drop:
        bm = bmesh.new()
        bm.from_mesh(mesh)
        if recalc:
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        if drop:
            bm.normal_update()
            dirs = [v3(d).normalized() for d in drop]
            doomed = [f for f in bm.faces if any(f.normal.dot(d) > .95 for d in dirs)]
            if doomed:
                bmesh.ops.delete(bm, geom=doomed, context='FACES')
        bm.to_mesh(mesh)
        bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def finish(obj, name, mat, group, bevel=0.0, segments=2, smooth=False, weighted=True, lightmap_scale=1.0):
    obj.name = name
    obj['bake_group'] = group
    obj['lightmap_scale'] = float(lightmap_scale)
    obj['author'] = 'Frame Cinema'
    for m in (mat if isinstance(mat, (list, tuple)) else [mat]):
        obj.data.materials.append(MATS[m])
    if bevel:
        bpy.context.view_layer.objects.active = obj
        mod = obj.modifiers.new('Soft edges', 'BEVEL')
        mod.width = bevel
        mod.segments = segments
        mod.affect = 'EDGES'
        mod.limit_method = 'ANGLE'
        mod.angle_limit = math.radians(30)
        mod.harden_normals = False
        bpy.ops.object.modifier_apply(modifier=mod.name)
    if smooth:
        for face in obj.data.polygons:
            face.use_smooth = True
    elif bevel and weighted:
        for face in obj.data.polygons:
            face.use_smooth = True
        bpy.context.view_layer.objects.active = obj
        mod = obj.modifiers.new('Weighted face normals', 'WEIGHTED_NORMAL')
        mod.keep_sharp = True
        mod.weight = 45
        bpy.ops.object.modifier_apply(modifier=mod.name)
    OBJECTS.append(obj)
    return obj


CUBE_FACES = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]


def clamp_bevel(bevel, size):
    if min(size) < .006:
        return 0.0
    return min(bevel, .4 * min(size))


def box(name, center, size, mat, group='shell', bevel=0.0, segments=2, rotation=None, drop=None, lightmap_scale=1.0):
    bevel = clamp_bevel(bevel, size)
    R = Euler(rotation).to_matrix() if rotation else Matrix.Identity(3)
    c = v3(center)
    half = [s / 2 for s in size]
    verts = [c + R.col[0] * (sx * half[0]) + R.col[1] * (sy * half[1]) + R.col[2] * (sz * half[2])
             for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    obj = make_object(name, verts, CUBE_FACES, drop=drop)
    return finish(obj, name, mat, group, bevel, segments, lightmap_scale=lightmap_scale)


def zbox(name, x0, x1, y0, y1, z0, z1, mat, group='shell', bevel=0.0, segments=1, drop=None, lightmap_scale=1.0):
    return box(name, ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)),
               mat, group, bevel, segments, drop=drop, lightmap_scale=lightmap_scale)


def oriented_quads(name, verts, quads, facing, mat, group, smooth=False, lightmap_scale=1.0, mat_index=None):
    faces = []
    for q in quads:
        a, b, c = (v3(verts[i]) for i in q[:3])
        n = (b - a).cross(c - a)
        centre = sum((v3(verts[i]) for i in q), Vector()) / len(q)
        want = facing(centre) if callable(facing) else v3(facing)
        faces.append(tuple(q) if n.dot(want) >= 0 else tuple(reversed(q)))
    obj = make_object(name, verts, faces, recalc=False)
    if mat_index is not None:
        for poly, m in zip(obj.data.polygons, mat_index):
            poly.material_index = m
    return finish(obj, name, mat, group, smooth=smooth, lightmap_scale=lightmap_scale)


def plane(name, corners, facing, mat, group='shell', lightmap_scale=1.0):
    return oriented_quads(name, corners, [(0, 1, 2, 3)], facing, mat, group, lightmap_scale=lightmap_scale)


def crease_cube(name, center, size, rotation, mat, group, levels=2):
    hx, hy, hz = size[0] / 2, size[1] / 2, size[2] / 2
    verts = [(sx * hx, sy * hy, sz * hz) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    obj = make_object(name, verts, CUBE_FACES)
    mesh = obj.data
    attr = mesh.attributes.get('crease_edge') or mesh.attributes.new('crease_edge', 'FLOAT', 'EDGE')
    values = []
    for edge in mesh.edges:
        a, b = (mesh.vertices[i].co for i in edge.vertices)
        if abs(a.z - b.z) > 1e-6:
            values.append(.75)
        elif a.z > 0:
            values.append(.45)
        else:
            values.append(1.0)
    attr.data.foreach_set('value', values)
    bpy.context.view_layer.objects.active = obj
    mod = obj.modifiers.new('Cushion subdivision', 'SUBSURF')
    mod.levels = levels
    mod.render_levels = levels
    bpy.ops.object.modifier_apply(modifier=mod.name)
    R = Euler(rotation or (0, 0, 0)).to_matrix().to_4x4()
    mesh.transform(Matrix.Translation(v3(center)) @ R)
    mesh.update()
    return finish(obj, name, mat, group, smooth=True)


def pleats(name, start, end, z0, z1, into, period, depth, mat, group='shell', steps=8, lightmap_scale=1.0):
    a, b = Vector((start[0], start[1], 0)), Vector((end[0], end[1], 0))
    length = (b - a).length
    folds = max(1, round(length / period))
    count = folds * steps
    n = Vector((into[0], into[1], 0)).normalized()
    verts = []
    for i in range(count + 1):
        t = i / count
        offset = depth * .5 * (1 - math.cos(2 * math.pi * folds * t))
        p = a.lerp(b, t) + n * offset
        verts.append((p.x, p.y, z0))
        verts.append((p.x, p.y, z1))
    quads = [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(count)]
    return oriented_quads(name, verts, quads, n, mat, group, smooth=True, lightmap_scale=lightmap_scale)


def spot_light(name, c, direction, watts, color, size_deg, blend, radius=.02, kind='sconce'):
    data = bpy.data.lights.new(name, 'SPOT')
    data.energy = watts
    data.color = color
    data.spot_size = math.radians(size_deg)
    data.spot_blend = blend
    data.shadow_soft_size = radius
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = c
    obj.rotation_euler = v3(direction).to_track_quat('-Z', 'Y').to_euler()
    obj['light_kind'] = kind
    LIGHTS.append(obj)
    return obj


def area_rect(name, c, facing, along, L, W, watts, color, spread=150, kind='step'):
    f = v3(facing).normalized()
    a = v3(along)
    a = (a - f * f.dot(a)).normalized()
    data = bpy.data.lights.new(name, 'AREA')
    data.shape = 'RECTANGLE'
    data.size = L
    data.size_y = W
    data.energy = watts
    data.color = color
    data.spread = math.radians(spread)
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    zc = -f
    yc = zc.cross(a)
    obj.matrix_world = Matrix.Translation(v3(c)) @ Matrix((a, yc, zc)).transposed().to_4x4()
    obj['light_kind'] = kind
    LIGHTS.append(obj)
    return obj


def build_materials():
    for name in MATERIAL_NAMES:
        mat = bpy.data.materials.new('SR ' + name)
        try:
            mat.use_nodes = True
        except AttributeError:
            pass
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links
        nodes.clear()
        out = nodes.new('ShaderNodeOutputMaterial')
        diffuse = nodes.new('ShaderNodeBsdfDiffuse')
        diffuse.name = 'SR diffuse'
        diffuse.inputs['Color'].default_value = (.05, .05, .05, 1)
        emission = nodes.new('ShaderNodeEmission')
        emission.name = 'SR emission'
        emission.inputs['Strength'].default_value = 0.0
        add = nodes.new('ShaderNodeAddShader')
        links.new(diffuse.outputs[0], add.inputs[0])
        links.new(emission.outputs[0], add.inputs[1])
        links.new(add.outputs[0], out.inputs['Surface'])
        mat['runtime_material'] = name
        MATS[name] = mat


def emitter_material(name, color):
    mat = bpy.data.materials.new(name)
    try:
        mat.use_nodes = True
    except AttributeError:
        pass
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new('ShaderNodeOutputMaterial')
    emission = nodes.new('ShaderNodeEmission')
    emission.inputs['Color'].default_value = (*color, 1)
    emission.inputs['Strength'].default_value = 1.0
    black = nodes.new('ShaderNodeBsdfDiffuse')
    black.inputs['Color'].default_value = (0, 0, 0, 1)
    geometry = nodes.new('ShaderNodeNewGeometry')
    mix = nodes.new('ShaderNodeMixShader')
    links.new(geometry.outputs['Backfacing'], mix.inputs['Fac'])
    links.new(emission.outputs[0], mix.inputs[1])
    links.new(black.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs['Surface'])
    return mat


def tier_floor_at(y):
    for z, front, back in TIERS:
        if back <= y <= front:
            return z
    return 0.0


def tiers():
    below = None
    for index, (z, front, back) in enumerate(TIERS):
        name = f'Tier {index}'
        if index == 0:
            plane(name + ' floor', [(-HALF_W, back, z), (HALF_W, back, z), (HALF_W, front, z), (-HALF_W, front, z)],
                  (0, 0, 1), 'carpet')
        else:
            zbox(name, -HALF_W, HALF_W, back, front, below, z, 'carpet', drop=[(0, 0, -1), (0, -1, 0), (1, 0, 0), (-1, 0, 0)])
            nosing(f'{name} nosing', -HALF_W, HALF_W, front, z)
            mid = (below + z) / 2
            for side in (-1, 1):
                x0, x1 = sorted((side * AISLE_X, side * HALF_W))
                zbox(f'{name} aisle half step {side}', x0, x1, front, front + .30, below, mid, 'carpet',
                     drop=[(0, 0, -1), (0, -1, 0), (side, 0, 0)])
                nosing(f'{name} aisle half step nosing {side}', x0, x1, front + .30, mid)
                step_light(f'{name} step light {side}', side, front, z)
                step_light(f'{name} half step light {side}', side, front + .30, mid)
        below = z


def nosing(name, x0, x1, y, z):
    zbox(name, x0, x1, y - .015, y + .015, z - .04, z + .002, 'wood_trim', bevel=.004, segments=1,
         drop=[(0, -1, 0), (0, 0, -1)])


def step_light(name, side, y, z):
    x0, x1 = sorted((side * (AISLE_X + .10), side * (HALF_W - .10)))
    c = ((x0 + x1) / 2, y + .004, z - .062)
    zbox(name, x0, x1, y, y + .008, c[2] - .006, c[2] + .006, 'step_led', 'fixtures', drop=[(0, -1, 0)])
    STEP_LIGHTS.append({'name': name, 'c': Vector(c), 'L': x1 - x0})


def seat(name, x, yr, zf, back_top):
    box(f'{name} plinth', (x, yr - .20, zf + .12), (.66, .62, .24), 'black_matte', 'seats', .015, 1, drop=[(0, 0, -1)])
    crease_cube(f'{name} seat cushion', (x, yr - .12, zf + .36), (.72, .64, .22), None, 'velvet_red', 'seats')
    h = back_top - .26
    tilt = math.radians(10)
    cz = zf + .26 + h / 2
    cy = yr - .52 - math.sin(tilt) * h / 2
    crease_cube(f'{name} back', (x, cy, cz), (.72, .24, h), (tilt, 0, 0), 'velvet_red', 'seats')


def armrest(name, x, yr, zf):
    zbox(f'{name} body', x - .075, x + .075, yr - .60, yr + .14, zf, zf + .60, 'velvet_red', 'seats', bevel=.03, segments=2,
         drop=[(0, 0, -1)])
    zbox(f'{name} cap', x - .08, x + .08, yr - .62, yr + .16, zf + .60, zf + .63, 'wood_trim', 'seats', bevel=.008, segments=2,
         drop=[(0, 0, -1)])


def front_sofa():
    yr, zf = SOFA
    x0, x1 = -2.33, 2.33
    zbox('Sofa base', x0, x1, yr - .47, yr + .20, zf, zf + .22, 'black_matte', 'seats', bevel=.015, drop=[(0, 0, -1)])
    zbox('Sofa back panel', x0, x1, yr - .62, yr - .47, zf, zf + .66, 'velvet_red', 'seats', bevel=.04, segments=2,
         drop=[(0, 0, -1)])
    for side in (-1, 1):
        a, b = sorted((side * 2.33, side * 2.49))
        zbox(f'Sofa arm {side}', a, b, yr - .62, yr + .22, zf, zf + .52, 'velvet_red', 'seats', bevel=.05, segments=2,
             drop=[(0, 0, -1)])
    tilt = math.radians(14)
    for x in SEAT_X:
        crease_cube(f'Sofa seat cushion {x:+.1f}', (x, yr - .12, zf + .30), (.88, .66, .18), None, 'velvet_red', 'seats')
        crease_cube(f'Sofa back cushion {x:+.1f}', (x, yr - .40, zf + .52), (.88, .20, .42), (tilt, 0, 0), 'velvet_red', 'seats')


def seating():
    front_sofa()
    for r, (yr, zf, back_top) in enumerate(ROWS):
        for x in SEAT_X:
            seat(f'Row {r} seat {x:+.1f}', x, yr, zf, back_top)
        for x in ARM_X:
            armrest(f'Row {r} arm {x:+.2f}', x, yr, zf)


def side_walls():
    for side in (-1, 1):
        inward = (-side, 0, 0)
        wall_x = side * HALF_W
        pleats(f'Side drape {side}', (wall_x - side * .005, VELVET_SIDE_Y), (wall_x - side * .005, PROSCENIUM[0]), TIERS[0][0],
               CEILING, (-side, 0), .16, .05, 'velvet_curtain')
        spans = [(VELVET_SIDE_Y, TIERS[0][2], TIERS[0][0])] + [(front, back, z) for z, front, back in TIERS[1:]]
        for i, (front, back, z) in enumerate(spans):
            x = side * PANEL_X
            plane(f'Wall panels {side} {i}', [(x, back, z), (x, front, z), (x, front, PANEL_TOP), (x, back, PANEL_TOP)],
                  inward, 'wood_panel')
        x0, x1 = sorted((side * HALF_W, side * (HALF_W - .06)))
        zbox(f'Cornice {side}', x0, x1, REAR, VELVET_SIDE_Y, PANEL_TOP, PANEL_TOP + .08, 'wood_trim', bevel=.006, segments=1,
             drop=[(side, 0, 0), (0, -1, 0)])
        plane(f'Upper fabric {side}', [(wall_x, REAR, PANEL_TOP + .08), (wall_x, VELVET_SIDE_Y, PANEL_TOP + .08),
                                       (wall_x, VELVET_SIDE_Y, CEILING), (wall_x, REAR, CEILING)], inward, 'velvet_curtain',
              lightmap_scale=.6)
        for y in SIDE_SCONCE_Y:
            z0 = tier_floor_at(y)
            x0, x1 = sorted((side * PANEL_X, side * PILASTER_X))
            zbox(f'Pilaster {side} {y}', x0, x1, y - .14, y + .14, z0, PANEL_TOP, 'wood_trim', bevel=.008, segments=1,
                 drop=[(side, 0, 0), (0, 0, -1), (0, 0, 1)])
            sconce(f'Sconce {side} {y}', Vector((side * PILASTER_X, y, SCONCE_Z)), Vector(inward))


def back_wall():
    y = REAR + .02
    x0, x1, z0, z1 = DOOR
    z = TIERS[-1][0]
    facing = (0, 1, 0)
    plane('Back panels left', [(-HALF_W, y, z), (x0, y, z), (x0, y, PANEL_TOP), (-HALF_W, y, PANEL_TOP)], facing, 'wood_panel')
    plane('Back panels right', [(x1, y, z), (HALF_W, y, z), (HALF_W, y, PANEL_TOP), (x1, y, PANEL_TOP)], facing, 'wood_panel')
    plane('Back panels over door', [(x0, y, z1), (x1, y, z1), (x1, y, PANEL_TOP), (x0, y, PANEL_TOP)], facing, 'wood_panel')
    zbox('Back cornice', -HALF_W + .06, HALF_W - .06, REAR, REAR + .06, PANEL_TOP, PANEL_TOP + .08, 'wood_trim', bevel=.006, segments=1,
         drop=[(0, -1, 0), (1, 0, 0), (-1, 0, 0)])
    plane('Back upper fabric', [(-HALF_W, REAR, PANEL_TOP + .08), (HALF_W, REAR, PANEL_TOP + .08), (HALF_W, REAR, CEILING),
                                (-HALF_W, REAR, CEILING)], facing, 'velvet_curtain', lightmap_scale=.6)
    plane('Door leaf', [(x0, REAR + .005, z0), (x1, REAR + .005, z0), (x1, REAR + .005, z1), (x0, REAR + .005, z1)], facing,
          'velvet_black')
    for name, a, b, c, d in (('left', x0 - .06, x0, z0, z1 + .06), ('right', x1, x1 + .06, z0, z1 + .06), ('top', x0, x1, z1, z1 + .06)):
        zbox(f'Door frame {name}', a, b, REAR, REAR + .05, c, d, 'wood_trim', bevel=.008, segments=1, drop=[(0, -1, 0), (0, 0, -1)])
    zbox('Door handle', x1 - .14, x1 - .10, REAR + .005, REAR + .06, z0 + .95, z0 + 1.15, 'bronze', 'fixtures', bevel=.008,
         drop=[(0, -1, 0)])
    for x in BACK_SCONCE_X:
        zbox(f'Back pilaster {x}', x - .14, x + .14, REAR + .02, REAR + .08, z, PANEL_TOP, 'wood_trim', bevel=.008, segments=1,
             drop=[(0, -1, 0), (0, 0, -1), (0, 0, 1)])
        sconce(f'Back sconce {x}', Vector((x, REAR + .08, SCONCE_Z)), Vector(facing))


def ceiling():
    plane('Ceiling', [(-HALF_W, REAR, CEILING), (HALF_W, REAR, CEILING), (HALF_W, PROSCENIUM[0], CEILING),
                      (-HALF_W, PROSCENIUM[0], CEILING)], (0, 0, -1), 'velvet_black', lightmap_scale=.5)
    for y in BEAMS_Y:
        zbox(f'Beam {y}', -HALF_W, HALF_W, y - .18, y + .18, CEILING - .38, CEILING, 'black_matte', bevel=.01, segments=1,
             drop=[(0, 0, 1), (1, 0, 0), (-1, 0, 0)], lightmap_scale=.6)


def front():
    py0, py1, half, top = PROSCENIUM
    sy0, sy1, sz = STAGE
    z0 = TIERS[0][0]
    plane('Stage skirt', [(-HALF_W, sy0, z0), (HALF_W, sy0, z0), (HALF_W, sy0, sz), (-HALF_W, sy0, sz)], (0, -1, 0), 'velvet_black')
    plane('Stage top', [(-HALF_W, sy0, sz), (HALF_W, sy0, sz), (HALF_W, sy1, sz), (-HALF_W, sy1, sz)], (0, 0, 1), 'carpet_black')
    zbox('Stage nosing', -HALF_W, HALF_W, sy0 - .015, sy0 + .015, sz - .04, sz + .002, 'wood_trim', bevel=.004, segments=1,
         drop=[(0, 1, 0), (0, 0, -1)])
    for side in (-1, 1):
        pleats(f'Proscenium leg {side}', (side * HALF_W, py0), (side * half, py0), sz, top, (0, -1), .16, .05, 'velvet_curtain')
        x = side * half
        plane(f'Proscenium return {side}', [(x, py0, sz), (x, py1, sz), (x, py1, top), (x, py0, top)], (-side, 0, 0), 'velvet_curtain')
    pleats('Proscenium header', (-HALF_W, py0), (HALF_W, py0), top, CEILING, (0, -1), .16, .05, 'velvet_curtain')
    plane('Proscenium soffit', [(-half, py0, top), (half, py0, top), (half, py1, top), (-half, py1, top)], (0, 0, -1), 'velvet_black')
    y, sh, z0, z1 = SCREEN_SURFACE
    plane('Screen sheet', [(-sh, y, z0), (sh, y, z0), (sh, y, z1), (-sh, y, z1)], (0, -1, 0), 'screen', lightmap_scale=.5)


def sconce(name, mount, inward):
    along = Vector((0, 0, 1)).cross(inward).normalized()
    plate_c = mount + inward * .01
    m = Matrix((along, inward, Vector((0, 0, 1)))).transposed()
    half = (.065, .01, .21)
    verts = [plate_c + m @ Vector((sx * half[0], sy * half[1], sz * half[2])) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    obj = make_object(f'{name} plate', verts, CUBE_FACES, drop=[-inward])
    finish(obj, f'{name} plate', 'bronze', 'fixtures', bevel=.006, segments=2)
    centre = mount + inward * .02
    radius, h = .085, .30
    segs = 12

    def facing(c):
        return Vector((c.x - centre.x, c.y - centre.y, 0))
    shades = []
    for layer, (r, mat, sign) in enumerate(((radius, 'sconce_glass', 1), (radius - .004, 'sconce_inner', -1))):
        verts = []
        for k in range(segs + 1):
            a = math.pi * k / segs
            p = centre + (along * math.cos(a) + inward * math.sin(a)) * r
            verts.append((p.x, p.y, SCONCE_Z - h / 2))
            verts.append((p.x, p.y, SCONCE_Z + h / 2))
        quads = [(2 * k, 2 * k + 2, 2 * k + 3, 2 * k + 1) for k in range(segs)]
        shades.append(oriented_quads(f'{name} shade {layer}', verts, quads, lambda c, s=sign: facing(c) * s, mat, 'fixtures',
                                     smooth=True))
    for shade in shades:
        shade.visible_shadow = False
    SCONCES.append({'name': name, 'c': Vector(centre + inward * radius * .5), 'mount': Vector(mount), 'n': Vector(inward),
                    'u': along, 'size': [2 * radius, h]})


def screen_emitters():
    w = BAKE_SCREEN_WIDTH
    h = w * 9 / 16
    for i, color in enumerate(((1, 0, 0), (0, 1, 0), (0, 0, 1))):
        x0 = -w / 2 + i * w / 3
        x1 = x0 + w / 3
        verts = [(x0, SCREEN_Y, SCREEN_Z - h / 2), (x1, SCREEN_Y, SCREEN_Z - h / 2), (x1, SCREEN_Y, SCREEN_Z + h / 2),
                 (x0, SCREEN_Y, SCREEN_Z + h / 2)]
        obj = make_object(f'Screen emitter {i}', verts, [(0, 1, 2, 3)], recalc=False)
        obj.data.materials.append(emitter_material(f'SR screen emitter {i}', color))
        obj['bake_helper'] = True
        obj['screen_third'] = i
        obj.hide_render = True


def build_interior():
    for store in (OBJECTS, SCONCES, STEP_LIGHTS, LIGHTS):
        store.clear()
    MATS.clear()
    build_materials()
    tiers()
    seating()
    side_walls()
    back_wall()
    ceiling()
    front()
    screen_emitters()
    bpy.context.view_layer.update()
    return list(OBJECTS)


WARM = (1.0, .56, .26)


def build_lights():
    for s in SCONCES:
        c = s['c']
        spot_light(s['name'] + ' up', c + Vector((0, 0, .10)), (s['n'] * .18 + Vector((0, 0, 1))), 10.0, WARM, 75, .7, .03, 'sconce_up')
        spot_light(s['name'] + ' down', c - Vector((0, 0, .10)), (s['n'] * .25 + Vector((0, 0, -1))), 7.0, WARM, 85, .75, .03, 'sconce_down')
    for strip in STEP_LIGHTS:
        area_rect(strip['name'] + ' pool', strip['c'] + Vector((0, .012, 0)), Vector((0, .8, -.6)), Vector((1, 0, 0)), strip['L'], .012,
                  .25, WARM, 120, 'step')
    py0, _, half, _ = PROSCENIUM
    for side in (-1, 1):
        x = side * (half + HALF_W) / 2
        spot_light(f'Curtain wash {side}', Vector((x, py0 - .30, STAGE[2] + .03)), Vector((0, .22, 1)), 3.0, WARM, 70, .9, .04, 'curtain')
    return list(LIGHTS)


def summary():
    deps = bpy.context.evaluated_depsgraph_get()
    groups = {}
    min_area, min_name = float('inf'), None
    for obj in OBJECTS:
        if obj.name not in bpy.data.objects:
            continue
        mesh = obj.evaluated_get(deps).data
        mesh.calc_loop_triangles()
        groups[obj['bake_group']] = groups.get(obj['bake_group'], 0) + len(mesh.loop_triangles)
        for tri in mesh.loop_triangles:
            if tri.area < min_area:
                min_area, min_name = tri.area, obj.name
    return {'groups': groups, 'triangles': sum(groups.values()), 'min_face_area_m2': min_area, 'min_face_object': min_name,
            'lights': len(LIGHTS), 'meshes': len(OBJECTS), 'sconces': len(SCONCES), 'step_lights': len(STEP_LIGHTS), 'blend': BLEND_PATH}


if __name__ == '__main__':
    import argparse
    import json
    import sys
    from pathlib import Path
    p = argparse.ArgumentParser()
    p.add_argument('--output', required=True)
    args = p.parse_args(sys.argv[sys.argv.index('--') + 1:])
    out = Path(args.output).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_interior()
    build_lights()
    BLEND_PATH = str(out)
    bpy.ops.wm.save_as_mainfile(filepath=str(out))
    info = summary()
    print('SCREENING_INTERIOR ' + json.dumps(info))
    if info['min_face_area_m2'] < 1e-9:
        print('SCREENING_MIN_FACE_AREA_FAIL', info['min_face_object'], info['min_face_area_m2'])
        sys.exit(1)
