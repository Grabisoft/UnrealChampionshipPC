"""Build the game with the bundled llvm-mingw: no CMake, Ninja or Visual Studio.

    python scripts/build_clang.py [--clang <llvm-mingw folder>] [--out <folder>] [--jobs N]

Same sources and options as CMakeLists.txt with MINGW. Object files are kept, so an
interrupted build goes on where it stopped.
"""
import argparse
import concurrent.futures as cf
import os
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TK = ROOT / "tools" / "xboxrecomp" / "src"
LIBS = ("kernel", "audio", "usb", "apu", "video", "d3d", "input", "nv2a", "platform")
NOT_WINDOWS = {"d3d8_gl.c", "keyboard_sdl.c", "win32_compat.c", "fb_present_sdl.c"}
DEFINES = ["-DNOMINMAX", "-DWIN32_LEAN_AND_MEAN", "-D_WIN32_WINNT=0x0A00", "-DWINVER=0x0A00", "-DNTDDI_VERSION=0x0A00000C",
           "-DNDEBUG"]
FLAGS = ["-std=gnu11", "-fms-extensions", "-fno-strict-aliasing", "-fwrapv", "-fno-delete-null-pointer-checks",
         "-ffp-contract=off", "-w"]
LINK = ["d3d11", "d3dcompiler", "dxgi", "dxguid", "xinput1_4", "winmm", "dbghelp", "bcrypt", "ws2_32", "iphlpapi", "xaudio2_8",
        "hid", "setupapi", "mfplay", "mfplat", "mfreadwrite", "mfuuid", "mf", "ole32", "oleaut32", "uuid", "user32", "gdi32",
        "shell32", "advapi32", "kernel32", "m"]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class BuildError(RuntimeError):
    pass


def memory_gb():
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(f"v{i}", ctypes.c_ulonglong) for i in range(7)]
    s = Status(length=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.v1 / 2 ** 30           # available now


def run(cmd, cwd=ROOT, what="compiling"):
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       creationflags=NO_WINDOW)
    if r.returncode:
        text = r.stdout.decode("utf-8", "replace")
        raise BuildError(f"Error {r.returncode} {what}\n{text[-3000:]}")


def sources():
    out = [(p, ["-O3"]) for p in (*sorted((ROOT / "src").glob("*.c")), *sorted((ROOT / "src/recomp/gen").glob("*.c")))]
    for lib in LIBS:
        out += [(p, ["-O2"]) for p in sorted((TK / lib).glob("*.c")) if p.name not in NOT_WINDOWS]
    return out


