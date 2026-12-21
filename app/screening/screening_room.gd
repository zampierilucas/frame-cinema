extends Node3D

const MESH_MAGIC := 0x4E524353
const SLOTS := 16
const PICTURE_AREA := 4.2 * 2.3625
const APERTURE_MARGIN := 0.012
const MASK_OUTER := Rect2(-2.95, 0.30, 5.90, 3.65)
const MASK_DEPTH := -0.005
const PROFILE_VARIANTS := ["movie light off", "masking hidden", "fixtures hidden"]
const RUNTIME_DEFAULTS := {"movie_gain": 4.0, "movie_limit": 1.0, "field_bleed": 0.35, "bleed_falloff": 5.0}

var metadata: Dictionary = {}
var triangles := 0
var ambient_profile := {"haze": false, "halo_spread": 0.3}
var runtime := RUNTIME_DEFAULTS.duplicate()
var masking_irradiance := Vector3(0.010, 0.0075, 0.006)
var source_root := ""
var part_materials: Array[ShaderMaterial] = []
var part_nodes: Array[MeshInstance3D] = []
var masking: MeshInstance3D
var masking_material: ShaderMaterial
var screen_center := Vector3(0, 2.1, -4.5)
var screen_width := 4.2
var masking_key := Vector4(-1, -1, -1, -1)
var room_light := 0.55
var spill_colors := PackedColorArray()
var spill_gain := 0.0
var spill_picture := Vector2.ZERO
var field_texture: Texture2D
var field_size := Vector2.ZERO
var profile_movie_off := false

static func mesh_file(path: String) -> ArrayMesh:
	var file := FileAccess.open(path, FileAccess.READ)
	assert(file != null and file.get_32() == MESH_MAGIC, "Invalid Screening Room mesh: " + path)
	var count := file.get_32()
	var indices := file.get_32()
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = file.get_buffer(count * 12).to_vector3_array()
	arrays[Mesh.ARRAY_NORMAL] = file.get_buffer(count * 12).to_vector3_array()
	arrays[Mesh.ARRAY_TANGENT] = file.get_buffer(count * 16).to_float32_array()
	arrays[Mesh.ARRAY_TEX_UV] = file.get_buffer(count * 8).to_vector2_array()
	arrays[Mesh.ARRAY_TEX_UV2] = file.get_buffer(count * 8).to_vector2_array()
	arrays[Mesh.ARRAY_CUSTOM0] = file.get_buffer(count * 4).to_float32_array()
	arrays[Mesh.ARRAY_INDEX] = file.get_buffer(indices * 4).to_int32_array()
	assert(file.get_position() == file.get_length(), "Truncated Screening Room mesh: " + path)
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays, [], {}, Mesh.ARRAY_CUSTOM_R_FLOAT << Mesh.ARRAY_FORMAT_CUSTOM0_SHIFT)
	return mesh

static func texture_file(path: String) -> ImageTexture:
	var image: Image = load(path)
	assert(image != null and image.is_compressed(), "Missing compressed Screening Room texture: " + path)
	return ImageTexture.create_from_image(image)

func _layer_array(kind: String) -> Texture2DArray:
	var images: Array[Image] = []
	for layer in metadata.layers:
		var image: Image = load(source_root + "layer-%s-%s.res" % [str(layer.name), kind])
		assert(image != null and image.is_compressed(), "Missing Screening Room layer: " + str(layer.name) + " " + kind)
		images.append(image)
	var array := Texture2DArray.new()
	var error := array.create_from_images(images)
	assert(error == OK, "Screening Room layers differ in size or format: " + kind)
	return array

