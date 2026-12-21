extends SceneTree

const SEAT := Vector3(0, 1.65, 0)
const SCREEN := Vector3(0, 2.1, -4.5)
const SHOT_SIZE := Vector2i(1600, 1000)
const HEADSET_SIZE := 2160
const HEADSET_FOCAL := 748.0

class RoomStub extends RefCounted:
	var contents: Node3D

class AmbientHost extends Node3D:
	var screen_width := 4.2
	var ambient_mode := 2
	var ambient_brightness := 0.5
	var environment_index := 13
	var picture_top := 0.0
	var ui := {"page": "cinema"}
	var room: RoomStub = RoomStub.new()
	var xr_active := false
	var preview := true
	var library_open := false
	var source_pending := false
	var browser_keyboard := false
	var panel_fresh := true
	var panel_aligned := true
	var placement_session := ""
	var ipc := ""
	var fit_picture := false
	var fit_media := {}
	var profiling := false
	func _screen_center() -> Vector3: return Vector3(0, 2.1, -4.5)
	func _display_screen_width() -> float: return screen_width
	func _alpine_room() -> bool: return false
	func _dark_room() -> bool: return false
	func _effective_ambient_mode() -> int: return ambient_mode
	func _lake_reflection_wanted() -> bool: return false
	func _placement_session_state() -> int: return OpenXRInterface.SESSION_STATE_FOCUSED

