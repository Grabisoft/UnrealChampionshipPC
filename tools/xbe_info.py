"""Summarize an original Xbox executable (.xbe): headers, sections, XDK
libraries and kernel imports. Usage: python tools/xbe_info.py <default.xbe>"""
import struct
import sys

XOR_ENTRY_RETAIL, XOR_ENTRY_DEBUG = 0xA8FC57AB, 0x94859D4B
XOR_THUNK_RETAIL, XOR_THUNK_DEBUG = 0x5B6D40B6, 0xEFB1F152


def main(path):
    d = open(path, "rb").read()
    assert d[:4] == b"XBEH", "not an XBE"
    u32 = lambda o: struct.unpack_from("<I", d, o)[0]
    base = u32(0x104)
    va = lambda a: a - base  # header-mapped addresses -> file offsets

    entry_enc, thunk_enc = u32(0x128), u32(0x158)
    entry = entry_enc ^ XOR_ENTRY_RETAIL
    kind = "retail"
    if not (0x10000 <= entry < 0x4000000):
        entry, kind = entry_enc ^ XOR_ENTRY_DEBUG, "debug"
    thunk = thunk_enc ^ (XOR_THUNK_RETAIL if kind == "retail" else XOR_THUNK_DEBUG)

    cert = va(u32(0x118))
    title_id = u32(cert + 8)
    title = d[cert + 0xC: cert + 0xC + 80].decode("utf-16-le").split("\0")[0]
    regions = u32(cert + 0xA0)
    print(f"Title        : {title}")
    print(f"Title ID     : {title_id:08X}  ({chr(title_id >> 24)}{chr((title_id >> 16) & 0xFF)}-{title_id & 0xFFFF:03d})")
    print(f"Version      : {u32(cert + 0xAC):08X}   regions mask {regions:#x}")
    print(f"Build kind   : {kind}")
    print(f"Base / entry : {base:#010x} / {entry:#010x}")
    print(f"Image size   : {u32(0x10C) / 2**20:.2f} MiB in memory, file {len(d) / 2**20:.2f} MiB")
    print(f"Stack commit : {u32(0x13C):#x}   TLS dir {u32(0x12C):#x}")

    print("\nSections:")
    nsec, sec = u32(0x11C), va(u32(0x120))
    code = 0
    for i in range(nsec):
        o = sec + i * 56
        flags, vaddr, vsize, raw, rsize, name_addr = struct.unpack_from("<6I", d, o)
        name = d[va(name_addr):].split(b"\0")[0].decode("latin-1")
        tags = "".join(t for b, t in ((1, "W"), (2, "P"), (4, "X")) if flags & b)
        if flags & 4:
            code += vsize
        print(f"  {name:<12} {vaddr:#010x}  {vsize / 1024:9.1f} KiB  [{tags}]")
    print(f"  executable total: {code / 2**20:.2f} MiB")

    print("\nXDK libraries:")
    nlib, lib = u32(0x160), va(u32(0x164))
    for i in range(nlib):
        o = lib + i * 16
        name = d[o:o + 8].split(b"\0")[0].decode()
        maj, minor, build, flags = struct.unpack_from("<HHHH", d, o + 8)
        print(f"  {name:<9} {maj}.{minor}.{build}")

    # Kernel thunk table lives in a section; map it through the section list.
    def to_off(addr):
        for i in range(nsec):
            o = sec + i * 56
            _, vaddr, vsize, raw, rsize, _ = struct.unpack_from("<6I", d, o)
            if vaddr <= addr < vaddr + rsize:
                return raw + addr - vaddr
        return None

    t = to_off(thunk)
    imports = []
    while t is not None:
        v = u32(t)
        if v == 0:
            break
        imports.append(v & 0x7FFFFFFF)
        t += 4
    print(f"\nKernel imports: {len(imports)}")
    print("  ordinals:", " ".join(str(x) for x in imports))


if __name__ == "__main__":
    main(sys.argv[1])
