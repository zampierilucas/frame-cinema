uniform float baked_strength = 1.0;
uniform vec3 night_tint = vec3(1.0);
uniform float night_scale = 1.0;
uniform float night_reference = 0.13;
uniform float night_gamma = 1.0;
uniform float night_saturation = 1.0;
uniform float night_dome = 0.0;
uniform vec3 glow_direction = vec3(0.0, 1.0, 0.0);
uniform float glow_weight = 0.0;
const vec3 NIGHT_LUMA = vec3(0.2126, 0.7152, 0.0722);

vec3 night_light(vec3 baked, vec3 n) {
	float luma = max(dot(baked, NIGHT_LUMA), 1e-6);
	vec3 colour = mix(vec3(1.0), baked / luma, night_saturation);
	float sky = 1.0 - night_dome + night_dome * (0.5 + 0.5 * n.y);
	float glow = 1.0 - glow_weight + glow_weight * max(0.0, dot(n, glow_direction)) / max(0.05, glow_direction.y);
	return colour * night_tint * (night_scale * night_reference * pow(luma / night_reference, night_gamma) * sky * glow);
}
