shader_type spatial;
render_mode specular_disabled, ambient_light_disabled, fog_disabled;
#include "namaqualand_night.gdshaderinc"

uniform sampler2D radiance : filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D reflectance : filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D surface_normal : filter_linear_mipmap_anisotropic, repeat_disable;
uniform float detail_ratio = 1.0;
uniform vec3 radiance_tint = vec3(1.0);
uniform mat3 source_normal_basis;
uniform bool normal_map = true;
varying vec3 room_normal;

void vertex() {
	room_normal = NORMAL;
}

void fragment() {
	vec3 n = normalize(normal_map ? source_normal_basis * (texture(surface_normal, UV).rgb * 2.0 - vec3(1.0)) : room_normal);
	NORMAL = normalize((VIEW_MATRIX * MODEL_MATRIX * vec4(n, 0.0)).xyz);
	vec3 albedo = texture(reflectance, UV).rgb;
	vec3 baked = texture(radiance, UV).rgb * radiance_tint;
	if (detail_ratio > 1.01) {
		vec2 scan_size = vec2(textureSize(reflectance, 0));
		vec2 dx = dFdx(UV) * scan_size;
		vec2 dy = dFdy(UV) * scan_size;
		float lod = max(0.0, 0.5 * log2(max(dot(dx, dx), dot(dy, dy))));
		vec3 soft = textureLod(reflectance, UV, lod + log2(detail_ratio)).rgb;
		baked *= clamp((albedo + 0.03) / (soft + 0.03), vec3(0.55), vec3(1.7));
	}
	ALBEDO = albedo;
	EMISSION = night_light(baked, n) * baked_strength;
	ROUGHNESS = 1.0;
}
