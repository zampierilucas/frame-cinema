shader_type spatial;
render_mode unshaded, fog_disabled;
#include "openair_common.gdshaderinc"

uniform sampler2D albedo_map : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_map : filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D lighting : filter_linear_mipmap, repeat_disable;
uniform vec3 albedo_tint = vec3(1.0);
uniform float relief = 0.6;

varying vec3 room_pos;
varying vec3 room_normal;

void vertex() {
	room_pos = VERTEX;
	room_normal = NORMAL;
}

void fragment() {
	vec3 albedo = texture(albedo_map, UV).rgb * albedo_tint;
	vec3 g = normalize(room_normal);
	vec3 n = derivative_normal(room_pos, g, UV, texture(normal_map, UV).rg * 2.0 - 1.0);
	vec3 light = texture(lighting, UV2).rgb;
	light *= mix(1.0, clamp((0.6 + 0.4 * n.y) / (0.6 + 0.4 * g.y), 0.6, 1.5), relief);
	vec3 color = albedo * light * baked_strength;
	if (movie_on) {
		color += albedo * movie_light(room_pos, n);
	}
	ALBEDO = color;
}
