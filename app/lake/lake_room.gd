extends Node3D

const SHORE_COLUMNS := 1440
const SHORE_ROWS := [-0.003, 0.0, 0.004, 0.012, 0.03, 0.07, 0.15, 0.3, 0.55, 1.0]
const MOVIE_ENERGY := 24.0
const MOVIE_LIMIT := 1.0
const MOVIE_SOURCE_DROP := 0.45
const MOVIE_SOURCE_AHEAD := 1.25
const DEFAULT_LIGHT := 0.55
const RIDGE_OCTAVES := [Vector3(3, 0.22, 0.4), Vector3(7, 0.3, 1.0), Vector3(13, 0.18, 4.0), Vector3(23, 0.12, 2.6),
	Vector3(41, 0.08, 5.1), Vector3(73, 0.05, 0.9), Vector3(127, 0.03, 3.3), Vector3(211, 0.018, 1.7)]
const EYE := Vector3(0, 1.65, 0)
const PROFILE_VARIANTS := ["pier hidden", "shore hidden", "water hidden"]

var metadata: Dictionary = {}
var tuning: Dictionary = {}
var triangles := 0
var texture_bytes := 0
var sky_material: ShaderMaterial
var water_material: ShaderMaterial
var shore_material: ShaderMaterial
var pier_materials: Array[ShaderMaterial] = []
var sky_resource: Sky
var water_node: MeshInstance3D
var pier_node: MeshInstance3D
var shore_node: MeshInstance3D
var saved_basis := Basis(Vector3.ZERO, Vector3.ZERO, Vector3.ZERO)
var room_light := DEFAULT_LIGHT
var screen_center := Vector3(0, 2.1, -4.5)
var screen_width := 4.2
var ambient_profile := {"haze": false, "halo_spread": 0.7}
var field_texture: Texture2D
var field_size := Vector2.ZERO
var field_gain := 0.0
var spill_colors := PackedColorArray()
var spill_gain := 0.0
var spill_picture := Vector2.ZERO
var world: Environment

func _texture(path: String) -> ImageTexture:
	var image: Image = load(path)
	assert(image != null and image.is_compressed(), "Missing compressed lake texture: " + path)
	texture_bytes += image.get_data_size()
	return ImageTexture.create_from_image(image)

static func pier_file(path: String) -> ArrayMesh:
	var file := FileAccess.open(path, FileAccess.READ)
	assert(file != null, "Missing pier mesh: " + path)
	var magic := file.get_32()
	assert(magic == 0x4c414b45, "Invalid pier mesh: " + path)
	var surfaces := file.get_32()
	var mesh := ArrayMesh.new()
	for surface in surfaces:
		var kind := file.get_32()
		var count := file.get_32()
		var indices := file.get_32()
		var arrays := []
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX] = file.get_buffer(count * 12).to_vector3_array()
		arrays[Mesh.ARRAY_NORMAL] = file.get_buffer(count * 12).to_vector3_array()
		arrays[Mesh.ARRAY_TEX_UV] = file.get_buffer(count * 8).to_vector2_array()
		arrays[Mesh.ARRAY_TEX_UV2] = file.get_buffer(count * 8).to_vector2_array()
		arrays[Mesh.ARRAY_INDEX] = file.get_buffer(indices * 4).to_int32_array()
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		mesh.surface_set_name(surface, "poles" if kind == 1 else "planks")
	assert(file.get_position() == file.get_length())
	return mesh

static func _vec3(value: Array) -> Vector3:
	return Vector3(float(value[0]), float(value[1]), float(value[2]))

