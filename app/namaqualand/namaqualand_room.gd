extends Node3D

const SOURCE_ROOT := "res://desert/"
const Desert := preload("res://desert/desert_room.gd")
const SAND_TINT := Vector3(1.28, 1.08, 0.82)
const LUMA := Vector3(0.2126, 0.7152, 0.0722)
const PROFILE_VARIANTS := ["floor without ripple", "floor without grain", "rocks without normal maps"]

var metadata: Dictionary
var materials: Array[ShaderMaterial] = []
var floor_materials: Array[ShaderMaterial] = []
var rock_materials: Array[ShaderMaterial] = []
var sky_material: ShaderMaterial
var sky_resource: Sky
var triangles := 0
var texture_bytes := 0
var saved_basis := Basis(Vector3.ZERO, Vector3.ZERO, Vector3.ZERO)
var ambient_profile := {"contact_room": 6}

func setup(prefix: String, world: Environment) -> void:
	metadata = JSON.parse_string(FileAccess.get_file_as_string(prefix + "namaqualand.json"))
	var source: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(SOURCE_ROOT + "desert.json"))
	var source_parts := {}
	for part in source.parts:
		source_parts[str(part.name)] = part
	var textures := {}
	var night: Dictionary = metadata.night
	for entry in metadata.parts:
		var name := str(entry.name)
		var part: Dictionary = source_parts[name]
		var material := ShaderMaterial.new()
		match str(entry.kind):
			"rock":
				material.shader = load(prefix + "namaqualand_rock.gdshader")
				var bake := _texture(textures, SOURCE_ROOT + name + "-lighting.res")
				var scan := _texture(textures, SOURCE_ROOT + str(part.asset) + "-albedo.res")
				material.set_shader_parameter("radiance", bake)
				material.set_shader_parameter("reflectance", scan)
				material.set_shader_parameter("surface_normal", _texture(textures, SOURCE_ROOT + str(part.asset) + "-normal.res"))
				material.set_shader_parameter("detail_ratio", maxf(1.0, float(scan.get_width()) / float(bake.get_width())))
				if entry.has("radiance_tint"):
					material.set_shader_parameter("radiance_tint", _vector(entry.radiance_tint))
				var columns: Array = part.source_normal_basis_columns
				material.set_shader_parameter("source_normal_basis", Basis(_vector(columns[0]), _vector(columns[1]), _vector(columns[2])))
				rock_materials.append(material)
			"floor":
				material.shader = load(prefix + "namaqualand_floor.gdshader")
				material.set_shader_parameter("radiance", _texture(textures, SOURCE_ROOT + name + "-lighting.res"))
				material.set_shader_parameter("mineral_grain", _texture(textures, SOURCE_ROOT + "sand-grain.res"))
				material.set_shader_parameter("ripple_detail", _texture(textures, SOURCE_ROOT + "ripple-detail.res"))
				material.set_shader_parameter("sand_albedo", _vector(metadata.sand_albedo))
				floor_materials.append(material)
			"dunes":
				material.shader = load(prefix + "namaqualand_dunes.gdshader")
				material.set_shader_parameter("radiance", _texture(textures, SOURCE_ROOT + name + "-lighting.res"))
				material.set_shader_parameter("near_radiance", _texture(textures, SOURCE_ROOT + str(entry.near) + "-lighting.res"))
				material.set_shader_parameter("distant_sand", _vector(metadata.distant_sand))
				material.set_shader_parameter("haze_colour", night_colour(_vector(metadata.distant_sand) * SAND_TINT) * float(metadata.haze.level))
				material.set_shader_parameter("haze_density", float(metadata.haze.density))
		material.set_shader_parameter("night_tint", _vector(night.tint))
		material.set_shader_parameter("night_scale", float(night.scale))
		material.set_shader_parameter("night_reference", float(night.reference))
		material.set_shader_parameter("night_gamma", float(night.gamma))
		material.set_shader_parameter("night_saturation", float(night.saturation))
		material.set_shader_parameter("night_dome", float(night.dome))
		material.set_shader_parameter("glow_direction", glow_direction())
		material.set_shader_parameter("glow_weight", float(night.glow_weight))
		var node := MeshInstance3D.new()
		node.name = name
		node.mesh = Desert.mesh_file(SOURCE_ROOT + name + ".bin")
		node.material_override = material
		node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(node)
		materials.append(material)
		triangles += int(part.triangles)
	var sky_texture := _texture(textures, prefix + str(metadata.sky.file))
	sky_material = ShaderMaterial.new()
	sky_material.shader = load(prefix + "namaqualand_sky.gdshader")
	sky_material.set_shader_parameter("panorama", sky_texture)
	sky_material.set_shader_parameter("north_pole", _vector(metadata.sky.north_pole))
	sky_material.set_shader_parameter("south_pole", _vector(metadata.sky.south_pole))
	sky_resource = Sky.new()
	sky_resource.sky_material = sky_material
	sky_resource.radiance_size = Sky.RADIANCE_SIZE_32
	apply_environment(world)
	set_light(0.55)
	refresh_transform()

