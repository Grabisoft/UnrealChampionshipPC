"""Run the xboxrecomp pipeline on assets/default.xbe, one logged stage at a time.

    build\\venv\\Scripts\\python scripts/prepare.py [--from-stage parse|disasm|identify|abi|eh|recompile]

Logs go to build/prepare_<stage>.log. Modelled on ClydeyEXE/uc2-recomp (MIT).
"""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TK = ROOT / "tools" / "xboxrecomp"
XBE = str(ROOT / "assets" / "default.xbe")
GEN = ROOT / "src" / "recomp" / "gen"
EXTRA = "D3D,D3DX,XGRPH,DSOUND,WMADEC,WMVDEC,XACTENG,XONLINE,XNET,XPP"

STAGES = [
    ("parse", ["-m", "tools.xbe_parser", XBE, "--json", str(ROOT / "assets" / "default_analysis.json")]),
    ("disasm", ["-m", "tools.disasm", XBE, "--text-only", "--force", "-v", "--extra-sections", EXTRA,
                "--seed-functions", str(ROOT / "scripts" / "seeds_manual.json")]),
    ("identify", ["-m", "tools.func_id", XBE, "-v"]),
    ("abi", ["-m", "tools.abi_analysis", XBE, "-v"]),
    ("eh", ["-I", str(ROOT / "tools" / "add_eh_entries.py"),
            str(TK / "tools" / "disasm" / "output" / "functions.json"), str(ROOT / "build" / "functions_eh.json")]),
    ("recompile", ["-m", "tools.recomp", XBE, "--all", "--split", "250", "--game-name", "Unreal Championship",
                   "--gen-dir", str(GEN), "--functions", str(ROOT / "build" / "functions_eh.json"),
                   "--exclude-manual", str(ROOT / "src" / "recomp_manual.c")]),
]


HUGE_LINES = 20000  # generated functions longer than this compile for an hour+ with /d2OptimizeHugeFunctions


def deoptimize_huge_functions():
    """Wrap very long generated functions in #pragma optimize("", off).

    tools.recomp only does this by instruction count (RECOMP_UNOPTIMIZED_INSNS); UC1's
    sub_00318D8E (XGRPH, 38k lines) is under that count but stalled MSVC for over an hour."""
    import re
    head = re.compile(r"^(?:void|uint32_t|static\b.*)\s+sub_[0-9A-F]+\(.*\)\s*$")
    for path in sorted(GEN.glob("recomp_[0-9]*.c")):
        lines = path.read_text(encoding="utf-8").split("\n")
        starts = [i for i, l in enumerate(lines) if head.match(l)] + [len(lines)]
        wrap = [(a, b) for a, b in zip(starts, starts[1:]) if b - a > HUGE_LINES
                and not (a > 0 and lines[a - 1].startswith("#pragma optimize"))]
        if not wrap:
            continue
        for a, b in reversed(wrap):
            lines[b:b] = ['#pragma optimize("", on)']
            lines[a:a] = ['#pragma optimize("", off)']
            print(f"  unoptimized: {lines[a + 1].strip()} ({b - a} lines) in {path.name}", flush=True)
        path.write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--from-stage", choices=[n for n, _ in STAGES], default="parse")
    ap.add_argument("--only", action="store_true", help="run just that one stage")
    args = ap.parse_args()
    (ROOT / "build").mkdir(exist_ok=True)
    GEN.mkdir(parents=True, exist_ok=True)
    names = [n for n, _ in STAGES]
    todo = STAGES[names.index(args.from_stage):]
    if args.only:
        todo = todo[:1]
    for name, argv in todo:
        # The recompiler rewrites every chunk; keep timestamps of byte-identical
        # files so a one-function change does not rebuild all 80 (~1 h).
        import hashlib, os
        keep = {}
        if name == "recompile":
            for f in GEN.glob("*"):
                if f.is_file():
                    st = f.stat()
                    keep[f.name] = (hashlib.sha256(f.read_bytes()).digest(), st.st_atime_ns, st.st_mtime_ns)
        log = ROOT / "build" / f"prepare_{name}.log"
        print(f"[{name}] -> {log}", flush=True)
        with log.open("w", encoding="utf-8") as fh:
            rc = subprocess.run([sys.executable, "-X", "utf8", "-u", *argv], cwd=TK, stdout=fh, stderr=subprocess.STDOUT).returncode
        if rc:
            print(log.read_text(encoding="utf-8", errors="replace")[-4000:], file=sys.stderr)
            print(f"[{name}] FAILED rc={rc}", flush=True)
            return rc
        print(f"[{name}] ok", flush=True)
        if name == "recompile":
            deoptimize_huge_functions()
            changed = 0
            for fname, (digest, at, mt) in keep.items():
                f = GEN / fname
                if f.is_file() and hashlib.sha256(f.read_bytes()).digest() == digest:
                    os.utime(f, ns=(at, mt))
                else:
                    changed += 1
            print(f"  {changed} generated files changed", flush=True)
    return 0


if len(sys.argv) > 1 and sys.argv[1] == "--deopt-only":
    deoptimize_huge_functions()
    sys.exit(0)


if __name__ == "__main__":
    sys.exit(main())
