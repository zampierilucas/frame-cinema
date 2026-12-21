extends Node3D

# Numeric IDs are retained so installed Moon/Coast preferences keep their meaning.
# Removed prototype IDs are never built or offered in the interface.
const IDS := ["retired_lake", "retired_gallery", "retired_blue_hour", "lunar_landscape", "coastal_dusk", "dark_room", "desert_alcove", "alpine_night", "starship", "qwantani_night", "rogland_night", "kloppenheim_night", "still_lake", "screening_room", "namaqualand_night", "snow_porch", "engawa_garden", "lighthouse", "open_air_cinema"]
const NAMES := ["", "", "", "Lunar Landscape", "Coastal Dusk", "Dark Room", "Desert Alcove", "Alpine Night", "Observation Deck", "Qwantani Night", "Rogland Night", "Kloppenheim Night", "Still Lake", "Screening Room", "Namaqualand Night", "Snow Porch", "Engawa Garden", "Lighthouse", "Open-Air Cinema"]
const DARK_ROOM := 5
const DESERT := 6
const ALPINE := 7
const STARSHIP := 8
const HDRI_ROOMS := [9, 10, 11]
const LAKE := 12
const SCREENING := 13
const NAMAQUALAND := 14
const SNOW_PORCH := 15
const OPENAIR := 18
const LIGHTHOUSE := 17
const ENGAWA := 16
const STARSHIP_ROOT := "res://starship/"
const ALPINE_ROOT := "res://alpine/"
const LUNAR_ROOT := "res://lunar/"
const COAST_ROOT := "res://coast/"
const DESERT_ROOT := "res://desert/"
const HDRI_ROOT := "res://hdri/"
const HDRI_SKIES := {9: "qwantani_night-sky.res", 10: "rogland_clear_night-sky.res", 11: "kloppenheim_02-sky.res"}
const LAKE_ROOT := "res://lake/"
const SCREENING_ROOT := "res://screening/"
const NAMAQUALAND_ROOT := "res://namaqualand/"
const SNOW_PORCH_ROOT := "res://snowporch/"
const OPENAIR_ROOT := "res://openair/"
const LIGHTHOUSE_ROOT := "res://lighthouse/"
const ENGAWA_ROOT := "res://engawa/"
var room_index := -1
var room_light := 0.55
var world: Environment
var contents: Node3D
var geometry_cache := {}
var meshes := 0
var triangles := 0
var build_ms := 0.0

# 0.4.51: Alpine Night is retired (over the frame budget with its lake and
# reflection); its files remain, but it is never offered or built.
static func available(index: int) -> bool:
	return index == DARK_ROOM or (index == 3 and FileAccess.file_exists(LUNAR_ROOT + "package.json")) or (index == 4 and FileAccess.file_exists(COAST_ROOT + "package.json")) or (index == DESERT and FileAccess.file_exists(DESERT_ROOT + "package.json")) or (index == STARSHIP and FileAccess.file_exists(STARSHIP_ROOT + "package.json")) or (index in HDRI_ROOMS and FileAccess.file_exists(HDRI_ROOT + "package.json") and FileAccess.file_exists(HDRI_ROOT + HDRI_SKIES[index])) or (index == LAKE and FileAccess.file_exists(LAKE_ROOT + "package.json")) or (index == SCREENING and FileAccess.file_exists(SCREENING_ROOT + "package.json")) or (index == NAMAQUALAND and FileAccess.file_exists(NAMAQUALAND_ROOT + "package.json") and FileAccess.file_exists(DESERT_ROOT + "package.json")) or (index == ENGAWA and FileAccess.file_exists(ENGAWA_ROOT + "package.json")) or (index == LIGHTHOUSE and FileAccess.file_exists(LIGHTHOUSE_ROOT + "package.json")) or (index == OPENAIR and FileAccess.file_exists(OPENAIR_ROOT + "package.json")) or (index == SNOW_PORCH and FileAccess.file_exists(SNOW_PORCH_ROOT + "package.json"))