var view: SubViewport
var environment: Environment
var room: Node3D
var eye: Camera3D
var screen: MeshInstance3D
var quad: QuadMesh
var host: AmbientHost
var ambient: Node3D
var palette: Array[Color] = []
var only := {}
var output := ""
var frames := []

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	output = OS.get_environment("SCREENING_PREVIEW_OUT")
	assert(not output.is_empty())
	DirAccess.make_dir_recursive_absolute(output)
	for name in OS.get_environment("SCREENING_PREVIEW_SHOTS").split(",", false):
		only[name.strip_edges()] = true
	view = SubViewport.new()
	view.size = SHOT_SIZE
	view.own_world_3d = true
	view.msaa_3d = Viewport.MSAA_2X
	view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(view)
	var world := WorldEnvironment.new()
	world.environment = Environment.new()
	environment = world.environment
	view.add_child(world)
	var started := Time.get_ticks_usec()
	room = load("res://screening/screening_room.gd").new()
	view.add_child(room)
	room.setup("res://screening/", environment)
	var build_ms := (Time.get_ticks_usec() - started) / 1000.0
	eye = Camera3D.new()
	eye.near = 0.04
	eye.far = 1800.0
	view.add_child(eye)
	eye.current = true
	screen = MeshInstance3D.new()
	screen.name = "PreviewOnlyVideoPlaceholder"
	quad = QuadMesh.new()
	quad.size = Vector2(4.2, 4.2 * 0.5625)
	screen.mesh = quad
	var picture := StandardMaterial3D.new()
	picture.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	picture.albedo_color = Color(0.008, 0.012, 0.02)
	var still_path := OS.get_environment("SCREENING_PREVIEW_PICTURE")
	var still := Image.load_from_file(still_path) if not still_path.is_empty() else null
	if still != null:
		var crop := OS.get_environment("SCREENING_PREVIEW_CROP").split_floats(",", false)
		if crop.size() == 4:
			still = still.get_region(Rect2i(int(crop[0]), int(crop[1]), int(crop[2]), int(crop[3])))
		still.resize(1280, 720, Image.INTERPOLATE_LANCZOS)
		picture.albedo_color = Color.WHITE
		picture.albedo_texture = ImageTexture.create_from_image(still)
		palette = _edge_palette(still)
	else:
		for i in 256:
			palette.append(Color(0.05, 0.07, 0.12))
	screen.material_override = picture
	screen.position = SCREEN
	room.add_child(screen)
	_build_ambient()
	var shots := []
	for s in [["front", 0.0, -8.0, Vector3.ZERO, 0.55, 4.2, true],
			["front_dark", 0.0, -8.0, Vector3.ZERO, 0.55, 4.2, false],
			["front_level", 0.0, 0.0, Vector3.ZERO, 0.55, 4.2, true],
			["small", 0.0, -4.0, Vector3.ZERO, 0.55, 3.2, true],
			["large", 0.0, -4.0, Vector3.ZERO, 0.55, 5.4, true],
			["focus", 0.0, -8.0, Vector3.ZERO, 0.12, 4.2, true],
			["full_light", 0.0, -8.0, Vector3.ZERO, 1.0, 4.2, false],
			["left", 90.0, -10.0, Vector3.ZERO, 0.55, 4.2, true],
			["right", -90.0, -10.0, Vector3.ZERO, 0.55, 4.2, true],
			["behind", 180.0, -5.0, Vector3.ZERO, 0.55, 4.2, true],
			["up", 0.0, 70.0, Vector3.ZERO, 0.55, 4.2, true],
			["down", 0.0, -60.0, Vector3.ZERO, 0.55, 4.2, true],
			["lean", 25.0, -15.0, Vector3(0.35, 0.10, 0.25), 0.55, 4.2, true],
			["near_seat", -60.0, -35.0, Vector3.ZERO, 0.55, 4.2, true],
			["standing_back", 0.0, -12.0, Vector3(2.9, 1.25, 4.5), 0.55, 4.2, true]]:
		shots.append({"name": s[0], "yaw": s[1], "pitch": s[2], "offset": s[3], "light": s[4], "width": s[5],
			"ambient": s[6], "size": SHOT_SIZE, "fov": 78.0})
	shots.append({"name": "headset_front", "yaw": 0.0, "pitch": -5.0, "offset": Vector3.ZERO, "light": 0.55, "width": 4.2,
		"ambient": true, "size": Vector2i(HEADSET_SIZE, HEADSET_SIZE), "fov": rad_to_deg(2.0 * atan(HEADSET_SIZE * 0.5 / HEADSET_FOCAL))})
	for shot in shots:
		if not only.is_empty() and not only.has(shot.name):
			continue
		await _shot(shot)
	await _rebuild_check()
	var report := FileAccess.open(output.path_join("render-report.json"), FileAccess.WRITE)
	report.store_string(JSON.stringify({"engine": Engine.get_version_info(), "renderer": RenderingServer.get_current_rendering_method(),
		"adapter": RenderingServer.get_video_adapter_name(), "msaa": "2x", "ambient_mode": host.ambient_mode,
		"ambient_brightness": host.ambient_brightness, "build_ms": build_ms, "room": room.metrics(), "frames": frames}, "  "))
	report.close()
	view.queue_free()
	await process_frame
	print("SCREENING_PREVIEW_OK")
	quit()

func _place(shot: Dictionary) -> void:
	eye.rotation_degrees = Vector3(shot.pitch, shot.yaw, 0)
	eye.position = SEAT + shot.offset
	room.set_light(shot.light)
	var width: float = shot.width
	room.follow_screen(SCREEN, width)
	quad.size = Vector2(width, width * 0.5625)
	host.screen_width = width
	_set_ambient(shot.ambient)

func _shot(shot: Dictionary) -> void:
	view.size = shot.size
	eye.fov = shot.fov
	_place(shot)
	var picture := await _capture(8)
	assert(picture.save_png(output.path_join(shot.name + ".png")) == OK)
	if shot.name == "front":
		var thumb: Image = picture.duplicate()
		thumb.resize(768, 480, Image.INTERPOLATE_LANCZOS)
		thumb.save_png(output.path_join("screening_room-thumb.png"))
	var record := {"view": shot.name, "size": [shot.size.x, shot.size.y], "fov": shot.fov, "yaw": shot.yaw, "pitch": shot.pitch,
		"light": shot.light, "screen_width": shot.width, "ambient": shot.ambient,
		"eye": [eye.global_position.x, eye.global_position.y, eye.global_position.z],
		"draw_calls": view.get_render_info(Viewport.RENDER_INFO_TYPE_VISIBLE, Viewport.RENDER_INFO_DRAW_CALLS_IN_FRAME),
		"primitives": view.get_render_info(Viewport.RENDER_INFO_TYPE_VISIBLE, Viewport.RENDER_INFO_PRIMITIVES_IN_FRAME),
		"luma": _luma(picture)}
	frames.append(record)
	print("SCREENING_SHOT ", shot.name, " draw_calls=", record.draw_calls, " luma=", record.luma)

