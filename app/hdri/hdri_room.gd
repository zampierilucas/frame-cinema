extends Node3D

const FIRST_RING := 0.05

var room_name := ""
var config: Dictionary
var world: Environment
var sky_material: ShaderMaterial
var proxy_material: ShaderMaterial
var sky_resource: Sky
var triangles := 0
var saved_basis := Basis(Vector3.ZERO, Vector3.ZERO, Vector3.ZERO)

static func texture_file(path: String) -> ImageTexture:
	var image: Image = load(path)
	assert(image != null and image.is_compressed())
	return ImageTexture.create_from_image(image)

static func vector(values: Array) -> Vector3:
	return Vector3(float(values[0]), float(values[1]), float(values[2]))

func setup(prefix: String, environment: Environment) -> void:
	config = JSON.parse_string(FileAccess.get_file_as_string(prefix + room_name + ".json"))
	var yaw := deg_to_rad(float(config.yaw_degrees))
	transform = Transform3D(Basis(Vector3.UP, yaw), Vector3.ZERO)
	var panorama := texture_file(prefix + str(config.sky))
	sky_material = ShaderMaterial.new()
	sky_material.shader = load(prefix + "hdri_sky.gdshader")
	sky_material.set_shader_parameter("panorama", panorama)
	sky_material.set_shader_parameter("north_pole", vector(config.north_pole))
	sky_material.set_shader_parameter("south_pole", vector(config.south_pole))
	sky_resource = Sky.new()
	sky_resource.radiance_size = Sky.RADIANCE_SIZE_32
	sky_resource.sky_material = sky_material
	var eye := float(config.capture_height)
	var up := vector(config.irradiance_up)
	proxy_material = ShaderMaterial.new()
	proxy_material.shader = load(prefix + "hdri_proxy.gdshader")
	proxy_material.set_shader_parameter("panorama", panorama)
	proxy_material.set_shader_parameter("capture_point", Vector3(0, eye, 0))
	proxy_material.set_shader_parameter("albedo_scale", 1.0 / maxf(0.2126 * up.x + 0.7152 * up.y + 0.0722 * up.z, 1e-6))
	var ground: Dictionary = config.ground
	proxy_material.set_shader_parameter("ground_albedo", texture_file(prefix + str(ground.albedo_map)))
	proxy_material.set_shader_parameter("ground_normal", texture_file(prefix + str(ground.normal_map)))
	proxy_material.set_shader_parameter("ground_tile", float(ground.tile_m))
	var mean := vector(ground.texture_mean)
	proxy_material.set_shader_parameter("ground_inverse_mean", Vector3(1.0 / mean.x, 1.0 / mean.y, 1.0 / mean.z))
	proxy_material.set_shader_parameter("ground_radiance", vector(ground.radiance))
	proxy_material.set_shader_parameter("ground_inner", Vector2(float(ground.inner[0]), float(ground.inner[1])))
	proxy_material.set_shader_parameter("ground_fade", Vector2(float(ground.fade[0]), float(ground.fade[1])))
	proxy_material.set_shader_parameter("edge_wobble", float(ground.edge_wobble))
	var proxy := MeshInstance3D.new()
	proxy.name = "Terrain"
	proxy.mesh = proxy_mesh(config.proxy)
	proxy.material_override = proxy_material
	proxy.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(proxy)
	apply_environment(environment)
	set_light(0.55)
	refresh_transform()

func proxy_mesh(data: Dictionary) -> ArrayMesh:
	var segments := int(data.segments)
	var crest_radius: Array = data.crest_radius
	var crest_height: Array = data.crest_height
	var rise_start: Array = data.rise_start
	var near_rings := 36
	var far_rings := 10
	var rings := near_rings + far_rings + 1
	var vertices := PackedVector3Array()
	vertices.resize(segments * rings + 1)
	var center := segments * rings
	vertices[center] = Vector3.ZERO
	for s in segments:
		var azimuth := TAU * float(s) / float(segments)
		var direction := Vector2(-sin(azimuth), cos(azimuth))
		var radius := float(crest_radius[s])
		var top := float(crest_height[s])
		var start := clampf(float(rise_start[s]), FIRST_RING * 1.5, radius * 0.98)
		for j in rings:
			var r: float
			if j <= near_rings:
				r = FIRST_RING * pow(start / FIRST_RING, float(j) / near_rings)
			else:
				r = lerpf(start, radius, float(j - near_rings) / far_rings)
			var y: float
			if top < 0.0:
				y = top * (r / radius) * (r / radius)
			elif r <= start:
				y = 0.0
			else:
				y = top * (r - start) / (radius - start)
			vertices[s * rings + j] = Vector3(direction.x * r, y, direction.y * r)
	var normals := PackedVector3Array()
	normals.resize(vertices.size())
	for s in segments:
		var left := ((s + segments - 1) % segments) * rings
		var right := ((s + 1) % segments) * rings
		for j in rings:
			var outward := vertices[s * rings + mini(j + 1, rings - 1)] - vertices[s * rings + maxi(j - 1, 0)]
			var around := vertices[right + j] - vertices[left + j]
			var normal := around.cross(outward).normalized()
			normals[s * rings + j] = normal if normal.y >= 0.0 else -normal
	normals[center] = Vector3.UP
	var indices := PackedInt32Array()
	indices.resize(segments * ((rings - 1) * 6 + 3))
	var k := 0
	for s in segments:
		var a := s * rings
		var b := ((s + 1) % segments) * rings
		indices[k] = center
		indices[k + 1] = a
		indices[k + 2] = b
		k += 3
		for j in rings - 1:
			indices[k] = a + j
			indices[k + 1] = a + j + 1
			indices[k + 2] = b + j
			indices[k + 3] = a + j + 1
			indices[k + 4] = b + j + 1
			indices[k + 5] = b + j
			k += 6
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	triangles += indices.size() / 3
	return mesh

func apply_environment(environment: Environment) -> void:
	world = environment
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
	var strength := clampf(level, 0.03, 1.0) / 0.55 * float(config.exposure)
	for material in [sky_material, proxy_material]:
		material.set_shader_parameter("brightness", strength)

func metrics() -> Dictionary:
	return {"proxy_segments": int(config.proxy.segments), "sky": str(config.sky), "exposure": float(config.exposure), "ground": str(config.ground.texture)}

func _notification(what: int) -> void:
	if what == NOTIFICATION_PREDELETE and world != null and world.sky == sky_resource:
		world.sky = null
		world.background_mode = Environment.BG_COLOR
		world.background_color = Color.BLACK

func _process(_delta: float) -> void:
	if is_visible_in_tree():
		refresh_transform()