static func available_indices() -> Array[int]:
	var result: Array[int] = []
	for index in [3, 4, DESERT, ALPINE, STARSHIP, 9, 10, 11, LAKE, SCREENING, NAMAQUALAND, ENGAWA, LIGHTHOUSE, OPENAIR, SNOW_PORCH, DARK_ROOM]:
		if available(index):
			result.append(index)
	return result

static func default_index() -> int:
	return 3 if available(3) else (4 if available(4) else (DESERT if available(DESERT) else DARK_ROOM))

func configure(environment: Environment, index: int, brightness: float) -> void:
	world = environment
	if not available(index):
		index = default_index()
	if room_index != index or contents == null:
		_build(index)
	set_light(brightness)
	refresh_transform()

func refresh_transform() -> void:
	# Rooms with custom sky shaders transform the ray into their own space.
	# Applying Environment.sky_rotation too would rotate those skies twice.
	var custom_sky := is_instance_valid(contents) and contents.has_method("refresh_transform")
	world.sky_rotation = Vector3.ZERO if custom_sky else Vector3(0, global_rotation.y, 0)
	if custom_sky:
		contents.refresh_transform()

func _exit_tree() -> void:
	for cached in geometry_cache.values():
		if is_instance_valid(cached.contents) and cached.contents.get_parent() == null:
			cached.contents.free()
	geometry_cache.clear()

func _build(index: int) -> void:
	var started := Time.get_ticks_usec()
	if index != room_index:
		_release(room_index)
	if is_instance_valid(contents):
		contents.hide()
	room_index = index
	world.tonemap_exposure = 1.0
	if index == 3:
		_build_lunar()
	elif index == 4:
		_build_coast()
	elif index == DESERT:
		_build_desert()
	elif index == ALPINE:
		_build_alpine()
	elif index == STARSHIP:
		_build_starship()
	elif index in HDRI_ROOMS:
		_build_hdri(index)
	elif index == LAKE:
		_build_lake()
	elif index == SCREENING:
		_build_screening()
	elif index == NAMAQUALAND:
		_build_namaqualand()
	elif index == SNOW_PORCH:
		_build_snowporch()
	elif index == OPENAIR:
		_build_openair()
	elif index == LIGHTHOUSE:
		_build_lighthouse()
	elif index == ENGAWA:
		_build_engawa()
	else:
		world.background_mode = Environment.BG_COLOR
		world.background_color = Color.BLACK
		world.sky = null
		world.fog_enabled = false
		world.ambient_light_source = Environment.AMBIENT_SOURCE_DISABLED
		world.reflected_light_source = Environment.REFLECTION_SOURCE_DISABLED
		world.tonemap_mode = Environment.TONE_MAPPER_AGX
		if not geometry_cache.has(DARK_ROOM):
			contents = Node3D.new()
			contents.name = "DarkRoom"
			add_child(contents)
			geometry_cache[DARK_ROOM] = {"contents": contents}
		else:
			contents = geometry_cache[DARK_ROOM].contents
		contents.show()
		meshes = 0
		triangles = 0
	build_ms = (Time.get_ticks_usec() - started) / 1000.0

func _release(index: int) -> void:
	if index == DARK_ROOM or not geometry_cache.has(index):
		return
	var cached: Node = geometry_cache[index].contents
	geometry_cache.erase(index)
	if cached == contents:
		contents = null
	if is_instance_valid(cached):
		if cached.get_parent():
			cached.get_parent().remove_child(cached)
		cached.free()

