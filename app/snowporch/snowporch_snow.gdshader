shader_type spatial;
render_mode unshaded, fog_disabled;
#include "snowporch_common.gdshaderinc"
#include "snowporch_surface.gdshaderinc"

uniform sampler2D albedo_map : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_map : filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D lighting : filter_linear_mipmap, repeat_disable;
uniform vec3 eye = vec3(0.0, 1.65, 0.0);
uniform vec2 far_blend = vec2(55.0, 105.0);
uniform float relief = 0.5;

varying vec3 room_pos;
varying vec3 room_normal;

void vertex() {
	room_pos = VERTEX;
	room_normal = NORMAL;
}

void fragment() {
	vec2 uv_dx = dFdx(UV);
	vec2 uv_dy = dFdy(UV);
	vec2 light_dx = dFdx(UV2);
	vec2 light_dy = dFdy(UV2);
	vec3 pos_dx = dFdx(room_pos);
	vec3 pos_dy = dFdy(room_pos);
	vec2 uv = pano_uv(normalize(room_pos - eye));
	vec2 dx = dFdx(uv);
	vec2 dy = dFdy(uv);
	dx.x -= round(dx.x);
	dy.x -= round(dy.x);
	float far = smoothstep(far_blend.x, far_blend.y, length(room_pos.xz));
	vec3 color = vec3(0.0);
	vec3 albedo = vec3(0.0);
	vec3 n = vec3(0.0, 1.0, 0.0);
	if (far < 1.0) {
		vec3 g = normalize(room_normal);
		albedo = textureGrad(albedo_map, UV, uv_dx, uv_dy).rgb;
		n = detail_normal(normal_map, UV, uv_dx, uv_dy, pos_dx, pos_dy, g);
		vec3 light = textureGrad(lighting, UV2, light_dx, light_dy).rgb;
		light *= mix(1.0, clamp((0.6 + 0.4 * n.y) / (0.6 + 0.4 * g.y), 0.6, 1.5), relief);
		color = albedo * light * (1.0 - far);
	}
	if (far > 0.0) {
		color += textureGrad(panorama, uv, dx, dy).rgb * far;
	}
	color *= brightness;
	if (movie_on && far < 1.0) {
		color += albedo * movie_light(room_pos, n) * (1.0 - far);
	}
	ALBEDO = color;
}
