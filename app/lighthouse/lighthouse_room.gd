extends Node3D

const MESH_MAGIC := 0x5448474C
const SLOTS := 16
const DEFAULT_LIGHT := 0.55
const PICTURE_AREA := 4.2 * 2.3625
const SEA_COLUMNS := 96
const SEA_RINGS := [3.5, 8.0, 20.0, 50.0, 110.0, 220.0, 420.0, 750.0, 1200.0, 1750.0]
const PARTS := ["shell", "props"]
const PROFILE_VARIANTS := ["movie light off", "props hidden", "sea hidden"]

var metadata: Dictionary = {}
var tuning: Dictionary = {}
var triangles := 0
var texture_bytes := 0
var ambient_profile := {"haze": false, "halo_spread": 0.6}
var sky_material: ShaderMaterial
var sea_material: ShaderMaterial
var part_materials: Array[ShaderMaterial] = []
var part_nodes: Array[MeshInstance3D] = []
var sea_node: MeshInstance3D
var sky_resource: Sky
var world: Environment
var saved_basis := Basis(Vector3.ZERO, Vector3.ZERO, Vector3.ZERO)
var room_light := DEFAULT_LIGHT
var screen_center := Vector3(0, 2.1, -4.5)
var screen_width := 4.2
var spill_colors := PackedColorArray()
var spill_gain := 0.0
var spill_picture := Vector2.ZERO
var profile_movie_off := false

static func mesh_file(path: String) -> ArrayMesh:
	var file := FileAccess.open(path, FileAccess.READ)
	assert(file != null, "Missing Lighthouse mesh: " + path)
	var magic := file.get_32()
	assert(magic == MESH_MAGIC, "Invalid Lighthouse mesh: " + path)
	var count := file.get_32()
	var indices := file.get_32()
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = file.get_buffer(count * 12).to_vector3_array()
	arrays[Mesh.ARRAY_NORMAL] = file.get_buffer(count * 12).to_vector3_array()
	arrays[Mesh.ARRAY_TEX_UV] = file.get_buffer(count * 8).to_vector2_array()
	arrays[Mesh.ARRAY_TEX_UV2] = file.get_buffer(count * 8).to_vector2_array()
	arrays[Mesh.ARRAY_CUSTOM0] = file.get_buffer(count * 4).to_float32_array()
	arrays[Mesh.ARRAY_INDEX] = file.get_buffer(indices * 4).to_int32_array()
	assert(file.get_position() == file.get_length(), "Truncated Lighthouse mesh: " + path)
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays, [], {}, Mesh.ARRAY_CUSTOM_R_FLOAT << Mesh.ARRAY_FORMAT_CUSTOM0_SHIFT)
	return mesh

static func _vec3(value: Array) -> Vector3:
	return Vector3(float(value[0]), float(value[1]), float(value[2]))

func _image(path: String) -> Image:
	var image: Image = load(path)
	assert(image != null and image.is_compressed(), "Missing compressed Lighthouse texture: " + path)
	texture_bytes += image.get_data_size()
	return image

func _texture(path: String) -> ImageTexture:
	return ImageTexture.create_from_image(_image(path))

func _layer_array(prefix: String, group: String, kind: String) -> Texture2DArray:
	var images: Array[Image] = []
	for layer_name in metadata.layers[group]:
		images.append(_image(prefix + "layer-%s-%s.res" % [str(layer_name), kind]))
	var array := Texture2DArray.new()
	var error := array.create_from_images(images)
	assert(error == OK, "Lighthouse layers differ in size or format: " + group + " " + kind)
	return array

