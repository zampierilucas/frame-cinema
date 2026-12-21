extends Node3D

const MESH_MAGIC := 0x57474E45
const KINDS := ["tatami", "hinoki", "cedar", "plaster", "paper", "gravel", "moss", "rock", "lantern", "glass"]
const TEXTURED := ["tatami", "hinoki", "cedar", "plaster", "moss", "rock", "lantern", "gravel"]
const HOUSE := ["tatami", "hinoki", "cedar", "plaster", "paper", "lantern", "glass"]
const GARDEN := ["gravel", "moss", "rock"]
const DEFAULT_LIGHT := 0.55
const MOVIE_ENERGY := 24.0
const MOVIE_LIMIT := 1.0
const MOVIE_SOURCE_DROP := 0.45
const MOVIE_SOURCE_AHEAD := 1.25
const MAX_ISLANDS := 8
const PROFILE_VARIANTS := ["house hidden", "garden hidden", "movie light off"]

var metadata: Dictionary = {}
var tuning: Dictionary = {}
var triangles := 0
var texture_bytes := 0
var ambient_profile := {"haze": false, "halo_spread": 0.45}
var sky_material: ShaderMaterial
var sky_resource: Sky
var lit_materials: Array[ShaderMaterial] = []
var glow_material: ShaderMaterial
var nodes := {}
var world: Environment
var saved_basis := Basis(Vector3.ZERO, Vector3.ZERO, Vector3.ZERO)
var room_light := DEFAULT_LIGHT
var screen_center := Vector3(0, 2.1, -4.5)
var screen_width := 4.2
var spill_colors := PackedColorArray()
var spill_gain := 0.0
var movie_off := false

func _texture(path: String) -> ImageTexture:
	var image: Image = load(path)
	assert(image != null and image.is_compressed(), "Missing compressed Engawa texture: " + path)
	texture_bytes += image.get_data_size()
	return ImageTexture.create_from_image(image)

static func mesh_file(path: String) -> Dictionary:
	var file := FileAccess.open(path, FileAccess.READ)
	assert(file != null, "Missing Engawa mesh: " + path)
	var magic := file.get_32()
	assert(magic == MESH_MAGIC, "Invalid Engawa mesh: " + path)
	var surfaces := file.get_32()
	var result := {}
	for surface in surfaces:
		var kind: int = file.get_32()
		var count := file.get_32()
		var indices := file.get_32()
		var arrays := []
		arrays.resize(Mesh.ARRAY_MAX)
		arrays[Mesh.ARRAY_VERTEX] = file.get_buffer(count * 12).to_vector3_array()
		arrays[Mesh.ARRAY_NORMAL] = file.get_buffer(count * 12).to_vector3_array()
		arrays[Mesh.ARRAY_TEX_UV] = file.get_buffer(count * 8).to_vector2_array()
		arrays[Mesh.ARRAY_TEX_UV2] = file.get_buffer(count * 8).to_vector2_array()
		arrays[Mesh.ARRAY_INDEX] = file.get_buffer(indices * 4).to_int32_array()
		var mesh := ArrayMesh.new()
		mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		result[KINDS[kind]] = mesh
	assert(file.get_position() == file.get_length(), "Truncated Engawa mesh: " + path)
	return result

static func _vec3(value: Array) -> Vector3:
	return Vector3(float(value[0]), float(value[1]), float(value[2]))

func setup(prefix: String, environment: Environment) -> void:
	metadata = JSON.parse_string(FileAccess.get_file_as_string(prefix + "engawa.json"))
	tuning = metadata.tuning
	if tuning.has("halo_spread"):
		ambient_profile.halo_spread = float(tuning.halo_spread)
	sky_material = ShaderMaterial.new()
	sky_material.shader = load(prefix + "engawa_sky.gdshader")
	sky_material.set_shader_parameter("panorama", _texture(prefix + "sky.res"))
	sky_material.set_shader_parameter("north_pole", _vec3(metadata.sky.north_pole))
	sky_material.set_shader_parameter("south_pole", _vec3(metadata.sky.south_pole))
	sky_resource = Sky.new()
	sky_resource.process_mode = Sky.PROCESS_MODE_QUALITY
	sky_resource.radiance_size = Sky.RADIANCE_SIZE_32
	sky_resource.sky_material = sky_material
	_build_surfaces(prefix)
	apply_environment(environment)
	set_light(DEFAULT_LIGHT)
	refresh_transform()
	follow_screen(screen_center, screen_width)
	triangles = int(metrics().triangles)

