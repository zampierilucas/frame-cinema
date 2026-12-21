"""Night HDRI room: raw RGB float32 equirect (to_raw.gd) -> radiance for pack_sky.gd and the room JSON.

    prepare_hdri.py ROOM input.raw output.raw app/hdri/ROOM.json
"""
import json
import math
import re
import sys

import numpy as np

WIDTH, HEIGHT = 8192, 4096
EYE = 1.65
SEGMENTS = 512

ROOMS = {
    'qwantani_night': {
        'title': 'Qwantani Night',
        'sky': 'qwantani_night-sky.res',
        'source': 'https://polyhaven.com/a/qwantani_night',
        'yaw_degrees': 212.0,
        'exposure': 0.058,
        'clamp': 3000.0,
        'denoise_px': 0.0,
        'crest_overrides': [(338, -5.6), (350, -5.8), (0, -6.0), (10, -6.1), (20, -6.3), (30, -6.8), (40, -8.3),
                            (50, -9.5), (60, -9.9), (70, -9.9), (77, -9.7), (85, -8.1), (95, -6.6), (105, -6.1),
                            (110, -5.8), (113, -5.5)],
        'crest_limits': (-10.5, 3.0),
        'brow': 1.15,
        'foot': [(0, 60.0)],
        'slope': [(0, 25.0)],
    },
    'rogland_night': {
        'title': 'Rogland Night',
        'sky': 'rogland_clear_night-sky.res',
        'source': 'https://polyhaven.com/a/rogland_clear_night',
        'yaw_degrees': 162.0,
        'exposure': 0.094,
        'clamp': 3000.0,
        'denoise_px': 0.0,
        'crest_overrides': [],
        'crest_limits': (-3.0, 24.0),
        'brow': 1.15,
        'foot': [(0, 45.0), (25, 50.0), (35, 60.0), (77, 60.0), (79, 250.0), (111, 250.0), (113, 400.0),
                 (121, 400.0), (123, 18.0), (148, 18.0), (150, 200.0), (157, 200.0), (159, 400.0),
                 (177, 400.0), (179, 60.0), (210, 60.0), (216, 45.0)],
        'slope': [(0, 30.0), (35, 28.0), (77, 28.0), (79, 15.0), (111, 15.0), (113, 10.0), (121, 10.0),
                  (123, 45.0), (148, 45.0), (150, 15.0), (157, 15.0), (159, 8.0), (177, 8.0), (179, 30.0),
                  (216, 33.0), (340, 33.0)],
    },
    'kloppenheim_night': {
        'title': 'Kloppenheim Night',
        'sky': 'kloppenheim_02-sky.res',
        'source': 'https://polyhaven.com/a/kloppenheim_02',
        'yaw_degrees': 120.0,
        'exposure': 0.16,
        'clamp': 3000.0,
        'denoise_px': 0.0,
        'crest_overrides': [],
        'crest_limits': (-1.0, 3.0),
        'brow': 1.15,
        'foot': [(0, 500.0)],
        'slope': [(0, 60.0)],
    },
}


def box_blur(image, radius, axis):
    if radius < 1:
        return image
    pad = [(0, 0)] * image.ndim
    pad[axis] = (radius + 1, radius)
    mode = 'wrap' if axis == 1 else 'edge'
    padded = np.pad(image, pad, mode=mode)
    total = np.cumsum(padded, axis=axis, dtype=np.float64)
    n = image.shape[axis]
    upper = np.take(total, np.arange(2 * radius + 1, 2 * radius + 1 + n), axis=axis)
    lower = np.take(total, np.arange(0, n), axis=axis)
    return ((upper - lower) / (2 * radius + 1)).astype(np.float32)


def gaussian(image, sigma):
    radius = max(1, int(round(math.sqrt(4.0 * sigma * sigma + 1.0) / 2.0 - 0.5)))
    for axis in (0, 1):
        for _ in range(3):
            image = box_blur(image, radius, axis)
    return image


