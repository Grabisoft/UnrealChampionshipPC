"""Put together the download for players (maintainers only).

    python tools/release/make_release.py --work <empty folder> [--no-zip]

Fetches the official llvm-mingw, Python (embeddable) and capstone, checks their SHA-256, keeps
only what the setup needs, adds this project's sources and Setup.exe, and writes
UnrealChampionshipPC-<version>.zip. Tcl/Tk comes from the Python running this script (3.12).
Nothing of the game is included: check() stops the release if anything of it shows up.
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import build_clang  # noqa: E402

VERSION = (ROOT / "tools/version.txt").read_text().strip()
LLVM = ("https://github.com/mstorsjo/llvm-mingw/releases/download/20260616/llvm-mingw-20260616-ucrt-x86_64.zip",
        "b9b68a4d276e16fa25802aaba458e4638f64b3884c290aaccdc2d87083b6ca35")
PYTHON = ("https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
          "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3")
LLVM_BIN = ("clang.exe", "clang-22.exe", "ld.lld.exe", "llvm-ar.exe", "llvm-windres.exe", "llvm-rc.exe", "libLLVM-22.dll", "libclang-cpp.dll",
            "libc++.dll", "libunwind.dll", "libffi-8.dll", "zlib1.dll", "libwinpthread-1.dll", "x86_64-w64-windows-gnu.cfg",
            "x86_64-w64-mingw32.cfg", "mingw32-common.cfg", "x86_64-pc-windows-gnu.cfg")
# The sources that go in: everything git tracks here, less the test and release tools.
SKIP = ("STATUS.md", "HANDOFF.md", "PENDIENTES.md", "CLAUDE.md", "Launcher.cmd", "Play.cmd", "tools/drive.ps1", "tools/play.ps1", "tools/watch.ps1", "tools/vpad.py",
        "tools/lan2.py", "tools/stacks.py", "tools/ramdump.py", "tools/xemu_ref.py", "tools/view_shift.py", "tools/xbe_info.py",
        "tools/test_", "tools/make_pages.py", "tools/make_backup.py", "tools/release/", "scripts/patch_relaunch.py", "scripts/exe_icon.py", "patches/", ".git")
TOOLKIT = ("src", "include", "templates", "LICENSES", "LICENSE", "NOTICE", "CONTRIBUTORS.md", "README.md", "CMakeLists.txt", "cmake",
           "tools/__init__.py", "tools/xbe_parser", "tools/disasm", "tools/func_id", "tools/abi_analysis", "tools/recomp")
GAME_EXT = {".iso", ".xiso", ".xbe", ".xbx", ".xwb", ".xsb", ".wmv", ".umx", ".utx", ".uax", ".usx", ".ukx", ".unr", ".u", ".ka",
            ".int", ".tga", ".ini"}


def fetch(url, sha, folder):
    dest = folder / url.rsplit("/", 1)[1]
    if not dest.exists():
        print("fetching", url, flush=True)
        urllib.request.urlretrieve(url, dest)
    got = hashlib.sha256(dest.read_bytes()).hexdigest()
    if sha and got != sha:
        sys.exit(f"{dest.name}: SHA-256 is {got}, expected {sha}")
    print(dest.name, got)
    return dest


def take_llvm(archive, dest):
    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            rel = name.split("/", 1)[1]
            p = rel.split("/")
            keep = (rel == "LICENSE.TXT" or (p[0] == "bin" and p[-1] in LLVM_BIN)
                    or (p[0] == "include" and not rel.startswith("include/c++/"))
                    or rel.startswith("x86_64-w64-mingw32/lib/") or rel.startswith("x86_64-w64-mingw32/include/")
                    or rel.startswith("lib/clang/22/include/") or rel == "lib/clang/22/lib/windows/libclang_rt.builtins-x86_64.a")
            if keep and not name.endswith("/"):
                out = dest / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(z.read(name))


def take_python(archive, dest, work):
    with zipfile.ZipFile(archive) as z:
        z.extractall(dest)
    for name in ("sqlite3.dll", "_sqlite3.pyd", "_msi.pyd", "libcrypto-3.dll", "libssl-3.dll", "_ssl.pyd"):
        (dest / name).unlink(missing_ok=True)
    home = Path(sys.base_prefix)
    for name in ("_tkinter.pyd", "tcl86t.dll", "tk86t.dll", "zlib1.dll"):
        shutil.copy2(home / "DLLs" / name, dest / name)
    for sub in ("tcl8.6", "tk8.6", "tcl8"):
        shutil.copytree(home / "tcl" / sub, dest / "tcl" / sub, ignore=shutil.ignore_patterns("demos", "tzdata", "msgs", "images"))
    site = dest / "site"
    shutil.copytree(home / "Lib" / "tkinter", site / "tkinter", ignore=shutil.ignore_patterns("test", "__pycache__", "idlelib"))
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--only-binary=:all:", "--target", str(site),
                    "capstone==5.0.7", "pillow==13.0.0", "pypdfium2==5.15.2"], check=True)   # manual viewer: PDF -> pages
    # This Python's whole search path (with the toolkit's modules): not the player's own packages.
    (dest / "python312._pth").write_text("python312.zip\n.\nsite\n..\\..\\tools\\xboxrecomp\n")


def copy_sources(dest):
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    for rel in filter(None, tracked):
        if rel == "tools/xboxrecomp" or rel.startswith(SKIP):
            continue
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dest / rel)
    ignore = shutil.ignore_patterns("output", "__pycache__", "*.rej", "*.orig", "test_*", "tests", "*.pyc")
    for rel in TOOLKIT:
        src, out = ROOT / "tools/xboxrecomp" / rel, dest / "tools/xboxrecomp" / rel
        if src.is_dir():
            shutil.copytree(src, out, ignore=ignore)
        elif src.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, out)


def check(top):
    """No game content and no trace of the maintainer's PC may leave."""
    bad, me = [], [os.environ.get("USERNAME", "").lower()]
    email = subprocess.run(["git", "config", "user.email"], cwd=ROOT, capture_output=True, text=True).stdout.strip().lower()
    me = [w.encode() for w in (*me, email) if len(w) > 3]
    ours = top / "files"
    disc = {p.name.lower() for p in (ROOT / "extracted").rglob("*") if p.is_file()} if (ROOT / "extracted").exists() else set()
    for p in top.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(top).as_posix()
        if rel.startswith("files/runtime/"):
            theirs = True
        else:
            theirs = False
            if p.suffix.lower() in GAME_EXT or p.name.lower() in disc or "/gen/" in rel:
                bad.append(f"{rel}: looks like game content")
        data = p.read_bytes().lower()
        if any(w in data or w.decode().encode("utf-16-le") in data for w in me) and not theirs:
            bad.append(f"{rel}: has the maintainer's user name or e-mail")
        if data[:4] == b"xbeh" or data[:4] == b"xpr0":
            bad.append(f"{rel}: Xbox file")
    if bad:
        sys.exit("RELEASE STOPPED\n  " + "\n  ".join(bad))
    print("check: no game content, no personal data")
    return ours


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", required=True)
    ap.add_argument("--no-zip", action="store_true")
    ap.add_argument("--personal-icon", metavar="ICO",
                    help="a PRIVATE copy for the owner only: this .ico on Setup.exe, the launcher and the game. "
                         "Never publish what it makes (the zip's name ends in -personal)")
    a = ap.parse_args()
    if sys.version_info[:2] != (3, 12):
        sys.exit("run this with Python 3.12 (its Tcl/Tk is copied)")
    work = Path(a.work).resolve()
    name = f"UnrealChampionshipPC-{VERSION}" + ("-personal" if a.personal_icon else "")
    downloads, top = work / "downloads", work / name
    downloads.mkdir(parents=True, exist_ok=True)
    if top.exists():
        sys.exit(f"{top} exists: use another --work folder")
    files = top / "files"
    llvm, python = fetch(*LLVM, downloads), fetch(*PYTHON, downloads)
    take_llvm(llvm, files / "runtime/llvm-mingw")
    take_python(python, files / "runtime/python", work)
    copy_sources(files)
    ico = files / "tools/launcher/logo.ico"         # the project's logo; the personal copy's own wins
    if not ico.exists():
        ico = None
    if a.personal_icon:
        ico = files / "custom/icon.ico"              # the launcher uses it for itself and the game
        ico.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(a.personal_icon, ico)
    build_clang.build_stub(files / "runtime/llvm-mingw", top / "Setup.exe", ico, work=work / "stub")
    for name in ("LICENSE", "NOTICE.md"):
        if (ROOT / name).exists():
            shutil.copy2(ROOT / name, top / name)
    if (ROOT / "tools/setup/READ ME FIRST.txt").exists():
        shutil.copy2(ROOT / "tools/setup/READ ME FIRST.txt", top / "READ ME FIRST.txt")
    check(top)
    size = sum(p.stat().st_size for p in top.rglob("*") if p.is_file())
    print(f"{top}: {size / 2 ** 20:.0f} MB")
    if not a.no_zip:
        z = work / f"{top.name}.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
            for p in sorted(top.rglob("*")):
                if p.is_file():
                    out.write(p, f"{top.name}/{p.relative_to(top).as_posix()}")
        print(f"{z}: {z.stat().st_size / 2 ** 20:.0f} MB, SHA-256 {hashlib.sha256(z.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