func _texture(cache: Dictionary, path: String) -> ImageTexture:
	if not cache.has(path):
		var image: Image = load(path)
		assert(image != null and image.is_compressed())
		texture_bytes += image.get_data_size()
		cache[path] = ImageTexture.create_from_image(image)
	return cache[path]

func glow_direction() -> Vector3:
	var yaw := deg_to_rad(float(metadata.night.glow_yaw))
	var elevation := deg_to_rad(float(metadata.night.glow_elevation))
	return Vector3(sin(yaw) * cos(elevation), sin(elevation), -cos(yaw) * cos(elevation))

func night_colour(baked: Vector3) -> Vector3:
	var night: Dictionary = metadata.night
	var luma := maxf(baked.dot(LUMA), 0.000001)
	var colour := Vector3.ONE.lerp(baked / luma, float(night.saturation))
	return colour * _vector(night.tint) * (float(night.scale) * float(night.reference) * pow(luma / float(night.reference), float(night.gamma)))

static func _vector(values: Array) -> Vector3:
	return Vector3(float(values[0]), float(values[1]), float(values[2]))

func apply_environment(world: Environment) -> void:
	world.sky = sky_resource
	world.background_mode = Environment.BG_SKY
	world.ambient_light_source = Environment.AMBIENT_SOURCE_DISABLED
	world.reflected_light_source = Environment.REFLECTION_SOURCE_DISABLED
	world.tonemap_mode = Environment.TONE_MAPPER_AGX
	world.tonemap_agx_contrast = 1.25
	world.tonemap_exposure = 1.0
	world.fog_enabled = false

func refresh_transform() -> void:
	if global_basis != saved_basis:
		saved_basis = global_basis
		sky_material.set_shader_parameter("world_to_room", global_basis.orthonormalized().inverse())

func set_light(level: float) -> void:
	var strength := clampf(level, 0.03, 1.0) / 0.55 * float(metadata.exposure)
	for material in materials:
		material.set_shader_parameter("baked_strength", strength)
	sky_material.set_shader_parameter("tint", _vector(metadata.sky_balance) * strength * float(metadata.sky_gain))

func _process(_delta: float) -> void:
	if is_visible_in_tree():
		refresh_transform()

func metrics() -> Dictionary:
	return {"draw_calls": get_child_count() + 1, "texture_mb": snappedf(texture_bytes / 1048576.0, 0.1)}

func profile_variants() -> Array:
	return PROFILE_VARIANTS.duplicate()

func profile_variant(variant: String, enabled: bool) -> void:
	match variant:
		"floor without ripple":
			for material in floor_materials:
				material.set_shader_parameter("ripple_enabled", not enabled)
		"floor without grain":
			for material in floor_materials:
				material.set_shader_parameter("grain_enabled", not enabled)
		"rocks without normal maps":
			for material in rock_materials:
				material.set_shader_parameter("normal_map", not enabled)