func setup(prefix: String, environment: Environment) -> void:
	metadata = JSON.parse_string(FileAccess.get_file_as_string(prefix + "lake.json"))
	tuning = metadata.tuning
	var sky_info: Dictionary = metadata.sky
	var pier: Dictionary = metadata.pier
	var water_y := float(pier.water_height)
	var panorama := _texture(prefix + "sky.res")
	var cap := _texture(prefix + "sky-cap.res")
	var cap_degrees := float(metadata.cap.degrees)
	var profile := _build_shore(prefix, water_y, sky_info.horizon)
	sky_material = ShaderMaterial.new()
	sky_material.shader = load(prefix + "lake_sky.gdshader")
	water_material = ShaderMaterial.new()
	water_material.shader = load(prefix + "lake_water.gdshader")
	for material in [sky_material, water_material]:
		material.set_shader_parameter("panorama", panorama)
		material.set_shader_parameter("zenith_cap", cap)
		material.set_shader_parameter("cap_tan", tan(deg_to_rad(cap_degrees)))
		material.set_shader_parameter("cap_fade", Vector2(cos(deg_to_rad(cap_degrees - 2.0)), cos(deg_to_rad(cap_degrees - 5.0))))
		material.set_shader_parameter("shore_profile", profile)
		material.set_shader_parameter("water_f0", float(tuning.water_f0))
		material.set_shader_parameter("water_body", _vec3(tuning.water_body))
	sky_resource = Sky.new()
	sky_resource.process_mode = Sky.PROCESS_MODE_QUALITY
	sky_resource.radiance_size = Sky.RADIANCE_SIZE_32
	sky_resource.sky_material = sky_material
	_build_water(water_y, pier)
	_build_pier(prefix, pier)
	apply_environment(environment)
	set_light(DEFAULT_LIGHT)
	refresh_transform()
	follow_screen(screen_center, screen_width)
	var counted := metrics()
	triangles = int(counted.triangles)

func _build_water(water_y: float, pier: Dictionary) -> void:
	var vertices := PackedVector3Array()
	var normals := PackedVector3Array()
	var indices := PackedInt32Array()
	for region in [Vector4(0, 0, 384, 384), Vector4(0, -1096, 4000, 1808), Vector4(0, 1096, 4000, 1808), Vector4(-1096, 0, 1808, 384), Vector4(1096, 0, 1808, 384)]:
		var patch := PlaneMesh.new()
		patch.size = Vector2(region.z, region.w)
		var arrays := patch.surface_get_arrays(0)
		var base := vertices.size()
		for vertex: Vector3 in arrays[Mesh.ARRAY_VERTEX]:
			vertices.append(vertex + Vector3(region.x, water_y, region.y))
			normals.append(Vector3.UP)
		for index: int in arrays[Mesh.ARRAY_INDEX]:
			indices.append(base + index)
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	water_node = MeshInstance3D.new()
	water_node.name = "Water"
	water_node.mesh = mesh
	water_node.material_override = water_material
	water_node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(water_node)
	var half := float(pier.half_width) * float(tuning.pier_box_width)
	water_material.set_shader_parameter("pier_min", Vector3(-half, water_y, float(pier.front_z)))
	water_material.set_shader_parameter("pier_max", Vector3(half, float(pier.deck_top), float(pier.back_z)))
	water_material.set_shader_parameter("deck_bottom", float(pier.deck_top) - float(tuning.deck_thickness))
	water_material.set_shader_parameter("pier_color", _vec3(tuning.pier_reflection))
	water_material.set_shader_parameter("ripple_slope", float(tuning.ripple_slope))
	water_material.set_shader_parameter("screen_gain", float(tuning.screen_gain))
	water_material.set_shader_parameter("halo_gain", float(tuning.halo_gain))

func _build_pier(prefix: String, pier: Dictionary) -> void:
	pier_node = MeshInstance3D.new()
	pier_node.name = "Pier"
	pier_node.mesh = pier_file(prefix + "pier.bin")
	pier_node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var lighting := _texture(prefix + "pier-lighting.res")
	var shader: Shader = load(prefix + "lake_pier.gdshader")
	for surface in pier_node.mesh.get_surface_count():
		var kind: String = pier_node.mesh.surface_get_name(surface)
		var material := ShaderMaterial.new()
		material.shader = shader
		material.set_shader_parameter("albedo_map", _texture(prefix + kind + "-albedo.res"))
		material.set_shader_parameter("normal_map", _texture(prefix + kind + "-normal.res"))
		material.set_shader_parameter("lighting", lighting)
		material.set_shader_parameter("relief", float(tuning.relief))
		material.set_shader_parameter("spill_gain", float(tuning.spill_gain))
		pier_node.set_surface_override_material(surface, material)
		pier_materials.append(material)
	add_child(pier_node)