def icon_object(clang, ico, work, name="icon"):
    """An .ico as a resource object (icon 1) to link into an exe."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    if Path(ico).resolve() != (work / f"{name}.ico").resolve():
        (work / f"{name}.ico").write_bytes(Path(ico).read_bytes())
    (work / f"{name}.rc").write_text(f'1 ICON "{name}.ico"\n')
    run([Path(clang) / "bin" / "llvm-windres.exe", "--no-preprocess", "--target=pe-x86-64", "-O", "coff", "-o", f"{name}.o",
         f"{name}.rc"], cwd=work)
    return work / f"{name}.o"


def build(clang, out, progress=print, jobs=None, cancelled=lambda: False, ico=None):
    """Compile and link; returns the exe's path. progress(done, total, name). With ico: the exe's
    icon, which the game window also shows."""
    out = Path(out)
    obj = out / "obj"
    obj.mkdir(parents=True, exist_ok=True)
    cc = Path(clang) / "bin" / "clang.exe"
    version = (ROOT / "tools" / "version.txt").read_text().strip()
    header = obj / "version.h"
    text = f'#define UC_VERSION "{version}"\n'
    if not header.exists() or header.read_text() != text:
        header.write_text(text)
    includes = [ROOT / "src", ROOT / "src/recomp", obj, TK.parent / "include", TK, *(TK / lib for lib in LIBS)]
    common = [cc, "--target=x86_64-w64-mingw32", *DEFINES, *FLAGS, *(f"-I{i}" for i in includes),
              "-include", ROOT / "src" / "mingw_compat.h"]
    newest_header = max(p.stat().st_mtime for d in (ROOT / "src", TK) for p in d.rglob("*.h"))
    todo, objects = [], []
    for src, opt in sources():
        o = obj / (f"{src.parent.name}_{src.stem}.o")
        objects.append(o)
        if not o.exists() or o.stat().st_mtime < max(src.stat().st_mtime, newest_header):
            todo.append((src, opt, o))
    todo.sort(key=lambda t: -t[0].stat().st_size)      # the big ones first: an even finish
    total, done, lock = len(objects), len(objects) - len(todo), threading.Lock()
    if jobs is None:
        # A generated file takes up to about 1 GB while it compiles.
        jobs = max(1, min(os.cpu_count() or 4, int(memory_gb() / 1.0)))
    progress(done, total, "")

    def one(item):
        nonlocal done
        src, opt, o = item
        if cancelled():
            raise BuildError("cancelled")
        part = o.with_suffix(".part")
        run([*common, *opt, "-c", "-o", part, src], what=f"compiling {src.name}")
        os.replace(part, o)                            # never a half-written object
        with lock:
            done += 1
            progress(done, total, src.name)
    with cf.ThreadPoolExecutor(jobs) as pool:
        futures = [pool.submit(one, t) for t in todo]
        try:
            for f in cf.as_completed(futures):
                f.result()
        except BaseException:
            for f in futures:
                f.cancel()
            raise
    exe = out / "uc_recomp.exe"
    rsp = obj / "link.rsp"                             # the command line would be too long
    quoted = ['"' + str(o).replace("\\", "/") + '"' for o in objects]
    own = sum(1 for src, _ in sources() if TK not in src.parents)
    # The toolkit's objects as a library: only the ones the game uses are linked.
    lib = obj / "libtoolkit.a"
    lib.unlink(missing_ok=True)
    rsp.write_text("\n".join(quoted[own:]), encoding="utf-8")
    run([Path(clang) / "bin" / "llvm-ar.exe", "qcs", lib, f"@{rsp}"], what="joining the toolkit")
    res = []
    if ico and Path(ico).exists():
        res = ['"' + str(icon_object(clang, ico, obj, "game_icon")).replace("\\", "/") + '"']
    rsp.write_text("\n".join([*quoted[:own], *res, '"' + str(lib).replace("\\", "/") + '"']), encoding="utf-8")
    run([cc, "--target=x86_64-w64-mingw32", "-mwindows", "-Wl,--stack,67108864", f"-Wl,-Map,{obj / 'uc_recomp.map'}", "-o", exe,
         f"@{rsp}", *(f"-l{x}" for x in LINK)], what="linking the game")
    return exe


def build_stub(clang, exe, ico=None, work=None):
    """The small exe that opens the launcher, with an icon if there is one."""
    binaries, work = Path(clang) / "bin", Path(work or ROOT / "build")
    work.mkdir(parents=True, exist_ok=True)
    extra = [icon_object(clang, ico, work)] if ico else []
    run([binaries / "clang.exe", "--target=x86_64-w64-mingw32", "-O2", "-s", "-municode", "-mwindows", "-o", exe,
         ROOT / "tools/setup/stub.c", *extra])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clang", default=str(ROOT / "runtime" / "llvm-mingw"))
    ap.add_argument("--out", default=str(ROOT / "build" / "game"))
    ap.add_argument("--jobs", type=int)
    ap.add_argument("--icon", help="an .ico for the exe and the game window")
    a = ap.parse_args()
    try:
        exe = build(a.clang, a.out, lambda d, t, n: print(f"[{d}/{t}] {n}", flush=True), a.jobs, ico=a.icon)
    except BuildError as e:
        sys.exit(str(e))
    print(exe)


if __name__ == "__main__":
    main()
