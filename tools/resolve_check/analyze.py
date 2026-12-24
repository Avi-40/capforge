"""Bounding boxes of the test card's colour blocks (and of bright text) in an exported frame.
usage: python analyze.py frame.jpg [timeline_w timeline_h]"""
import subprocess
import sys

import numpy as np


def load(path):
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
                           capture_output=True, text=True, check=True).stdout.strip().split(",")
    w, h = int(probe[0]), int(probe[1])
    raw = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w, 3).astype(int)


def bbox(mask):
    ys, xs = np.nonzero(mask)
    if len(xs) < 20:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1, len(xs)


def main():
    img = load(sys.argv[1])
    h, w = img.shape[:2]
    tw, th = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (w, h)
    sx, sy = tw / w, th / h
    r, g, b = img[..., 0], img[..., 1], img[..., 2]
    masks = {"red": (r > 180) & (g < 80) & (b < 80), "green": (g > 180) & (r < 80) & (b < 80),
             "yellow": (r > 180) & (g > 180) & (b < 80), "white": (r > 200) & (g > 200) & (b > 200)}
    print(f"image {w}x{h} -> timeline {tw}x{th}")
    for name, m in masks.items():
        bb = bbox(m)
        if bb:
            x0, y0, x1, y1, n = bb
            print(f"{name:7s} px x {x0 * sx:7.1f}..{x1 * sx:7.1f}  y {y0 * sy:7.1f}..{y1 * sy:7.1f}   "
                  f"(w {(x1 - x0) * sx:6.1f} h {(y1 - y0) * sy:6.1f}, {n} px)")
        else:
            print(f"{name:7s} -")


if __name__ == "__main__":
    main()
