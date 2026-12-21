shader_type spatial;
render_mode unshaded, fog_disabled;
#include "engawa_common.gdshaderinc"

uniform sampler2D albedo_map : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_map : filter_linear_mipmap_anisotropic, repeat_enable;
// Raked ridges: straight lines along x, concentric rings around each island (centre xz, radii; cos, sin, band).
uniform vec4 island_shape[8];
uniform vec4 island_frame[8];
uniform int island_count = 0;
uniform float rake_spacing = 0.075;
uniform float rake_slope = 0.7;
uniform float rake_shade = 0.22;
uniform float rake_start_z = -2.35;

void vertex() {
	room_pos = VERTEX;
	room_normal = NORMAL;
}

void fragment() {
	vec2 p = room_pos.xz;
	float distance_out = p.y;
	vec2 across = vec2(0.0, 1.0);
	float nearest = 1e6;
	for (int i = 0; i < island_count; i++) {
		vec4 shape = island_shape[i];
		vec4 frame = island_frame[i];
		vec2 d = p - shape.xy;
		vec2 q = vec2(d.x * frame.x + d.y * frame.y, d.y * frame.x - d.x * frame.y);
		float k = max(length(q / shape.zw), 1e-4);
		float out_dist = length(q) * (1.0 - 1.0 / k);
		if (out_dist < frame.z && out_dist < nearest) {
			nearest = out_dist;
			distance_out = out_dist;
			across = d * inversesqrt(max(dot(d, d), 1e-8));
		}
	}
	float phase = distance_out / rake_spacing;
	float fade = (1.0 - smoothstep(0.18, 0.42, fwidth(phase))) * (1.0 - smoothstep(rake_start_z - 0.05, rake_start_z, p.y));
	float wave = cos(6.2831853 * phase);
	float slope = -rake_slope * sin(6.2831853 * phase) * fade;
	vec3 albedo = look(texture(albedo_map, UV).rgb) * (1.0 + rake_shade * wave * fade);
	vec3 g = normalize(room_normal);
	vec3 n = detail_normal(g, UV, texture(normal_map, UV).rg * 2.0 - 1.0);
	n = normalize(n + vec3(-slope * across.x, 0.0, -slope * across.y));
	vec3 color = albedo * baked_light(n, g, UV2);
	if (movie_on) {
		color += albedo * movie_light(n);
	}
	ALBEDO = color;
}
