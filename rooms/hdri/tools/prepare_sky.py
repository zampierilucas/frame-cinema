"""Roll and scale a raw RGB float32 equirect (to_raw.gd).

    prepare_sky.py input.raw output.raw WIDTH HEIGHT ROLL_COLUMNS SCALE
"""
import sys

import numpy as np


def main():
    src, dst = sys.argv[1], sys.argv[2]
    width, height, roll = int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
    scale = float(sys.argv[6])
    image = np.fromfile(src, dtype=np.float32).reshape(height, width, 3)
    image = np.roll(image, roll, axis=1) * np.float32(scale)
    np.clip(image, 0.0, 65000.0, out=image)
    image.astype(np.float32).tofile(dst)
    print('PREPARED', dst, image.reshape(-1, 3).mean(0), image.max())


if __name__ == '__main__':
    main()
