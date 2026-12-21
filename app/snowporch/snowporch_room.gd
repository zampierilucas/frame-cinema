extends Node3D

const MAGIC := 0x534E4F57
const DEFAULT_LIGHT := 0.55
const MOVIE_ENERGY := 24.0
const MOVIE_LIMIT := 1.0
const MOVIE_SOURCE_DROP := 0.45
const MOVIE_SOURCE_AHEAD := 1.25
const EYE := Vector3(0, 1.65, 0)
const PROFILE_VARIANTS := ["porch hidden", "snow hidden"]

var metadata: Dictionary = {}
var tuning: Dictionary = {}
var triangles := 0
var texture_bytes := 0
var sky_material: ShaderMaterial
var snow_material: ShaderMaterial
var wood_material: ShaderMaterial
var sky_resource: Sky
var porch_node: MeshInstance3D
var snow_node: MeshInstance3D
var saved_basis := Basis(Vector3.ZERO, Vector3.ZERO, Vector3.ZERO)
var room_light := DEFAULT_LIGHT
var screen_center := Vector3(0, 2.1, -4.5)
var screen_width := 4.2
var ambient_profile := {"haze": false, "halo_spread": 0.7}
var spill_colors := PackedColorArray()
var spill_gain := 0.0
var world: Environment

func _texture(path: String) -> ImageTexture:
	var image: Image = load(path)
	assert(image != null and image.is_compressed(), "Missing compressed Snow Porch texture: " + path)
	texture_bytes += image.get_data_size()
	return ImageTexture.create_from_image(image)

static func mesh_file(path: String) -> ArrayMesh:
	var file := FileAccess.open(path, FileAccess.READ)
	assert(file != null, "Missing Snow Porch mesh: " + path)
	var magic := file.get_32()
	assert(magic == MAGIC, "Invalid Snow Porch mesh: " + path)
	var surfaces := file.get_32()
	var mesh := ArrayMesh.new()
	for surface in surfaces:
		file.get_32()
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
	assert(file.get_position() == file.get_length())
	return mesh

static func _vec3(value: Array) -> Vector3:
	return Vector3(float(value[0]), float(value[1]), float(value[2]))

func setup(prefix: String, environment: Environment) -> void:
	metadata = JSON.parse_string(FileAccess.get_file_as_string(prefix + "snowporch.json"))
	tuning = metadata.tuning
	var panorama := _texture(prefix + "sky.res")
	var cap := _texture(prefix + "sky-cap.res")
	var cap_degrees := float(metadata.cap.degrees)
	sky_material = ShaderMaterial.new()
	sky_material.shader = load(prefix + "snowporch_sky.gdshader")
	snow_material = ShaderMaterial.new()
	snow_material.shader = load(prefix + "snowporch_snow.gdshader")
	for material in [sky_material, snow_material]:
		material.set_shader_parameter("panorama", panorama)
		material.set_shader_parameter("zenith_cap", cap)
		material.set_shader_parameter("cap_tan", tan(deg_to_rad(cap_degrees)))
		material.set_shader_parameter("cap_fade", Vector2(cos(deg_to_rad(cap_degrees - 2.0)), cos(deg_to_rad(cap_degrees - 5.0))))
	sky_resource = Sky.new()
	sky_resource.process_mode = Sky.PROCESS_MODE_QUALITY
	sky_resource.radiance_size = Sky.RADIANCE_SIZE_32
	sky_resource.sky_material = sky_material
	snow_material.set_shader_parameter("albedo_map", _texture(prefix + "snow-albedo.res"))
	snow_material.set_shader_parameter("normal_map", _texture(prefix + "snow-normal.res"))
	snow_material.set_shader_parameter("lighting", _texture(prefix + "snow-lighting.res"))
	snow_material.set_shader_parameter("eye", EYE)
	snow_material.set_shader_parameter("far_blend", Vector2(float(tuning.far_blend[0]), float(tuning.far_blend[1])))
	snow_material.set_shader_parameter("relief", float(tuning.snow_relief))
	snow_material.set_shader_parameter("spill_gain", float(tuning.snow_spill_gain))
	snow_node = _mesh_node("Snowfield", mesh_file(prefix + "snow.bin"), snow_material)
	wood_material = ShaderMaterial.new()
	wood_material.shader = load(prefix + "snowporch_wood.gdshader")
	wood_material.set_shader_parameter("albedo_map", _texture(prefix + "deck-albedo.res"))
	wood_material.set_shader_parameter("normal_map", _texture(prefix + "deck-normal.res"))
	wood_material.set_shader_parameter("lighting", _texture(prefix + "porch-lighting.res"))
	wood_material.set_shader_parameter("relief", float(tuning.wood_relief))
	wood_material.set_shader_parameter("spill_gain", float(tuning.wood_spill_gain))
	porch_node = _mesh_node("Porch", mesh_file(prefix + "porch.bin"), wood_material)
	apply_environment(environment)
	set_light(DEFAULT_LIGHT)
	refresh_transform()
	follow_screen(screen_center, screen_width)
	triangles = int(metrics().triangles)

