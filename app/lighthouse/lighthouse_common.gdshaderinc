uniform sampler2D panorama : filter_linear_mipmap, repeat_disable;
uniform sampler2D zenith_cap : filter_linear_mipmap, repeat_disable;
uniform float cap_tan = 0.57735;
uniform vec2 cap_fade = vec2(0.8829, 0.9063);
uniform float water_f0 = 0.02;
uniform vec3 water_body = vec3(0.0);
uniform float reflection_blur = 8.0;
uniform float reflection_clamp = 4.0;
uniform vec3 moon_dir = vec3(0.0, 0.29, -0.96);
uniform vec3 moon_irradiance = vec3(0.0);
uniform float glitter_sigma2 = 0.006;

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

vec3 panorama_soft(vec3 direction) {
	vec2 uv = pano_uv(normalize(direction));
	vec2 dx = dFdx(uv);
	vec2 dy = dFdy(uv);
	dx.x -= round(dx.x);
	dy.x -= round(dy.x);
	uv.y = min(uv.y, 0.4999);
	return min(textureGrad(panorama, uv, dx * reflection_blur, dy * reflection_blur).rgb, vec3(reflection_clamp));
}

float water_fresnel(float cos_incidence) {
	float k = 1.0 - clamp(cos_incidence, 0.0, 1.0);
	float k2 = k * k;
	return water_f0 + (1.0 - water_f0) * k2 * k2 * k;
}

vec3 moon_glitter(vec3 to_eye, vec3 n) {
	vec3 h = normalize(to_eye + moon_dir);
	float c = max(dot(h, n), 1e-3);
	float c2 = c * c;
	float tan2 = (1.0 - c2) / c2;
	float p = exp(-tan2 / glitter_sigma2) / (PI * glitter_sigma2);
	return moon_irradiance * (water_fresnel(dot(to_eye, h)) * p / (4.0 * max(dot(to_eye, n), 0.02) * c2 * c2));
}
