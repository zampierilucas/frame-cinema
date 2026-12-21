extends SceneTree

func _initialize() -> void:
	var source := OS.get_environment("SCREENING_BAKE")
	var destination := OS.get_environment("SCREENING_DEST")
	assert(not source.is_empty() and not destination.is_empty())
	var metadata: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(source.path_join("screening.json")))
	var total := 0
	for part in metadata.parts:
		for kind in ["lighting", "screen"]:
			var name: String = str(part.name) + "-" + kind
			var image := Image.load_from_file(source.path_join(name + ".exr"))
			assert(image != null and not image.is_empty(), name)
			image.convert(Image.FORMAT_RGBH)
			image.generate_mipmaps()
			assert(image.compress(Image.COMPRESS_BPTC) == OK, name)
			assert(ResourceSaver.save(image, destination.path_join(name + ".res")) == OK, name)
			total += image.get_data_size()
			print("SCREENING_TEXTURE ", name, " ", image.get_width(), "x", image.get_height(), " ", image.get_data_size(), " BC6H")
	for layer in metadata.layers:
		var name := str(layer.name)
		var size := int(layer.size)
		var albedo := Image.create_from_data(size, size, false, Image.FORMAT_RGBA8, FileAccess.get_file_as_bytes(source.path_join("layers/" + name + "-albedo.rgba8")))
		albedo.generate_mipmaps()
		assert(albedo.compress(Image.COMPRESS_BPTC, Image.COMPRESS_SOURCE_SRGB) == OK, name)
		assert(ResourceSaver.save(albedo, destination.path_join("layer-" + name + "-albedo.res")) == OK, name)
		total += albedo.get_data_size()
		print("SCREENING_TEXTURE layer-", name, "-albedo ", size, "x", size, " ", albedo.get_data_size(), " BC7")
		var normal := Image.create_from_data(size, size, false, Image.FORMAT_RG8, FileAccess.get_file_as_bytes(source.path_join("layers/" + name + "-normal.rg8")))
		normal.generate_mipmaps()
		assert(normal.compress(Image.COMPRESS_S3TC, Image.COMPRESS_SOURCE_GENERIC) == OK, name)
		assert(ResourceSaver.save(normal, destination.path_join("layer-" + name + "-normal.res")) == OK, name)
		total += normal.get_data_size()
		print("SCREENING_TEXTURE layer-", name, "-normal ", size, "x", size, " ", normal.get_data_size(), " format ", normal.get_format())
	print("SCREENING_TEXTURE_TOTAL ", total)
	quit()
