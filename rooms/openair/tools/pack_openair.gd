extends SceneTree

# usage: godot --headless --path app --script pack_openair.gd -- sky input=<8K exr> roll=<columns> output=<res>
#        | light input=<exr> output=<res> | albedo input=<png> output=<res> | normal input=<png> output=<res>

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
		"albedo":
			_albedo(options)
		"normal":
			_normal(options)
		_:
			push_error("usage: pack_openair.gd -- sky|light|albedo|normal key=value ...")
	quit()

func _save(image: Image, path: String) -> void:
	var error := ResourceSaver.save(image, path)
	if error != OK:
		push_error("Could not save " + path)
		return
	print("OPENAIR_PACK ", path.get_file(), " ", image.get_width(), "x", image.get_height(), " format ", image.get_format(), " bytes ", image.get_data_size())

func _load(path: String) -> Image:
	var image := Image.load_from_file(path)
	if image == null or image.is_empty():
		push_error("Could not load " + path)
	return image

func _sky(options: Dictionary) -> void:
	var source := _load(options.input)
	source.convert(Image.FORMAT_RGBH)
	var width := source.get_width()
	var height := source.get_height()
	if width != 2 * height:
		push_error("The sky must be a 2:1 equirect")
		return
	var roll := posmod(int(options.get("roll", "0")), width)
	var rolled := Image.create_empty(width, height, false, Image.FORMAT_RGBH)
	rolled.blit_rect(source, Rect2i(0, 0, width - roll, height), Vector2i(roll, 0))
	if roll > 0:
		rolled.blit_rect(source, Rect2i(width - roll, 0, roll, height), Vector2i(0, 0))
	source = null
	rolled.generate_mipmaps()
	if rolled.compress(Image.COMPRESS_BPTC) != OK or rolled.get_format() != Image.FORMAT_BPTC_RGBFU:
		push_error("BC6H compression failed")
		return
	_save(rolled, options.output)

func _light(options: Dictionary) -> void:
	var image := _load(options.input)
	image.convert(Image.FORMAT_RGBH)
	image.generate_mipmaps()
	if image.compress(Image.COMPRESS_BPTC) != OK or image.get_format() != Image.FORMAT_BPTC_RGBFU:
		push_error("BC6H compression failed")
		return
	_save(image, options.output)

func _albedo(options: Dictionary) -> void:
	var image := _load(options.input)
	image.convert(Image.FORMAT_RGB8)
	image.generate_mipmaps()
	if image.compress(Image.COMPRESS_BPTC, Image.COMPRESS_SOURCE_SRGB) != OK or image.get_format() != Image.FORMAT_BPTC_RGBA:
		push_error("BC7 compression failed")
		return
	_save(image, options.output)

func _normal(options: Dictionary) -> void:
	var image := _load(options.input)
	image.convert(Image.FORMAT_RG8)
	image.generate_mipmaps(true)
	if image.compress(Image.COMPRESS_S3TC, Image.COMPRESS_SOURCE_NORMAL) != OK or image.get_format() != Image.FORMAT_RGTC_RG:
		push_error("BC5 compression failed")
		return
	_save(image, options.output)
