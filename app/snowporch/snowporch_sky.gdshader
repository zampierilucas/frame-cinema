shader_type sky;
#include "snowporch_common.gdshaderinc"

uniform mat3 world_to_room = mat3(1.0);

void sky() {
	COLOR = panorama_radiance(world_to_room * EYEDIR) * brightness;
}
