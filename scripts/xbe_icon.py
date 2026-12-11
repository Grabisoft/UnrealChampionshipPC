"""Make a Windows icon from the title image inside the player's own default.xbe.

Every Xbox title carries its dashboard picture in the $$XTIMAGE section (XPR0, DXT1).
    python scripts/xbe_icon.py <default.xbe> <out.ico>
"""
import struct
import sys


def section(xbe, want):
    base, = struct.unpack_from("<I", xbe, 0x104)
    count, headers = struct.unpack_from("<II", xbe, 0x11C)
    for i in range(count):
        _, _, _, raw, size, name = struct.unpack_from("<6I", xbe, headers - base + i * 56)
        name -= base
        if xbe[name:xbe.index(b"\0", name)].decode("latin-1") == want:
            return xbe[raw:raw + size]
    return None


def decode(xpr):
    """XPR0 with one DXT1 texture -> (width, height, rows of (r, g, b))."""
    magic, _, header = struct.unpack_from("<4sII", xpr)
    fmt, = struct.unpack_from("<I", xpr, 24)
    if magic != b"XPR0" or (fmt >> 8) & 0xFF != 0x0C:
        raise ValueError("not a DXT1 title image")
    w, h = 1 << ((fmt >> 20) & 15), 1 << ((fmt >> 24) & 15)
    rows, at = [[(0, 0, 0)] * w for _ in range(h)], header

    def rgb(c):
        return (c >> 11) * 255 // 31, ((c >> 5) & 63) * 255 // 63, (c & 31) * 255 // 31
    for by in range(0, h, 4):
        for bx in range(0, w, 4):
            c0, c1, bits = struct.unpack_from("<HHI", xpr, at)
            at += 8
            a, b = rgb(c0), rgb(c1)
            if c0 > c1:
                pal = [a, b, tuple((2 * x + y) // 3 for x, y in zip(a, b)), tuple((x + 2 * y) // 3 for x, y in zip(a, b))]
            else:
                pal = [a, b, tuple((x + y) // 2 for x, y in zip(a, b)), (0, 0, 0)]
            for k in range(16):
                rows[by + k // 4][bx + k % 4] = pal[(bits >> (2 * k)) & 3]
    return w, h, rows


def cut_background(w, h, rows):
    """Alpha: the black that touches the edges is transparent, the black inside the logo stays."""
    alpha = [[255] * w for _ in range(h)]
    todo = [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]
    while todo:
        x, y = todo.pop()
        if 0 <= x < w and 0 <= y < h and alpha[y][x] == 255 and max(rows[y][x]) < 14:
            alpha[y][x] = 0
            todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    return alpha


def scaled(w, h, rows, alpha, n):
    """n x n BGRA rows, bottom up: box filter going down, bilinear going up."""
    out = []
    for y in range(n - 1, -1, -1):
        line = bytearray()
        for x in range(n):
            acc, total, weights = [0.0] * 3, 0.0, 0.0
            if n <= w:
                pts = [(sx, sy, 1.0) for sy in range(y * h // n, max(y * h // n + 1, (y + 1) * h // n))
                       for sx in range(x * w // n, max(x * w // n + 1, (x + 1) * w // n))]
            else:
                fx, fy = (x + .5) * w / n - .5, (y + .5) * h / n - .5
                ix, iy = int(fx // 1), int(fy // 1)
                tx, ty = fx - ix, fy - iy
                pts = [(min(max(ix + i, 0), w - 1), min(max(iy + j, 0), h - 1), (tx if i else 1 - tx) * (ty if j else 1 - ty))
                       for j in (0, 1) for i in (0, 1)]
            for sx, sy, k in pts:
                a = alpha[sy][sx] / 255 * k
                weights += k
                total += a
                for c in range(3):
                    acc[c] += rows[sy][sx][c] * a
            r, g, b = (int(v / total + .5) if total else 0 for v in acc)
            line += bytes((b, g, r, int(total / weights * 255 + .5)))
        out.append(bytes(line))
    return out


def make_icon(xbe_path, ico_path, sizes=(16, 24, 32, 48, 64, 128, 256)):
    data = section(open(xbe_path, "rb").read(), "$$XTIMAGE")
    if not data:
        raise ValueError("the XBE has no title image")
    w, h, rows = decode(data)
    alpha = cut_background(w, h, rows)
    images = []
    for n in sizes:
        pixels = b"".join(scaled(w, h, rows, alpha, n))
        mask = bytes(((n + 31) // 32 * 4) * n)
        images.append(struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0, len(pixels) + len(mask), 0, 0, 0, 0) + pixels + mask)
    at, head = 6 + 16 * len(sizes), struct.pack("<HHH", 0, 1, len(sizes))
    for n, img in zip(sizes, images):
        head += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(img), at)
        at += len(img)
    with open(ico_path, "wb") as f:
        f.write(head + b"".join(images))


if __name__ == "__main__":
    make_icon(sys.argv[1], sys.argv[2])
