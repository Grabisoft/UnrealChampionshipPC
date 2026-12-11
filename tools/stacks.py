"""Print the native call stack of every thread of a running process, with PDB symbols.

    python tools/stacks.py <pid or exe name> [max_frames]

Uses dbghelp (StackWalk64 + SymFromAddr). Recompiled guest functions show up as
sub_XXXXXXXX, so a hung boot shows which guest function each thread is waiting in.
"""
import ctypes as C
import ctypes.wintypes as W
import subprocess
import sys

k32 = C.WinDLL("kernel32", use_last_error=True)
dbg = C.WinDLL("dbghelp", use_last_error=True)

PROCESS_ALL = 0x1F0FFF
THREAD_ALL = 0x1F03FF
TH32CS_SNAPTHREAD = 4
CONTEXT_FULL = 0x10000B
IMAGE_FILE_MACHINE_AMD64 = 0x8664


class THREADENTRY32(C.Structure):
    _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("th32ThreadID", W.DWORD),
                ("th32OwnerProcessID", W.DWORD), ("tpBasePri", C.c_long), ("tpDeltaPri", C.c_long),
                ("dwFlags", W.DWORD)]


class M128A(C.Structure):
    _fields_ = [("Low", C.c_uint64), ("High", C.c_int64)]


class CONTEXT(C.Structure):
    _pack_ = 16
    _fields_ = [("P1Home", C.c_uint64), ("P2Home", C.c_uint64), ("P3Home", C.c_uint64),
                ("P4Home", C.c_uint64), ("P5Home", C.c_uint64), ("P6Home", C.c_uint64),
                ("ContextFlags", W.DWORD), ("MxCsr", W.DWORD),
                ("SegCs", W.WORD), ("SegDs", W.WORD), ("SegEs", W.WORD), ("SegFs", W.WORD),
                ("SegGs", W.WORD), ("SegSs", W.WORD), ("EFlags", W.DWORD),
                ("Dr0", C.c_uint64), ("Dr1", C.c_uint64), ("Dr2", C.c_uint64), ("Dr3", C.c_uint64),
                ("Dr6", C.c_uint64), ("Dr7", C.c_uint64),
                ("Rax", C.c_uint64), ("Rcx", C.c_uint64), ("Rdx", C.c_uint64), ("Rbx", C.c_uint64),
                ("Rsp", C.c_uint64), ("Rbp", C.c_uint64), ("Rsi", C.c_uint64), ("Rdi", C.c_uint64),
                ("R8", C.c_uint64), ("R9", C.c_uint64), ("R10", C.c_uint64), ("R11", C.c_uint64),
                ("R12", C.c_uint64), ("R13", C.c_uint64), ("R14", C.c_uint64), ("R15", C.c_uint64),
                ("Rip", C.c_uint64), ("FltSave", C.c_byte * 512), ("VectorRegister", M128A * 26),
                ("VectorControl", C.c_uint64), ("DebugControl", C.c_uint64),
                ("LastBranchToRip", C.c_uint64), ("LastBranchFromRip", C.c_uint64),
                ("LastExceptionToRip", C.c_uint64), ("LastExceptionFromRip", C.c_uint64)]


class ADDRESS64(C.Structure):
    _fields_ = [("Offset", C.c_uint64), ("Segment", W.WORD), ("Mode", C.c_int)]


class KDHELP64(C.Structure):
    _fields_ = [("data", C.c_uint64 * 24)]


class STACKFRAME64(C.Structure):
    _fields_ = [("AddrPC", ADDRESS64), ("AddrReturn", ADDRESS64), ("AddrFrame", ADDRESS64),
                ("AddrStack", ADDRESS64), ("AddrBStore", ADDRESS64), ("FuncTableEntry", C.c_void_p),
                ("Params", C.c_uint64 * 4), ("Far", W.BOOL), ("Virtual", W.BOOL),
                ("Reserved", C.c_uint64 * 3), ("KdHelp", KDHELP64)]


class SYMBOL_INFO(C.Structure):
    _fields_ = [("SizeOfStruct", W.ULONG), ("TypeIndex", W.ULONG), ("Reserved", C.c_uint64 * 2),
                ("Index", W.ULONG), ("Size", W.ULONG), ("ModBase", C.c_uint64), ("Flags", W.ULONG),
                ("Value", C.c_uint64), ("Address", C.c_uint64), ("Register", W.ULONG),
                ("Scope", W.ULONG), ("Tag", W.ULONG), ("NameLen", W.ULONG), ("MaxNameLen", W.ULONG),
                ("Name", C.c_char * 256)]