func _build_surfaces(prefix: String) -> void:
	var meshes := mesh_file(prefix + "engawa.bin")
	var lighting := _texture(prefix + "lighting.res")
	var look: Dictionary = metadata.look
	var shaders := {"surface": load(prefix + "engawa_surface.gdshader"), "gravel": load(prefix + "engawa_gravel.gdshader"),
		"flat": load(prefix + "engawa_flat.gdshader"), "glow": load(prefix + "engawa_glow.gdshader")}
	for kind in KINDS:
		if not meshes.has(kind):
			continue
		var material := ShaderMaterial.new()
		if kind == "glass":
			material.shader = shaders.glow
			material.set_shader_parameter("candle", _vec3(metadata.lantern.candle))
			glow_material = material
		else:
			material.shader = shaders.gravel if kind == "gravel" else (shaders.flat if kind == "paper" else shaders.surface)
			material.set_shader_parameter("lighting", lighting)
			material.set_shader_parameter("relief", float(tuning.relief))
			material.set_shader_parameter("spill_gain", float(tuning.spill_gain))
			var entry: Dictionary = look.get(kind, {})
			if kind in TEXTURED:
				material.set_shader_parameter("albedo_map", _texture(prefix + kind + "-albedo.res"))
				material.set_shader_parameter("normal_map", _texture(prefix + kind + "-normal.res"))
				material.set_shader_parameter("tint", _vec3(entry.get("tint", [1, 1, 1])))
				material.set_shader_parameter("desaturate", float(entry.get("desaturate", 0.0)))
			else:
				material.set_shader_parameter("color", _vec3(entry.get("color", [0.6, 0.6, 0.6])))
			lit_materials.append(material)
		if kind == "gravel":
			_configure_rake(material)
		var node := MeshInstance3D.new()
		node.name = kind.capitalize()
		node.mesh = meshes[kind]
		node.material_override = material
		node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(node)
		nodes[kind] = node

func _configure_rake(material: ShaderMaterial) -> void:
	var rake: Dictionary = metadata.rake
	var shapes := PackedVector4Array()
	var frames := PackedVector4Array()
	for island in rake.islands:
		if shapes.size() == MAX_ISLANDS:
			break
		var yaw := deg_to_rad(float(island[4]))
		shapes.append(Vector4(float(island[0]), float(island[1]), float(island[2]), float(island[3])))
		frames.append(Vector4(cos(yaw), sin(yaw), float(tuning.rake_band), 0.0))
	var count := shapes.size()
	while shapes.size() < MAX_ISLANDS:
		shapes.append(Vector4(0, 0, 1, 1))
		frames.append(Vector4(1, 0, 0, 0))
	material.set_shader_parameter("island_shape", shapes)
	material.set_shader_parameter("island_frame", frames)
	material.set_shader_parameter("island_count", count)
	material.set_shader_parameter("rake_spacing", float(tuning.rake_spacing))
	material.set_shader_parameter("rake_slope", float(tuning.rake_slope))
	material.set_shader_parameter("rake_shade", float(tuning.rake_shade))
	material.set_shader_parameter("rake_start_z", float(rake.start_z))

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
	for material in lit_materials:
		material.set_shader_parameter("baked_strength", exposure * strength)
	if sky_material != null:
		sky_material.set_shader_parameter("sky_gain", exposure * pow(strength, float(tuning.sky_curve)))
	if glow_material != null:
		glow_material.set_shader_parameter("glow", _vec3(tuning.glow) * pow(strength, float(tuning.glow_curve)))

func set_screen_spill(colors: PackedColorArray, picture: Vector2, gain: float) -> void:
	if gain == spill_gain and colors == spill_colors:
		return
	spill_gain = gain
	spill_colors = colors.duplicate()
	_apply_spill()

func _apply_spill() -> void:
	if spill_colors.size() != 6:
		return
	var peak := 0.0
	for index in 3:
		peak = maxf(peak, spill_colors[index].v)
	var limited := spill_gain * peak
	var gain := spill_gain / (1.0 + MOVIE_LIMIT * limited * limited)
	var on := gain > 0.0 and not movie_off
	for material in lit_materials:
		material.set_shader_parameter("movie_on", on)
		if on:
			material.set_shader_parameter("movie_left", _color3(spill_colors[0]) * gain * MOVIE_ENERGY)
			material.set_shader_parameter("movie_right", _color3(spill_colors[1]) * gain * MOVIE_ENERGY)
			material.set_shader_parameter("movie_top", _color3(spill_colors[2]) * gain * MOVIE_ENERGY)

func _color3(color: Color) -> Vector3:
	return Vector3(color.r, color.g, color.b)

func follow_screen(center: Vector3, width: float) -> void:
	screen_center = center
	screen_width = width
	for material in lit_materials:
		material.set_shader_parameter("screen_z", center.z)
		material.set_shader_parameter("movie_source", Vector3(center.x, center.y - MOVIE_SOURCE_DROP, center.z + MOVIE_SOURCE_AHEAD))
		material.set_shader_parameter("movie_side", 1.0 / (width * 1.2))

func profile_variants() -> Array:
	return PROFILE_VARIANTS.duplicate()

func profile_variant(variant: String, enabled: bool) -> void:
	match variant:
		"house hidden":
			for kind in HOUSE:
				if nodes.has(kind):
					nodes[kind].visible = not enabled
		"garden hidden":
			for kind in GARDEN:
				if nodes.has(kind):
					nodes[kind].visible = not enabled
		"movie light off":
			movie_off = enabled
			_apply_spill()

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
		"screen_width": screen_width, "lighting": "baked sky and lantern; analytic movie light; analytic rake"}
