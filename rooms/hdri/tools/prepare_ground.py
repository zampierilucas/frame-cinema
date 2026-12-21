"""Near-field ground for the night HDRI rooms.

    prepare_ground.py texture ID RAW_DIR OUT_DIR
        RAW_DIR holds ID_{diff,ao,disp,nor_gl}_2k.raw: the Poly Haven 2k 16-bit PNGs as raw RGB float32
        (magick IN.png -depth 32 -define quantum:format=floating-point RGB:OUT.raw).
        Writes OUT_DIR/ID-albedo.rgba8 (sRGB albedo x AO, height in alpha) and OUT_DIR/ID-normal.rgb8,
        both with a linear-light mip chain for pack_ground.gd, and OUT_DIR/ID.stats.json.
    prepare_ground.py room ROOM SKY_RAW app/hdri/ROOM.json STATS_DIR
        SKY_RAW is the packed sky decoded by to_raw.gd. Adds the "ground" block to the room JSON.
"""
import json
import math
import re
import sys

import numpy as np

SIZE = 2048
WIDTH, HEIGHT = 8192, 4096
EYE = 1.65

TEXTURES = {
    'withered_grass': {'tile_m': 2.0, 'author': 'Charlotte Baglioni', 'ao': 0.8},
    'gravelly_sand': {'tile_m': 2.48, 'author': 'Dario Barresi', 'ao': 0.8},
}

ROOMS = {
    'qwantani_night': {'texture': 'withered_grass', 'inner': (1.5, 3.0), 'fade': (2.6, 5.5), 'edge_wobble': 0.15,
                       'match_band': (30.0, 90.0)},
    'rogland_night': {'texture': 'gravelly_sand', 'inner': (1.5, 3.0), 'fade': (2.6, 5.5), 'edge_wobble': 0.15,
                      'match_band': (55.0, 95.0)},
    'kloppenheim_night': {'texture': 'withered_grass', 'inner': (1.6, 3.0), 'fade': (2.6, 5.5), 'edge_wobble': 0.15,
                          'match_band': (30.0, 90.0)},
}


def load(path, channels=3):
    data = np.fromfile(path, dtype=np.float32).reshape(SIZE, SIZE, 3)
    return data if channels == 3 else data[..., 0]


def to_linear(srgb):
    return np.where(srgb <= 0.04045, srgb / 12.92, np.power((srgb + 0.055) / 1.055, 2.4))


def to_srgb(linear):
    linear = np.clip(linear, 0.0, 1.0)
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.power(linear, 1.0 / 2.4) - 0.055)


def halve(image):
    return 0.25 * (image[0::2, 0::2] + image[1::2, 0::2] + image[0::2, 1::2] + image[1::2, 1::2])


def chain(level, encode):
    out = []
    while True:
        out.append(encode(level).tobytes())
        if level.shape[0] == 1:
            return b''.join(out)
        level = halve(level)


def quantize(values):
    return np.clip(np.rint(values * 255.0), 0, 255).astype(np.uint8)


def texture(texture_id, raw_dir, out_dir):
    spec = TEXTURES[texture_id]
    base = f'{raw_dir}/{texture_id}_%s_2k.raw'
    diffuse = to_linear(load(base % 'diff').astype(np.float64))
    ao = load(base % 'ao', 1).astype(np.float64)
    height = load(base % 'disp', 1).astype(np.float64)
    normal = load(base % 'nor_gl').astype(np.float64) * 2.0 - 1.0
    albedo = np.clip(diffuse * (1.0 - spec['ao'] * (1.0 - np.clip(ao, 0.0, 1.0)))[..., None], 0.0, 1.0)
    low, high = np.percentile(height, [1.0, 99.0])
    height = np.clip((height - low) / max(high - low, 1e-6), 0.0, 1.0)
    rgba = np.concatenate([albedo, height[..., None]], axis=2)

    def encode_albedo(level):
        return np.concatenate([quantize(to_srgb(level[..., :3])), quantize(level[..., 3:])], axis=2)

    def encode_normal(level):
        unit = level / np.maximum(np.linalg.norm(level, axis=2, keepdims=True), 1e-6)
        return quantize(unit * 0.5 + 0.5)

    with open(f'{out_dir}/{texture_id}-albedo.rgba8', 'wb') as stream:
        stream.write(chain(rgba, encode_albedo))
    with open(f'{out_dir}/{texture_id}-normal.rgb8', 'wb') as stream:
        stream.write(chain(normal, encode_normal))
    stats = {'texture': texture_id, 'size': SIZE, 'tile_m': spec['tile_m'],
             'mean': [round(float(v), 6) for v in albedo.reshape(-1, 3).mean(axis=0)],
             'normal_mean': [round(float(v), 4) for v in normal.reshape(-1, 3).mean(axis=0)],
             'height_range': [round(float(low), 6), round(float(high), 6)]}
    with open(f'{out_dir}/{texture_id}.stats.json', 'w') as stream:
        json.dump(stats, stream, indent=1)
    print('TEXTURE', json.dumps(stats))