func _mesh_node(node_name: String, mesh: ArrayMesh, material: ShaderMaterial) -> MeshInstance3D:
	var node := MeshInstance3D.new()
	node.name = node_name
	node.mesh = mesh
	node.material_override = material
	node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(node)
	return node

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
		world.background_mode = Environment.BG_COLOR
		world.background_color = Color.BLACK

func refresh_transform() -> void:
	if sky_material != null and global_basis != saved_basis:
		saved_basis = global_basis
		sky_material.set_shader_parameter("world_to_room", global_basis.orthonormalized().inverse())

func _process(_delta: float) -> void:
	if is_visible_in_tree():
		refresh_transform()

func set_light(level: float) -> void:
	room_light = clampf(level, 0.03, 1.0)
	var strength := _vec3(tuning.tint) * float(tuning.exposure) * room_light / DEFAULT_LIGHT
	for material in [sky_material, snow_material]:
		if material != null:
			material.set_shader_parameter("brightness", strength)
	if wood_material != null:
		wood_material.set_shader_parameter("brightness", strength * float(tuning.wood_gain))

func set_screen_spill(colors: PackedColorArray, _picture: Vector2, gain: float) -> void:
	if gain == spill_gain and colors == spill_colors:
		return
	spill_gain = gain
	spill_colors = colors.duplicate()
	if spill_colors.size() != 6:
		return
	var peak := 0.0
	for index in 3:
		peak = maxf(peak, spill_colors[index].v)
	var limited := spill_gain * peak
	var scaled := spill_gain / (1.0 + MOVIE_LIMIT * limited * limited)
	var on := scaled > 0.0
	for material in [wood_material, snow_material]:
		material.set_shader_parameter("movie_on", on)
		if on:
			material.set_shader_parameter("movie_left", _color3(spill_colors[0]) * scaled * MOVIE_ENERGY)
			material.set_shader_parameter("movie_right", _color3(spill_colors[1]) * scaled * MOVIE_ENERGY)
			material.set_shader_parameter("movie_top", _color3(spill_colors[2]) * scaled * MOVIE_ENERGY)

func _color3(color: Color) -> Vector3:
	return Vector3(color.r, color.g, color.b)

func follow_screen(center: Vector3, width: float) -> void:
	screen_center = center
	screen_width = width
	for material in [wood_material, snow_material]:
		if material == null:
			continue
		material.set_shader_parameter("screen_z", center.z)
		material.set_shader_parameter("movie_source", Vector3(center.x, center.y - MOVIE_SOURCE_DROP, center.z + MOVIE_SOURCE_AHEAD))
		material.set_shader_parameter("movie_side", 1.0 / (width * 1.2))

func profile_variants() -> Array:
	return PROFILE_VARIANTS.duplicate()

func profile_variant(variant: String, enabled: bool) -> void:
	match variant:
		"porch hidden":
			porch_node.visible = not enabled
		"snow hidden":
			snow_node.visible = not enabled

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
		"screen_width": screen_width, "lighting": "baked porch and snowfield, rendered far terrain in the sky panorama, analytic movie light"}
