extends SceneTree

# usage: godot --headless --path app --script pack_lighthouse.gd -- sky input=<8K exr> roll=<columns> output=<res>
#        | light input=<exr> output=<res> | layer albedo=<png> normal=<png> out=<dir> name=<layer>

func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var options := {}
	for arg in args.slice(1):
		var pair := arg.split("=", true, 1)
		options[pair[0]] = pair[1] if pair.size() > 1 else ""
	match args[0] if args.size() > 0 else "":
		"sky":
			_sky(options)
		"light":
			_light(options)
		"layer":
			_layer(options)
		_:
			push_error("usage: pack_lighthouse.gd -- sky|light|layer key=value ...")
	quit()

func _save(image: Image, path: String) -> void:
	assert(ResourceSaver.save(image, path) == OK, path)
	print("LIGHTHOUSE_PACK ", path.get_file(), " ", image.get_width(), "x", image.get_height(), " format ", image.get_format(), " bytes ", image.get_data_size())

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
	rolled.generate_mipmaps()
	assert(rolled.compress(Image.COMPRESS_BPTC) == OK)
	assert(rolled.get_format() == Image.FORMAT_BPTC_RGBFU, "expected BC6H sky")
	_save(rolled, options.output)

func _light(options: Dictionary) -> void:
	var image := Image.load_from_file(options.input)
	assert(image != null and not image.is_empty(), "lighting")
	image.convert(Image.FORMAT_RGBH)
	image.generate_mipmaps()
	assert(image.compress(Image.COMPRESS_BPTC) == OK)
	assert(image.get_format() == Image.FORMAT_BPTC_RGBFU, "expected BC6H light")
	_save(image, options.output)

func _layer(options: Dictionary) -> void:
	var albedo := Image.load_from_file(options.albedo)
	assert(albedo != null and not albedo.is_empty(), "albedo")
	albedo.convert(Image.FORMAT_RGB8)
	albedo.generate_mipmaps()
	assert(albedo.compress(Image.COMPRESS_BPTC, Image.COMPRESS_SOURCE_SRGB) == OK)
	_save(albedo, options.out.path_join("layer-" + str(options.name) + "-albedo.res"))
	var normal := Image.load_from_file(options.normal)
	assert(normal != null and not normal.is_empty(), "normal")
	normal.convert(Image.FORMAT_RG8)
	normal.generate_mipmaps(true)
	assert(normal.compress(Image.COMPRESS_S3TC, Image.COMPRESS_SOURCE_NORMAL) == OK)
	assert(normal.get_format() == Image.FORMAT_RGTC_RG, "expected BC5 normal map")
	_save(normal, options.out.path_join("layer-" + str(options.name) + "-normal.res"))
