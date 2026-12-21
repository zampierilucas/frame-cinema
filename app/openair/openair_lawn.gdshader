shader_type spatial;
render_mode unshaded, fog_disabled;
#include "openair_common.gdshaderinc"

uniform sampler2D albedo_map : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_map : filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D lighting : filter_linear_mipmap, repeat_disable;
uniform vec3 albedo_tint = vec3(1.0);
uniform float tile = 2.0;
uniform float extent = 27.0;
uniform float relief = 0.7;
uniform vec3 key_direction = vec3(0.0, 1.0, 0.0);
uniform float key_share = 0.5;

varying vec3 room_pos;

void vertex() {
	room_pos = VERTEX;
}

void fragment() {
	vec2 uv = room_pos.xz / tile;
	vec3 albedo = texture(albedo_map, uv).rgb * albedo_tint;
	vec2 nm = texture(normal_map, uv).rg * 2.0 - 1.0;
	vec3 n = normalize(vec3(nm.x, sqrt(max(1.0 - dot(nm, nm), 0.0)), -nm.y));
	vec3 light = texture(lighting, (room_pos.xz + extent) / (2.0 * extent)).rgb;
	float key = max(dot(n, key_direction), 0.0) / max(key_direction.y, 0.05);
	light *= mix(1.0, clamp(mix(n.y, key, key_share), 0.5, 1.6), relief);
	vec3 color = albedo * light * baked_strength;
	if (movie_on) {
		color += albedo * movie_light(room_pos, n);
	}
	ALBEDO = color;
}
