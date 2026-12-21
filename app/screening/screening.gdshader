shader_type spatial;
render_mode unshaded;

uniform sampler2D lighting : filter_linear_mipmap, repeat_disable;
uniform sampler2D screen_light : filter_linear_mipmap, repeat_disable;
uniform sampler2DArray albedo_maps : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2DArray normal_maps : filter_linear_mipmap_anisotropic, repeat_enable;
uniform vec4 mat_tint[16];
uniform vec4 mat_layer[16];
uniform vec4 mat_surface[16];
uniform vec4 mat_emission[16];
uniform float baked_strength = 1.0;
uniform float emitter_strength = 1.0;
uniform bool movie_on = false;
uniform vec3 movie_left = vec3(0.0);
uniform vec3 movie_mid = vec3(0.0);
uniform vec3 movie_right = vec3(0.0);
uniform vec3 screen_center = vec3(0.0, 2.1, -4.5);

varying flat float material_id;
varying vec3 to_screen;

void vertex() {
	material_id = CUSTOM0.r;
	to_screen = (MODELVIEW_MATRIX * vec4(screen_center - VERTEX, 0.0)).xyz;
}

void fragment() {
	int id = int(material_id + 0.5);
	vec4 tint = mat_tint[id];
	vec4 layer = mat_layer[id];
	vec4 surface = mat_surface[id];
	vec3 base = tint.rgb;
	float ao = 1.0;
	vec3 n = vec3(0.0, 0.0, 1.0);
	if (layer.x >= 0.0) {
		vec3 uvw = vec3(UV2 * layer.yz, layer.x);
		vec4 a = texture(albedo_maps, uvw);
		base = mix(a.rgb, vec3(dot(a.rgb, vec3(0.2126, 0.7152, 0.0722))), tint.a) * tint.rgb;
		ao = mix(1.0, a.a, layer.w);
		if (surface.x > 0.0) {
			vec2 xy = texture(normal_maps, uvw).rg * 2.0 - 1.0;
			n = vec3(xy, sqrt(max(1.0 - dot(xy, xy), 0.0)));
		}
	}
	vec3 normal = normalize(NORMAL);
	vec3 detail = normalize(TANGENT * n.x + BINORMAL * n.y + normal * n.z);
	float cavity = clamp(1.0 - surface.x * (1.0 - n.z) * 2.5, 0.55, 1.0);
	vec3 light = texture(lighting, UV).rgb * (baked_strength * surface.z * cavity);
	if (movie_on) {
		vec3 seen = texture(screen_light, UV).rgb;
		vec3 movie = seen.r * movie_left + seen.g * movie_mid + seen.b * movie_right;
		vec3 l = normalize(to_screen);
		float flat_facing = max(dot(normal, l), 0.08);
		float relief = clamp(max(dot(detail, l), 0.0) / flat_facing, 0.0, 2.0);
		light += movie * mix(1.0, relief, min(surface.x, 1.0)) * surface.z;
	}
	vec3 color = base * light * ao;
	if (surface.y > 0.0) {
		float ndv = clamp(dot(detail, VIEW), 0.0, 1.0);
		float rim = 1.0 - ndv;
		color += (base + 0.012) * light * surface.y * rim * rim * rim;
	}
	float glow = surface.z > 0.5 ? 1.0 : mix(0.45, 1.0, abs(dot(normal, VIEW)));
	ALBEDO = color + mat_emission[id].rgb * (emitter_strength * glow);
}
