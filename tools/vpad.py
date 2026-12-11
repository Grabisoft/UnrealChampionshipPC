"""Drive uc_recomp.exe through its virtual pad, without touching the desktop.

The game reads port 0 from the shared memory "uc_recomp_vpad" (RECOMP_VPAD=1),
opens behind the other windows and is captured with PrintWindow, so the user
can keep using the PC during a test.

    from vpad import Game
    g = Game(page="build/antalus_page.bin"); g.tap(A); g.set(ly=1.0); g.shot("x")
"""
import ctypes, ctypes.wintypes as wt, mmap, os, re, struct, subprocess, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UP, DOWN, LEFT, RIGHT, START, BACK, LTHUMB, RTHUMB = (1 << i for i in range(8))
LB, RB, A, B, X, Y = 0x100, 0x200, 0x1000, 0x2000, 0x4000, 0x8000
u32, g32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
u32.SetProcessDPIAware()
u32.GetWindowDpiAwarenessContext.restype = ctypes.c_void_p
for f, r, a in [(u32.GetDC, wt.HDC, [wt.HWND]), (g32.CreateCompatibleDC, wt.HDC, [wt.HDC]),
                (g32.CreateCompatibleBitmap, wt.HBITMAP, [wt.HDC, ctypes.c_int, ctypes.c_int]),
                (g32.SelectObject, wt.HGDIOBJ, [wt.HDC, wt.HGDIOBJ]), (g32.DeleteObject, wt.BOOL, [wt.HGDIOBJ]),
                (g32.DeleteDC, wt.BOOL, [wt.HDC]), (u32.ReleaseDC, ctypes.c_int, [wt.HWND, wt.HDC]),
                (u32.PrintWindow, wt.BOOL, [wt.HWND, wt.HDC, wt.UINT]),
                (g32.GetDIBits, ctypes.c_int, [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT])]:
    f.restype, f.argtypes = r, a

BASE_ENV = dict(RECOMP_EXT_VMA="1", RECOMP_AC97_READY="1", RECOMP_PB_EXEC="1", RECOMP_VBLANK="paced",
                RECOMP_PB_WALK="dma", RECOMP_GUEST_CPUS="2", RECOMP_HEAP_RECLAIM="1", RECOMP_DISPATCH_GATE="1",
                RECOMP_FB_WINDOW="1", RECOMP_USB="1", RECOMP_D3D_PRESENT="1", RECOMP_APU_MIXDOWN_ALL="1",
                RECOMP_VPAD="1", RECOMP_LOG="test_log.txt")


