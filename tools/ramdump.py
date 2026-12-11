"""Dump the guest RAM of a running uc_recomp.exe (for debugging a frozen game).

    python tools/ramdump.py [out.bin] [size_mb]

Reads g_xbox_mem_offset from the live process (its address comes from
build/game/uc_recomp.map) and copies guest addresses 0..size from it.
"""
import ctypes, ctypes.wintypes as wt, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build" / "ram.bin"
size = (int(sys.argv[2]) if len(sys.argv) > 2 else 128) << 20

m = (ROOT / "build/game/uc_recomp.map").read_text(errors="replace")
pref = int(re.search(r"Preferred load address is ([0-9a-fA-F]+)", m).group(1), 16)
sym = int(re.search(r"\sg_xbox_mem_offset\s+([0-9a-fA-F]{16})", m).group(1), 16)

pid = None
for line in subprocess.run(["tasklist", "/FI", "IMAGENAME eq uc_recomp.exe", "/FO", "CSV", "/NH"],
                           capture_output=True, text=True).stdout.splitlines():
    if line.startswith('"uc_recomp.exe"'):
        pid = int(line.split('","')[1])
if not pid:
    sys.exit("uc_recomp.exe is not running")

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi")
k32.OpenProcess.restype = wt.HANDLE
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_size_t)]
h = k32.OpenProcess(0x0410, False, pid)          # QUERY_INFORMATION | VM_READ
mods = (ctypes.c_void_p * 1)(); need = wt.DWORD()
psapi.EnumProcessModules(h, mods, ctypes.sizeof(mods), ctypes.byref(need))
base = mods[0]

def rd(addr, n):
    buf = ctypes.create_string_buffer(n); got = ctypes.c_size_t()
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got))
    return buf.raw[:got.value] if ok else None

off = int.from_bytes(rd(base + sym - pref, 8), "little", signed=True)
print(f"pid {pid} base {base:#x} guest offset {off:#x}")
class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD), ("RegionSize", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD)]
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
# Sparse dump of every committed region in the guest's 4 GB window:
# records of <u32 guest addr><u32 length><bytes>.
total = 0
with open(out, "wb") as f:
    a = 0
    while a < (1 << 32):
        mbi = MBI()
        if not k32.VirtualQueryEx(h, ctypes.c_void_p(off + a), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            break
        start = mbi.BaseAddress - off; end = start + mbi.RegionSize
        if mbi.State == 0x1000 and not (mbi.Protect & 0x101):     # committed, not NOACCESS/GUARD
            s0 = max(start, 0); e0 = min(end, 1 << 32)
            for c in range(s0, e0, 1 << 20):
                n = min(1 << 20, e0 - c); d = rd(off + c, n)
                if d:
                    f.write(c.to_bytes(4, "little") + len(d).to_bytes(4, "little") + d); total += len(d)
        a = end
print(f"wrote {total >> 20} MB of committed guest memory to {out}")