func _build_lunar() -> void:
	world.background_mode = Environment.BG_COLOR
	world.background_color = Color.BLACK
	world.sky = null
	world.fog_enabled = false
	world.ambient_light_source = Environment.AMBIENT_SOURCE_DISABLED
	world.reflected_light_source = Environment.REFLECTION_SOURCE_DISABLED
	world.tonemap_mode = Environment.TONE_MAPPER_AGX
	world.tonemap_agx_contrast = 1.25
	if geometry_cache.has(3):
		contents = geometry_cache[3].contents
	else:
		contents = load(LUNAR_ROOT + "lunar_room.gd").new()
		contents.name = "LunarLandscape"
		add_child(contents)
		contents.setup(LUNAR_ROOT)
		# Match the artist's horizontal composition to Cinema's forward view.
		# Only yaw changes; the terrain remains level and metre-scale.
		var front: Dictionary = contents.metadata.views[0]
		var forward := -Vector3(front.basis_columns[2][0], front.basis_columns[2][1], front.basis_columns[2][2])
		contents.rotation.y = atan2(forward.x, -forward.z)
		# Lower the lunar foreground; keep the screen and seated view shared by all rooms.
		contents.position.y = 1.65 - float(contents.metadata.source_eye_height_m) - 0.35
		if contents.has_method("place_earth"):
			# Seat space: 32 degrees right of the screen axis, 24 degrees up.
			var azimuth := deg_to_rad(32.0)
			var elevation := deg_to_rad(24.0)
			var seat_direction := Vector3(sin(azimuth) * cos(elevation), sin(elevation), -cos(azimuth) * cos(elevation))
			var to_local := contents.transform.affine_inverse()
			contents.place_earth(to_local * Vector3(0, 1.65, 0), to_local.basis * seat_direction, 600.0, 2.7)
		geometry_cache[3] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = int(contents.metadata.triangles) + contents.prop_triangles
	contents.show()

func _build_coast() -> void:
	if geometry_cache.has(4):
		contents = geometry_cache[4].contents
		contents.apply_environment(world)
	else:
		contents = load(COAST_ROOT + "coast_room.gd").new()
		contents.name = "CoastalDusk"
		add_child(contents)
		contents.setup(COAST_ROOT, world)
		geometry_cache[4] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = contents.triangles
	contents.show()
	contents.refresh_transform()

func set_light(value: float) -> void:
	room_light = clampf(value, 0.03, 1.0)
	if room_index in [3, 4, DESERT, ALPINE, STARSHIP, LAKE, SCREENING, NAMAQUALAND, SNOW_PORCH, OPENAIR, LIGHTHOUSE, ENGAWA] or room_index in HDRI_ROOMS:
		contents.set_light(room_light)

func _build_desert() -> void:
	if geometry_cache.has(DESERT):
		contents = geometry_cache[DESERT].contents
		contents.apply_environment(world)
	else:
		contents = load(DESERT_ROOT + "desert_room.gd").new()
		contents.name = "DesertAlcove"
		add_child(contents)
		contents.setup(DESERT_ROOT, world)
		geometry_cache[DESERT] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = contents.triangles
	contents.show()

func _build_alpine() -> void:
	if geometry_cache.has(ALPINE):
		contents = geometry_cache[ALPINE].contents
		contents.apply_environment(world)
	else:
		contents = load(ALPINE_ROOT + "alpine_room.gd").new()
		contents.name = "AlpineNight"
		add_child(contents)
		contents.setup(ALPINE_ROOT, world)
		geometry_cache[ALPINE] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = contents.triangles
	contents.show()
	contents.refresh_transform()

func _build_starship() -> void:
	if geometry_cache.has(STARSHIP):
		contents = geometry_cache[STARSHIP].contents
		contents.apply_environment(world)
	else:
		contents = load(STARSHIP_ROOT + "starship_room.gd").new()
		contents.name = "ObservationDeck"
		add_child(contents)
		contents.setup(STARSHIP_ROOT, world)
		geometry_cache[STARSHIP] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = contents.triangles
	contents.show()

func _build_hdri(index: int) -> void:
	if geometry_cache.has(index):
		contents = geometry_cache[index].contents
		contents.apply_environment(world)
	else:
		contents = load(HDRI_ROOT + "hdri_room.gd").new()
		contents.name = NAMES[index].replace(" ", "")
		contents.room_name = IDS[index]
		add_child(contents)
		contents.setup(HDRI_ROOT, world)
		geometry_cache[index] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = contents.triangles
	contents.show()
	contents.refresh_transform()

func _build_lake() -> void:
	if geometry_cache.has(LAKE):
		contents = geometry_cache[LAKE].contents
		contents.apply_environment(world)
	else:
		contents = load(LAKE_ROOT + "lake_room.gd").new()
		contents.name = "StillLake"
		add_child(contents)
		contents.setup(LAKE_ROOT, world)
		geometry_cache[LAKE] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = contents.triangles
	contents.show()
	contents.refresh_transform()