def ground_radiance(sky, inner, outer, band, count=400000):
    rng = np.random.default_rng(7)
    r = np.sqrt(rng.uniform(inner * inner, outer * outer, count))
    azimuth = rng.uniform(0.0, 2.0 * math.pi, count)
    x, z = -np.sin(azimuth) * r, np.cos(azimuth) * r
    length = np.sqrt(x * x + z * z + EYE * EYE)
    u = np.arctan2(x / length, -z / length) / (2.0 * math.pi) + 0.5
    v = np.arccos(-EYE / length) / math.pi
    samples = sky[np.clip((v * HEIGHT).astype(int), 0, HEIGHT - 1), (u * WIDTH).astype(int) % WIDTH].astype(np.float64)
    luma = samples @ np.array([0.2126, 0.7152, 0.0722])
    low, high = np.percentile(luma, band)
    kept = samples[(luma >= low) & (luma <= high)]
    return kept.mean(axis=0), samples.mean(axis=0)


def room(room_id, sky_raw, room_json, stats_dir):
    spec = ROOMS[room_id]
    texture_id = spec['texture']
    stats = json.load(open(f'{stats_dir}/{texture_id}.stats.json'))
    data = json.load(open(room_json))
    sky = np.fromfile(sky_raw, dtype=np.float32).reshape(HEIGHT, WIDTH, 3)
    stretch = 1.0 / (1.0 - spec['edge_wobble'])
    match = (spec['inner'][1] - 0.5, (spec['inner'][1] + 1.5) * stretch)
    mean, overall = ground_radiance(sky, *match, spec['match_band'])
    albedo = mean / np.array(data['irradiance_up'], dtype=np.float64)
    data.pop('deck_albedo', None)
    data['proxy'].pop('inner_radius', None)
    data['ground'] = {
        'texture': texture_id,
        'source': f'https://polyhaven.com/a/{texture_id}',
        'author': TEXTURES[texture_id]['author'],
        'license': 'CC0-1.0',
        'albedo_map': f'{texture_id}-albedo.res',
        'normal_map': f'{texture_id}-normal.res',
        'tile_m': stats['tile_m'],
        'texture_mean': stats['mean'],
        'inner': list(spec['inner']),
        'fade': list(spec['fade']),
        'edge_wobble': spec['edge_wobble'],
        'match_radius': [round(v, 3) for v in match],
        'match_band': list(spec['match_band']),
        'radiance': [round(float(v), 6) for v in mean],
        'albedo': [round(float(v), 4) for v in albedo],
    }
    text = json.dumps(data, indent=1)
    text = re.sub(r'\[\s*([-0-9.,\s]+?)\s*\]', lambda m: '[' + ', '.join(m.group(1).split()).replace(',,', ',') + ']', text)
    with open(room_json, 'w') as stream:
        stream.write(text + '\n')
    print('GROUND', room_id, texture_id, 'radiance', data['ground']['radiance'], 'ring mean',
          [round(float(v), 6) for v in overall], 'albedo', data['ground']['albedo'])


def main():
    if sys.argv[1] == 'texture':
        texture(*sys.argv[2:5])
    else:
        room(*sys.argv[2:6])


if __name__ == '__main__':
    main()
