shader_type spatial;
render_mode unshaded, fog_disabled;
#include "namaqualand_night.gdshaderinc"

uniform sampler2D radiance : filter_linear_mipmap, repeat_disable;
uniform sampler2D near_radiance : filter_linear_mipmap, repeat_disable;
uniform vec3 sand_tint = vec3(1.28, 1.08, 0.82);
uniform vec3 distant_sand = vec3(0.154, 0.114, 0.115);
uniform vec3 haze_colour = vec3(0.0);
uniform float haze_density = 0.0032;
varying vec3 room_position;
varying vec3 far_colour;
varying float far_weight;
varying float haze;
varying vec3 room_normal;

void vertex() {
	room_position = VERTEX;
	float radius = length(VERTEX.xz);
	far_weight = smoothstep(28.0, 60.0, radius);
	haze = 1.0 - exp(-max(0.0, radius - 20.0) * haze_density);
	room_normal = NORMAL;
	far_colour = night_light(distant_sand * sand_tint, room_normal);
}

void fragment() {
	vec2 p = room_position.xz;
	vec3 base = texture(radiance, UV).rgb;
	float extent = max(abs(p.x), abs(p.y));
	float handover = smoothstep(12.0, 28.0, extent);
	if (handover < 1.0) {
		float edge_lod = max(3.5, log2(max(1.0, (extent - 12.0) * 72.0)));
		base = mix(textureLod(near_radiance, clamp(p / 24.0 + vec2(0.5), vec2(0.001), vec2(0.999)), edge_lod).rgb, base, handover);
	}
	vec3 colour = mix(night_light(base * sand_tint, room_normal), far_colour, far_weight);
	ALBEDO = mix(colour, haze_colour, haze) * baked_strength;
}