func _bank_line(x: float) -> float:
	return float(tuning.bank_z) + 2.0 * sin(x * 0.06 + 0.5) + 1.2 * sin(x * 0.17 + 2.0)

func _shore_radius(phi: float) -> float:
	var far := float(tuning.far_shore) + 210.0 * sin(2.0 * phi + 0.7) + 130.0 * sin(3.0 * phi - 1.3) + 70.0 * sin(5.0 * phi + 2.1)
	var back := -cos(phi)
	if back < 0.01:
		return far
	var wiggle := smoothstep(0.35, 0.6, back)
	var bank := float(tuning.bank_z)
	var radius := bank / back
	for i in 4:
		radius = minf(lerpf(bank, _bank_line(radius * sin(phi)), wiggle) / back, 5000.0)
	return -40.0 * log(exp(-far / 40.0) + exp(-radius / 40.0))

func _horizon_color(table: Array, u: float) -> Vector3:
	var x := fposmod(u * table.size() - 0.5, float(table.size()))
	var i := int(floor(x))
	return _vec3(table[i]).lerp(_vec3(table[(i + 1) % table.size()]), x - floor(x))

func _build_shore(prefix: String, water_y: float, horizon: Array) -> ImageTexture:
	var mirror_y := 2.0 * water_y - EYE.y
	var haze: Array = tuning.shore_haze
	var vertices := PackedVector3Array()
	var colors_rg := PackedVector2Array()
	var colors_b := PackedVector2Array()
	var profile := Image.create_empty(SHORE_COLUMNS, 1, false, Image.FORMAT_RGBAH)
	var rows := SHORE_ROWS.size()
	for column in SHORE_COLUMNS:
		var u := (column + 0.5) / SHORE_COLUMNS
		var phi := (u - 0.5) * TAU
		var radius := _shore_radius(phi)
		var near := 1.0 - smoothstep(80.0, 700.0, radius)
		var band := minf(lerpf(450.0, 380.0, near), 1720.0 - radius)
		var bumps := 1.0
		for octave in RIDGE_OCTAVES:
			bumps += octave.y * sin(octave.x * phi + octave.z)
		var height := lerpf(float(tuning.far_hills), float(tuning.near_hills), near) * bumps
		var sky := _horizon_color(horizon, u)
		var best := -1.0
		var reflected := Vector3.ZERO
		for row in rows:
			var d: float = SHORE_ROWS[row] * band
			var r := radius + d
			var y := water_y - 0.5 if d < 0.0 else water_y + float(tuning.bank_height) * smoothstep(0.0, 4.0, d) + height * pow(smoothstep(0.0, 1.0, d / band), 1.2)
			vertices.append(Vector3(r * sin(phi), y, -r * cos(phi)))
			var rise := clampf((y - water_y) / maxf(height, 1.0), 0.0, 1.0)
			var color := sky * (float(haze[0]) + float(haze[1]) * (1.0 - exp(-r / 1500.0))) * (0.75 + 0.5 * rise)
			colors_rg.append(Vector2(color.x, color.y))
			colors_b.append(Vector2(color.z, 0.0))
			if row > 0:
				best = maxf(best, (y - mirror_y) / r)
				reflected += color / float(rows - 1)
		profile.set_pixel(column, 0, Color(best, reflected.x, reflected.y, reflected.z))
	var indices := PackedInt32Array()
	for column in SHORE_COLUMNS:
		var next := (column + 1) % SHORE_COLUMNS
		for row in rows - 1:
			var a := column * rows + row
			var b := next * rows + row
			indices.append_array(PackedInt32Array([a, b, a + 1, b, b + 1, a + 1]))
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_TEX_UV] = colors_rg
	arrays[Mesh.ARRAY_TEX_UV2] = colors_b
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	shore_material = ShaderMaterial.new()
	shore_material.shader = load(prefix + "lake_shore.gdshader")
	shore_node = MeshInstance3D.new()
	shore_node.name = "Shore"
	shore_node.mesh = mesh
	shore_node.material_override = shore_material
	shore_node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(shore_node)
	return ImageTexture.create_from_image(profile)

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
	var sky_gain := exposure * pow(strength, float(tuning.sky_curve))
	for material in pier_materials:
		material.set_shader_parameter("baked_strength", exposure * strength)
	for material in [sky_material, water_material, shore_material]:
		if material != null:
			material.set_shader_parameter("sky_gain", sky_gain)

