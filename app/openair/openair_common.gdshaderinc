uniform vec3 baked_strength = vec3(1.0);
uniform bool movie_on = false;
uniform float spill_gain = 0.6;
uniform float screen_z = -4.5;
uniform vec3 movie_source = vec3(0.0, 1.65, -3.25);
uniform vec3 movie_left = vec3(0.0);
uniform vec3 movie_right = vec3(0.0);
uniform vec3 movie_top = vec3(0.0);
uniform float movie_side = 0.2;
uniform float movie_reach = 0.0001;

vec3 movie_light(vec3 pos, vec3 n) {
	mediump vec3 to_source = movie_source - pos;
	mediump float d2 = dot(to_source, to_source);
	mediump float wrapped = clamp(dot(n, to_source) * inversesqrt(d2) * 0.74 + 0.26, 0.0, 1.0);
	mediump float reach = max(1.0 - d2 * d2 * movie_reach, 0.0);
	mediump float lit = (wrapped / (0.8 + 0.25 * d2) + 0.006) * reach * reach
		* clamp((pos.z - screen_z + 0.25) * 1.667, 0.0, 1.0) * spill_gain;
	mediump vec3 side = mix(movie_left, movie_right, clamp(pos.x * movie_side + 0.5, 0.0, 1.0));
	return mix(side, movie_top, clamp(pos.y * 0.5 - 1.2, 0.0, 1.0)) * lit;
}

vec3 derivative_normal(vec3 pos, vec3 geometric, vec2 uv, vec2 nm) {
	vec3 local = vec3(nm, sqrt(max(1.0 - dot(nm, nm), 0.0)));
	vec3 dp1 = dFdx(pos);
	vec3 dp2 = dFdy(pos);
	vec2 duv1 = dFdx(uv);
	vec2 duv2 = dFdy(uv);
	vec3 dp2perp = cross(dp2, geometric);
	vec3 dp1perp = cross(geometric, dp1);
	vec3 t = dp2perp * duv1.x + dp1perp * duv2.x;
	vec3 b = dp2perp * duv1.y + dp1perp * duv2.y;
	float scale = inversesqrt(max(max(dot(t, t), dot(b, b)), 1e-20));
	return normalize(t * scale * local.x - b * scale * local.y + geometric * local.z);
}
