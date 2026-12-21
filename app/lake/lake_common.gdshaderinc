uniform sampler2D panorama : filter_linear_mipmap, repeat_disable;
uniform sampler2D zenith_cap : filter_linear_mipmap, repeat_disable;
uniform float cap_tan = 0.57735;
uniform vec2 cap_fade = vec2(0.8829, 0.9063);
uniform sampler2D shore_profile : filter_linear, repeat_enable;
uniform float water_f0 = 0.1;
uniform vec3 water_body = vec3(0.0);

vec2 pano_uv(vec3 direction) {
	return vec2(atan(direction.x, -direction.z) / (2.0 * PI) + 0.5, acos(clamp(direction.y, -1.0, 1.0)) / PI);
}

vec3 panorama_radiance(vec3 direction) {
	vec3 d = normalize(direction);
	vec2 uv = pano_uv(d);
	vec2 dx = dFdx(uv);
	vec2 dy = dFdy(uv);
	dx.x -= round(dx.x);
	dy.x -= round(dy.x);
	vec2 cap_uv = d.xz / (max(d.y, 0.1) * cap_tan) * 0.5 + 0.5;
	vec2 cap_dx = dFdx(cap_uv);
	vec2 cap_dy = dFdy(cap_uv);
	float cap = smoothstep(cap_fade.x, cap_fade.y, d.y);
	vec3 color = vec3(0.0);
	if (cap < 1.0) {
		color = textureGrad(panorama, uv, dx, dy).rgb * (1.0 - cap);
	}
	if (cap > 0.0) {
		color += textureGrad(zenith_cap, cap_uv, cap_dx, cap_dy).rgb * cap;
	}
	return color;
}

vec3 shore_over(vec3 r, vec3 seen) {
	float slope = r.y / max(length(r.xz), 1e-5);
	vec4 shore = texture(shore_profile, vec2(atan(r.x, -r.z) / (2.0 * PI) + 0.5, 0.5));
	float edge = fwidth(slope) + 1e-5;
	return mix(seen, shore.gba, smoothstep(-edge, edge, shore.r - slope));
}

float water_fresnel(float cos_incidence) {
	float k = 1.0 - clamp(cos_incidence, 0.0, 1.0);
	float k2 = k * k;
	return water_f0 + (1.0 - water_f0) * k2 * k2 * k;
}