func setup(prefix: String, environment: Environment) -> void:
	metadata = JSON.parse_string(FileAccess.get_file_as_string(prefix + "lighthouse.json"))
	tuning = metadata.tuning
	var panorama := _texture(prefix + "sky.res")
	var cap := _texture(prefix + "sky-cap.res")
	var cap_degrees := float(metadata.cap.degrees)
	var moon_azimuth := deg_to_rad(float(metadata.sky.moon_azimuth))
	var moon_elevation := deg_to_rad(float(metadata.sky.moon_elevation))
	var moon_dir := Vector3(sin(moon_azimuth) * cos(moon_elevation), sin(moon_elevation), -cos(moon_azimuth) * cos(moon_elevation))
	sky_material = ShaderMaterial.new()
	sky_material.shader = load(prefix + "lighthouse_sky.gdshader")
	sea_material = ShaderMaterial.new()
	sea_material.shader = load(prefix + "lighthouse_sea.gdshader")
	for material in [sky_material, sea_material]:
		material.set_shader_parameter("panorama", panorama)
		material.set_shader_parameter("zenith_cap", cap)
		material.set_shader_parameter("cap_tan", tan(deg_to_rad(cap_degrees)))
		material.set_shader_parameter("cap_fade", Vector2(cos(deg_to_rad(cap_degrees - 2.0)), cos(deg_to_rad(cap_degrees - 5.0))))
		material.set_shader_parameter("water_f0", float(tuning.water_f0))
		material.set_shader_parameter("water_body", _vec3(tuning.water_body))
		material.set_shader_parameter("reflection_blur", float(tuning.reflection_blur))
		material.set_shader_parameter("reflection_clamp", float(tuning.reflection_clamp))
		material.set_shader_parameter("moon_dir", moon_dir)
		material.set_shader_parameter("moon_irradiance", _vec3(metadata.sky.moon_irradiance) * float(tuning.glitter_gain))
		material.set_shader_parameter("glitter_sigma2", float(tuning.glitter_sigma2))
	sea_material.set_shader_parameter("swell_slope", float(tuning.swell_slope))
	sky_resource = Sky.new()
	sky_resource.process_mode = Sky.PROCESS_MODE_QUALITY
	sky_resource.radiance_size = Sky.RADIANCE_SIZE_32
	sky_resource.sky_material = sky_material
	_build_sea(float(metadata.room.sea_level), float(metadata.room.radius) + float(metadata.room.wall))
	_build_parts(prefix)
	apply_environment(environment)
	set_light(DEFAULT_LIGHT)
	refresh_transform()
	follow_screen(screen_center, screen_width)
	_apply_spill()
	triangles = int(metrics().triangles)

func _build_parts(prefix: String) -> void:
	var layer := []
	var tint := []
	var emission := []
	for table in [layer, tint, emission]:
		table.resize(SLOTS)
		table.fill(Vector4.ZERO)
	for entry in metadata.materials:
		var id := int(entry.id)
		var tile: Array = entry.tile_m
		layer[id] = Vector4(float(entry.layer), 1.0 / float(tile[0]), 1.0 / float(tile[1]), float(entry.relief))
		tint[id] = Vector4(float(entry.tint[0]), float(entry.tint[1]), float(entry.tint[2]), 0.0)
		emission[id] = Vector4(float(entry.emission[0]), float(entry.emission[1]), float(entry.emission[2]), 0.0)
	var shader: Shader = load(prefix + "lighthouse_interior.gdshader")
	var arrays := {"shell": [_layer_array(prefix, "shell", "albedo"), _layer_array(prefix, "shell", "normal")],
		"props": [_layer_array(prefix, "props", "albedo"), _layer_array(prefix, "props", "normal")]}
	for part in PARTS:
		var material := ShaderMaterial.new()
		material.shader = shader
		material.set_shader_parameter("lighting", _texture(prefix + part + "-lighting.res"))
		material.set_shader_parameter("screen_light", _texture(prefix + part + "-screen.res"))
		material.set_shader_parameter("albedo_maps", arrays[part][0])
		material.set_shader_parameter("normal_maps", arrays[part][1])
		material.set_shader_parameter("mat_layer", layer)
		material.set_shader_parameter("mat_tint", tint)
		material.set_shader_parameter("mat_emission", emission)
		var node := MeshInstance3D.new()
		node.name = part.capitalize()
		node.mesh = mesh_file(prefix + part + ".bin")
		node.material_override = material
		node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(node)
		part_nodes.append(node)
		part_materials.append(material)

