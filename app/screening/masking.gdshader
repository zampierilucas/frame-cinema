shader_type spatial;
render_mode unshaded;

uniform sampler2DArray albedo_maps : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform float layer = 0.0;
uniform vec2 tile_scale = vec2(3.5, 3.6);
uniform vec4 tint = vec4(0.045, 0.043, 0.045, 1.0);
uniform vec3 irradiance = vec3(0.01);
uniform float strength = 1.0;
uniform sampler2D field : hint_default_black, filter_linear, repeat_disable;
uniform vec2 field_size = vec2(8.57, 6.73);
uniform vec2 picture_half = vec2(2.1, 1.18125);
uniform vec2 screen_xy = vec2(0.0, 2.1);
uniform float field_gain = 0.0;
uniform float bleed = 0.35;
uniform float bleed_falloff = 5.0;

varying vec2 local_xy;

void vertex() {
	local_xy = VERTEX.xy;
}

void fragment() {
	vec2 room_xy = local_xy + screen_xy;
	vec4 a = texture(albedo_maps, vec3(vec2(room_xy.x, -room_xy.y) * tile_scale, layer));
	vec3 base = mix(a.rgb, vec3(dot(a.rgb, vec3(0.2126, 0.7152, 0.0722))), tint.a) * tint.rgb * a.a;
	vec3 light = irradiance * strength;
	if (field_gain > 0.0) {
		vec2 outside = max(abs(local_xy) - picture_half, vec2(0.0));
		float near = exp(-length(outside) * bleed_falloff);
		light += textureLod(field, vec2(local_xy.x, -local_xy.y) / field_size + 0.5, 0.0).rgb * near * bleed * field_gain;
	}
	ALBEDO = base * light;
}