def chroma_denoise(image, sigma):
    luma = image @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    out = np.empty_like(image)
    rows = 512
    for top in range(0, HEIGHT, rows):
        lo, hi = max(0, top - 32), min(HEIGHT, top + rows + 32)
        block = gaussian(image[lo:hi], sigma)
        block_luma = block @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
        ratio = block / np.maximum(block_luma, 1e-6)[..., None]
        out[top:top + rows] = ratio[top - lo:top - lo + min(rows, HEIGHT - top)] * luma[top:top + rows, :, None]
    return np.maximum(out, 0.0)


def periodic(points, azimuths):
    points = sorted(points)
    if len(points) == 1:
        return np.full_like(azimuths, points[0][1], dtype=np.float64)
    xs = np.array([p[0] for p in points], dtype=np.float64)
    ys = np.array([p[1] for p in points], dtype=np.float64)
    xs = np.concatenate([xs - 360.0, xs, xs + 360.0])
    ys = np.concatenate([ys, ys, ys])
    return np.interp(azimuths % 360.0, xs, ys)


def auto_crest(image, smooth_degrees):
    ppd = 8
    width, height = 360 * ppd, 180 * ppd
    ys = ((np.arange(height) + 0.5) / height * HEIGHT).astype(int)
    xs = ((np.arange(width) + 0.5) / width * WIDTH).astype(int)
    small = np.zeros((height, width), np.float32)
    luma = image.mean(axis=2)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            small += luma[np.clip(ys + dy, 0, HEIGHT - 1)][:, (xs + dx) % WIDTH]
    log = np.log(small / 9.0 + 1e-5)

    def row(elevation):
        return int(round((90.0 - elevation) * ppd))

    sky = np.median(log[row(25):row(12)], axis=0)
    ground = np.median(log[row(-6):row(-15)], axis=0)
    threshold = 0.5 * (sky + ground)
    crest = np.empty(width)
    window = log[row(25):row(-8)]
    for x in range(width):
        below = np.nonzero(window[:, x] < threshold[x])[0]
        crest[x] = 25.0 - (below[0] / ppd if len(below) else 33.0)
    reach = max(4, int(round(smooth_degrees * ppd)))
    index = np.arange(width)
    raised = np.max([crest[(index + k) % width] for k in range(-reach, reach + 1)], axis=0)
    if smooth_degrees > 0:
        raised = np.mean([raised[(index + k) % width] for k in range(-reach, reach + 1)], axis=0)
    return raised


def segment_crest(column_crest, overrides, limits):
    ppd = 8
    crest = np.empty(SEGMENTS)
    for s in range(SEGMENTS):
        a0 = int(math.floor((s - 0.5) * 360.0 / SEGMENTS * ppd))
        a1 = int(math.ceil((s + 0.5) * 360.0 / SEGMENTS * ppd))
        crest[s] = column_crest[np.arange(a0, a1 + 1) % (360 * ppd)].max()
    if overrides:
        azimuths = np.arange(SEGMENTS) * 360.0 / SEGMENTS
        start, end = overrides[0][0], overrides[-1][0]
        span = (end - start) % 360.0
        inside = ((azimuths - start) % 360.0) <= span
        unwrapped = [(start + ((a - start) % 360.0), e) for a, e in overrides]
        xs = np.array([p[0] for p in unwrapped])
        ys = np.array([p[1] for p in unwrapped])
        local = start + ((azimuths - start) % 360.0)
        crest[inside] = np.interp(local[inside], xs, ys)
    return np.clip(crest, *limits)


def profile(crest, foot, slope, brow):
    radius = np.empty(SEGMENTS)
    height = np.empty(SEGMENTS)
    start = np.empty(SEGMENTS)
    for s in range(SEGMENTS):
        tan_crest = math.tan(math.radians(crest[s]))
        if crest[s] < 0.0 and -tan_crest * foot[s] > EYE:
            radius[s] = min(brow * EYE / -tan_crest, 1500.0)
            height[s] = EYE + radius[s] * tan_crest
            start[s] = 0.7 * radius[s]
            continue
        tan_slope = math.tan(math.radians(slope[s]))
        rise = (EYE + foot[s] * tan_crest) / (1.0 - tan_crest / tan_slope)
        radius[s] = min(foot[s] + rise / tan_slope, 1500.0)
        height[s] = max(EYE + radius[s] * tan_crest, 0.0)
        start[s] = foot[s]
    return radius, height, start


