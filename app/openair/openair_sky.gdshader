shader_type sky;

uniform sampler2D panorama : filter_linear_mipmap, repeat_disable;
uniform sampler2D zenith_cap : filter_linear_mipmap, repeat_disable;
uniform float cap_tan = 0.57735;
uniform vec2 cap_fade = vec2(0.8829, 0.9063);
uniform vec3 sky_gain = vec3(1.0);
uniform mat3 world_to_room = mat3(1.0);

void sky() {
	vec3 d = normalize(world_to_room * EYEDIR);
	vec2 uv = vec2(atan(d.x, -d.z) / (2.0 * PI) + 0.5, acos(clamp(d.y, -1.0, 1.0)) / PI);
	vec2 dx = dFdx(uv);
	vec2 dy = dFdy(uv);
	dx.x -= round(dx.x);
	dy.x -= round(dy.x);
	float cap = smoothstep(cap_fade.x, cap_fade.y, d.y);
	vec3 color = vec3(0.0);
	if (cap < 1.0) {
		color = textureGrad(panorama, uv, dx, dy).rgb * (1.0 - cap);
	}
	if (cap > 0.0) {
		vec2 cap_uv = d.xz / (max(d.y, 0.1) * cap_tan) * 0.5 + 0.5;
		color += textureGrad(zenith_cap, cap_uv, dFdx(cap_uv), dFdy(cap_uv)).rgb * cap;
	}
	COLOR = color * sky_gain;
}
