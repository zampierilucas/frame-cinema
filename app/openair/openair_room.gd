extends Node3D

const MAGIC := 0x4f50454e
const FLAG_UV := 1
const FLAG_UV2 := 2
const FLAG_COLOR := 4
const KINDS := ["lawn", "wood", "canvas", "structure", "foliage"]
const DEFAULT_LIGHT := 0.55
const MOVIE_LIMIT := 1.0
const MOVIE_SOURCE_DROP := 0.45
const MOVIE_SOURCE_AHEAD := 1.25
const MASKING_INSET := 0.012
const SCREEN_MARGIN := 0.012
const PROFILE_VARIANTS := ["lawn hidden", "props hidden", "foliage hidden"]

var metadata: Dictionary = {}
var tuning: Dictionary = {}
var triangles := 0
var texture_bytes := 0
var sky_material: ShaderMaterial
var sky_resource: Sky
var baked_materials: Array[ShaderMaterial] = []
var spill_materials: Array[ShaderMaterial] = []
var masking_material: ShaderMaterial
var parts := {}
var masking_node: MeshInstance3D
var masking_key := Vector4(-1, -1, -1, -1)
var saved_basis := Basis(Vector3.ZERO, Vector3.ZERO, Vector3.ZERO)
var room_light := DEFAULT_LIGHT
var screen_center := Vector3(0, 2.1, -4.5)
var screen_width := 4.2
var ambient_profile := {"haze": false, "halo_spread": 0.3}
var spill_colors := PackedColorArray()
var spill_gain := 0.0
var world: Environment

func _texture(path: String) -> ImageTexture:
	var image: Image = load(path)
	if image == null or not image.is_compressed():
		push_error("Missing compressed Open-Air texture: " + path)
		return null
	texture_bytes += image.get_data_size()
	return ImageTexture.create_from_image(image)

static func mesh_file(path: String) -> Dictionary:
	var result := {}
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		push_error("Missing Open-Air mesh: " + path)
		return result
	if file.get_32() != MAGIC:
		push_error("Invalid Open-Air mesh: " + path)
		return result
	var surfaces := file.get_32()
	for surface in surfaces:
		var kind := file.get_32()
		var flags := file.get_32()
		var count := file.get_32()
		var indices := file.get_32()
		var arrays := []
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX] = file.get_buffer(count * 12).to_vector3_array()
		arrays[Mesh.ARRAY_NORMAL] = file.get_buffer(count * 12).to_vector3_array()
		if flags & FLAG_UV:
			arrays[Mesh.ARRAY_TEX_UV] = file.get_buffer(count * 8).to_vector2_array()
		if flags & FLAG_UV2:
			arrays[Mesh.ARRAY_TEX_UV2] = file.get_buffer(count * 8).to_vector2_array()
		if flags & FLAG_COLOR:
			arrays[Mesh.ARRAY_TEX_UV] = file.get_buffer(count * 8).to_vector2_array()
			arrays[Mesh.ARRAY_TEX_UV2] = file.get_buffer(count * 8).to_vector2_array()
		arrays[Mesh.ARRAY_INDEX] = file.get_buffer(indices * 4).to_int32_array()
		var mesh := ArrayMesh.new()
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		result[KINDS[kind]] = mesh
	if file.get_position() != file.get_length():
		push_error("Trailing data in Open-Air mesh: " + path)
	return result

static func _vec3(value: Array) -> Vector3:
	return Vector3(float(value[0]), float(value[1]), float(value[2]))

func _material(prefix: String, shader: String) -> ShaderMaterial:
	var material := ShaderMaterial.new()
	material.shader = load(prefix + shader)
	baked_materials.append(material)
	return material

