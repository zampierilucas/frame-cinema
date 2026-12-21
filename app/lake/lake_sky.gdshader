shader_type sky;
#include "lake_common.gdshaderinc"

uniform vec3 sky_gain = vec3(1.0);
uniform mat3 world_to_room = mat3(1.0);

void sky() {
	vec3 d = normalize(world_to_room * EYEDIR);
	vec3 up = vec3(d.x, abs(d.y), d.z);
	vec3 color = panorama_radiance(up);
	vec3 below = shore_over(up, color);
	float f = water_fresnel(up.y);
	COLOR = (d.y < 0.0 ? below * f + water_body * (1.0 - f) : color) * sky_gain;
}
