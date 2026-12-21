shader_type spatial;
render_mode unshaded, fog_disabled;
#include "openair_common.gdshaderinc"

uniform sampler2D lighting : filter_linear_mipmap, repeat_disable;
uniform vec3 albedo = vec3(0.028, 0.028, 0.03);

varying vec3 room_pos;
varying vec3 room_normal;

void vertex() {
	room_pos = VERTEX;
	room_normal = NORMAL;
}

void fragment() {
	vec3 color = albedo * texture(lighting, UV2).rgb * baked_strength;
	if (movie_on) {
		color += albedo * movie_light(room_pos, normalize(room_normal));
	}
	ALBEDO = color;
}
