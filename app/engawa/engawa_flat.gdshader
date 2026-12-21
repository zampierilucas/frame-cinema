shader_type spatial;
render_mode unshaded, fog_disabled;
#include "engawa_common.gdshaderinc"

uniform vec3 color = vec3(0.6);

void vertex() {
	room_pos = VERTEX;
	room_normal = NORMAL;
}

void fragment() {
	vec3 g = normalize(room_normal) * (FRONT_FACING ? 1.0 : -1.0);
	vec3 result = color * baked_light(g, g, UV2);
	if (movie_on) {
		result += color * movie_light(g);
	}
	ALBEDO = result;
}
