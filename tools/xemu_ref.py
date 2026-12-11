"""Drive the user's xemu in the background as the reference picture.
Uses copies in build/xemu (config, EEPROM, HDD): the user's own are not touched."""
import sys, time, socket, json; sys.path.insert(0, 'tools')
from vpad import *
import vpad
KEY = dict(a=0x41, b=0x42, x=0x58, y=0x59, start=0x50, back=0x08, up=0x26, down=0x28, left=0x25, right=0x27,
           lt=0x57, rt=0x4F, fwd=0x45, backw=0x44, sl=0x53, sr=0x46, lu=0x49, ld=0x4B, ll=0x4A, lr=0x4C)
class Xemu(Game):
    def __init__(self, *args):
        si = subprocess.STARTUPINFO(); si.dwFlags = subprocess.STARTF_USESHOWWINDOW; si.wShowWindow = 4
        self.p = subprocess.Popen([str(ROOT / 'XEMU/xemu.exe'), '-config_path', str(ROOT / 'build/xemu/xemu.toml'), *args],
                                  cwd=ROOT / 'build/xemu', startupinfo=si, stdout=open(ROOT / 'build/xemu/out.txt', 'w'), stderr=subprocess.STDOUT)
        self.h = None
        for _ in range(200):
            time.sleep(0.05); h = self.find()
            if h: u32.SetWindowPos(h, 1, 0, 0, 0, 0, 0x13); self.h = h; break
    def find(self):
        out = []
        @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def cb(h, l):
            pid = wt.DWORD(); u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value == self.p.pid and u32.IsWindowVisible(h): out.append(h)
            return True
        u32.EnumWindows(cb, 0); return out[0] if out else None
    def hwnd(self): return self.h
    def key(self, name, ms=150):
        vk = KEY[name]; sc = u32.MapVirtualKeyW(vk, 0); ext = 1 << 24 if vk in (0x25, 0x26, 0x27, 0x28) else 0
        u32.PostMessageW(self.h, 0x100, vk, 1 | sc << 16 | ext); time.sleep(ms / 1000)
        u32.PostMessageW(self.h, 0x101, vk, 1 | sc << 16 | ext | 0xC0000000)
    def close(self):
        self.p.terminate(); self.p.wait()
