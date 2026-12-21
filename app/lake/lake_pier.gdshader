shader_type spatial;
render_mode unshaded, fog_disabled;

uniform sampler2D albedo_map : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_map : filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D lighting : filter_linear_mipmap, repeat_disable;
uniform vec3 baked_strength = vec3(1.0);
uniform float relief = 0.7;
uniform bool movie_on = false;
uniform float spill_gain = 0.6;
uniform float screen_z = -4.5;
uniform vec3 movie_source = vec3(0.0, 1.65, -3.25);
uniform vec3 movie_left = vec3(0.0);
uniform vec3 movie_right = vec3(0.0);
uniform vec3 movie_top = vec3(0.0);
uniform float movie_side = 0.2;

varying vec3 room_pos;
varying vec3 room_normal;

void vertex() {
	room_pos = VERTEX;
	room_normal = NORMAL;
}

void fragment() {
	vec3 albedo = texture(albedo_map, UV).rgb;
	vec2 nm = texture(normal_map, UV).rg * 2.0 - 1.0;
	vec3 local = vec3(nm, sqrt(max(1.0 - dot(nm, nm), 0.0)));
	vec3 g = normalize(room_normal) * (FRONT_FACING ? 1.0 : -1.0);
	vec3 dp1 = dFdx(room_pos);
	vec3 dp2 = dFdy(room_pos);
	vec2 duv1 = dFdx(UV);
	vec2 duv2 = dFdy(UV);
	vec3 dp2perp = cross(dp2, g);
	vec3 dp1perp = cross(g, dp1);
	vec3 t = dp2perp * duv1.x + dp1perp * duv2.x;
	vec3 b = dp2perp * duv1.y + dp1perp * duv2.y;
	float scale = inversesqrt(max(max(dot(t, t), dot(b, b)), 1e-20));
	vec3 n = normalize(t * scale * local.x - b * scale * local.y + g * local.z);
	vec3 light = texture(lighting, UV2).rgb;
	light *= mix(1.0, clamp((0.6 + 0.4 * n.y) / (0.6 + 0.4 * g.y), 0.6, 1.5), relief);
	vec3 color = albedo * light * baked_strength;
	if (movie_on) {
		mediump vec3 to_source = movie_source - room_pos;
		mediump float d2 = dot(to_source, to_source);
		mediump float wrapped = clamp(dot(n, to_source) * inversesqrt(d2) * 0.74 + 0.26, 0.0, 1.0);
		mediump float reach = d2 * d2 * 0.000316;
		reach = max(1.0 - reach, 0.0);
		mediump float lit = (wrapped / (0.8 + 0.25 * d2) + 0.006) * reach * reach
			* clamp((room_pos.z - screen_z + 0.25) * 1.667, 0.0, 1.0) * spill_gain;
		mediump vec3 side = mix(movie_left, movie_right, clamp(room_pos.x * movie_side + 0.5, 0.0, 1.0));
		color += albedo * mix(side, movie_top, clamp(room_pos.y * 0.5 - 1.2, 0.0, 1.0)) * lit;
	}
	ALBEDO = color;
}
