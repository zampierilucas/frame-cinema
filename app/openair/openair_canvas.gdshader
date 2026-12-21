shader_type spatial;
render_mode unshaded, fog_disabled;
#include "openair_common.gdshaderinc"

uniform sampler2D lighting : filter_linear_mipmap, repeat_disable;
uniform float stripes = 7.0;

const vec3 STRIPE_A[3] = vec3[3](vec3(0.034, 0.05, 0.11), vec3(0.03, 0.09, 0.085), vec3(0.16, 0.035, 0.03));
const vec3 STRIPE_B[3] = vec3[3](vec3(0.5, 0.46, 0.38), vec3(0.48, 0.47, 0.42), vec3(0.47, 0.42, 0.33));

varying vec3 room_pos;
varying vec3 room_normal;

void vertex() {
	room_pos = VERTEX;
	room_normal = NORMAL;
}

void fragment() {
	int palette = clamp(int(floor(UV.x)), 0, 2);
	float x = fract(UV.x) * stripes;
	float w = max(fwidth(x), 1e-4);
	float stripe = clamp((abs(fract(x) - 0.5) - 0.25) / w + 0.5, 0.0, 1.0);
	vec3 albedo = mix(STRIPE_A[palette], STRIPE_B[palette], stripe);
	vec3 color = albedo * texture(lighting, UV2).rgb * baked_strength;
	if (movie_on) {
		color += albedo * movie_light(room_pos, normalize(room_normal));
	}
	ALBEDO = color;
}
