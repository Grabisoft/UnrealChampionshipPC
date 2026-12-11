"""Estimate how far the view moved between two screenshots of the game window
(phase correlation on the window's client area). Usage:
    python tools/view_shift.py a.png b.png [c.png ...]   -> dx, dy between consecutive images
Positive dx: the picture moved right (the view turned left)."""
import sys
import numpy as np
from PIL import Image

BOX = (700, 310, 1180, 490)   # scene above the crosshair, below the score boxes (no HUD)


def load(p):
    im = Image.open(p).convert("L").crop(BOX)
    a = np.asarray(im, dtype=np.float32)
    return (a - a.mean()) * np.hanning(a.shape[0])[:, None] * np.hanning(a.shape[1])[None, :]


def shift(a, b):
    f = np.fft.fft2(a) * np.conj(np.fft.fft2(b))
    r = np.fft.ifft2(f / (np.abs(f) + 1e-9)).real
    y, x = np.unravel_index(np.argmax(r), r.shape)
    if y > a.shape[0] // 2: y -= a.shape[0]
    if x > a.shape[1] // 2: x -= a.shape[1]
    return -x, -y, float(r.max())


imgs = [load(p) for p in sys.argv[1:]]
for i in range(1, len(imgs)):
    dx, dy, q = shift(imgs[i - 1], imgs[i])
    print(f"{sys.argv[i]} -> {sys.argv[i+1]}: dx {dx:+4d} dy {dy:+4d} (peak {q:.2f})")
