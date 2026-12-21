extends SceneTree

# usage: FRAME_CINEMA_PREVIEW_OUT=<dir> godot --path app --display-driver x11 --xr-mode off --script preview_engawa.gd

const SHOTS := [
	["front", Vector3(0, 1.65, 0), Vector3(-8, 0, 0), 0.55, false],
	["side", Vector3(0, 1.65, 0), Vector3(-8, 65, 0), 0.55, false],
	["left", Vector3(0, 1.65, 0), Vector3(-8, -65, 0), 0.55, false],
	["back", Vector3(0, 1.65, 0), Vector3(-8, 180, 0), 0.55, false],
	["up", Vector3(0, 1.65, 0), Vector3(22, 0, 0), 0.55, false],
	["down", Vector3(0, 1.65, 0), Vector3(-35, 0, 0), 0.55, false],
	["lean", Vector3(0.35, 1.65, 0), Vector3(-8, 0, 0), 0.55, false],
	["focus", Vector3(0, 1.65, 0), Vector3(-8, 0, 0), 0.12, false],
	["overlay", Vector3(0, 1.65, 0), Vector3(-8, 0, 0), 0.55, true],
	["overlay-lean", Vector3(0.35, 1.65, -0.15), Vector3(-8, 0, 0), 0.55, true],
	["movie", Vector3(0, 1.65, 0), Vector3(-8, 0, 0), 0.55, true],
]

func _initialize() -> void:
	call_deferred("run")

func _screen(view: Node) -> MeshInstance3D:
	var quad := MeshInstance3D.new()
	var mesh := QuadMesh.new()
	mesh.size = Vector2(5.4, 5.4 * 9.0 / 16.0)
	quad.mesh = mesh
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	material.albedo_color = Color(0.9, 0.9, 1.0, 0.35)
	material.no_depth_test = true
	quad.material_override = material
	quad.position = Vector3(0, 2.1, -4.5)
	view.add_child(quad)
	var console := MeshInstance3D.new()
	var console_mesh := QuadMesh.new()
	console_mesh.size = Vector2(2.15, 2.15 * 620.0 / 1600.0)
	console.mesh = console_mesh
	var console_material := material.duplicate()
	console_material.albedo_color = Color(1.0, 0.4, 0.4, 0.35)
	console.material_override = console_material
	console.position = Vector3(0, 0.67, -1.65)
	console.rotation_degrees.x = -55.0
	quad.add_child(console)
	console.global_position = Vector3(0, 0.67, -1.65)
	return quad

func run() -> void:
	var output := OS.get_environment("FRAME_CINEMA_PREVIEW_OUT")
	if output.is_empty():
		quit(2)
		return
	DirAccess.make_dir_recursive_absolute(output)
	var view := SubViewport.new()
	view.size = Vector2i(1600, 1000)
	view.own_world_3d = true
	view.msaa_3d = Viewport.MSAA_4X
	view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(view)
	var environment := WorldEnvironment.new()
	environment.environment = Environment.new()
	view.add_child(environment)
	var room: Node3D = load("res://cinema_rooms.gd").new()
	view.add_child(room)
	var eye := Camera3D.new()
	eye.fov = 78
	eye.far = 1800
	view.add_child(eye)
	eye.current = true
	var index: int = room.ENGAWA
	room.configure(environment.environment, index, 0.55)
	if room.room_index != index:
		push_error("Engawa Garden is not available")
		quit(3)
		return
	var screen := _screen(view)
	var reports := []
	for shot in SHOTS:
		screen.visible = shot[4]
		eye.position = shot[1]
		eye.rotation_degrees = shot[2]
		room.set_light(shot[3])
		if shot[0] == "movie":
			room.contents.set_screen_spill(PackedColorArray([Color(0.55, 0.6, 0.75), Color(0.75, 0.55, 0.4), Color(0.6, 0.62, 0.7), Color(0.6, 0.6, 0.6), Color(0.6, 0.6, 0.6), Color(0.6, 0.6, 0.6)]), Vector2(5.4, 3.0375), 0.7)
		for i in 5:
			await process_frame
		await RenderingServer.frame_post_draw
		var picture := view.get_texture().get_image()
		picture.save_png(output.path_join("engawa_garden-" + shot[0] + ".png"))
		if shot[0] == "front":
			picture.resize(768, 480, Image.INTERPOLATE_LANCZOS)
			picture.save_png(output.path_join("engawa_garden-thumb.png"))
	room.contents.set_screen_spill(PackedColorArray([Color.BLACK, Color.BLACK, Color.BLACK, Color.BLACK, Color.BLACK, Color.BLACK]), Vector2(5.4, 3.0375), 0.0)
	reports.append(room.metrics())
	room.configure(environment.environment, room.DARK_ROOM, 0.55)
	await process_frame
	var freed := room.get_node_or_null("EngawaGarden") == null
	room.configure(environment.environment, index, 0.55)
	await process_frame
	reports.append(room.metrics())
	var file := FileAccess.open(output.path_join("engawa.json"), FileAccess.WRITE)
	file.store_string(JSON.stringify({"renderer": RenderingServer.get_current_rendering_method(), "freed_on_switch": freed, "rooms": reports}, "  "))
	file.close()
	view.queue_free()
	await process_frame
	print("ENGAWA_PREVIEW_OK ", JSON.stringify(reports[1]))
	quit()
