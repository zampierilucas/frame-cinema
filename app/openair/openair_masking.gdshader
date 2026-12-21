shader_type spatial;
render_mode unshaded, fog_disabled;
#include "openair_common.gdshaderinc"

uniform vec3 facing_light = vec3(0.1);

varying vec3 room_pos;

void vertex() {
	room_pos = VERTEX;
}

void fragment() {
	vec3 color = COLOR.rgb * facing_light * baked_strength;
	if (movie_on) {
		color += COLOR.rgb * movie_light(room_pos, vec3(0.0, 0.0, 1.0));
	}
	ALBEDO = color;
}