func _rebuild_check() -> void:
	_set_ambient(false)
	var before: Dictionary = room.metrics()
	room.get_parent().remove_child(room)
	room.free()
	await process_frame
	room = load("res://screening/screening_room.gd").new()
	view.add_child(room)
	room.setup("res://screening/", environment)
	host.room.contents = room
	var after: Dictionary = room.metrics()
	var same: bool = int(before.triangles) == int(after.triangles) and int(before.meshes) == int(after.meshes) + 1
	frames.append({"view": "rebuild", "freed_and_rebuilt": same, "triangles": after.triangles})
	print("SCREENING_REBUILD ", same)

func _luma(image: Image) -> Array:
	var small: Image = image.duplicate()
	small.resize(160, 100, Image.INTERPOLATE_BILINEAR)
	var total := 0.0
	var peak := 0.0
	for y in small.get_height():
		for x in small.get_width():
			var l := small.get_pixel(x, y).get_luminance()
			total += l
			peak = maxf(peak, l)
	return [snappedf(total / (small.get_width() * small.get_height()), 0.0001), snappedf(peak, 0.0001)]

func _capture(wait: int) -> Image:
	for i in wait:
		await process_frame
	await RenderingServer.frame_post_draw
	return view.get_texture().get_image()

func _build_ambient() -> void:
	host = AmbientHost.new()
	host.name = "PreviewAmbientHost"
	host.room.contents = room
	var mode := OS.get_environment("SCREENING_PREVIEW_AMBIENT_MODE")
	if not mode.is_empty():
		host.ambient_mode = int(mode)
	var brightness := OS.get_environment("SCREENING_PREVIEW_AMBIENT_BRIGHTNESS")
	if not brightness.is_empty():
		host.ambient_brightness = float(brightness)
	view.add_child(host)
	ambient = load("res://cinema_ambient.gd").new()
	ambient.host = host
	host.add_child(ambient)

func _set_ambient(enabled: bool) -> void:
	host.visible = enabled
	var mode := host.ambient_mode if enabled else 0
	if enabled:
		for i in mini(palette.size(), ambient.target.size()):
			ambient.target[i] = palette[i]
	for i in 60:
		ambient.advance(0.1, mode, host.ambient_brightness)
	if not enabled:
		for light_node in ambient.lights:
			light_node.light_energy = 0.0

func _edge_palette(image: Image) -> Array[Color]:
	var result: Array[Color] = []
	var small: Image = image.duplicate()
	small.resize(640, 360, Image.INTERPOLATE_BILINEAR)
	var w: int = small.get_width()
	var h: int = small.get_height()
	var dx: int = maxi(1, int(ceil(w * 0.05)))
	var dy: int = maxi(1, int(ceil(h * 0.05)))
	for zone: int in 256:
		var side: int = zone / 64
		var segment: int = zone % 64
		var forward: int = segment if side < 2 else 63 - segment
		var horizontal: bool = side % 2 == 0
		var length: int = w if horizontal else h
		var low: int = int(floor(forward * length / 64.0))
		var high: int = maxi(low + 1, int(ceil((forward + 1) * length / 64.0)))
		var depth: int = dy if horizontal else dx
		var total := Color(0, 0, 0, 0)
		var count := 0
		for a: int in range(low, high):
			for d: int in depth:
				var x: int = a
				var y: int = a
				if horizontal:
					y = d if side == 0 else h - 1 - d
				else:
					x = w - 1 - d if side == 1 else d
				total += small.get_pixel(x, y).srgb_to_linear()
				count += 1
		result.append(total / maxf(count, 1))
	return result