func set_screen_field(texture: Texture2D, size: Vector2, gain: float) -> void:
	if water_material == null:
		return
	if texture != field_texture:
		field_texture = texture
		water_material.set_shader_parameter("field", texture)
	if size != field_size and size.x > 0.0 and size.y > 0.0:
		field_size = size
		water_material.set_shader_parameter("field_size", size)
		_update_halo()
	if gain != field_gain:
		field_gain = gain
		water_material.set_shader_parameter("field_on", gain > 0.0)

func set_screen_spill(colors: PackedColorArray, picture: Vector2, gain: float) -> void:
	if water_material == null:
		return
	if picture != spill_picture and picture.x > 0.0:
		spill_picture = picture
		water_material.set_shader_parameter("picture_half", picture * 0.5)
		_update_halo()
	if gain == spill_gain and colors == spill_colors:
		return
	spill_gain = gain
	spill_colors = colors.duplicate()
	_apply_spill()

func _update_halo() -> void:
	if field_size.x <= 0.0 or spill_picture.x <= 0.0:
		return
	var spread := maxf((field_size.x - spill_picture.x) / (3.2 * 1.05), 0.05) * 0.65 * float(ambient_profile.halo_spread)
	water_material.set_shader_parameter("halo_k", 2.0 / (spread * spread))

func _apply_spill() -> void:
	if spill_colors.size() != 6:
		return
	var peak := 0.0
	for index in 3:
		peak = maxf(peak, spill_colors[index].v)
	var limited := spill_gain * peak
	var gain := spill_gain / (1.0 + MOVIE_LIMIT * limited * limited)
	var on := gain > 0.0
	for material in pier_materials:
		material.set_shader_parameter("movie_on", on)
		if on:
			material.set_shader_parameter("movie_left", _color3(spill_colors[0]) * gain * MOVIE_ENERGY)
			material.set_shader_parameter("movie_right", _color3(spill_colors[1]) * gain * MOVIE_ENERGY)
			material.set_shader_parameter("movie_top", _color3(spill_colors[2]) * gain * MOVIE_ENERGY)
	water_material.set_shader_parameter("field_gain", gain)
	water_material.set_shader_parameter("edge_top", _color3(spill_colors[2]))
	water_material.set_shader_parameter("edge_right", _color3(spill_colors[3]))
	water_material.set_shader_parameter("edge_bottom", _color3(spill_colors[4]))
	water_material.set_shader_parameter("edge_left", _color3(spill_colors[5]))

func _color3(color: Color) -> Vector3:
	return Vector3(color.r, color.g, color.b)

func follow_screen(center: Vector3, width: float) -> void:
	screen_center = center
	screen_width = width
	if water_material == null:
		return
	water_material.set_shader_parameter("screen_center", Vector2(center.x, center.y))
	water_material.set_shader_parameter("screen_z", center.z)
	for material in pier_materials:
		material.set_shader_parameter("screen_z", center.z)
		material.set_shader_parameter("movie_source", Vector3(center.x, center.y - MOVIE_SOURCE_DROP, center.z + MOVIE_SOURCE_AHEAD))
		material.set_shader_parameter("movie_side", 1.0 / (width * 1.2))

func profile_variants() -> Array:
	return PROFILE_VARIANTS.duplicate()

func profile_variant(variant: String, enabled: bool) -> void:
	match variant:
		"pier hidden":
			pier_node.visible = not enabled
		"shore hidden":
			shore_node.visible = not enabled
		"water hidden":
			water_node.visible = not enabled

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
		"screen_width": screen_width, "field_gain": field_gain, "lighting": "baked pier plus analytic movie light; sky-lookup water"}
