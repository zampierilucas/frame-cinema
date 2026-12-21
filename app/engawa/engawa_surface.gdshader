shader_type spatial;
render_mode unshaded, fog_disabled;
#include "engawa_common.gdshaderinc"

uniform sampler2D albedo_map : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_map : filter_linear_mipmap_anisotropic, repeat_enable;

void vertex() {
	room_pos = VERTEX;
	room_normal = NORMAL;
}

void fragment() {
	vec3 albedo = look(texture(albedo_map, UV).rgb);
	vec3 g = normalize(room_normal) * (FRONT_FACING ? 1.0 : -1.0);
	vec3 n = detail_normal(g, UV, texture(normal_map, UV).rg * 2.0 - 1.0);
	vec3 color = albedo * baked_light(n, g, UV2);
	if (movie_on) {
		color += albedo * movie_light(n);
	}
	ALBEDO = color;
}
