extends SceneTree
# Raw RGB float32 -> BC6H (BPTC_RGBFU) Godot image resource with mipmaps.
# PACK_LIST: input.raw|output.res|width|height
func _initialize() -> void:
	for entry in OS.get_environment("PACK_LIST").split(";"):
		var parts := entry.split("|")
		var image := Image.create_from_data(int(parts[2]), int(parts[3]), false, Image.FORMAT_RGBF, FileAccess.get_file_as_bytes(parts[0]))
		image.convert(Image.FORMAT_RGBH)
		image.generate_mipmaps()
		var err := image.compress(Image.COMPRESS_BPTC)
		print("PACK ", parts[1], " fmt ", image.get_format(), " compress ", err, " save ", ResourceSaver.save(image, parts[1]))
	quit()
