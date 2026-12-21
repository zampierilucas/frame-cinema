extends SceneTree

# usage: godot --headless --path <project> --script pack_lake.gd -- sky input=<8K exr> out=<dir> roll=<columns> json=<lake.json> | wood albedo=<png> normal=<png> out=<dir> name=<planks|poles> | light input=<exr> output=<res>

const HORIZON_BINS := 64

func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var options := {}
	for arg in args.slice(1):
		var pair := arg.split("=", true, 1)
		options[pair[0]] = pair[1] if pair.size() > 1 else ""
	match args[0] if args.size() > 0 else "":
		"sky":
			_sky(options)
		"wood":
			_wood(options)
		"light":
			_light(options)
		_:
			push_error("usage: pack_lake.gd -- sky|wood|light key=value ...")
	quit()

func _save(image: Image, path: String) -> void:
	assert(ResourceSaver.save(image, path) == OK, path)
	print("LAKE_PACK ", path.get_file(), " ", image.get_width(), "x", image.get_height(), " format ", image.get_format(), " bytes ", image.get_data_size())

func _sky(options: Dictionary) -> void:
	var source := Image.load_from_file(options.input)
	assert(source != null and not source.is_empty(), "sky input")
	source.convert(Image.FORMAT_RGBH)
	var width := source.get_width()
	var height := source.get_height()
	assert(width == 2 * height, "equirect 2:1")
	var roll := posmod(int(options.get("roll", "0")), width)
	var rolled := Image.create_empty(width, height, false, Image.FORMAT_RGBH)
	rolled.blit_rect(source, Rect2i(0, 0, width - roll, height), Vector2i(roll, 0))
	if roll > 0:
		rolled.blit_rect(source, Rect2i(width - roll, 0, roll, height), Vector2i(0, 0))
	source = null
	var info := {"source_width": width, "roll_columns": roll, "roll_turns": float(roll) / float(width)}
	var horizon := []
	var row_lo := int(height * (90.0 - 3.0) / 180.0)
	var row_hi := int(height * (90.0 - 0.5) / 180.0)
	var bin_width := width / HORIZON_BINS
	for bin in HORIZON_BINS:
		var sum := Vector3.ZERO
		var count := 0
		for row in range(row_lo, row_hi + 1, 2):
			for x in range(bin * bin_width, (bin + 1) * bin_width, 4):
				var c := rolled.get_pixel(x, row)
				sum += Vector3(c.r, c.g, c.b)
				count += 1
		sum /= float(count)
		horizon.append([snappedf(sum.x, 0.00001), snappedf(sum.y, 0.00001), snappedf(sum.z, 0.00001)])
	info["horizon"] = horizon
	var bake := rolled.duplicate()
	bake.convert(Image.FORMAT_RGBF)
	bake.resize(2048, 1024, Image.INTERPOLATE_CUBIC)
	assert(bake.save_exr(options.out.path_join("sky-bake.exr")) == OK)
	print("LAKE_PACK sky-bake.exr 2048x1024")
	bake = null
	rolled.generate_mipmaps()
	assert(rolled.compress(Image.COMPRESS_BPTC) == OK)
	_save(rolled, options.out.path_join("sky.res"))
	if options.has("json"):
		var metadata: Dictionary = {}
		if FileAccess.file_exists(options.json):
			metadata = JSON.parse_string(FileAccess.get_file_as_string(options.json))
		metadata["sky"] = info
		var file := FileAccess.open(options.json, FileAccess.WRITE)
		file.store_string(JSON.stringify(metadata, "  ", false) + "\n")
		file.close()
	print("LAKE_SKY ", JSON.stringify({"roll": roll}))

func _wood(options: Dictionary) -> void:
	var albedo := Image.load_from_file(options.albedo)
	assert(albedo != null and not albedo.is_empty(), "albedo")
	albedo.convert(Image.FORMAT_RGB8)
	albedo.generate_mipmaps()
	assert(albedo.compress(Image.COMPRESS_BPTC, Image.COMPRESS_SOURCE_SRGB) == OK)
	_save(albedo, options.out.path_join(str(options.name) + "-albedo.res"))
	var normal := Image.load_from_file(options.normal)
	assert(normal != null and not normal.is_empty(), "normal")
	normal.convert(Image.FORMAT_RG8)
	normal.generate_mipmaps(true)
	assert(normal.compress(Image.COMPRESS_S3TC, Image.COMPRESS_SOURCE_NORMAL) == OK)
	assert(normal.get_format() == Image.FORMAT_RGTC_RG, "expected BC5 normal map")
	_save(normal, options.out.path_join(str(options.name) + "-normal.res"))

func _light(options: Dictionary) -> void:
	var image := Image.load_from_file(options.input)
	assert(image != null and not image.is_empty(), "lighting")
	image.convert(Image.FORMAT_RGBH)
	image.generate_mipmaps()
	assert(image.compress(Image.COMPRESS_BPTC) == OK)
	_save(image, options.output)