func setup(prefix: String, environment: Environment) -> void:
	metadata = JSON.parse_string(FileAccess.get_file_as_string(prefix + "openair.json"))
	tuning = metadata.tuning
	var scene: Dictionary = metadata.scene
	var cap_degrees := float(metadata.cap.degrees)
	sky_material = ShaderMaterial.new()
	sky_material.shader = load(prefix + "openair_sky.gdshader")
	sky_material.set_shader_parameter("panorama", _texture(prefix + "sky.res"))
	sky_material.set_shader_parameter("zenith_cap", _texture(prefix + "sky-cap.res"))
	sky_material.set_shader_parameter("cap_tan", tan(deg_to_rad(cap_degrees)))
	sky_material.set_shader_parameter("cap_fade", Vector2(cos(deg_to_rad(cap_degrees - 2.0)), cos(deg_to_rad(cap_degrees - 5.0))))
	sky_resource = Sky.new()
	sky_resource.process_mode = Sky.PROCESS_MODE_QUALITY
	sky_resource.radiance_size = Sky.RADIANCE_SIZE_32
	sky_resource.sky_material = sky_material
	var meshes := mesh_file(prefix + "openair.bin")
	var moon := _vec3(metadata.sky.moon_direction)

	var lawn := _material(prefix, "openair_lawn.gdshader")
	lawn.set_shader_parameter("albedo_map", _texture(prefix + "grass-albedo.res"))
	lawn.set_shader_parameter("normal_map", _texture(prefix + "grass-normal.res"))
	lawn.set_shader_parameter("lighting", _texture(prefix + "lawn-lighting.res"))
	lawn.set_shader_parameter("albedo_tint", _vec3(tuning.lawn_tint))
	lawn.set_shader_parameter("tile", float(tuning.lawn_tile))
	lawn.set_shader_parameter("extent", float(scene.lawn_extent))
	lawn.set_shader_parameter("relief", float(tuning.lawn_relief))
	lawn.set_shader_parameter("key_direction", moon)
	lawn.set_shader_parameter("key_share", float(tuning.key_share))

	var props_light := _texture(prefix + "props-lighting.res")
	var wood := _material(prefix, "openair_wood.gdshader")
	wood.set_shader_parameter("albedo_map", _texture(prefix + "wood-albedo.res"))
	wood.set_shader_parameter("normal_map", _texture(prefix + "wood-normal.res"))
	wood.set_shader_parameter("lighting", props_light)
	wood.set_shader_parameter("albedo_tint", _vec3(tuning.wood_tint))
	var canvas := _material(prefix, "openair_canvas.gdshader")
	canvas.set_shader_parameter("lighting", props_light)
	var structure := _material(prefix, "openair_structure.gdshader")
	structure.set_shader_parameter("lighting", props_light)
	structure.set_shader_parameter("albedo", _vec3(tuning.structure_albedo))
	var foliage := _material(prefix, "openair_foliage.gdshader")
	foliage.set_shader_parameter("leaf_scale", float(tuning.leaf_scale))
	foliage.set_shader_parameter("leaf_contrast", float(tuning.leaf_contrast))
	masking_material = _material(prefix, "openair_masking.gdshader")
	masking_material.set_shader_parameter("facing_light", _vec3(metadata.sky.ambient["+z"]))
	var materials := {"lawn": lawn, "wood": wood, "canvas": canvas, "structure": structure, "foliage": foliage}
	for kind in KINDS:
		if not meshes.has(kind):
			continue
		var node := MeshInstance3D.new()
		node.name = String(kind).capitalize()
		node.mesh = meshes[kind]
		node.material_override = materials[kind]
		node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(node)
		parts[kind] = node
	for material in [lawn, wood, canvas, structure, masking_material]:
		material.set_shader_parameter("spill_gain", float(tuning.spill_gain))
		material.set_shader_parameter("movie_reach", float(tuning.movie_reach))
		spill_materials.append(material)
	masking_node = MeshInstance3D.new()
	masking_node.name = "Masking"
	masking_node.material_override = masking_material
	masking_node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(masking_node)
	ambient_profile["halo_spread"] = float(tuning.halo_spread)
	apply_environment(environment)
	set_light(DEFAULT_LIGHT)
	refresh_transform()
	follow_screen(screen_center, screen_width)
	triangles = int(metrics().triangles)

func apply_environment(environment: Environment) -> void:
	world = environment
	environment.sky = sky_resource
	environment.background_mode = Environment.BG_SKY
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_DISABLED
	environment.reflected_light_source = Environment.REFLECTION_SOURCE_DISABLED
	environment.tonemap_mode = Environment.TONE_MAPPER_AGX
	environment.tonemap_agx_contrast = float(tuning.agx_contrast)
	environment.tonemap_exposure = 1.0
	environment.fog_enabled = false

func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE and world != null and world.sky == sky_resource:
		world.sky = null

func refresh_transform() -> void:
	if sky_material != null and global_basis != saved_basis:
		saved_basis = global_basis
		sky_material.set_shader_parameter("world_to_room", global_basis.orthonormalized().inverse())

func _process(_delta: float) -> void:
	if is_visible_in_tree():
		refresh_transform()

func set_light(level: float) -> void:
	room_light = clampf(level, 0.03, 1.0)
	var strength := room_light / DEFAULT_LIGHT
	var exposure := _vec3(tuning.tint) * float(tuning.exposure)
	for material in baked_materials:
		material.set_shader_parameter("baked_strength", exposure * strength)
	if sky_material != null:
		sky_material.set_shader_parameter("sky_gain", exposure * float(tuning.sky_gain) * pow(strength, float(tuning.sky_curve)))

func set_screen_spill(colors: PackedColorArray, _picture: Vector2, gain: float) -> void:
	if spill_materials.is_empty() or (gain == spill_gain and colors == spill_colors):
		return
	spill_gain = gain
	spill_colors = colors.duplicate()
	if spill_colors.size() != 6:
		return
	var peak := 0.0
	for index in 3:
		peak = maxf(peak, spill_colors[index].v)
	var limited := spill_gain * peak
	var scaled := spill_gain / (1.0 + MOVIE_LIMIT * limited * limited) * float(tuning.movie_energy)
	var on := scaled > 0.0
	for material in spill_materials:
		material.set_shader_parameter("movie_on", on)
		if on:
			material.set_shader_parameter("movie_left", _color3(spill_colors[0]) * scaled)
			material.set_shader_parameter("movie_right", _color3(spill_colors[1]) * scaled)
			material.set_shader_parameter("movie_top", _color3(spill_colors[2]) * scaled)

