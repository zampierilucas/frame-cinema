extends SceneTree

# usage: FRAME_CINEMA_PREVIEW_OUT=<dir> godot --display-driver x11 --xr-mode off --path app --script preview_snowporch.gd
#        [-- shots=front,down,... width=1600 height=1000 fov=78 screen=1 rebuild=1 spill=<gain> prefix=<name>]

const SHOTS := {
	"front": [Vector3(-8, 0, 0), 0.55],
	"level": [Vector3(0, 0, 0), 0.55],
	"down": [Vector3(-32, 0, 0), 0.55],
	"left": [Vector3(-4, 62, 0), 0.55],
	"right": [Vector3(-4, -62, 0), 0.55],
	"back": [Vector3(-5, 180, 0), 0.55],
	"up": [Vector3(55, 0, 0), 0.55],
	"backup": [Vector3(40, 160, 0), 0.55],
	"focus": [Vector3(-8, 0, 0), 0.12],
	"recenter": [Vector3(-8, 0, 0), 0.55],
}

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var output := OS.get_environment("FRAME_CINEMA_PREVIEW_OUT")
	if output.is_empty():
		quit(2)
		return
	var options := {}
	for arg in OS.get_cmdline_user_args():
		var pair := arg.split("=", true, 1)
		options[pair[0]] = pair[1] if pair.size() > 1 else ""
	DirAccess.make_dir_recursive_absolute(output)
	var view := SubViewport.new()
	view.size = Vector2i(int(options.get("width", "1600")), int(options.get("height", "1000")))
	view.own_world_3d = true
	view.msaa_3d = Viewport.MSAA_4X
	view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(view)
	var environment := WorldEnvironment.new()
	environment.environment = Environment.new()
	view.add_child(environment)
	var room: Node3D = load("res://cinema_rooms.gd").new()
	view.add_child(room)
	var index: int = room.SNOW_PORCH
	room.configure(environment.environment, index, 0.55)
	if options.has("rebuild"):
		room.configure(environment.environment, 5, 0.55)
		room.configure(environment.environment, index, 0.55)
	if options.has("spill"):
		var bright := Color(0.9, 0.85, 0.8)
		room.contents.set_screen_spill(PackedColorArray([bright, bright, bright, bright, bright, bright]), Vector2(16, 9), float(options.spill))
	var eye := Camera3D.new()
	eye.fov = float(options.get("fov", "78"))
	eye.far = 1800
	view.add_child(eye)
	eye.current = true
	var outline: MeshInstance3D = null
	if options.get("screen", "") != "":
		outline = _screen_outline(float(options.screen) if options.screen.is_valid_float() else 5.4)
		view.add_child(outline)
	var shots: Array = options.get("shots", ",".join(SHOTS.keys())).split(",")
	for shot in shots:
		var spec: Array = SHOTS[shot]
		room.transform = Transform3D.IDENTITY
		eye.transform = Transform3D.IDENTITY
		eye.position = Vector3(0, 1.65, 0)
		eye.rotation_degrees = spec[0]
		if shot == "recenter":
			var placement := Transform3D(Basis(Vector3.UP, PI / 4.0), Vector3(2, 0.2, 4))
			room.transform = placement
			eye.transform = placement * eye.transform
		room.refresh_transform()
		room.set_light(spec[1])
		for i in 6:
			await process_frame
		await RenderingServer.frame_post_draw
		view.get_texture().get_image().save_png(output.path_join(options.get("prefix", "snow_porch") + "-" + shot + ".png"))
	var file := FileAccess.open(output.path_join("snow_porch.json"), FileAccess.WRITE)
	file.store_string(JSON.stringify({"renderer": RenderingServer.get_current_rendering_method(), "room": room.metrics()}, "  "))
	file.close()
	view.queue_free()
	await process_frame
	print("SNOWPORCH_PREVIEW_OK")
	quit()

func _screen_outline(width: float) -> MeshInstance3D:
	var height := width * 9.0 / 16.0
	var center := Vector3(0, 2.1, -4.5)
	var mesh := ImmediateMesh.new()
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = Color(1.0, 0.2, 0.1)
	material.no_depth_test = true
	mesh.surface_begin(Mesh.PRIMITIVE_LINES, material)
	var corners := [Vector3(-0.5, -0.5, 0), Vector3(0.5, -0.5, 0), Vector3(0.5, 0.5, 0), Vector3(-0.5, 0.5, 0)]
	for i in 4:
		for corner in [corners[i], corners[(i + 1) % 4]]:
			mesh.surface_add_vertex(center + Vector3(corner.x * width, corner.y * height, 0))
	mesh.surface_add_vertex(Vector3(-0.6, 0.67, -1.65))
	mesh.surface_add_vertex(Vector3(0.6, 0.67, -1.65))
	mesh.surface_end()
	var node := MeshInstance3D.new()
	node.mesh = mesh
	return node
