uniform sampler2D lighting : filter_linear_mipmap, repeat_disable;
uniform vec3 baked_strength = vec3(1.0);
uniform vec3 tint = vec3(1.0);
uniform float desaturate = 0.0;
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

vec3 look(vec3 albedo) {
	return mix(albedo, vec3(dot(albedo, vec3(0.2126, 0.7152, 0.0722))), desaturate) * tint;
}

vec3 detail_normal(vec3 g, vec2 uv, vec2 nm) {
	vec3 local = vec3(nm, sqrt(max(1.0 - dot(nm, nm), 0.0)));
	vec3 dp1 = dFdx(room_pos);
	vec3 dp2 = dFdy(room_pos);
	vec2 duv1 = dFdx(uv);
	vec2 duv2 = dFdy(uv);
	vec3 dp2perp = cross(dp2, g);
	vec3 dp1perp = cross(g, dp1);
	vec3 t = dp2perp * duv1.x + dp1perp * duv2.x;
	vec3 b = dp2perp * duv1.y + dp1perp * duv2.y;
	float scale = inversesqrt(max(max(dot(t, t), dot(b, b)), 1e-20));
	return normalize(t * scale * local.x - b * scale * local.y + g * local.z);
}

vec3 baked_light(vec3 n, vec3 g, vec2 uv2) {
	vec3 light = texture(lighting, uv2).rgb;
	return light * mix(1.0, clamp((0.6 + 0.4 * n.y) / (0.6 + 0.4 * g.y), 0.6, 1.5), relief) * baked_strength;
}

vec3 movie_light(vec3 n) {
	mediump vec3 to_source = movie_source - room_pos;
	mediump float d2 = dot(to_source, to_source);
	mediump float wrapped = clamp(dot(n, to_source) * inversesqrt(d2) * 0.74 + 0.26, 0.0, 1.0);
	mediump float reach = max(1.0 - d2 * d2 * 0.000316, 0.0);
	mediump float lit = (wrapped / (0.8 + 0.25 * d2) + 0.006) * reach * reach
		* clamp((room_pos.z - screen_z + 0.25) * 1.667, 0.0, 1.0) * spill_gain;
	mediump vec3 side = mix(movie_left, movie_right, clamp(room_pos.x * movie_side + 0.5, 0.0, 1.0));
	return mix(side, movie_top, clamp(room_pos.y * 0.5 - 1.2, 0.0, 1.0)) * lit;
}