def irradiance(image):
    h, w = 256, 512
    small = image.reshape(h, HEIGHT // h, w, WIDTH // w, 3).mean(axis=(1, 3)).astype(np.float64)
    theta = (np.arange(h) + 0.5) / h * math.pi
    phi = (np.arange(w) + 0.5) / w * 2.0 * math.pi - math.pi
    st, ct = np.sin(theta)[:, None], np.cos(theta)[:, None]
    dx, dy, dz = st * np.sin(phi)[None, :], np.broadcast_to(ct, (h, w)), -st * np.cos(phi)[None, :]
    solid = (math.pi / h) * (2.0 * math.pi / w) * np.broadcast_to(st, (h, w))

    def facing(nx, ny, nz):
        weight = np.maximum(dx * nx + dy * ny + dz * nz, 0.0) * solid
        return (small * weight[..., None]).sum(axis=(0, 1)) / math.pi

    side = sum(facing(*n) for n in [(1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)]) / 4.0
    return facing(0, 1, 0), side, facing(0, -1, 0)


def main():
    room, src, dst, out_json = sys.argv[1:5]
    spec = ROOMS[room]
    image = np.fromfile(src, dtype=np.float32).reshape(HEIGHT, WIDTH, 3)
    image = np.nan_to_num(image, nan=0.0, posinf=spec['clamp'])
    np.clip(image, 0.0, spec['clamp'], out=image)
    if spec['denoise_px'] > 0:
        image = chroma_denoise(image, spec['denoise_px'])
    image.astype(np.float32).tofile(dst)

    poles = [image[3:6].reshape(-1, 3).astype(np.float64).mean(axis=0),
             image[HEIGHT - 6:HEIGHT - 3].reshape(-1, 3).astype(np.float64).mean(axis=0)]
    up, side, down = irradiance(image)
    column_crest = auto_crest(image, spec.get('crest_smooth_degrees', 0.0))
    crest = segment_crest(column_crest, spec['crest_overrides'], spec['crest_limits'])
    azimuths = np.arange(SEGMENTS) * 360.0 / SEGMENTS
    foot = periodic(spec['foot'], azimuths)
    slope = periodic(spec['slope'], azimuths)
    radius, height, start = profile(crest, foot, slope, spec['brow'])
    np.save(dst + '.crest.npy', column_crest)

    def rounded(values, digits=3):
        return [round(float(v), digits) for v in values]

    data = {
        'schema': 1,
        'title': spec['title'],
        'source': spec['source'],
        'license': 'CC0-1.0',
        'sky': spec['sky'],
        'sky_size': [WIDTH, HEIGHT],
        'yaw_degrees': spec['yaw_degrees'],
        'exposure': spec['exposure'],
        'radiance_clamp': spec['clamp'],
        'chroma_denoise_px': spec['denoise_px'],
        'north_pole': rounded(poles[0], 6),
        'south_pole': rounded(poles[1], 6),
        'irradiance_up': rounded(up, 6),
        'irradiance_side': rounded(side, 6),
        'irradiance_down': rounded(down, 6),
        'capture_height': EYE,
        'proxy': {
            'segments': SEGMENTS,
            'crest_elevation': rounded(crest, 2),
            'crest_radius': rounded(radius, 2),
            'crest_height': rounded(height, 3),
            'rise_start': rounded(start, 2),
        },
    }
    text = json.dumps(data, indent=1)
    text = re.sub(r'\[\s*([-0-9.,\s]+?)\s*\]', lambda m: '[' + ', '.join(m.group(1).split()).replace(',,', ',') + ']', text)
    with open(out_json, 'w') as stream:
        stream.write(text + '\n')
    print('ROOM', room, 'poles', data['north_pole'], data['south_pole'], 'E up', data['irradiance_up'],
          'side', data['irradiance_side'], 'crest', float(crest.min()), float(crest.max()),
          'radius', float(radius.min()), float(radius.max()), 'height', float(height.min()), float(height.max()))


if __name__ == '__main__':
    main()
