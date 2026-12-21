shader_type spatial;
render_mode specular_disabled, ambient_light_disabled;

uniform sampler2D panorama : filter_linear_mipmap, repeat_disable;
uniform sampler2D ground_albedo : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D ground_normal : hint_normal, filter_linear_mipmap_anisotropic, repeat_enable;
uniform float brightness = 1.0;
uniform vec3 capture_point = vec3(0.0, 1.65, 0.0);
uniform float albedo_scale = 1.0;
uniform float ground_tile = 2.0;
uniform vec3 ground_inverse_mean = vec3(1.0);
uniform vec3 ground_radiance = vec3(0.0);
uniform vec2 ground_inner = vec2(1.0, 2.2);
uniform vec2 ground_fade = vec2(2.5, 6.0);
uniform float edge_wobble = 0.15;
uniform float height_blend = 0.3;
uniform float blend_width = 0.6;

varying vec3 room_position;
varying vec3 room_normal;

void vertex() {
	room_position = VERTEX;
	room_normal = NORMAL;
}

void fragment() {
	vec3 direction = normalize(room_position - capture_point);
	vec2 uv = vec2(atan(direction.x, -direction.z) / (2.0 * PI) + 0.5, acos(clamp(direction.y, -1.0, 1.0)) / PI);
	vec2 dx = dFdx(uv);
	vec2 dy = dFdy(uv);
	dx.x -= round(dx.x);
	dy.x -= round(dy.x);
	float angle = atan(room_position.z, room_position.x);
	float wobble = 0.55 * sin(3.0 * angle + 1.3) + 0.3 * sin(7.0 * angle + 4.1) + 0.15 * sin(13.0 * angle + 2.2);
	float reach = length(room_position.xz) * (1.0 - edge_wobble + edge_wobble * wobble);
	float fade = 1.0 - smoothstep(ground_fade.x, ground_fade.y, reach);
	vec3 normal = normalize(room_normal);
	vec2 tile = room_position.xz / ground_tile;
	vec2 tile_dx = dFdx(tile);
	vec2 tile_dy = dFdy(tile);
	float weight = 0.0;
	vec3 detail = vec3(1.0);
	if (fade > 0.0) {
		vec4 surface = textureGrad(ground_albedo, tile, tile_dx, tile_dy);
		vec3 bump = textureGrad(ground_normal, tile, tile_dx, tile_dy).xyz * 2.0 - 1.0;
		weight = clamp((fade - 0.5 + (surface.a - 0.5) * height_blend) / blend_width + 0.5, 0.0, 1.0);
		vec3 relief = normalize(normal * max(bump.z, 0.05) + vec3(bump.x, 0.0, -bump.y));
		detail = surface.rgb * ground_inverse_mean;
		normal = normalize(mix(normal, relief, weight));
	}
	vec3 radiance = textureGrad(panorama, uv, dx, dy).rgb;
	radiance = mix(radiance, ground_radiance, 1.0 - smoothstep(ground_inner.x, ground_inner.y, reach));
	radiance *= mix(vec3(1.0), detail, weight);
	EMISSION = radiance * brightness;
	ALBEDO = clamp(radiance * albedo_scale, vec3(0.0), vec3(0.9));
	NORMAL = normalize((VIEW_MATRIX * (MODEL_MATRIX * vec4(normal, 0.0))).xyz);
	ROUGHNESS = 1.0;
}
