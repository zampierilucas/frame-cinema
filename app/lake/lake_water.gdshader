shader_type spatial;
render_mode unshaded, fog_disabled;
#include "lake_common.gdshaderinc"

uniform vec3 sky_gain = vec3(1.0);
uniform vec3 pier_min = vec3(-1.1, -0.25, -1.1);
uniform vec3 pier_max = vec3(1.1, 0.45, 31.0);
uniform float deck_bottom = 0.3;
uniform vec3 pier_color = vec3(0.004);
uniform float under_deck = 0.3;
uniform float ripple_slope = 0.003;
uniform vec2 ripple_range = vec2(60.0, 140.0);
uniform vec2 ripple_clear = vec2(0.57, 0.82);
uniform bool field_on = false;
uniform sampler2D field : hint_default_black, filter_linear, repeat_disable;
uniform vec2 field_size = vec2(8.57, 6.73);
uniform vec2 picture_half = vec2(2.1, 1.18125);
uniform vec2 screen_center = vec2(0.0, 2.1);
uniform float screen_z = -4.5;
uniform float field_gain = 0.0;
uniform float screen_gain = 1.0;
uniform float halo_gain = 0.5;
uniform float halo_k = 5.0;
uniform vec3 edge_top = vec3(0.0);
uniform vec3 edge_right = vec3(0.0);
uniform vec3 edge_bottom = vec3(0.0);
uniform vec3 edge_left = vec3(0.0);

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
	vec3 n = vec3(0.0, 1.0, 0.0);
	vec2 flat_dir = normalize(v_room.xz + vec2(0.0, 1e-4));
	float far = smoothstep(ripple_range.x, ripple_range.y, length(v_room.xz))
		* (1.0 - smoothstep(ripple_clear.x, ripple_clear.y, -flat_dir.y));
	vec2 dpx = dFdx(v_room.xz);
	vec2 dpy = dFdy(v_room.xz);
	if (far > 0.0) {
		vec2 slope = wave(v_room.xz, dpx, dpy, vec2(0.6, 0.8), 9.0, 0.35);
		slope += wave(v_room.xz, dpx, dpy, vec2(-0.8, 0.6), 14.0, 0.45) * 0.7;
		slope += wave(v_room.xz, dpx, dpy, vec2(0.96, -0.28), 23.0, 0.6) * 0.5;
		n = normalize(vec3(-slope.x, 1.0 / (ripple_slope * far), -slope.y));
	}
	vec3 r = reflect(-to_eye, n);
	r.y = max(r.y, 1e-4);
	float f = water_fresnel(dot(to_eye, n));
	vec3 seen = shore_over(r, panorama_radiance(r));
	vec3 rs = mix(vec3(1e-5), r, step(vec3(1e-5), abs(r)));
	vec3 t0 = (pier_min - v_room) / rs;
	vec3 t1 = (pier_max - v_room) / rs;
	vec3 near_t = min(t0, t1);
	vec3 far_t = max(t0, t1);
	float t_in = max(max(near_t.x, near_t.y), max(near_t.z, 0.0));
	float t_out = min(min(far_t.x, far_t.y), far_t.z);
	float inside = t_out - t_in;
	float hit = clamp(inside / max(fwidth(inside), 1e-4), 0.0, 1.0);
	float slab = step(deck_bottom, v_room.y + r.y * t_out);
	seen = mix(seen, pier_color, hit * mix(under_deck, 1.0, slab));
	vec3 color = (seen * f + water_body * (1.0 - f)) * sky_gain;
	if (field_on) {
		float th = (screen_z - v_room.z) / min(r.z, -1e-4);
		vec2 hit_xy = v_room.xy + r.xy * th - screen_center;
		vec3 c = textureLod(field, vec2(hit_xy.x, -hit_xy.y) / field_size + 0.5, 0.0).rgb;
		vec2 in_film = picture_half - abs(hit_xy);
		vec2 across = clamp(hit_xy / picture_half, -1.0, 1.0) * 0.5 + 0.5;
		vec3 picture = 0.5 * (mix(edge_left, edge_right, across.x) + mix(edge_bottom, edge_top, across.y));
		vec2 outside = max(-in_film, vec2(0.0));
		float inside_film = smoothstep(-0.05, 0.05, min(in_film.x, in_film.y));
		vec3 glow = mix(c * halo_gain * exp(-dot(outside, outside) * halo_k), picture * screen_gain, inside_film);
		color += glow * f * field_gain * step(r.z, -1e-3);
	}
	ALBEDO = color;
}
