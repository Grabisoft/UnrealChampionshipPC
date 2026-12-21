"""Sampling profiler for a running game: where each busy thread spends its time.

    python tools/profile.py <pid or exe name> [seconds=15] [depth=10]

Suspends each thread ~100 times a second, walks its stack (tools/stacks.py, symbols from build/game), and prints
per thread the leaf functions (self time) and the functions on the stack (inclusive), busiest threads first.
Threads that are only waiting (leaf in Nt/Zw wait, sleep or Wait functions) are counted as idle."""
import collections, ctypes as C, os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
import stacks as S

WATCH = os.environ.get("PROF_WATCH", "")     # a leaf (prefix) whose callers to print, e.g. 0x7FFB
IDLE = ("NtWait", "ZwWait", "NtDelay", "ZwDelay", "NtRemoveIo", "ZwRemoveIo", "NtUserMsgWait", "SleepConditionVariable",
        "WaitForSingleObject", "WaitForMultipleObjects", "RtlSleep", "NtSignalAndWait", "ZwSignalAndWait")


def main():
    pid = S.find_pid(sys.argv[1]); secs = float(sys.argv[2]) if len(sys.argv) > 2 else 15
    depth = int(sys.argv[3]) if len(sys.argv) > 3 else 10
    hp = S.k32.OpenProcess(S.PROCESS_ALL, False, pid)
    S.dbg.SymSetOptions(0x2)
    spath = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "build", "game")).encode()
    S.dbg.SymInitialize(hp, spath, True)
    mods = (C.c_void_p * 1)(); need = C.c_ulong()
    C.WinDLL("psapi").EnumProcessModules(hp, mods, C.sizeof(mods), C.byref(need)); S.MODBASE = mods[0] or 0
    snap = S.k32.CreateToolhelp32Snapshot(S.TH32CS_SNAPTHREAD, 0); te = S.THREADENTRY32(); te.dwSize = C.sizeof(te)
    tids = []; ok = S.k32.Thread32First(snap, C.byref(te))
    while ok:
        if te.th32OwnerProcessID == pid: tids.append(te.th32ThreadID)
        ok = S.k32.Thread32Next(snap, C.byref(te))
    hts = {t: S.k32.OpenThread(S.THREAD_ALL, False, t) for t in tids}
    leaf = collections.defaultdict(collections.Counter); incl = collections.defaultdict(collections.Counter)
    busy = collections.Counter(); total = collections.Counter(); cache = {}; chains = collections.Counter()
    raw = C.create_string_buffer(C.sizeof(S.CONTEXT) + 16); ctx = S.CONTEXT.from_address((C.addressof(raw) + 15) & ~15)
    name = lambda a: cache.setdefault(a, S.sym(hp, a).split("+0x")[0])
    t_end = time.time() + secs
    while time.time() < t_end:
        for tid, ht in hts.items():
            if S.k32.SuspendThread(ht) == 0xFFFFFFFF: continue
            ctx.ContextFlags = S.CONTEXT_FULL; frames = []
            if S.k32.GetThreadContext(ht, C.byref(ctx)):
                sf = S.STACKFRAME64()
                sf.AddrPC.Offset, sf.AddrPC.Mode = ctx.Rip, 3
                sf.AddrFrame.Offset, sf.AddrFrame.Mode = ctx.Rbp, 3
                sf.AddrStack.Offset, sf.AddrStack.Mode = ctx.Rsp, 3
                for _ in range(depth):
                    if not S.dbg.StackWalk64(S.IMAGE_FILE_MACHINE_AMD64, hp, ht, C.byref(sf), C.byref(ctx), None,
                                             C.cast(S.FTA, C.c_void_p), C.cast(S.GMB, C.c_void_p), None) or not sf.AddrPC.Offset:
                        break
                    frames.append(name(sf.AddrPC.Offset))
            S.k32.ResumeThread(ht)
            if not frames: continue
            total[tid] += 1
            if any(frames[0].startswith(p) or p in frames[0] for p in IDLE) or any(p in f for f in frames[:3] for p in IDLE):
                continue
            busy[tid] += 1; leaf[tid][frames[0]] += 1
            if WATCH and frames[0].startswith(WATCH) and any(os.environ.get("PROF_IN", "") in f for f in frames): chains[" < ".join(frames[:9])] += 1
            for f in set(frames): incl[tid][f] += 1
        time.sleep(0.01)
    for tid, n in busy.most_common(int(os.environ.get("PROF_THREADS", "4"))):
        print(f"=== thread {tid}: busy {n}/{total[tid]} samples ({100 * n / max(1, total[tid]):.0f}%)")
        print("  self:      " + "; ".join(f"{f} {100 * c / n:.0f}%" for f, c in leaf[tid].most_common(int(os.environ.get("PROF_TOP", "14")))))
        print("  inclusive: " + "; ".join(f"{f} {100 * c / n:.0f}%" for f, c in incl[tid].most_common(int(os.environ.get("PROF_TOP", "16")))))
    if WATCH:
        print("callers of", WATCH)
        for ch, c in chains.most_common(12): print(f"  {c:5d}  {ch}")
        return


    if WATCH:
        print("callers of", WATCH)
        for ch, c in chains.most_common(12): print(f"  {c:5d}  {ch}")


if __name__ == "__main__":
    main()