func _color3(color: Color) -> Vector3:
	return Vector3(color.r, color.g, color.b)

func follow_screen(center: Vector3, width: float) -> void:
	screen_center = center
	screen_width = width
	for material in spill_materials:
		material.set_shader_parameter("screen_z", center.z)
		material.set_shader_parameter("movie_source", Vector3(center.x, center.y - MOVIE_SOURCE_DROP, center.z + MOVIE_SOURCE_AHEAD))
		material.set_shader_parameter("movie_side", 1.0 / (width * 1.2))
	_build_masking()

func _build_masking() -> void:
	if masking_node == null:
		return
	var frame: Dictionary = metadata.scene.frame
	var key := Vector4(screen_center.x, screen_center.y, screen_center.z, screen_width)
	if key == masking_key:
		return
	masking_key = key
	var outer_x := float(frame.inner_half_width) + MASKING_INSET
	var outer_bottom := float(frame.inner_bottom) - MASKING_INSET
	var outer_top := float(frame.inner_top) + MASKING_INSET
	var half := Vector2(screen_width * 0.5 + SCREEN_MARGIN, screen_width * 9.0 / 32.0 + SCREEN_MARGIN)
	var left := clampf(screen_center.x - half.x, -outer_x, outer_x)
	var right := clampf(screen_center.x + half.x, -outer_x, outer_x)
	var bottom := clampf(screen_center.y - half.y, outer_bottom, outer_top)
	var top := clampf(screen_center.y + half.y, outer_bottom, outer_top)
	var front := float(frame.front_z) - 0.012
	var velvet := Color(_vec3(tuning.masking_albedo).x, _vec3(tuning.masking_albedo).y, _vec3(tuning.masking_albedo).z)
	var surface := Color(_vec3(tuning.screen_albedo).x, _vec3(tuning.screen_albedo).y, _vec3(tuning.screen_albedo).z)
	var vertices := PackedVector3Array()
	var colors := PackedColorArray()
	var normals := PackedVector3Array()
	var indices := PackedInt32Array()
	var rects := [[Rect2(-outer_x, outer_bottom, left + outer_x, outer_top - outer_bottom), front, velvet],
		[Rect2(right, outer_bottom, outer_x - right, outer_top - outer_bottom), front, velvet],
		[Rect2(left, top, right - left, outer_top - top), front, velvet],
		[Rect2(left, outer_bottom, right - left, bottom - outer_bottom), front, velvet],
		[Rect2(left, bottom, right - left, top - bottom), front - 0.008, surface]]
	for entry in rects:
		var rect: Rect2 = entry[0]
		if rect.size.x <= 0.0001 or rect.size.y <= 0.0001:
			continue
		var base := vertices.size()
		var z: float = entry[1]
		for corner in [Vector2(rect.position.x, rect.position.y), Vector2(rect.end.x, rect.position.y), Vector2(rect.end.x, rect.end.y), Vector2(rect.position.x, rect.end.y)]:
			vertices.append(Vector3(corner.x, corner.y, z))
			normals.append(Vector3.BACK)
			colors.append(entry[2])
		indices.append_array(PackedInt32Array([base, base + 2, base + 1, base, base + 3, base + 2]))
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_COLOR] = colors
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	masking_node.mesh = mesh

func profile_variants() -> Array:
	return PROFILE_VARIANTS.duplicate()

func profile_variant(variant: String, enabled: bool) -> void:
	match variant:
		"lawn hidden":
			parts["lawn"].visible = not enabled
		"props hidden":
			for kind in ["wood", "canvas", "structure"]:
				parts[kind].visible = not enabled
			masking_node.visible = not enabled
		"foliage hidden":
			parts["foliage"].visible = not enabled

func metrics() -> Dictionary:
	var meshes := 0
	var draws := 1
	var count := 0
	for node in find_children("*", "MeshInstance3D", true, false):
		var mesh := (node as MeshInstance3D).mesh as ArrayMesh
		if mesh == null:
			continue
		meshes += 1
		for surface in mesh.get_surface_count():
			draws += 1
			count += mesh.surface_get_array_index_len(surface) / 3
	return {"kind": "baked_3d", "meshes": meshes, "draw_calls": draws, "triangles": count, "lights": 0,
		"texture_bytes": texture_bytes, "room_light": room_light, "screen_center": [screen_center.x, screen_center.y, screen_center.z],
		"screen_width": screen_width, "spill_gain": spill_gain, "lighting": "baked lawn, props and foliage plus analytic movie light"}
