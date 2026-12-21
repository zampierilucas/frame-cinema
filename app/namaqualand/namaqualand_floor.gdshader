shader_type spatial;
render_mode specular_disabled, ambient_light_disabled, fog_disabled;
#include "namaqualand_night.gdshaderinc"

uniform sampler2D radiance : filter_linear_mipmap, repeat_disable;
uniform sampler2D mineral_grain : filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D ripple_detail : filter_linear_mipmap_anisotropic, repeat_enable;
uniform vec3 sand_albedo = vec3(0.45, 0.36, 0.245);
uniform vec3 sand_tint = vec3(1.28, 1.08, 0.82);
uniform bool grain_enabled = true;
uniform bool ripple_enabled = true;
varying vec3 room_position;
varying vec3 room_normal;

void vertex() {
	room_position = VERTEX;
	room_normal = NORMAL;
}

void fragment() {
	vec2 p = room_position.xz;
	vec3 n = normalize(room_normal);
	float seat_distance = length(p);
	float nearby = 1.0 - smoothstep(6.0, 28.0, seat_distance);
	vec3 mineral = vec3(1.0);
	float modulation = 1.0;
	if (grain_enabled) {
		vec4 grain = texture(mineral_grain, p / 2.14);
		mineral = mix(vec3(1.0), clamp(grain.rgb * 2.0, vec3(0.5), vec3(1.7)), nearby * 0.6);
		modulation = 1.0 + (grain.a - 0.5) * (0.24 + 0.12 * nearby);
	}
	if (ripple_enabled) {
		vec2 ripple_uv = vec2(p.x * 0.94 - p.y * 0.342, p.x * 0.342 + p.y * 0.94) / 7.5 + vec2(0.317, 0.683);
		vec4 ripple = texture(ripple_detail, ripple_uv);
		float exposed = 0.48 + 0.52 * smoothstep(2.2, 8.0, seat_distance);
		vec2 slopes = (ripple.rg - vec2(0.5)) * 1.4 * exposed;
		n = normalize(n + vec3(slopes.x * 0.94 + slopes.y * 0.342, 0.0, slopes.y * 0.94 - slopes.x * 0.342));
		modulation *= mix(1.0, clamp(ripple.a / 0.57, 0.82, 1.18), 0.28 - 0.12 * nearby);
	}
	NORMAL = normalize((VIEW_MATRIX * MODEL_MATRIX * vec4(n, 0.0)).xyz);
	ALBEDO = sand_albedo * sand_tint * mineral;
	vec3 base = textureLod(radiance, UV, 3.5).rgb * sand_tint * mineral * modulation;
	EMISSION = night_light(base, n) * baked_strength;
	ROUGHNESS = 1.0;
}
