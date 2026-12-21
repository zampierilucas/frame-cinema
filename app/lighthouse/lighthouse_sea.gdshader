shader_type spatial;
render_mode unshaded, fog_disabled;
#include "lighthouse_common.gdshaderinc"

uniform vec3 sky_gain = vec3(1.0);
uniform float swell_slope = 0.015;
uniform vec2 swell_range = vec2(120.0, 400.0);

varying vec3 v_room;
varying vec3 v_eye;

void vertex() {
	v_room = VERTEX;
	vec3 eye_world = (INV_VIEW_MATRIX * vec4(EYE_OFFSET, 1.0)).xyz;
	v_eye = transpose(mat3(MODEL_MATRIX)) * (eye_world - MODEL_MATRIX[3].xyz) - VERTEX;
}

vec2 wave(vec2 p, vec2 dpx, vec2 dpy, vec2 direction, float length_m, float speed) {
	float k = 2.0 * PI / length_m;
	float spread = k * (abs(dot(direction, dpx)) + abs(dot(direction, dpy)));
	float keep = 1.0 - smoothstep(0.5, 1.4, spread);
	return direction * (cos(k * dot(direction, p) - k * speed * TIME) * keep);
}

void fragment() {
	vec3 to_eye = normalize(v_eye);
	vec2 dpx = dFdx(v_room.xz);
	vec2 dpy = dFdy(v_room.xz);
	float far = smoothstep(swell_range.x, swell_range.y, length(v_room.xz));
	vec2 slope = wave(v_room.xz, dpx, dpy, vec2(0.8, -0.6), 47.0, 0.9);
	slope += wave(v_room.xz, dpx, dpy, vec2(0.28, -0.96), 71.0, 1.1) * 0.7;
	vec3 n = normalize(vec3(-slope.x * swell_slope * far, 1.0, -slope.y * swell_slope * far));
	vec3 r = reflect(-to_eye, n);
	r.y = max(r.y, 1e-4);
	float f = water_fresnel(dot(to_eye, n));
	ALBEDO = (panorama_soft(r) * f + water_body * (1.0 - f) + moon_glitter(to_eye, n)) * sky_gain;
}