func setup(prefix: String, environment: Environment) -> void:
	source_root = prefix
	metadata = JSON.parse_string(FileAccess.get_file_as_string(prefix + "screening.json"))
	var block: Variant = metadata.get("runtime", {})
	if block is Dictionary:
		for key in RUNTIME_DEFAULTS:
			if block.has(key):
				runtime[key] = float(block[key])
		var irradiance: Variant = block.get("masking_irradiance")
		if irradiance is Array and irradiance.size() == 3:
			masking_irradiance = Vector3(float(irradiance[0]), float(irradiance[1]), float(irradiance[2]))
	var albedo := _layer_array("albedo")
	var normal := _layer_array("normal")
	var tint := []
	var layer := []
	var surface := []
	var emission := []
	for table in [tint, layer, surface, emission]:
		table.resize(SLOTS)
		table.fill(Vector4.ZERO)
	var velvet_black: Dictionary = {}
	for entry in metadata.materials:
		var id := int(entry.id)
		var tile: Array = entry.tile_m
		var glow: Array = entry.emission
		tint[id] = Vector4(float(entry.tint[0]), float(entry.tint[1]), float(entry.tint[2]), float(entry.desaturate))
		layer[id] = Vector4(float(entry.layer), 1.0 / float(tile[0]), 1.0 / float(tile[1]), float(entry.ao))
		surface[id] = Vector4(float(entry.relief), float(entry.sheen), 0.0 if float(glow[0]) + float(glow[1]) + float(glow[2]) > 0.0 else 1.0, 0.0)
		emission[id] = Vector4(float(glow[0]), float(glow[1]), float(glow[2]), 0.0)
		if str(entry.name) == "velvet_black":
			velvet_black = entry
	var shader: Shader = load(prefix + "screening.gdshader")
	for part in metadata.parts:
		var part_name := str(part.name)
		var material := ShaderMaterial.new()
		material.shader = shader
		material.set_shader_parameter("lighting", texture_file(prefix + part_name + "-lighting.res"))
		material.set_shader_parameter("screen_light", texture_file(prefix + part_name + "-screen.res"))
		material.set_shader_parameter("albedo_maps", albedo)
		material.set_shader_parameter("normal_maps", normal)
		material.set_shader_parameter("mat_tint", tint)
		material.set_shader_parameter("mat_layer", layer)
		material.set_shader_parameter("mat_surface", surface)
		material.set_shader_parameter("mat_emission", emission)
		var node := MeshInstance3D.new()
		node.name = part_name.capitalize()
		node.mesh = mesh_file(prefix + part_name + ".bin")
		node.material_override = material
		node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(node)
		part_nodes.append(node)
		part_materials.append(material)
	masking_material = ShaderMaterial.new()
	masking_material.shader = load(prefix + "masking.gdshader")
	masking_material.set_shader_parameter("albedo_maps", albedo)
	masking_material.set_shader_parameter("irradiance", masking_irradiance)
	masking_material.set_shader_parameter("bleed", float(runtime.field_bleed))
	masking_material.set_shader_parameter("bleed_falloff", float(runtime.bleed_falloff))
	if not velvet_black.is_empty():
		var tile: Array = velvet_black.tile_m
		masking_material.set_shader_parameter("layer", float(velvet_black.layer))
		masking_material.set_shader_parameter("tile_scale", Vector2(1.0 / float(tile[0]), 1.0 / float(tile[1])))
		masking_material.set_shader_parameter("tint", Vector4(float(velvet_black.tint[0]), float(velvet_black.tint[1]), float(velvet_black.tint[2]), float(velvet_black.desaturate)))
	masking = MeshInstance3D.new()
	masking.name = "Masking"
	masking.material_override = masking_material
	masking.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(masking)
	masking_key = Vector4(-1, -1, -1, -1)
	follow_screen(screen_center, screen_width)
	apply_environment(environment)
	set_light(room_light)
	_apply_spill()
	triangles = int(metrics().triangles)

func apply_environment(environment: Environment) -> void:
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = Color.BLACK
	environment.sky = null
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_DISABLED
	environment.reflected_light_source = Environment.REFLECTION_SOURCE_DISABLED
	environment.tonemap_mode = Environment.TONE_MAPPER_AGX
	environment.tonemap_agx_contrast = 1.25
	environment.tonemap_exposure = 1.0
	environment.fog_enabled = false

func refresh_transform() -> void:
	pass

func set_light(level: float) -> void:
	room_light = clampf(level, 0.03, 1.0)
	var strength := room_light / 0.55
	var emitter := pow(minf(strength, 1.0), 1.7)
	for material in part_materials:
		material.set_shader_parameter("baked_strength", strength)
		material.set_shader_parameter("emitter_strength", emitter)
	if masking_material != null:
		masking_material.set_shader_parameter("strength", strength)

