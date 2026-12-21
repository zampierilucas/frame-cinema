shader_type spatial;
render_mode unshaded, fog_disabled, cull_disabled;

uniform vec3 glow = vec3(1.0, 0.5, 0.2);
uniform vec3 candle = vec3(0.0);
uniform float falloff = 60.0;

varying vec3 room_pos;

void vertex() {
	room_pos = VERTEX;
}

void fragment() {
	vec3 d = room_pos - candle;
	ALBEDO = glow * (0.35 + 0.65 * exp(-dot(d, d) * falloff));
}
