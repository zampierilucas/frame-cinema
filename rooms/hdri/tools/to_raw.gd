extends SceneTree
# An EXR or a Godot image resource -> raw RGB float32 at mip 0.
# RAW_LIST: input.exr|output.raw;input.res|output.raw
func _initialize() -> void:
	for entry in OS.get_environment("RAW_LIST").split(";"):
		var parts := entry.split("|")
		var image: Image = Image.load_from_file(parts[0]) if parts[0].ends_with(".exr") else load(parts[0]).duplicate()
		if image.is_compressed():
			image.decompress()
		image.clear_mipmaps()
		image.convert(Image.FORMAT_RGBF)
		var file := FileAccess.open(parts[1], FileAccess.WRITE)
		file.store_buffer(image.get_data())
		file.close()
		print("RAW ", parts[0], " ", image.get_width(), "x", image.get_height())
	quit()
