extends SceneTree
# prepare_ground.py mip chains -> BC7 (BPTC_RGBA) Godot image resources.
# GROUND_LIST: input.rgba8|output.res|size;input.rgb8|output.res|size
func _initialize() -> void:
	for entry in OS.get_environment("GROUND_LIST").split(";"):
		var parts := entry.split("|")
		var format := Image.FORMAT_RGBA8 if parts[0].ends_with(".rgba8") else Image.FORMAT_RGB8
		var image := Image.create_from_data(int(parts[2]), int(parts[2]), true, format, FileAccess.get_file_as_bytes(parts[0]))
		var err := image.compress(Image.COMPRESS_BPTC)
		print("PACK ", parts[1], " fmt ", image.get_format(), " mips ", image.get_mipmap_count(), " compress ", err, " save ", ResourceSaver.save(image, parts[1]))
	quit()
