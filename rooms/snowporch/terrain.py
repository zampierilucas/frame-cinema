# Coordinates: x right, f forward (Godot -z, Blender +y), heights in metres (Godot y, Blender z).
# The seat is at (0, 0) with the eye 1.65 m above y = 0; the snow in front of the porch lies at Y0.
import math

import numpy as np

Y0 = -0.35
CENTRE = (0.0, 2500.0)
SHELF = 6.0
PROFILE = ((15.0, 120.0), (235.0, 1880.0))
BACK_SLOPE = 0.09
RING = (4300.0, 6600.0)
FAR_RING = (10000.0, 13500.0)
PORCH = (-3.6, 3.6, -1.1, 2.28)
HUT = (-4.6, 4.6, -9.0, -1.1)
# Peak height above the seat by azimuth from the seat (degrees, metres), interpolated around the circle.
HEIGHTS = ((-180, 640), (-165, 470), (-150, 420), (-135, 560), (-115, 860), (-95, 1150), (-75, 1350), (-55, 1450),
           (-40, 1150), (-27, 780), (-12, 620), (4, 700), (16, 760), (28, 980), (42, 1250), (58, 1180), (75, 1320),
           (95, 1200), (115, 1000), (140, 860), (160, 760), (180, 640))


def _hash(ix, iy, seed):
    h = (ix.astype(np.int64) * 374761393 + iy.astype(np.int64) * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return h ^ (h >> 16)


def noise(x, y, seed=0):
    """2D gradient noise, roughly in [-0.7, 0.7]."""
    xi = np.floor(x)
    yi = np.floor(y)
    xf = x - xi
    yf = y - yi
    xi = xi.astype(np.int64)
    yi = yi.astype(np.int64)
    u = xf * xf * xf * (xf * (xf * 6 - 15) + 10)
    v = yf * yf * yf * (yf * (yf * 6 - 15) + 10)
    out = None
    for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
        angle = (_hash(xi + dx, yi + dy, seed) & 1023).astype(np.float64) * (2.0 * math.pi / 1024.0)
        g = np.cos(angle) * (xf - dx) + np.sin(angle) * (yf - dy)
        w = (u if dx else 1.0 - u) * (v if dy else 1.0 - v)
        out = g * w if out is None else out + g * w
    return out


def fbm(x, y, octaves, seed, lacunarity=2.03, gain=0.5):
    total = np.zeros_like(x)
    amplitude = 1.0
    for i in range(octaves):
        total += amplitude * noise(x, y, seed + 17 * i)
        x = x * lacunarity + 3.1
        y = y * lacunarity - 1.7
        amplitude *= gain
    return total


def ridged(x, y, octaves, seed, lacunarity=2.07, gain=1.5, offset=1.0, h=1.15):
    signal = offset - np.abs(noise(x, y, seed)) * 1.45
    signal = signal * signal
    total = signal.copy()
    norm = 1.0
    for i in range(1, octaves):
        x = x * lacunarity + 5.3
        y = y * lacunarity - 2.9
        weight = np.clip(signal * gain, 0.0, 1.0)
        signal = offset - np.abs(noise(x, y, seed + 31 * i)) * 1.45
        signal = signal * signal * weight
        amp = lacunarity ** (-h * i)
        total += signal * amp
        norm += amp
    return total / norm


def smoothstep(a, b, t):
    t = np.clip((t - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def softplus(t, k):
    return k * np.logaddexp(0.0, t / k)


def peak_height(azimuth_deg):
    table = np.array(HEIGHTS, dtype=np.float64)
    return np.interp(azimuth_deg, table[:, 0], table[:, 1])


def rect_distance(x, f, rect):
    x0, x1, f0, f1 = rect
    dx = np.maximum(np.maximum(x0 - x, x - x1), 0.0)
    df = np.maximum(np.maximum(f0 - f, f - f1), 0.0)
    return np.hypot(dx, df)


def base(x, f):
    rc = np.hypot(x - CENTRE[0], f - CENTRE[1])
    s = CENTRE[1] - rc
    u = softplus(s - SHELF, 2.5) - softplus(-SHELF, 2.5)
    down = np.zeros_like(s)
    for amplitude, length in PROFILE:
        down += amplitude * (1.0 - np.exp(-np.maximum(u, 0.0) / length))
    up = softplus(-s - 8.0, 6.0)
    up = 450.0 * np.tanh(BACK_SLOPE * up / 450.0)
    return Y0 - down + up, rc


def mountains(x, f, rc):
    azimuth = np.degrees(np.arctan2(x, f))
    height = peak_height(azimuth)
    wx = x / 2600.0
    wf = f / 2600.0
    qx = fbm(wx + 1.7, wf + 9.2, 4, 101)
    qf = fbm(wx - 6.3, wf + 2.8, 4, 202)
    px = x / 6500.0 + 0.45 * qx
    pf = f / 6500.0 + 0.45 * qf
    ridge = np.clip((ridged(px, pf, 12, 303) - 0.12) / 0.55, 0.0, None) ** 1.6
    massif = 0.35 + 0.65 * smoothstep(-0.25, 0.45, fbm(x / 7000.0 + 4.0, f / 7000.0 - 1.0, 3, 404))
    ring = smoothstep(RING[0], RING[1], rc)
    far = smoothstep(FAR_RING[0], FAR_RING[1], rc) * (0.55 + 0.45 * smoothstep(-0.2, 0.3, fbm(x / 9000.0, f / 9000.0, 2, 505)))
    shape = np.maximum(ring * massif, far * 1.15)
    return height * shape * ridge


def surface_detail(x, f):
    r = np.hypot(x, f)
    near = smoothstep(2.0, 6.0, rect_distance(x, f, PORCH))
    drifts = 0.22 * fbm(x / 9.0 + 0.3, f / 3.8, 3, 606) * near
    rolling = smoothstep(5.0, 45.0, r) * (1.4 * fbm(x / 38.0, f / 38.0, 3, 707) + 3.5 * fbm(x / 160.0, f / 160.0, 3, 808))
    basin = smoothstep(200.0, 900.0, r) * 14.0 * fbm(x / 650.0, f / 650.0, 4, 909)
    bank = 0.28 * np.exp(-rect_distance(x, f, PORCH) / 0.9) + 0.6 * np.exp(-rect_distance(x, f, HUT) / 1.6)
    return drifts + rolling + basin + bank


def height(x, f):
    x = np.asarray(x, dtype=np.float64)
    f = np.asarray(f, dtype=np.float64)
    y, rc = base(x, f)
    y = y + surface_detail(x, f)
    far = rc > RING[0] - 200.0
    if np.any(far):
        y[far] += mountains(x[far], f[far], rc[far])
    return y


def rock_fraction(slope_cos, y, x, f):
    """Exposed rock on steep faces, broken up by noise; used for the far render's material."""
    breakup = 0.08 * fbm(x / 90.0, f / 90.0, 3, 1111)
    return smoothstep(0.74, 0.62, slope_cos + breakup)
