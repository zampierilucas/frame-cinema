shader_type spatial;
render_mode unshaded, fog_disabled;

uniform vec3 baked_strength = vec3(1.0);
uniform float leaf_scale = 1.6;
uniform float leaf_contrast = 0.45;

varying vec3 room_pos;
varying vec3 radiance;

void vertex() {
	room_pos = VERTEX;
	radiance = vec3(UV, UV2.x);
}

float hash(vec3 p) {
	p = fract(p * 0.3183099 + 0.1);
	p *= 17.0;
	return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
}

float value_noise(vec3 x) {
	vec3 i = floor(x);
	vec3 f = fract(x);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(mix(hash(i), hash(i + vec3(1, 0, 0)), f.x), mix(hash(i + vec3(0, 1, 0)), hash(i + vec3(1, 1, 0)), f.x), f.y),
		mix(mix(hash(i + vec3(0, 0, 1)), hash(i + vec3(1, 0, 1)), f.x), mix(hash(i + vec3(0, 1, 1)), hash(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}

void fragment() {
	float leaves = value_noise(room_pos * leaf_scale) * 0.65 + value_noise(room_pos * leaf_scale * 3.1) * 0.35;
	ALBEDO = radiance * baked_strength * (1.0 + leaf_contrast * (leaves * 2.0 - 1.0));
}
