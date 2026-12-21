extends SceneTree

# usage: godot --headless --path app --script pack_snowporch.gd -- <mode> key=value ...
#   hdr input=<raw float32 RGB> width=<w> height=<h> output=<res>   BC6H with mipmaps (sky, cap, lightmaps)
#   albedo input=<png> output=<res>                                    BC7 sRGB with mipmaps
#   normal input=<png> output=<res>                                    BC5 (RG) with normal-map mipmaps

func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var options := {}
	for arg in args.slice(1):
		var pair := arg.split("=", true, 1)
		options[pair[0]] = pair[1] if pair.size() > 1 else ""
	match args[0] if args.size() > 0 else "":
		"hdr":
			_hdr(options)
		"albedo":
			_albedo(options)
		"normal":
			_normal(options)
		_:
			push_error("usage: pack_snowporch.gd -- hdr|albedo|normal key=value ...")
	quit()

func _save(image: Image, path: String) -> void:
	var err := ResourceSaver.save(image, path)
	if err != OK:
		push_error("save failed: " + path)
		return
	print("SNOWPORCH_PACK ", path.get_file(), " ", image.get_width(), "x", image.get_height(), " format ", image.get_format(), " bytes ", image.get_data_size())

func _hdr(options: Dictionary) -> void:
	var width := int(options.width)
	var height := int(options.height)
	var data := FileAccess.get_file_as_bytes(options.input)
	if data.size() != width * height * 12:
		push_error("raw size mismatch: " + options.input)
		return
	var image := Image.create_from_data(width, height, false, Image.FORMAT_RGBF, data)
	image.convert(Image.FORMAT_RGBH)
	image.generate_mipmaps()
	if image.compress(Image.COMPRESS_BPTC) != OK:
		push_error("BC6H compression failed: " + options.input)
		return
	_save(image, options.output)

func _albedo(options: Dictionary) -> void:
	var image := Image.load_from_file(options.input)
	image.convert(Image.FORMAT_RGB8)
	image.generate_mipmaps()
	if image.compress(Image.COMPRESS_BPTC, Image.COMPRESS_SOURCE_SRGB) != OK:
		push_error("BC7 compression failed: " + options.input)
		return
	_save(image, options.output)

func _normal(options: Dictionary) -> void:
	var image := Image.load_from_file(options.input)
	image.convert(Image.FORMAT_RG8)
	image.generate_mipmaps(true)
	if image.compress(Image.COMPRESS_S3TC, Image.COMPRESS_SOURCE_NORMAL) != OK or image.get_format() != Image.FORMAT_RGTC_RG:
		push_error("BC5 compression failed: " + options.input)
		return
	_save(image, options.output)
