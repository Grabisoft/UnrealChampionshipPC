"""Read and extract an original Xbox disc image (XDVDFS / XISO).

Works with Redump full-disc images (game partition at an offset) and with
plain .xiso files. Usage:

    python tools/xiso.py list    <image>
    python tools/xiso.py extract <image> <out_dir> [only_path ...]
"""
import os
import struct
import sys

SECTOR = 2048
MAGIC = b"MICROSOFT*XBOX*MEDIA"
# Offsets of the game partition: plain xiso, XGD1 (Redump), XGD2, XGD3.
PARTITION_OFFSETS = (0, 0x18300000, 0x0FD90000, 0x02080000)
ATTR_DIRECTORY = 0x10


class XIso:
    def __init__(self, path):
        self.f = open(path, "rb")
        self.base = None
        for off in PARTITION_OFFSETS:
            self.f.seek(off + 32 * SECTOR)
            if self.f.read(len(MAGIC)) == MAGIC:
                self.base = off
                break
        if self.base is None:
            raise ValueError("not an Xbox disc image (no XDVDFS volume found)")
        self.f.seek(self.base + 32 * SECTOR + len(MAGIC))
        self.root_sector, self.root_size = struct.unpack("<II", self.f.read(8))

    def _read(self, sector, size):
        self.f.seek(self.base + sector * SECTOR)
        return self.f.read(size)

    def walk(self, sector=None, size=None, prefix=""):
        """Yield (path, is_dir, start_sector, size) for every entry, depth first."""
        if sector is None:
            sector, size = self.root_sector, self.root_size
        if size == 0:
            return
        data = self._read(sector, size)
        seen = set()
        stack = [0]
        entries = []
        while stack:
            off = stack.pop()
            if off in seen or off + 14 > len(data):
                continue
            seen.add(off)
            left, right, start, fsize, attr, nlen = struct.unpack_from("<HHIIBB", data, off)
            if left == 0xFFFF and right == 0xFFFF and start == 0xFFFFFFFF:
                continue  # padding
            name = data[off + 14: off + 14 + nlen].decode("latin-1")
            entries.append((name, attr, start, fsize))
            if left:
                stack.append(left * 4)
            if right:
                stack.append(right * 4)
        for name, attr, start, fsize in sorted(entries, key=lambda e: e[0].lower()):
            path = prefix + name
            is_dir = bool(attr & ATTR_DIRECTORY)
            yield path, is_dir, start, fsize
            if is_dir:
                yield from self.walk(start, fsize, path + "/")

    def extract_file(self, start, size, dest):
        os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
        self.f.seek(self.base + start * SECTOR)
        remaining = size
        with open(dest, "wb") as out:
            while remaining:
                chunk = self.f.read(min(remaining, 8 << 20))
                if not chunk:
                    raise IOError(f"image truncated while reading {dest}")
                out.write(chunk)
                remaining -= len(chunk)


def main(argv):
    if len(argv) < 3 or argv[1] not in ("list", "extract"):
        print(__doc__)
        return 2
    iso = XIso(argv[2])
    print(f"game partition at 0x{iso.base:X}", file=sys.stderr)
    if argv[1] == "list":
        for path, is_dir, start, size in iso.walk():
            print(f"{'<DIR>' if is_dir else size:>12}  {path}")
        return 0
    out_dir = argv[3]
    only = {p.replace("\\", "/").lower() for p in argv[4:]}
    count = total = 0
    for path, is_dir, start, size in iso.walk():
        if is_dir or (only and path.lower() not in only):
            continue
        iso.extract_file(start, size, os.path.join(out_dir, *path.split("/")))
        count += 1
        total += size
    print(f"extracted {count} files, {total / 2**20:.1f} MiB", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