class Game:
    def __init__(self, page=None, name=None, **env):
        """name: a second instance at the same time (its own pad, log, TEMP)."""
        running = subprocess.run(["tasklist", "/FI", "IMAGENAME eq uc_recomp.exe", "/NH"], capture_output=True, text=True).stdout
        if "uc_recomp.exe" in running and not name:
            raise SystemExit("uc_recomp.exe is already running (the user's game?): not touching it")
        pad = "uc_recomp_vpad" + (f"_{name}" if name else "")
        self.shm = mmap.mmap(-1, 4096, pad)
        self.packet = 0
        self.state = dict(buttons=0, lt=0, rt=0, lx=0, ly=0, rx=0, ry=0)
        self._write()
        e = {k: v for k, v in os.environ.items() if not k.startswith("RECOMP_")}
        e.update(BASE_ENV)
        if name:
            tmp = ROOT / "build" / f"tmp_{name}"; tmp.mkdir(parents=True, exist_ok=True)
            e.update(RECOMP_VPAD_NAME=pad, RECOMP_LOG=f"test_log_{name}.txt", TEMP=str(tmp), TMP=str(tmp))
        e.update({k: str(v) for k, v in env.items()})
        if page: e["RECOMP_RELAUNCH_PAGE"] = str((ROOT / page).resolve())
        cwd = Path(os.environ.get("UC_CWD", str(ROOT)))     # a game installed somewhere else (with UC_EXE)
        self.log = cwd / e["RECOMP_LOG"]
        if self.log.exists(): self.log.unlink()
        self.p = subprocess.Popen([os.environ.get("UC_EXE", str(ROOT / "build/game/uc_recomp.exe"))], cwd=cwd, env=e,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.t0 = time.time()

    def _write(self):
        s = self.state; self.packet += 1
        ax = lambda v: max(-32768, min(32767, int(v * 32767)))
        self.shm.seek(0)
        self.shm.write(struct.pack("<IHBBhhhh", self.packet, s["buttons"], int(s["lt"] * 255), int(s["rt"] * 255),
                                   ax(s["lx"]), ax(s["ly"]), ax(s["rx"]), ax(s["ry"])))

    def set(self, **kw):
        self.state.update(kw); self._write()

    def rest(self): self.set(buttons=0, lt=0, rt=0, lx=0, ly=0, rx=0, ry=0)

    def tap(self, button=0, ms=120, **kw):
        old = dict(self.state)
        self.set(buttons=self.state["buttons"] | button, **kw); time.sleep(ms / 1000); self.set(**old); time.sleep(0.1)

    def pids(self):
        """This game's process and the ones it relaunched itself into."""
        class PE(ctypes.Structure):
            _fields_ = [("size", wt.DWORD), ("usage", wt.DWORD), ("pid", wt.DWORD), ("heap", ctypes.c_size_t), ("mod", wt.DWORD),
                        ("threads", wt.DWORD), ("parent", wt.DWORD), ("pri", ctypes.c_long), ("flags", wt.DWORD), ("exe", ctypes.c_char * 260)]
        k = ctypes.WinDLL("kernel32"); k.CreateToolhelp32Snapshot.restype = wt.HANDLE
        self._fam = getattr(self, "_fam", {self.p.pid}); live = set()
        h = k.CreateToolhelp32Snapshot(2, 0); e = PE(); e.size = ctypes.sizeof(PE); rows = []
        ok = k.Process32First(wt.HANDLE(h), ctypes.byref(e))
        while ok:
            if e.exe == b"uc_recomp.exe": rows.append((e.pid, e.parent))
            ok = k.Process32Next(wt.HANDLE(h), ctypes.byref(e))
        k.CloseHandle(wt.HANDLE(h))
        for _ in rows:
            self._fam |= {p for p, q in rows if q in self._fam}
        return {p for p, _ in rows if p in self._fam}

    def alive(self): return bool(self.pids())

    def text(self):
        return self.log.read_text(errors="replace") if self.log.exists() else ""

    def hwnd(self):
        mine, out = self.pids(), []
        @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def cb(h, _):
            c = ctypes.create_string_buffer(64); u32.GetClassNameA(h, c, 64)
            pid = wt.DWORD(); u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if c.value == b"XboxRecompFramebuffer" and pid.value in mine: out.append(h)
            return True
        u32.EnumWindows(cb, 0)
        return out[-1] if out else None

    def image(self):
        from PIL import Image
        h = self.hwnd()
        if not h: return None
        # See the window in its own DPI, or the picture fills only part of the capture.
        u32.SetThreadDpiAwarenessContext(ctypes.c_void_p(u32.GetWindowDpiAwarenessContext(wt.HWND(h))))
        r = wt.RECT(); u32.GetClientRect(h, ctypes.byref(r)); w, hh = r.right, r.bottom
        if not w or not hh: return None
        dc = u32.GetDC(h); m = g32.CreateCompatibleDC(dc); bmp = g32.CreateCompatibleBitmap(dc, w, hh)
        old = g32.SelectObject(m, bmp)
        u32.PrintWindow(h, m, 3)                         # client only | full content
        g32.SelectObject(m, old)
        hdr = struct.pack("<IiiHHIIiiII", 40, w, -hh, 1, 32, 0, 0, 0, 0, 0, 0) + b"\0" * 16
        buf = ctypes.create_string_buffer(w * hh * 4)
        g32.GetDIBits(m, bmp, 0, hh, buf, ctypes.create_string_buffer(hdr), 0)
        g32.DeleteObject(bmp); g32.DeleteDC(m); u32.ReleaseDC(h, dc)
        return Image.frombuffer("RGB", (w, hh), buf.raw, "raw", "BGRX", 0, 1)

    def shot(self, name):
        im = self.image()
        if im: im.save(ROOT / "build" / f"vp_{name}.png")
        return im

    def close(self):
        for pid in self.pids():
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
        self.p.wait()


def sheet(images, path, cols=5, w=480):
    """Tile (label, image) pairs into one picture."""
    from PIL import Image, ImageDraw
    images = [(n, i) for n, i in images if i]
    h = w * images[0][1].height // images[0][1].width
    out = Image.new("RGB", (cols * w, ((len(images) + cols - 1) // cols) * h)); d = ImageDraw.Draw(out)
    for k, (n, i) in enumerate(images):
        x, y = (k % cols) * w, (k // cols) * h
        out.paste(i.resize((w, min(h, w * i.height // i.width))), (x, y)); d.text((x + 6, y + h // 2), str(n), fill="yellow")
    out.save(path)