func _build_screening() -> void:
	if geometry_cache.has(SCREENING):
		contents = geometry_cache[SCREENING].contents
		contents.apply_environment(world)
	else:
		contents = load(SCREENING_ROOT + "screening_room.gd").new()
		contents.name = "ScreeningRoom"
		add_child(contents)
		contents.setup(SCREENING_ROOT, world)
		geometry_cache[SCREENING] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = contents.triangles
	contents.show()

func _build_namaqualand() -> void:
	if geometry_cache.has(NAMAQUALAND):
		contents = geometry_cache[NAMAQUALAND].contents
		contents.apply_environment(world)
	else:
		contents = load(NAMAQUALAND_ROOT + "namaqualand_room.gd").new()
		contents.name = "NamaqualandNight"
		add_child(contents)
		contents.setup(NAMAQUALAND_ROOT, world)
		geometry_cache[NAMAQUALAND] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = contents.triangles
	contents.show()

func _build_engawa() -> void:
	if geometry_cache.has(ENGAWA):
		contents = geometry_cache[ENGAWA].contents
		contents.apply_environment(world)
	else:
		contents = load(ENGAWA_ROOT + "engawa_room.gd").new()
		contents.name = "EngawaGarden"
		add_child(contents)
		contents.setup(ENGAWA_ROOT, world)
		geometry_cache[ENGAWA] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = contents.triangles
	contents.show()
	contents.refresh_transform()

func _build_lighthouse() -> void:
	if geometry_cache.has(LIGHTHOUSE):
		contents = geometry_cache[LIGHTHOUSE].contents
		contents.apply_environment(world)
	else:
		contents = load(LIGHTHOUSE_ROOT + "lighthouse_room.gd").new()
		contents.name = "Lighthouse"
		add_child(contents)
		contents.setup(LIGHTHOUSE_ROOT, world)
		geometry_cache[LIGHTHOUSE] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = contents.triangles
	contents.show()
	contents.refresh_transform()

func _build_openair() -> void:
	if geometry_cache.has(OPENAIR):
		contents = geometry_cache[OPENAIR].contents
		contents.apply_environment(world)
	else:
		contents = load(OPENAIR_ROOT + "openair_room.gd").new()
		contents.name = "OpenAirCinema"
		add_child(contents)
		contents.setup(OPENAIR_ROOT, world)
		geometry_cache[OPENAIR] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = contents.triangles
	contents.show()
	contents.refresh_transform()

func _build_snowporch() -> void:
	if geometry_cache.has(SNOW_PORCH):
		contents = geometry_cache[SNOW_PORCH].contents
		contents.apply_environment(world)
	else:
		contents = load(SNOW_PORCH_ROOT + "snowporch_room.gd").new()
		contents.name = "SnowPorch"
		add_child(contents)
		contents.setup(SNOW_PORCH_ROOT, world)
		geometry_cache[SNOW_PORCH] = {"contents": contents}
	meshes = contents.get_child_count()
	triangles = contents.triangles
	contents.show()
	contents.refresh_transform()

func metrics() -> Dictionary:
	var result := {"kind": "dark" if room_index == DARK_ROOM else ("foreground_3d_distant_photo" if room_index == ALPINE else ("photo_proxy" if room_index in HDRI_ROOMS else "baked_3d")), "id": IDS[room_index] if room_index >= 0 else "unavailable", "meshes": meshes,
		"triangles": triangles, "lights": 0, "build_ms": snappedf(build_ms, 0.1),
		"material_maps": 0, "missing_maps": [], "room_light": room_light, "panorama": room_index == ALPINE or room_index in HDRI_ROOMS}
	if (room_index in [STARSHIP, LAKE, SCREENING, NAMAQUALAND, SNOW_PORCH, OPENAIR, LIGHTHOUSE, ENGAWA] or room_index in HDRI_ROOMS) and is_instance_valid(contents) and contents.has_method("metrics"):
		result.merge(contents.metrics(), true)
	return result
