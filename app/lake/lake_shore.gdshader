shader_type spatial;
render_mode unshaded, cull_disabled, fog_disabled;

uniform vec3 sky_gain = vec3(1.0);

void fragment() {
	ALBEDO = vec3(UV.x, UV.y, UV2.x) * sky_gain;
}
