shader_type sky;
#include "lighthouse_common.gdshaderinc"

uniform vec3 sky_gain = vec3(1.0);
uniform mat3 world_to_room = mat3(1.0);

void sky() {
	vec3 d = normalize(world_to_room * EYEDIR);
	if (d.y >= 0.0) {
		COLOR = panorama_radiance(d) * sky_gain;
	} else {
		vec3 up = vec3(d.x, -d.y, d.z);
		float f = water_fresnel(up.y);
		COLOR = (panorama_soft(up) * f + water_body * (1.0 - f) + moon_glitter(-d, vec3(0.0, 1.0, 0.0))) * sky_gain;
	}
}
