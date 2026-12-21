extends SceneTree
func _initialize() -> void:
	var image := Image.load_from_file(OS.get_environment("SKY_SOURCE"))
	assert(image != null and image.get_width() == 2 * image.get_height())
	image.convert(Image.FORMAT_RGBAF)
	var width := image.get_width()
	var height := image.get_height()
	var shift := posmod(int(round(float(OS.get_environment("SKY_YAW")) / 360.0 * width)), width)
	if shift != 0:
		var rotated := Image.create_empty(width, height, false, Image.FORMAT_RGBAF)
		rotated.blit_rect(image, Rect2i(0, 0, width - shift, height), Vector2i(shift, 0))
		rotated.blit_rect(image, Rect2i(width - shift, 0, shift, height), Vector2i.ZERO)
		image = rotated
	image.convert(Image.FORMAT_RGBH)
	image.generate_mipmaps()
	var compressed := image.compress(Image.COMPRESS_BPTC)
	if compressed != OK or image.get_format() != Image.FORMAT_BPTC_RGBFU:
		push_error("BC6H compression failed")
		quit(1)
		return
	if ResourceSaver.save(image, OS.get_environment("SKY_OUTPUT")) != OK:
		push_error("Could not save the sky")
		quit(1)
		return
	var check: Image = image.duplicate()
	check.decompress()
	var poles := []
	for side in 2:
		var sum := Vector3.ZERO
		for offset in range(3, 6):
			var row := offset if side == 0 else check.get_height() - 1 - offset
			for x in check.get_width():
				var value := check.get_pixel(x, row)
				sum += Vector3(value.r, value.g, value.b)
		sum /= float(check.get_width() * 3)
		poles.append([sum.x, sum.y, sum.z])
	var file := FileAccess.open(OS.get_environment("SKY_POLES"), FileAccess.WRITE)
	file.store_string(JSON.stringify({"yaw_degrees": float(OS.get_environment("SKY_YAW")), "shift_pixels": shift, "width": width, "north_pole": poles[0], "south_pole": poles[1]}, "  "))
	file.close()
	print("SKY_PACKED ", width, "x", height, " shift ", shift)
	quit()
