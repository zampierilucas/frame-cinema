shader_type spatial;
render_mode unshaded, fog_disabled;

uniform sampler2D lighting : filter_linear_mipmap, repeat_disable;
uniform sampler2D screen_light : filter_linear_mipmap, repeat_disable;
uniform sampler2DArray albedo_maps : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2DArray normal_maps : filter_linear_mipmap_anisotropic, repeat_enable;
uniform vec4 mat_layer[16];
uniform vec4 mat_tint[16];
uniform vec4 mat_emission[16];
uniform vec3 baked_strength = vec3(1.0);
uniform vec3 emitter_strength = vec3(1.0);
uniform bool movie_on = false;
uniform vec3 movie_left = vec3(0.0);
uniform vec3 movie_mid = vec3(0.0);
uniform vec3 movie_right = vec3(0.0);
uniform vec3 screen_center = vec3(0.0, 2.1, -4.5);

varying flat float material_id;
varying vec3 room_pos;
varying vec3 room_normal;

void vertex() {
	material_id = CUSTOM0.r;
	room_pos = VERTEX;
	room_normal = NORMAL;
}

void fragment() {
	int id = int(material_id + 0.5);
	vec4 layer = mat_layer[id];
	vec2 uv = UV * layer.yz;
	vec3 uvw = vec3(uv, layer.x);
	vec3 albedo = texture(albedo_maps, uvw).rgb * mat_tint[id].rgb;
	vec2 nm = texture(normal_maps, uvw).rg * 2.0 - 1.0;
	vec3 local = vec3(nm, sqrt(max(1.0 - dot(nm, nm), 0.0)));
	vec3 g = normalize(room_normal) * (FRONT_FACING ? 1.0 : -1.0);
	vec3 dp1 = dFdx(room_pos);
	vec3 dp2 = dFdy(room_pos);
	vec2 duv1 = dFdx(uv);
	vec2 duv2 = dFdy(uv);
	vec3 dp2perp = cross(dp2, g);
	vec3 dp1perp = cross(g, dp1);
	vec3 t = dp2perp * duv1.x + dp1perp * duv2.x;
	vec3 b = dp2perp * duv1.y + dp1perp * duv2.y;
	float scale = inversesqrt(max(max(dot(t, t), dot(b, b)), 1e-20));
	vec3 n = normalize(t * scale * local.x - b * scale * local.y + g * local.z);
	float relief = layer.w;
	vec3 light = texture(lighting, UV2).rgb * baked_strength;
	light *= mix(1.0, clamp((0.6 + 0.4 * n.y) / (0.6 + 0.4 * g.y), 0.6, 1.5), relief);
	if (movie_on) {
		mediump vec3 seen = texture(screen_light, UV2).rgb;
		mediump vec3 movie = seen.r * movie_left + seen.g * movie_mid + seen.b * movie_right;
		mediump vec3 l = normalize(screen_center - room_pos);
		mediump float facing = max(dot(g, l), 0.08);
		light += movie * mix(1.0, clamp(max(dot(n, l), 0.0) / facing, 0.0, 2.0), relief);
	}
	ALBEDO = albedo * (light + mat_emission[id].rgb * emitter_strength);
}
