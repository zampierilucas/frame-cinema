extends SceneTree

# usage: godot --headless --path <project> --script pack_engawa.gd -- sky input=<8K exr> out=<dir> roll=<columns> json=<engawa.json>
#        | material name=<kind> albedo=<png> normal=<png> out=<dir> | light input=<exr> output=<res>

func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var options := {}
	for arg in args.slice(1):
		var pair := arg.split("=", true, 1)
		options[pair[0]] = pair[1] if pair.size() > 1 else ""
	match args[0] if args.size() > 0 else "":
		"sky":
			_sky(options)
		"material":
			_material(options)
		"light":
			_light(options)
		_:
			push_error("usage: pack_engawa.gd -- sky|material|light key=value ...")
	quit()

func _save(image: Image, path: String) -> void:
	var error := ResourceSaver.save(image, path)
	if error != OK:
		push_error("save failed: " + path)
		return
	print("ENGAWA_PACK ", path.get_file(), " ", image.get_width(), "x", image.get_height(), " format ", image.get_format(), " bytes ", image.get_data_size())

func _row_mean(image: Image, row: int) -> Array:
	var sum := Vector3.ZERO
	for x in range(0, image.get_width(), 4):
		var c := image.get_pixel(x, row)
		sum += Vector3(c.r, c.g, c.b)
	sum /= float(image.get_width() / 4)
	return [snappedf(sum.x, 0.00001), snappedf(sum.y, 0.00001), snappedf(sum.z, 0.00001)]

func _sky(options: Dictionary) -> void:
	var source := Image.load_from_file(options.input)
	if source == null or source.is_empty():
		push_error("sky input")
		return
	source.convert(Image.FORMAT_RGBH)
	var width := source.get_width()
	var height := source.get_height()
	if width != 2 * height:
		push_error("equirect 2:1")
		return
	var roll := posmod(int(options.get("roll", "0")), width)
	var rolled := Image.create_empty(width, height, false, Image.FORMAT_RGBH)
	rolled.blit_rect(source, Rect2i(0, 0, width - roll, height), Vector2i(roll, 0))
	if roll > 0:
		rolled.blit_rect(source, Rect2i(width - roll, 0, roll, height), Vector2i(0, 0))
	source = null
	var info := {"source_width": width, "roll_columns": roll, "roll_turns": float(roll) / float(width),
		"north_pole": _row_mean(rolled, 0), "south_pole": _row_mean(rolled, height - 1)}
	var bake := rolled.duplicate()
	bake.convert(Image.FORMAT_RGBF)
	bake.resize(2048, 1024, Image.INTERPOLATE_CUBIC)
	if bake.save_exr(options.out.path_join("sky-bake.exr")) != OK:
		push_error("sky-bake.exr")
		return
	print("ENGAWA_PACK sky-bake.exr 2048x1024")
	bake = null
	rolled.generate_mipmaps()
	if rolled.compress(Image.COMPRESS_BPTC) != OK:
		push_error("sky compress")
		return
	_save(rolled, options.out.path_join("sky.res"))
	if options.has("json"):
		var metadata: Dictionary = {}
		if FileAccess.file_exists(options.json):
			metadata = JSON.parse_string(FileAccess.get_file_as_string(options.json))
		metadata["sky"] = info
		var file := FileAccess.open(options.json, FileAccess.WRITE)
		file.store_string(JSON.stringify(metadata, "  ", false) + "\n")
		file.close()
	print("ENGAWA_SKY ", JSON.stringify(info))

func _material(options: Dictionary) -> void:
	var albedo := Image.load_from_file(options.albedo)
	if albedo == null or albedo.is_empty():
		push_error("albedo " + str(options.albedo))
		return
	albedo.convert(Image.FORMAT_RGB8)
	albedo.generate_mipmaps()
	if albedo.compress(Image.COMPRESS_BPTC, Image.COMPRESS_SOURCE_SRGB) != OK:
		push_error("albedo compress")
		return
	_save(albedo, options.out.path_join(str(options.name) + "-albedo.res"))
	var normal := Image.load_from_file(options.normal)
	if normal == null or normal.is_empty():
		push_error("normal " + str(options.normal))
		return
	normal.convert(Image.FORMAT_RG8)
	normal.generate_mipmaps(true)
	if normal.compress(Image.COMPRESS_S3TC, Image.COMPRESS_SOURCE_NORMAL) != OK or normal.get_format() != Image.FORMAT_RGTC_RG:
		push_error("expected BC5 normal map")
		return
	_save(normal, options.out.path_join(str(options.name) + "-normal.res"))

func _light(options: Dictionary) -> void:
	var image := Image.load_from_file(options.input)
	if image == null or image.is_empty():
		push_error("lighting")
		return
	image.convert(Image.FORMAT_RGBH)
	image.generate_mipmaps()
	if image.compress(Image.COMPRESS_BPTC) != OK:
		push_error("lighting compress")
		return
	_save(image, options.output)