func _build_sea(level: float, inner: float) -> void:
	var vertices := PackedVector3Array()
	var normals := PackedVector3Array()
	var indices := PackedInt32Array()
	var rings: Array = [inner] + SEA_RINGS.filter(func(r: float) -> bool: return r > inner)
	for ring in rings:
		for column in SEA_COLUMNS:
			var phi := TAU * column / SEA_COLUMNS
			vertices.append(Vector3(ring * sin(phi), level, -ring * cos(phi)))
			normals.append(Vector3.UP)
	for ring in rings.size() - 1:
		for column in SEA_COLUMNS:
			var a := ring * SEA_COLUMNS + column
			var b := ring * SEA_COLUMNS + (column + 1) % SEA_COLUMNS
			indices.append_array(PackedInt32Array([a, b, a + SEA_COLUMNS, b, b + SEA_COLUMNS, a + SEA_COLUMNS]))
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	sea_node = MeshInstance3D.new()
	sea_node.name = "Sea"
	sea_node.mesh = mesh
	sea_node.material_override = sea_material
	sea_node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(sea_node)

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
	var interior := exposure * float(tuning.interior_gain)
	for material in part_materials:
		material.set_shader_parameter("baked_strength", interior * strength)
		material.set_shader_parameter("emitter_strength", interior * pow(strength, float(tuning.emitter_curve)))
	for material in [sky_material, sea_material]:
		if material != null:
			material.set_shader_parameter("sky_gain", sky_gain)

func follow_screen(center: Vector3, width: float) -> void:
	screen_center = center
	screen_width = width
	for material in part_materials:
		material.set_shader_parameter("screen_center", center)
	_apply_spill()

func set_screen_spill(colors: PackedColorArray, picture: Vector2, gain: float) -> void:
	if picture.x > 0.0:
		spill_picture = picture
	if gain == spill_gain and colors == spill_colors:
		return
	spill_gain = gain
	spill_colors = colors.duplicate()
	_apply_spill()

func _apply_spill() -> void:
	var on := spill_colors.size() == 6 and spill_gain > 0.0 and not profile_movie_off
	var gain := 0.0
	if on:
		var peak := 0.0
		for color in spill_colors:
			peak = maxf(peak, color.v)
		var limited := spill_gain * peak
		gain = spill_gain / (1.0 + float(tuning.movie_limit) * limited * limited)
	var picture := spill_picture if spill_picture.x > 0.0 else Vector2(screen_width, screen_width * 0.5625)
	var k := gain * float(tuning.movie_gain) * picture.x * picture.y / PICTURE_AREA
	var left := Vector3.ZERO
	var right := Vector3.ZERO
	var mid := Vector3.ZERO
	if on:
		left = _color3(spill_colors[0])
		right = _color3(spill_colors[1])
		mid = 0.25 * (left + right + _color3(spill_colors[2]) + _color3(spill_colors[4]))
	for material in part_materials:
		material.set_shader_parameter("movie_on", on and gain > 0.0)
		material.set_shader_parameter("movie_left", left * k)
		material.set_shader_parameter("movie_mid", mid * k)
		material.set_shader_parameter("movie_right", right * k)

func _color3(color: Color) -> Vector3:
	return Vector3(color.r, color.g, color.b)

func profile_variants() -> Array:
	return PROFILE_VARIANTS.duplicate()

func profile_variant(variant: String, enabled: bool) -> void:
	match variant:
		"movie light off":
			profile_movie_off = enabled
			_apply_spill()
		"props hidden":
			for node in part_nodes:
				if node.name == "Props":
					node.visible = not enabled
		"sea hidden":
			sea_node.visible = not enabled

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
		"texture_bytes": texture_bytes, "room_light": room_light, "panorama": false,
		"screen_center": [screen_center.x, screen_center.y, screen_center.z], "screen_width": screen_width,
		"movie_light": not profile_movie_off and spill_gain > 0.0,
		"lighting": "baked sky, moon and lamp light plus baked screen light; tiling albedo and normal maps; sky-lookup sea"}