k32.OpenProcess.restype = W.HANDLE
k32.OpenThread.restype = W.HANDLE
k32.CreateToolhelp32Snapshot.restype = W.HANDLE
dbg.SymFunctionTableAccess64.restype = C.c_void_p
dbg.SymFunctionTableAccess64.argtypes = [W.HANDLE, C.c_uint64]
dbg.SymGetModuleBase64.restype = C.c_uint64
dbg.SymGetModuleBase64.argtypes = [W.HANDLE, C.c_uint64]
dbg.SymFromAddr.argtypes = [W.HANDLE, C.c_uint64, C.POINTER(C.c_uint64), C.POINTER(SYMBOL_INFO)]
FTA = C.WINFUNCTYPE(C.c_void_p, W.HANDLE, C.c_uint64)(("SymFunctionTableAccess64", dbg))
GMB = C.WINFUNCTYPE(C.c_uint64, W.HANDLE, C.c_uint64)(("SymGetModuleBase64", dbg))
dbg.StackWalk64.argtypes = [W.DWORD, W.HANDLE, W.HANDLE, C.POINTER(STACKFRAME64), C.c_void_p,
                            C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p]


def find_pid(arg):
    if arg.isdigit():
        return int(arg)
    out = subprocess.run(["tasklist", "/fi", f"imagename eq {arg}", "/fo", "csv", "/nh"],
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = line.strip('"').split('","')
        if len(parts) > 1 and parts[1].isdigit():
            return int(parts[1])
    sys.exit(f"process {arg} not found")


_MAP = None


def map_symbols():
    """(rva, name) sorted, from build/game/uc_recomp.map (linker /MAP)."""
    import bisect, os, re
    global _MAP
    if _MAP is None:
        path = os.path.join(os.path.dirname(__file__), "..", "build", "game", "uc_recomp.map")
        base, rows = 0x140000000, []
        for line in open(path, errors="replace"):
            m = re.search(r"Preferred load address is ([0-9a-fA-F]+)", line)
            if m:
                base = int(m.group(1), 16)
            m = re.match(r"\s+[0-9a-fA-F]{4}:[0-9a-fA-F]+\s+(\S+)\s+([0-9a-fA-F]{16})\s", line)
            if m:
                rows.append((int(m.group(2), 16) - base, m.group(1)))
        rows.sort()
        _MAP = ([r for r, _ in rows], [n for _, n in rows])
    return _MAP


MODBASE = 0


def sym(hp, addr):
    si = SYMBOL_INFO()
    si.SizeOfStruct = C.sizeof(SYMBOL_INFO) - 256 + 1
    si.MaxNameLen = 255
    disp = C.c_uint64()
    if dbg.SymFromAddr(hp, addr, C.byref(disp), C.byref(si)):
        return f"{si.Name.decode()}+0x{disp.value:X}"
    import bisect
    rvas, names = map_symbols()
    rva = addr - MODBASE
    i = bisect.bisect_right(rvas, rva) - 1
    if MODBASE and 0 <= i and rva - rvas[i] < 0x400000:
        return f"{names[i]}+0x{rva - rvas[i]:X}"
    return f"0x{addr:X}"


def main():
    pid = find_pid(sys.argv[1])
    maxf = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    hp = k32.OpenProcess(PROCESS_ALL, False, pid)
    dbg.SymSetOptions(0x2 | 0x10)  # UNDNAME | LOAD_LINES
    import os
    spath = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "build", "game")).encode()
    if not dbg.SymInitialize(hp, spath, True):
        sys.exit(f"SymInitialize failed {C.get_last_error()}")
    global MODBASE
    mods = (C.c_void_p * 1)()
    need = W.DWORD()
    C.WinDLL("psapi").EnumProcessModules(hp, mods, C.sizeof(mods), C.byref(need))
    MODBASE = mods[0] or 0
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
    te = THREADENTRY32()
    te.dwSize = C.sizeof(te)
    tids = []
    ok = k32.Thread32First(snap, C.byref(te))
    while ok:
        if te.th32OwnerProcessID == pid:
            tids.append(te.th32ThreadID)
        ok = k32.Thread32Next(snap, C.byref(te))
    only = sys.argv[3:]
    for tid in tids:
        if only and str(tid) not in only:
            continue
        ht = k32.OpenThread(THREAD_ALL, False, tid)
        k32.SuspendThread(ht)
        raw = C.create_string_buffer(C.sizeof(CONTEXT) + 16)  # CONTEXT must be 16-byte aligned
        ctx = CONTEXT.from_address((C.addressof(raw) + 15) & ~15)
        ctx.ContextFlags = CONTEXT_FULL
        frames = []
        if k32.GetThreadContext(ht, C.byref(ctx)):
            sf = STACKFRAME64()
            sf.AddrPC.Offset, sf.AddrPC.Mode = ctx.Rip, 3
            sf.AddrFrame.Offset, sf.AddrFrame.Mode = ctx.Rbp, 3
            sf.AddrStack.Offset, sf.AddrStack.Mode = ctx.Rsp, 3
            for _ in range(maxf):
                if not dbg.StackWalk64(IMAGE_FILE_MACHINE_AMD64, hp, ht, C.byref(sf), C.byref(ctx),
                                       None, C.cast(FTA, C.c_void_p), C.cast(GMB, C.c_void_p), None):
                    break
                if not sf.AddrPC.Offset:
                    break
                frames.append(sym(hp, sf.AddrPC.Offset))
        k32.ResumeThread(ht)
        k32.CloseHandle(ht)
        print(f"--- thread {tid}")
        for f in frames:
            print("   ", f)


if __name__ == "__main__":
    main()