func follow_screen(center: Vector3, width: float) -> void:
	screen_center = center
	screen_width = width
	for material in part_materials:
		material.set_shader_parameter("screen_center", center)
	if masking == null:
		return
	var key := Vector4(center.x, center.y, center.z, width)
	if key != masking_key:
		masking_key = key
		_rebuild_masking()
	_apply_spill()

func _rebuild_masking() -> void:
	masking.position = screen_center
	var a := Vector2(screen_width * 0.5 + APERTURE_MARGIN, screen_width * 0.5625 * 0.5 + APERTURE_MARGIN)
	var c := Vector2(screen_center.x, screen_center.y)
	var lo := MASK_OUTER.position - c
	var hi := MASK_OUTER.end - c
	a = Vector2(minf(a.x, hi.x - 0.01), minf(a.y, hi.y - 0.01))
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var base := 0
	for quad in [Rect2(lo.x, a.y, hi.x - lo.x, hi.y - a.y), Rect2(lo.x, lo.y, hi.x - lo.x, -a.y - lo.y),
			Rect2(lo.x, -a.y, -a.x - lo.x, 2.0 * a.y), Rect2(a.x, -a.y, hi.x - a.x, 2.0 * a.y)]:
		if quad.size.x <= 0.0 or quad.size.y <= 0.0:
			continue
		for corner in [quad.position, Vector2(quad.end.x, quad.position.y), quad.end, Vector2(quad.position.x, quad.end.y)]:
			st.set_normal(Vector3.BACK)
			st.add_vertex(Vector3(corner.x, corner.y, MASK_DEPTH))
		for index in [0, 2, 1, 0, 3, 2]:
			st.add_index(base + index)
		base += 4
	masking.mesh = st.commit()
	masking_material.set_shader_parameter("screen_xy", c)
	masking_material.set_shader_parameter("picture_half", Vector2(screen_width * 0.5, screen_width * 0.5625 * 0.5))

func set_screen_field(texture: Texture2D, size: Vector2, _gain: float) -> void:
	if masking_material == null:
		return
	if texture != field_texture:
		field_texture = texture
		masking_material.set_shader_parameter("field", texture)
	if size != field_size and size.x > 0.0 and size.y > 0.0:
		field_size = size
		masking_material.set_shader_parameter("field_size", size)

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
		gain = spill_gain / (1.0 + float(runtime.movie_limit) * limited * limited)
	if masking_material != null:
		masking_material.set_shader_parameter("field_gain", gain if field_texture != null else 0.0)
	var picture := spill_picture if spill_picture.x > 0.0 else Vector2(screen_width, screen_width * 0.5625)
	var k := gain * float(runtime.movie_gain) * picture.x * picture.y / PICTURE_AREA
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
		"masking hidden":
			if masking != null:
				masking.visible = not enabled
		"fixtures hidden":
			for node in part_nodes:
				if node.name == "Fixtures":
					node.visible = not enabled

func metrics() -> Dictionary:
	var meshes := 0
	var count := 0
	for node in find_children("*", "MeshInstance3D", true, false):
		var mesh: Mesh = node.mesh
		if mesh == null:
			continue
		meshes += 1
		var array_mesh := mesh as ArrayMesh
		if array_mesh != null:
			for surface in array_mesh.get_surface_count():
				var indices: int = array_mesh.surface_get_array_index_len(surface)
				count += (indices if indices > 0 else array_mesh.surface_get_array_len(surface)) / 3
	triangles = count
	return {"kind": "modeled_3d", "meshes": meshes, "triangles": count, "lights": 0,
		"material_maps": metadata.get("parts", []).size() * 2 + metadata.get("layers", []).size() * 2,
		"missing_maps": [], "panorama": false, "room_light": room_light,
		"screen_center": [screen_center.x, screen_center.y, screen_center.z], "screen_width": screen_width,
		"movie_light": not profile_movie_off and spill_gain > 0.0,
		"lighting": "baked lamp light and baked screen light; tiling albedo and normal maps"}
