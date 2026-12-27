"""Unreal Championship PC launcher.

First run: asks for the user's own disc image (.iso / .xiso), checks it is Unreal
Championship (title 49470024), extracts it, applies the PC config tweaks, then
recompiles and builds the game on this machine (nothing from the game ships with
the project). Afterwards: video / controls / game settings and Play.

    python tools/launcher/uc_launcher.py
"""
import math
import os
import webbrowser
import queue
import re
import struct
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path[:0] = [os.path.join(ROOT, "tools"), os.path.join(ROOT, "scripts")]
import xiso  # noqa: E402  (tools/xiso.py)

TITLE_ID = 0x49470024
# The program of Unreal Championship (USA, Europe), the one the translation knows (xbe_digest).
XBE_DIGEST = "33c8fc73e60a45e5e95cfcd7c67314a8ccfdb93cc33cd3967aaf56ad9f40f332"
EXE = os.path.join(ROOT, "build", "game", "uc_recomp.exe")
ASSETS = os.path.join(ROOT, "assets")            # the disc's files, where the game looks for them
DATA = os.path.join(ROOT, "extracted")
if not os.path.isdir(DATA):
    DATA = ASSETS
# In the download everything is in "files", next to Setup.exe and the launcher's exe.
RELEASE = os.path.basename(ROOT) == "files" and os.path.isdir(os.path.join(ROOT, "runtime"))
RUNTIME = os.path.join(ROOT, "runtime")
LAUNCHER_EXE = os.path.join(os.path.dirname(ROOT), "Unreal Championship.exe")
ICON = os.path.join(ROOT, "build", "icon.ico")
CUSTOM_ICON = os.path.join(ROOT, "custom", "icon.ico")   # optional, the player's own (not in git)
LOGO_ICON = os.path.join(ROOT, "tools", "launcher", "logo.ico")   # the project's logo (GrabiSoft's own drawing)
SETUP_LOG = os.path.join(ROOT, "build", "setup_log.txt")
MANUAL_DIR = os.path.join(ROOT, "build", "manual")           # made from the player's own PDF
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CHILD = []                                          # the translation's process, to end it with the window
APPDATA = os.path.join(os.environ.get("LOCALAPPDATA", ROOT), "xboxrecomp")
VIDEO_INI = os.path.join(APPDATA, "uc_video.ini")
LAUNCH_INI = os.path.join(APPDATA, "uc_launcher.ini")
MANUAL_REF = os.path.join(APPDATA, "uc_manual.txt")          # the folder of page images the player chose (UTF-8)

MOUSE_BINDS = {
    "MouseX": "Axis aBaseX SpeedBase=32768.0 DeadZone=0.0",
    "MouseY": "Axis aBaseZ SpeedBase=32768.0 DeadZone=0.0",
}

# ---- look --------------------------------------------------------------------
# Silver background, black text, orange accents.
BG, PANEL, ROW, ROW_HI = "#c9ccd1", "#b3b7be", "#dfe2e6", "#f2c49b"
GOLD, TEXT, DIM = "#f07c00", "#000000", "#4a4f57"
GOLD_HI, GOLD_TX = "#ff9d33", "#b45500"
FONT = ("Segoe UI", 10, "bold")
FONT_BIG = ("Segoe UI", 22, "bold italic")
FONT_SMALL = ("Segoe UI", 9)


# ---- settings ----------------------------------------------------------------
def ini_read(path):
    data, sec = {}, None
    if os.path.exists(path):
        for line in open(path, encoding="latin-1"):
            line = line.strip()
            if line.startswith("[") and line.endswith("]"):
                sec = line[1:-1].lower()
                data.setdefault(sec, {})
            elif "=" in line and sec:
                k, v = line.split("=", 1)
                data[sec][k.strip().lower()] = v.strip()
    return data


def ini_write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="latin-1") as f:
        for sec, kv in data.items():
            f.write(f"[{sec}]\n")
            for k, v in kv.items():
                f.write(f"{k}={v}\n")
            f.write("\n")


# Each option: (section, key, label, [(value, shown text)], default, help).
VIDEO = [
    ("launcher", "display", "Display mode", [("window", "Windowed"), ("borderless", "Fullscreen (borderless)")],
     "borderless", "Windowed, or borderless fullscreen on the current monitor. F11 / Alt+Enter switches in game."),
    ("launcher", "window_scale", "Window size", [(str(n), f"{640 * n}x{480 * n}") for n in (1, 2, 3)],
     "2", "Size of the window when not fullscreen."),
    ("video", "scale", "Render scale", [(str(n), f"{n}x  (internal {1280 * n}x{480 * n})") for n in (1, 2, 3, 4, 5, 6)],
     "2", "Supersampling: the game is drawn at this multiple of 640x480 (2x horizontal AA built in) and scaled down. Higher is sharper and heavier."),
    ("launcher", "aspect", "Aspect ratio", [("43", "4:3 (original)"), ("wide", "16:9 widescreen (wider view)"),
                                            ("stretch", "16:9 stretched")], "43",
     "Widescreen shows more of the world at the sides (Hor+), with the HUD in its original proportions."),
    ("video", "fps_limit", "Frame rate cap", [("0", "Unlimited"), ("30", "30"), ("60", "60"), ("120", "120"),
                                               ("144", "144"), ("240", "240")],
     "60", "Upper limit on frames per second."),
    ("video", "vsync", "VSync", [("0", "Off"), ("1", "On")], "1", "Waits for the display's refresh: no tearing."),
    ("video", "anisotropy", "Anisotropic filtering", [("1", "Off"), ("2", "2x"), ("4", "4x"), ("8", "8x"), ("16", "16x")],
     "16", "Sharper textures on floors and walls seen at an angle."),
    ("video", "sharp", "Scaling filter", [("0", "Smooth"), ("1", "Sharp (nearest)")], "0",
     "How the picture is scaled to the window."),
    ("launcher", "crt", "Retro filter", [("off", "Off"), ("scanlines", "Scanlines"), ("crt", "CRT (curve + mask)")],
     "off", "Simulates an old TV: scanlines only, or a full CRT look (curved tube, RGB phosphor mask, vignette)."),
    ("video", "fps_counter", "FPS counter", [("0", "Off"), ("1", "On")], "0", "Shows the frame rate in game."),
]
CONTROLS = [
    ("launcher", "mkb", "Mouse + keyboard", [("1", "On"), ("0", "Off")], "1",
     "Mouse aims directly, as in a PC game. Left click fires, right click alt-fire, WASD moves (double tap to dodge), Space jumps, wheel changes weapon. F9 frees the mouse."),
    ("launcher", "mouse_sens", "Mouse sensitivity", [(f"{v:.2f}", f"{v:g}x") for v in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0,
                                                                    1.1, 1.2, 1.3, 1.4, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0)],
     "1.00", "How far the view turns per mouse movement. 1x: a full turn takes about 26 cm of mouse travel at 800 dpi (13 cm at 1600 dpi). Slower when zoomed in."),
    ("launcher", "mouse_invert", "Invert mouse Y", [("0", "Off"), ("1", "On")], "0",
     "Moving the mouse forward looks down instead of up."),
    ("launcher", "pad", "Controllers", [("1", "Auto"), ("2", "All (Xbox + PlayStation)"), ("0", "Xbox only")], "1",
     "Xbox pads (XInput) and PlayStation 4/5 pads (USB or Bluetooth) are detected automatically. Auto: a PlayStation pad that Steam or DS4Windows already shows as an Xbox pad is not counted twice."),
    ("launcher", "pads_from", "Split screen players", [("1", "Pads are players 1-4"), ("2", "Mouse + keyboard is player 1")], "1",
     "Up to 4 players on one screen: in a match (Instant Action), another player presses START on their own controller to join. "
     "\"Mouse + keyboard is player 1\": the controllers become players 2, 3 and 4, so a friend with a pad can join a mouse player."),
]
GAME = [
    ("launcher", "lan", "LAN play (System Link)", [("0", "Off"), ("1", "On")], "0",
     "Lets this PC find System Link games of other PCs on the same network (UDP port 30740; Windows may ask to allow it through the firewall). Over the internet: Tailscale is detected by itself."),
    ("launcher", "skip_intro", "Skip intro videos", [("1", "On"), ("0", "Off")], "1",
     "On: straight to the title screen. Off: plays the Atari, Epic/Digital Extremes and Unreal Championship intro movies."),
    ("game", "skip_boot_waits", "Skip boot waits", [("0", "Keep"), ("1", "Skip")], "0",
     "Skips the pauses on the startup screens."),
]


# PC keys: sent to the game's own bindings ([Engine.Input] of User.ini, as on a PC Unreal), and the
# keys taken here stop acting as pad buttons (RECOMP_UC_KEYS, src/recomp_manual.c).
# (id, shown name, the game's command, default key)
KEY_ACTIONS = [(f"weapon{n}", f"Weapon {n}", f"SwitchWeapon {n}", str(n % 10)) for n in range(1, 11)] + [
    ("next", "Next weapon", "NextWeapon", "MouseWheelDown"),
    ("prev", "Previous weapon", "PrevWeapon", "MouseWheelUp"),
    ("use", "Use / activate", "Use", "E"),
    ("throw", "Throw weapon", "ThrowWeapon", "G"),
    # The pad's own commands (manual, page 8): Black = Scoreboard, White = Stats, Y = Taunts / orders.
    ("scores", "Scoreboard", "ShowScores", "Tab"),
    ("stats", "Stats", "ShowPersonalStats", "Q"),
    ("taunt", "Taunts / orders", "VoiceMenu", "T"),
]
# Crouching is not offered: Unreal Championship's characters cannot crouch (xPawn.bCanCrouch is off on
# the Xbox, and "set" is not allowed to turn it on).
KEY_COMMANDS = {cmd.lower() for _, _, cmd, _ in KEY_ACTIONS} | {"duck"}
# The game's key name -> Windows virtual key, or "wheel"/"middle". W A S D, Space, the mouse buttons,
# Enter, Esc, arrows and the F keys stay as they are (movement, jump, fire, menus, F1/F9/F11).
# Tab is the pad's Back button until an action takes it (Tab = Show scores, as on a PC Unreal).
KEY_VK = {**{c: hex(ord(c)) for c in "BCEFGHIJKLMNOPQRTUVXYZ0123456789"},
          "Tab": hex(0x09), "Ctrl": hex(0x11), "Shift": hex(0x10), "Alt": hex(0x12), "CapsLock": hex(0x14),
          "MouseWheelUp": "wheel", "MouseWheelDown": "wheel", "MiddleMouse": "middle"}
KEY_SHOW = {"MouseWheelUp": "Wheel up", "MouseWheelDown": "Wheel down", "MiddleMouse": "Middle button"}
TK_KEYS = {"Control_L": "Ctrl", "Control_R": "Ctrl", "Shift_L": "Shift", "Shift_R": "Shift", "Alt_L": "Alt",
           "Alt_R": "Alt", "Caps_Lock": "CapsLock", "Tab": "Tab", "ISO_Left_Tab": "Tab"}

# Pads tab: per player (1-4), which button of the controller does each of the Xbox pad's controls
# (RECOMP_PAD<n> in tools/xboxrecomp/src/input/xinput_device.c). Order = the runtime's map order:
# A B X Y Black White LT RT Start Back LS RS Up Down Left Right; Black/White are LB/RB on today's pads.
PAD_ACTIONS = [("A", "Jump / select"), ("B", "Next weapon / back"), ("X", "Previous weapon"), ("Y", "Taunts / orders"),
               ("Black", "Scoreboard"), ("White", "Stats"), ("LT", "Secondary fire"), ("RT", "Primary fire"),
               ("Start", "Menu / pause"), ("Back", "Voice channels (online)"), ("L-stick click", "Jump"),
               ("R-stick click", "Center view"), ("D-pad up", "Move forward"), ("D-pad down", "Move back"),
               ("D-pad left", "Strafe left"), ("D-pad right", "Strafe right")]
PAD_SOURCES = ["A", "B", "X", "Y", "LB", "RB", "LT", "RT", "Start", "Back", "L-stick click", "R-stick click",
               "D-pad up", "D-pad down", "D-pad left", "D-pad right"]
PAD_IDENTITY = "0123456789abcdef"
PAD_OPTIONS = [("inv", "Invert look (up/down)", [("0", "Off"), ("1", "On")], "0",
                "Pushing the look stick forward looks down instead of up."),
               ("swap", "Swap sticks", [("0", "Off"), ("1", "On")], "0",
                "Move with the right stick and look with the left one (left-handed)."),
               ("rumble", "Vibration", [("1", "On"), ("0", "Off")], "1", "Controller vibration for this player.")]


def pad_env(cfg):
    """RECOMP_PAD<n> from one player's settings, or "" when they are the defaults."""
    parts = []
    if cfg.get("map", PAD_IDENTITY) != PAD_IDENTITY:
        parts.append("map=" + cfg["map"])
    for key, _, _, default, _ in PAD_OPTIONS:
        if cfg.get(key, default) != default:
            parts.append(f"{key}={cfg[key]}")
    return ",".join(parts)


class Settings:
    def __init__(self):
        self.video = ini_read(VIDEO_INI)
        self.launch = ini_read(LAUNCH_INI)

    def get(self, sec, key, default):
        src = self.launch if sec == "launcher" else self.video
        return src.get(sec, {}).get(key, default)

    def set(self, sec, key, value):
        src = self.launch if sec == "launcher" else self.video
        src.setdefault(sec, {})[key] = value

    def keys(self):
        """{action id: key name}, a key given to one action only."""
        out, used = {}, set()
        for aid, _, _, default in KEY_ACTIONS:
            k = self.launch.get("keys", {}).get(aid, default)
            if k and k in KEY_VK and k not in used:
                out[aid] = k
                used.add(k)
            else:
                out[aid] = ""
        return out

    def set_key(self, aid, key):
        keys = self.launch.setdefault("keys", {})
        if key:
            for other, k in self.keys().items():
                if k == key and other != aid:
                    keys[other] = ""
        keys[aid] = key

    def pad(self, n):
        """Player n's pad settings: map (16 hex digits), inv, swap, rumble."""
        raw = self.launch.get(f"pad{n}", {})
        m = raw.get("map", PAD_IDENTITY)
        if len(m) != 16 or sorted(m) != sorted(PAD_IDENTITY):
            m = PAD_IDENTITY
        out = {"map": m}
        for key, _, choices, default, _ in PAD_OPTIONS:
            v = raw.get(key, default)
            out[key] = v if v in [c for c, _ in choices] else default
        return out

    def set_pad_button(self, n, action, source):
        """Give `source` to `action`; whichever action had it takes the action's old button (a swap)."""
        m = list(self.pad(n)["map"])
        old, want = m[action], "%x" % source
        for i, c in enumerate(m):
            if c == want and i != action:
                m[i] = old
        m[action] = want
        self.launch.setdefault(f"pad{n}", {})["map"] = "".join(m)

    def set_pad(self, n, key, value):
        self.launch.setdefault(f"pad{n}", {})[key] = value

    def reset_pad(self, n):
        self.launch[f"pad{n}"] = {}

    def save(self):
        v = self.video.setdefault("video", {})
        asp = self.launch.get("launcher", {}).get("aspect", "43")
        v["widescreen"] = "0" if asp == "43" else "1"
        v["wide_view"] = "1" if asp == "wide" else "0"
        v["height"] = str(480 * int(v.get("scale", "2")))
        ini_write(VIDEO_INI, self.video)
        ini_write(LAUNCH_INI, self.launch)


# ---- setup (ISO → game) ------------------------------------------------------
def xbe_title_id(xbe_bytes):
    base = struct.unpack_from("<I", xbe_bytes, 0x104)[0]
    cert = struct.unpack_from("<I", xbe_bytes, 0x118)[0] - base
    return struct.unpack_from("<I", xbe_bytes, cert + 8)[0]


def xbe_digest(xbe):
    """SHA-256 of every section: the program itself. Repacked images change only flags of the header."""
    import hashlib
    base, = struct.unpack_from("<I", xbe, 0x104)
    count, headers = struct.unpack_from("<II", xbe, 0x11C)
    h = hashlib.sha256()
    for i in range(count):
        raw, size = struct.unpack_from("<II", xbe, headers - base + i * 56 + 12)
        h.update(xbe[raw:raw + size])
    return h.hexdigest()


def key_binds(keys):
    """[Engine.Input] lines for the PC keys: the chosen ones, and the rest of our commands cleared."""
    out = dict(MOUSE_BINDS)
    chosen = {k: cmd for aid, _, cmd, _ in KEY_ACTIONS for a, k in keys.items() if a == aid and k}
    for name in KEY_VK:
        out[name] = chosen.get(name)        # None: clear it only if it holds one of our commands
    return out


def patch_mouse_binds(path, keys=None):
    """Bind MouseX/MouseY and the PC keys in an ini's [Engine.Input] (idempotent)."""
    try:
        raw = open(path, "rb").read()
    except OSError:
        return False
    t = raw.decode("latin-1")
    for key, val in key_binds(keys if keys is not None else Settings().keys()).items():
        pat = re.compile(rf"(?mi)^{re.escape(key)}=([^\r\n]*)")
        if val is None:
            t = pat.sub(lambda m: m.group(0) if m.group(1).strip().lower() not in KEY_COMMANDS else f"{key}=", t)
        elif pat.search(t):
            t = pat.sub(lambda m: f"{key}={val}", t)
        elif "[Engine.Input]" in t:
            t = t.replace("[Engine.Input]", f"[Engine.Input]\r\n{key}={val}", 1)
    if t.encode("latin-1") != raw:
        open(path, "wb").write(t.encode("latin-1"))
        return True
    return False


def ensure_sound_cache():
    r"""The game copies its sound banks to the Z: cache disk on first boot and
    then only reads them from there (z:\sounds\everything.xsb ...). If that
    first copy was cut short, Z: is marked ready but empty and the game is
    silent. So the launcher keeps Cache\Sounds complete itself (MUSIC.xwb is
    streamed from the disc and is not cached)."""
    import shutil
    src = os.path.join(DATA, "Sounds")
    dst = os.path.join(APPDATA, "Cache", "Sounds")
    if not os.path.isdir(src):
        return
    os.makedirs(dst, exist_ok=True)
    for name in os.listdir(src):
        if name.upper() == "MUSIC.XWB":
            continue
        s, d = os.path.join(src, name), os.path.join(dst, name)
        if not os.path.exists(d) or os.path.getsize(d) != os.path.getsize(s):
            shutil.copyfile(s, d)


def uc_keys_env(keys):
    """RECOMP_UC_KEYS: the keys the game's bindings take."""
    vks = []
    for k in keys.values():
        v = KEY_VK.get(k)
        if v and v not in vks:
            vks.append(v)
    return ",".join(vks)


def patch_all_inis():
    paths = [os.path.join(DATA, "System", "DefUser.ini")]
    for sub in ("Cache\\System\\DefUser.ini", "Cache\\System\\User.ini"):
        paths.append(os.path.join(APPDATA, sub))
    udata = os.path.join(APPDATA, "UDATA", "49470024")
    if os.path.isdir(udata):
        for d in os.listdir(udata):
            paths.append(os.path.join(udata, d, "User.ini"))
    for p in paths:
        patch_mouse_binds(p)


class SetupError(RuntimeError):
    """A problem the player can act on: shown as it is."""


def open_disc(iso_path):
    """Check the image is Unreal Championship. Returns (image, files)."""
    try:
        img = xiso.XIso(iso_path)
        entries = [e for e in img.walk() if not e[1]]
    except Exception as e:  # noqa: BLE001
        raise SetupError("This file is not an Xbox disc image (.iso / .xiso) that can be read.\n\n"
                         f"({type(e).__name__}: {e})") from e
    xbe = [e for e in entries if e[0].lower() == "default.xbe"]
    if not xbe:
        raise SetupError("This image has no default.xbe: it is not an Xbox game disc.")
    img.f.seek(img.base + xbe[0][2] * xiso.SECTOR)
    data = img.f.read(xbe[0][3])
    tid = xbe_title_id(data)
    if tid != TITLE_ID:
        raise SetupError("This is another Xbox game, not Unreal Championship.\n\n"
                         f"(title id {tid:08X}, expected {TITLE_ID:08X}. Unreal Championship 2 does not work either.)")
    if xbe_digest(data) != XBE_DIGEST:
        raise SetupError("This is Unreal Championship, but with a different program than the USA/Europe disc this project "
                         "was made for: another regional version, or a modified one.\n\n"
                         "Use an image of Unreal Championship (USA, Europe) (En,Fr,De,Es,It).")
    return img, entries


def need_space(entries):
    """Free space the setup needs, in bytes: what is left to extract, plus the build."""
    left = sum(size for path, _, _, size in entries
               if not os.path.exists(os.path.join(DATA, *path.split("/"))))
    return left + 2 * 2 ** 30


def run_setup(iso_path, log, step=lambda part, frac: None, cancelled=lambda: False):
    """Extract the disc and build the game. log(str) adds a line; step(part, 0..1) moves the bar."""
    import shutil
    img, entries = open_disc(iso_path)
    log(f"Disc OK: Unreal Championship, {len(entries)} files.")
    need, free = need_space(entries), shutil.disk_usage(ROOT).free
    if free < need:
        raise SetupError(f"Not enough free space on this drive: {need / 2 ** 30:.1f} GB needed, "
                         f"{free / 2 ** 30:.1f} GB free.")
    total, done = sum(e[3] for e in entries), 0
    log("Copying the game's files...")
    for path, _, start, size in entries:
        if cancelled():
            raise SetupError("Cancelled.")
        dest = os.path.join(DATA, *path.split("/"))
        if not (os.path.exists(dest) and os.path.getsize(dest) == size):
            img.extract_file(start, size, dest)
        done += size
        step("extract", done / total)
    log("Applying the PC settings (mouse, sound cache)...")
    patch_all_inis()
    ensure_sound_cache()
    if DATA != ASSETS and not os.path.exists(ASSETS):
        subprocess.run(["cmd", "/c", "mklink", "/J", ASSETS, DATA], check=True, capture_output=True, creationflags=NO_WINDOW)
    if RELEASE:
        build_release(log, step, cancelled)
    elif not os.path.exists(EXE):
        build_from_checkout(log)
    if not os.path.exists(EXE):
        raise RuntimeError("The build finished without uc_recomp.exe.")
    log("Done! The game is ready.")


def build_release(log, step, cancelled):
    """The download's own Python and compiler: translate, compile, and make the launcher's exe."""
    import shutil
    import build_clang
    import xbe_icon
    clang = os.path.join(RUNTIME, "llvm-mingw")
    if not os.path.exists(os.path.join(ROOT, "build", "translated.ok")):
        log("Translating the game's code to C (a few minutes)...")
        # Where each stage ends, as a share of the translation's time (measured: the analysis is most of it).
        ends = {"parse": .02, "disasm": .60, "identify": .62, "abi": .63, "eh": .64, "recompile": 1.0}
        py = os.path.join(RUNTIME, "python", "python.exe")
        p = subprocess.Popen([py, "-u", os.path.join(ROOT, "scripts", "prepare.py")], cwd=ROOT, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NO_WINDOW, text=True,
                             encoding="utf-8", errors="replace")
        CHILD.append(p.pid)
        said = []
        for line in p.stdout:
            said.append(line)
            m = re.match(r"\[(\w+)\] ok", line)
            if m and m[1] in ends:
                step("translate", ends[m[1]])
            if cancelled():
                p.kill()
                raise SetupError("Cancelled.")
        if p.wait():
            raise RuntimeError("Translating the game failed:\n" + "".join(said)[-1500:])
        with open(os.path.join(ROOT, "build", "translated.ok"), "w") as f:
            f.write("ok")
    # The icon: the player's own one in custom\icon.ico if there is one (never shipped), else the project's
    # logo, else the disc's.
    try:
        if os.path.exists(CUSTOM_ICON):
            shutil.copyfile(CUSTOM_ICON, ICON)
        elif os.path.exists(LOGO_ICON):
            shutil.copyfile(LOGO_ICON, ICON)
        else:
            xbe_icon.make_icon(os.path.join(ASSETS, "default.xbe"), ICON)
    except (ValueError, OSError) as e:
        log(f"(no icon from the disc: {e})")
    icon = ICON if os.path.exists(ICON) else None
    log("Compiling the game on this PC (5 to 30 minutes, depending on the processor)...")
    build_clang.build(clang, os.path.dirname(EXE), lambda d, t, n: step("compile", d / t), cancelled=cancelled, ico=icon)
    log("Making the launcher...")
    build_clang.build_stub(clang, LAUNCHER_EXE, icon)
    shutil.rmtree(os.path.join(ROOT, "build", "game", "obj"), ignore_errors=True)


def build_from_checkout(log):
    """From the git repository: Git, Python 3.12 and Visual Studio 2022 of the developer's PC."""
    py = os.path.join(ROOT, "build", "venv", "Scripts", "python.exe")
    steps = []
    if not os.path.exists(py):
        steps.append(("Creating the Python environment", [sys.executable, "-m", "venv", os.path.join(ROOT, "build", "venv")]))
        steps.append(("Installing the recompiler's requirements",
                      [py, "-m", "pip", "install", "-q", "capstone==5.0.7", "unicorn==2.1.4", "numpy", "pillow", "pypdfium2"]))
    steps.append(("Fetching the recompiler toolkit", ["git", "-C", ROOT, "submodule", "update", "--init"]))
    steps.append(("Applying toolkit patches", ["git", "-C", os.path.join(ROOT, "tools", "xboxrecomp"), "apply",
                                               "--whitespace=nowarn", os.path.join(ROOT, "patches", "uc-runtime-local.patch")]))
    steps.append(("Recompiling the game to C (about 5-10 minutes)", [py, os.path.join(ROOT, "scripts", "prepare.py")]))
    steps.append(("Building with Visual Studio (can take 30-60 minutes the first time)",
                  ["cmd", "/c", os.path.join(ROOT, "tools", "build.cmd")]))
    for title, cmd in steps:
        log(title + "...")
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        if r.returncode and "Applying toolkit patches" not in title:
            raise RuntimeError(f"{title} failed:\n{(r.stdout + r.stderr)[-1500:]}")


def draw_argentina(cv, x, y, w, h):
    """The flag, drawn: sky blue, white, sky blue, and the Sun of May."""
    b = h / 3
    for k, col in enumerate(("#74acdf", "#ffffff", "#74acdf")):
        cv.create_rectangle(x, y + k * b, x + w, y + (k + 1) * b, fill=col, width=0)
    cx, cy, r0 = x + w / 2, y + h / 2, b * 0.26
    for k in range(32):                                 # 16 straight rays and 16 wavy ones, in turn
        a, half = math.pi * k / 16, 0.085 if k % 2 == 0 else 0.05
        r1 = b * (0.47 if k % 2 == 0 else 0.42)
        pts = [(r0, a - half * 2), (r1, a), (r0, a + half * 2)]
        cv.create_polygon([v for rr, t in pts for v in (cx + rr * math.cos(t), cy + rr * math.sin(t))], fill="#f6b40e")
    cv.create_oval(cx - r0, cy - r0, cx + r0, cy + r0, fill="#f6b40e", outline="#85340a")
    cv.create_rectangle(x, y, x + w, y + h, outline="#8a9099")


PAGE_NAME = re.compile(r"(?:p|pag|page|pagina|manual)?[ ._-]*(\d{1,4})\.(?:jpe?g|png|bmp|webp)", re.I)


def page_files(folder):
    """The page images of a folder (p01.jpg, p02.jpg ..., also "page 1.png" or "1.jpg"), by number."""
    found = {}
    try:
        for name in sorted(os.listdir(folder)):
            m = PAGE_NAME.fullmatch(name)
            if m:
                found.setdefault(int(m.group(1)), os.path.join(folder, name))
    except OSError:
        pass
    return [found[n] for n in sorted(found)]


def manual_files():
    """The manual's pages: the chosen folder's images, else the ones made from the PDF, else a folder called
    "manual" next to the launcher. [] when there is none."""
    try:
        with open(MANUAL_REF, encoding="utf-8") as f:
            files = page_files(f.read().strip())
        if files:
            return files
    except OSError:
        pass
    if os.path.exists(os.path.join(MANUAL_DIR, "pages.txt")):       # written last: the pages are complete
        files = page_files(MANUAL_DIR)
        if files:
            return files
    return page_files(os.path.join(os.path.dirname(ROOT) if RELEASE else ROOT, "manual"))


class ManualView(tk.Frame):
    """The manual inside the launcher, one page at a time as large as the window allows. Keyboard: Left/Right
    (also Page Up/Down, Space) turn the page, Home/End go to the covers, +/- zoom, 0 fits. Mouse: wheel zooms
    where it points, a double click zooms in or fits, dragging moves the page. Pad: see Launcher.on_pad."""
    BG = "#1a1b1e"

    def __init__(self, master, files, change):
        from PIL import Image
        super().__init__(master, bg=self.BG)
        self.Image, self.files, self.n = Image, files, len(files)
        self.cv = tk.Canvas(self, bg=self.BG, highlightthickness=0, cursor="fleur")
        self.cv.pack(fill="both", expand=True)
        foot = tk.Frame(self, bg=self.BG)
        foot.pack(side="bottom", fill="x", pady=(2, 4), before=self.cv)
        other = tk.Label(foot, text="Change manual (X)", bg=self.BG, fg=GOLD_HI, font=FONT_SMALL, padx=10, cursor="hand2")
        other.pack(side="right")
        other.bind("<Button-1>", lambda e: change())
        self.bar = tk.Label(foot, bg=self.BG, fg="#d0d3d8", font=FONT_SMALL, anchor="w", padx=10)
        self.bar.pack(side="left")
        self.page, self.zoom, self.cx, self.cy, self.img, self.tkimg, self.drag = 0, 1.0, 0.5, 0.5, None, None, None
        self.cv.bind("<MouseWheel>", lambda e: self.zoom_by(1.2 if e.delta > 0 else 1 / 1.2, e.x, e.y))
        self.cv.bind("<Double-Button-1>", lambda e: self.toggle_zoom(e.x, e.y))
        self.cv.bind("<ButtonPress-1>", lambda e: setattr(self, "drag", (e.x, e.y, self.cx, self.cy)))
        self.cv.bind("<B1-Motion>", self.grab_move)
        self.cv.bind("<Configure>", lambda e: self.after_idle(self.draw))
        self.load()

    def load(self):
        path = self.files[self.page]
        try:
            from PIL import ImageOps
            with self.Image.open(path) as f:
                self.img = ImageOps.exif_transpose(f).convert("RGB")
        except Exception:  # noqa: BLE001  (a damaged or missing page: say so, the others still open)
            from PIL import ImageDraw
            self.img = self.Image.new("RGB", (660, 1040), "#33353a")
            ImageDraw.Draw(self.img).text((330, 520), f"{os.path.basename(path)}\ncould not be opened", fill="#d0d3d8",
                                          font_size=30, anchor="mm", align="center")
        self.fit()

    def go(self, d):
        p = max(0, min(self.n - 1, self.page + d))
        if p != self.page:
            self.page = p
            self.load()

    def fit(self):
        self.zoom, self.cx, self.cy = 1.0, 0.5, 0.5
        self.draw()

    def base(self):
        """Scale of the whole page fitting the view."""
        w, h = max(1, self.cv.winfo_width()), max(1, self.cv.winfo_height())
        return min(w / self.img.width, h / self.img.height) * 0.98

    def zoom_by(self, k, x=None, y=None):
        w, h = self.cv.winfo_width(), self.cv.winfo_height()
        if x is None:
            x, y = w / 2, h / 2
        s = self.base() * self.zoom
        px = self.cx * self.img.width + (x - w / 2) / s        # the point under the mouse stays put
        py = self.cy * self.img.height + (y - h / 2) / s
        self.zoom = max(1.0, min(6.0, self.zoom * k))
        s2 = self.base() * self.zoom
        self.cx = (px - (x - w / 2) / s2) / self.img.width
        self.cy = (py - (y - h / 2) / s2) / self.img.height
        self.draw()

    def toggle_zoom(self, x=None, y=None):
        if self.zoom > 1.01:
            self.fit()
        else:
            self.zoom_by(2.2, x, y)

    def pan(self, dx, dy):
        """Move the view by dx, dy screen pixels."""
        s = self.base() * self.zoom
        self.cx += dx / s / self.img.width
        self.cy += dy / s / self.img.height
        self.draw()

    def grab_move(self, e):
        if not self.drag:
            return
        x0, y0, cx, cy = self.drag
        s = self.base() * self.zoom
        self.cx = cx - (e.x - x0) / s / self.img.width
        self.cy = cy - (e.y - y0) / s / self.img.height
        self.draw()

    def draw(self):
        from PIL import ImageTk
        if not self.img or not self.winfo_exists():
            return
        w, h = self.cv.winfo_width(), self.cv.winfo_height()
        if w < 10 or h < 10:
            return
        s = self.base() * self.zoom
        vw, vh = min(self.img.width, w / s), min(self.img.height, h / s)       # the part of the page in view
        self.cx = min(max(self.cx, vw / 2 / self.img.width), 1 - vw / 2 / self.img.width)
        self.cy = min(max(self.cy, vh / 2 / self.img.height), 1 - vh / 2 / self.img.height)
        x0, y0 = self.cx * self.img.width - vw / 2, self.cy * self.img.height - vh / 2
        part = self.img.resize((max(1, int(vw * s)), max(1, int(vh * s))), self.Image.LANCZOS,
                               box=(x0, y0, x0 + vw, y0 + vh))
        self.tkimg = ImageTk.PhotoImage(part)
        self.cv.delete("all")
        self.cv.create_image(w // 2, h // 2, image=self.tkimg)
        self.bar.configure(text=f"Page {self.page + 1} / {self.n}      Left/Right or D-pad: pages      Wheel, +/-, "
                                f"triggers: zoom      Drag or left stick: move      0: fit      B: back")


class XPad:
    """The first connected XInput controller, read with ctypes (no extra package)."""
    BUTTONS = {0x0001: "up", 0x0002: "down", 0x0004: "left", 0x0008: "right", 0x0010: "start", 0x0020: "back",
               0x0100: "lb", 0x0200: "rb", 0x1000: "a", 0x2000: "b", 0x4000: "x", 0x8000: "y"}

    def __init__(self):
        import ctypes

        class GP(ctypes.Structure):
            _fields_ = [("buttons", ctypes.c_ushort), ("lt", ctypes.c_ubyte), ("rt", ctypes.c_ubyte),
                        ("lx", ctypes.c_short), ("ly", ctypes.c_short), ("rx", ctypes.c_short), ("ry", ctypes.c_short)]

        class ST(ctypes.Structure):
            _fields_ = [("packet", ctypes.c_uint), ("gp", GP)]
        self.ctypes, self.ST, self.dll = ctypes, ST, None
        for name in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
            try:
                self.dll = ctypes.WinDLL(name)
                break
            except OSError:
                pass

    def read(self):
        if not self.dll:
            return None
        for i in range(4):
            st = self.ST()
            if self.dll.XInputGetState(i, self.ctypes.byref(st)) == 0:
                return st.gp
        return None

    def read_all(self):
        """Every connected controller's state."""
        out = []
        for i in range(4 if self.dll else 0):
            st = self.ST()
            if self.dll.XInputGetState(i, self.ctypes.byref(st)) == 0:
                out.append(st.gp)
        return out

    SOURCE_BITS = (0x1000, 0x2000, 0x4000, 0x8000, 0x0100, 0x0200, None, None, 0x0010, 0x0020, 0x0040, 0x0080,
                   0x0001, 0x0002, 0x0004, 0x0008)

    @classmethod
    def held_sources(cls, gp):
        """Which of the 16 controls (PAD_SOURCES order) are held: buttons, and triggers past the middle."""
        out = {i for i, bit in enumerate(cls.SOURCE_BITS) if bit and gp.buttons & bit}
        if gp.lt > 128: out.add(6)
        if gp.rt > 128: out.add(7)
        return out


class Launcher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Unreal Championship - PC")
        self.configure(bg=BG)
        # UC_LAUNCHER_TEST=<disc image>: an automated check, off the screen, that sets up from that image.
        self.test_iso = os.environ.get("UC_LAUNCHER_TEST")
        self.resizable(False, False)
        self.working = self.closing = False
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.set_icon()
        self.s = Settings()
        self.vars = {}
        self.tab = None
        self.last_tab = "Video"
        self.nav = None                 # the focused list: what the pad's D-pad moves through
        self.manual = None
        self.help = tk.StringVar(value="")
        self.q = queue.Queue()
        self._build_header()
        # As wide as the title and the tabs need (they depend on the font and its scale): a fixed width cut the
        # last tab when "Pads" was added.
        self.update_idletasks()
        width = max(940, self.header.winfo_reqwidth() + 2 * 28)
        self.LIST_W = width - 2 * 28            # the option lists reach both margins
        self.geometry(f"{width}x690" + ("-4000+0" if self.test_iso else "+120+10"))
        self._build_footer()
        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill="both", expand=True, padx=28, pady=(0, 6))
        self.bind("<F5>", lambda e: self.play())
        if not (os.path.exists(EXE) and os.path.exists(os.path.join(DATA, "default.xbe"))):
            self.show_setup()
        else:
            patch_all_inis()
            self.show_tab("Video")
        self.after(100, self._poll)
        # The manual's keys, while its tab is open.
        for seq, f in (("<Right>", lambda: self.manual.go(1)), ("<Left>", lambda: self.manual.go(-1)),
                       ("<Next>", lambda: self.manual.go(1)), ("<Prior>", lambda: self.manual.go(-1)),
                       ("<space>", lambda: self.manual.go(1)), ("<Home>", lambda: self.manual.go(-999)),
                       ("<End>", lambda: self.manual.go(999)), ("<plus>", lambda: self.manual.zoom_by(1.25)),
                       ("<equal>", lambda: self.manual.zoom_by(1.25)), ("<KP_Add>", lambda: self.manual.zoom_by(1.25)),
                       ("<minus>", lambda: self.manual.zoom_by(0.8)), ("<KP_Subtract>", lambda: self.manual.zoom_by(0.8)),
                       ("<Key-0>", lambda: self.manual.fit())):
            self.bind(seq, lambda e, f=f: f() if self.manual and self.manual.winfo_exists() else None)
        self.bind("<Escape>", lambda e: self.on_pad("b"))       # leaves the manual, cancels a key being set
        self.pad = XPad()
        self.pad_state = {}
        self.after(500, self.pad_poll)
        if self.test_iso and not os.path.exists(EXE):
            self.after(1500, lambda: self.start_setup(self.test_iso))

    def set_icon(self):
        for ico in (CUSTOM_ICON, ICON, LOGO_ICON):
            if os.path.exists(ico):
                try:
                    self.iconbitmap(default=ico)
                    return
                except tk.TclError:
                    pass

    TABS = ("Video", "Controls", "Keys", "Pads", "Game", "Manual")

    def paint_tab(self, n):
        b, on = self.tabs[n], n == self.tab
        if n == "Manual":
            b.configure(fg=TEXT, bg=GOLD_HI if on else GOLD)
        else:
            b.configure(fg=TEXT if on else DIM, bg=ROW_HI if on else PANEL)

    def show_footer(self, buttons, box):
        """The help box and the button row under the body (the setup hides the buttons, the manual both)."""
        for w, on, pad in ((self.footer, buttons, (0, 16)), (self.footer_box, box, (0, 8))):
            if w.winfo_manager() and not on:
                w.pack_forget()
        for w, on, pad in ((self.footer, buttons, (0, 16)), (self.footer_box, box, (0, 8))):
            if on and not w.winfo_manager():
                w.pack(side="bottom", fill="x", padx=28, pady=pad, before=self.body)

    # header with title + tabs
    def _build_header(self):
        top = self.header = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=28, pady=(14, 4))
        tk.Label(top, text="▶", fg=GOLD, bg=BG, font=("Segoe UI", 30, "bold")).pack(side="left")
        title = tk.Label(top, text="UNREAL CHAMPIONSHIP", fg=TEXT, bg=BG, font=FONT_BIG, cursor="hand2")
        title.pack(side="left", padx=(6, 24))
        title.bind("<Button-1>", lambda e: self.credits())
        self.title_hot = False
        self.title_shine = self._shine_frames()
        if self.title_shine:
            title.configure(image=self.title_shine[TEXT][0], text="")
            self.title_lbl = title
            self.after(1200, self._shine_step, 0)

        def hover(on):
            self.title_hot = on
            if self.title_shine:
                title.configure(image=self.title_shine[GOLD_TX if on else TEXT][0])
            else:
                title.configure(fg=GOLD_TX if on else TEXT)
        title.bind("<Enter>", lambda e: hover(True))
        title.bind("<Leave>", lambda e: hover(False))
        self.tabbar = tk.Frame(top, bg=BG)
        self.tabbar.pack(side="left")
        self.tabs = {}
        for name in self.TABS:
            manual = name == "Manual"
            b = tk.Label(self.tabbar, text=name.upper() if manual else name, fg=TEXT if manual else DIM,
                         bg=GOLD if manual else PANEL, font=FONT, padx=18, pady=6, cursor="hand2")
            b.pack(side="left", padx=(16, 4) if manual else 4)
            b.bind("<Button-1>", lambda e, n=name: self.show_tab(n))
            b.bind("<Enter>", lambda e, w=b, m=manual: w.configure(bg=GOLD_HI) if m else w.configure(fg=GOLD_TX))
            b.bind("<Leave>", lambda e, w=b, n=name: self.paint_tab(n))
            self.tabs[name] = b
        tk.Frame(self, bg=GOLD, height=3).pack(fill="x", padx=0, pady=(4, 10))

    # ---- the title's shine --------------------------------------------------
    SHINE_FRAMES, SHINE_MS, SHINE_EVERY = 16, 26, 4800

    def _shine_frames(self):
        """The title as pictures, plain and with a streak of light across the letters (a polished blade's
        glint): {colour: [plain, sweep 1..n]}. None when the font or Pillow is missing (the plain label stays)."""
        try:
            from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageTk
            font_file = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "segoeuiz.ttf")   # bold italic
            px = round(22 * float(self.tk.call("tk", "scaling")))
            font = ImageFont.truetype(font_file, px)
        except Exception:  # noqa: BLE001
            return None
        text = "UNREAL CHAMPIONSHIP"
        x0, y0, x1, y1 = font.getbbox(text)
        w, h = x1 - x0 + 8, y1 - y0 + 8
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).text((4 - x0, 4 - y0), text, font=font, fill=255)
        # The streak: a soft band with a bright core, slanted like the letters.
        bw = max(24, h)
        prof = [int(255 * max(0.0, 1 - abs(i - bw / 2) / (bw / 2)) ** 1.6) for i in range(bw)]
        prof = [max(p, 255 if abs(i - bw / 2) < bw * 0.07 else 0) for i, p in enumerate(prof)]
        band = Image.new("L", (bw, 1)); band.putdata(prof); band = band.resize((bw, h))
        skew = 0.45
        sheared = band.transform((bw + int(skew * h), h), Image.AFFINE, (1, skew, -skew * h, 0, 1, 0), Image.BILINEAR)
        out = {}
        for colour in (TEXT, GOLD_TX):
            rgb = tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))
            base = Image.new("RGBA", (w, h), rgb + (0,)); base.putalpha(mask)
            frames = [ImageTk.PhotoImage(base)]
            span = w + sheared.width
            for k in range(self.SHINE_FRAMES):
                light = Image.new("L", (w, h), 0)
                light.paste(sheared, (int(-sheared.width + span * (k + 1) / (self.SHINE_FRAMES + 1)), 0))
                light = ImageChops.multiply(light, mask)
                glint = Image.new("RGBA", (w, h), (255, 255, 255, 0)); glint.putalpha(light)
                frames.append(ImageTk.PhotoImage(Image.alpha_composite(base, glint)))
            out[colour] = frames
        return out

    def _shine_step(self, k):
        """One step of the sweep; then a pause before the next."""
        if not self.title_lbl.winfo_exists():
            return
        frames = self.title_shine[GOLD_TX if self.title_hot else TEXT]
        k = k + 1 if k < len(frames) - 1 else 0
        self.title_lbl.configure(image=frames[k])
        self.after(self.SHINE_MS if k else self.SHINE_EVERY, self._shine_step, k)

    # ---- the manual ------------------------------------------------------------
    def manual_body(self, choose=False):
        files = [] if choose else manual_files()
        if files:
            self.manual = ManualView(self.body, files, self.change_manual)
            self.manual.pack(fill="both", expand=True)
            return
        box = tk.Frame(self.body, bg=BG)
        box.pack(fill="both", expand=True, pady=40)
        tk.Label(box, fg=TEXT, bg=BG, font=("Segoe UI", 12), justify="left", wraplength=self.LIST_W - 64,
                 text="The game's manual does not come with this project. If you have it, choose it here, once:\n\n"
                      "\u2022  A PDF (the scan of your copy's booklet): it is made into sharp single pages, which stay "
                      "on this PC.\n"
                      "\u2022  A folder with the pages as images: p01.jpg, p02.jpg, p03.jpg ... They are shown from "
                      "there, so keep the folder.").pack(anchor="w")
        row = tk.Frame(box, bg=BG)
        row.pack(anchor="w", pady=20)
        self.btn_pdf = self._button(row, "Choose the manual (PDF)...  (A)", self.pick_manual, primary=True)
        self.btn_pdf.pack(side="left")
        self._button(row, "Choose the folder of pages...  (X)", self.pick_manual_folder, primary=True).pack(
            side="left", padx=16)

    def change_manual(self):
        """The choice again, with a manual already open."""
        self.manual = None
        self.clear_body()
        self.manual_body(choose=True)

    manual_busy = False

    def pick_manual(self):
        if self.manual_busy:
            return
        path = filedialog.askopenfilename(title="Unreal Championship manual (PDF)", filetypes=[("PDF", "*.pdf")])
        if not path:
            return
        self.manual_busy = True
        self.btn_pdf.configure(text="Preparing the manual...")

        def work():
            import shutil
            new = MANUAL_DIR + ".new"           # the manual in use stays whole until this one is
            try:
                import manual
                shutil.rmtree(new, ignore_errors=True)
                manual.convert(path, new, lambda d, t: self.q.put(("manual_progress", d * 100 // t)))
                if os.path.isdir(MANUAL_DIR):
                    shutil.rmtree(MANUAL_DIR)
                os.rename(new, MANUAL_DIR)
                if os.path.exists(MANUAL_REF):
                    os.remove(MANUAL_REF)
                self.q.put(("manual", None))
            except Exception as e:  # noqa: BLE001
                self.q.put(("manual_error", f"That PDF could not be read as a manual:\n\n{e}"))
        threading.Thread(target=work, daemon=True).start()

    def pick_manual_folder(self):
        if self.manual_busy:
            return
        folder = filedialog.askdirectory(title="The folder with the manual's pages (p01.jpg, p02.jpg ...)", mustexist=True)
        if folder:
            self.set_manual_folder(folder)

    def set_manual_folder(self, folder):
        if not page_files(folder) and page_files(os.path.join(folder, "manual")):
            folder = os.path.join(folder, "manual")         # the folder above it was chosen
        if not page_files(folder):
            messagebox.showerror("Manual", "There are no page images in that folder.\n\nThey must be called p01.jpg, "
                                           "p02.jpg, p03.jpg ... (.png works too).")
            return
        os.makedirs(APPDATA, exist_ok=True)
        with open(MANUAL_REF, "w", encoding="utf-8") as f:
            f.write(os.path.abspath(folder))
        self.show_tab("Manual")

    def credits(self):
        """A small credits window: click the title to open it, anywhere or Esc to close."""
        if getattr(self, "_credits", None) and self._credits.winfo_exists():
            self._credits.lift()
            return
        w, h = 400, 270
        win = self._credits = tk.Toplevel(self, bg=GOLD)
        win.overrideredirect(True)
        win.transient(self)
        win.geometry(f"{w}x{h}+{self.winfo_rootx() + (self.winfo_width() - w) // 2}+{self.winfo_rooty() + 130}")
        cv = tk.Canvas(win, width=w - 4, height=h - 4, bg=BG, highlightthickness=0, bd=0)
        cv.place(x=2, y=2)
        c = (w - 4) // 2
        draw_argentina(cv, c - 48, 24, 96, 60)
        cv.create_text(c, 112, text="UNREAL CHAMPIONSHIP", fill=TEXT, font=("Segoe UI", 15, "bold italic"))
        cv.create_line(c - 110, 132, c + 110, 132, fill=GOLD, width=2)
        cv.create_text(c, 154, text="Recomp by GrabiSoft · 2026", fill=TEXT, font=("Segoe UI", 12, "bold"))
        link = cv.create_text(c, 184, text="Visit grabisoftnet.com", fill=GOLD_TX, font=("Segoe UI", 11, "underline"))
        cv.create_text(c, 236, text="Fan project, not affiliated with Epic Games,\nDigital Extremes or Atari.", fill=DIM,
                       font=("Segoe UI", 8), justify="center")

        def visit(_):
            webbrowser.open("https://grabisoftnet.com")
            return "break"
        cv.tag_bind(link, "<Enter>", lambda e: (cv.itemconfigure(link, fill=GOLD), cv.configure(cursor="hand2")))
        cv.tag_bind(link, "<Leave>", lambda e: (cv.itemconfigure(link, fill=GOLD_TX), cv.configure(cursor="")))

        def click(e):
            if link in cv.find_overlapping(e.x, e.y, e.x, e.y):
                visit(e)
            else:
                win.destroy()
        cv.bind("<Button-1>", click)
        win.bind("<Escape>", lambda e: win.destroy())
        win.focus_force()

    def _build_footer(self):
        bar = tk.Frame(self, bg=BG)
        bar.pack(side="bottom", fill="x", padx=28, pady=(0, 16))
        box = tk.Frame(self, bg=PANEL, height=66)       # a fixed height, whatever the text
        box.pack(side="bottom", fill="x", padx=28, pady=(0, 8))
        box.pack_propagate(False)
        self.footer_box = box
        tk.Label(box, textvariable=self.help, fg=TEXT, bg=PANEL, font=FONT_SMALL, anchor="nw", justify="left",
                 wraplength=self.LIST_W - 34, padx=14, pady=8).pack(fill="both", expand=True)
        self.footer = bar
        self.btn_reset = self._button(bar, "Reset to defaults", self.reset)
        self.btn_reset.pack(side="left")
        self.btn_play = self._button(bar, "PLAY", self.play, primary=True)
        self.btn_play.pack(side="right")
        self._button(bar, "Save", self.save).pack(side="right", padx=10)

    def _button(self, parent, text, cmd, primary=False):
        b = tk.Label(parent, text=text, fg=TEXT, bg=GOLD if primary else ROW,
                     font=("Segoe UI", 12, "bold"), padx=22, pady=6, cursor="hand2")
        b.bind("<Button-1>", lambda e: cmd())
        base, hot = (GOLD, GOLD_HI) if primary else (ROW, ROW_HI)
        b.bind("<Enter>", lambda e: b.configure(bg=hot))
        b.bind("<Leave>", lambda e: b.configure(bg=base))
        return b

    def clear_body(self):
        for w in self.body.winfo_children():
            w.destroy()

    def show_tab(self, name):
        if not os.path.exists(EXE) or self.working:
            return
        if self.tab and self.tab != "Manual":
            self.last_tab = self.tab
        self.tab = name
        for n in self.tabs:
            self.paint_tab(n)
        self.nav, self.manual = None, None
        self.clear_body()
        if name == "Manual":
            self.show_footer(False, False)
            self.manual_body()
            return
        self.show_footer(True, True)
        self.help.set("")                       # not the last tab's text
        tk.Label(self.body, text=name, fg=TEXT, bg=PANEL, font=("Segoe UI", 14, "bold"),
                 padx=14, pady=4).pack(anchor="w", pady=(0, 8))
        if name == "Keys":
            self._key_list()
        elif name == "Pads":
            self._pad_list()
        else:
            self._option_list({"Video": VIDEO, "Controls": CONTROLS, "Game": GAME}[name])
        if name == "Keys":
            self.help.set("Click an action, then press its key (or turn the mouse wheel). Esc cancels, "
                          "Backspace leaves it without a key. Moving is W A S D, jumping Space, firing the mouse buttons.")
        if name == "Pads":
            self.help.set("Each player's controller. Click an action (or press A on it), then press the button for it on "
                          "any controller. Esc cancels. Reset puts this player's controller back as it was.")

    def _key_list(self):
        """Two columns of actions; a click waits for a key. Same look as the options: hover only recolours."""
        half = (len(KEY_ACTIONS) + 1) // 2
        col_w, gap = (self.LIST_W - 16) // 2, 16
        cv = tk.Canvas(self.body, bg=BG, width=self.LIST_W, height=half * (self.ROW_H + self.ROW_GAP),
                       highlightthickness=0, bd=0)
        cv.pack(anchor="nw")
        rows = []
        keys = self.s.keys()
        for n, (aid, label, _, _) in enumerate(KEY_ACTIONS):
            x = 0 if n < half else col_w + gap
            y = (n % half) * (self.ROW_H + self.ROW_GAP)
            my = y + self.ROW_H // 2
            rows.append(dict(aid=aid, x=x, y=y,
                             box=cv.create_rectangle(x, y, x + col_w, y + self.ROW_H, fill=ROW, width=0),
                             lab=cv.create_text(x + 14, my, text=label, fill=TEXT, font=FONT, anchor="w"),
                             key=cv.create_text(x + col_w - 20, my, text=KEY_SHOW.get(keys[aid], keys[aid]) or "-", fill=TEXT, font=FONT, anchor="e")))
        state = dict(hot=None, wait=None)

        def refresh():
            ks = self.s.keys()
            for row in rows:
                cv.itemconfigure(row["key"], text="press a key..." if row is state["wait"] else
                                 (KEY_SHOW.get(ks[row["aid"]], ks[row["aid"]]) or "-"),
                                 fill=GOLD_TX if row is state["wait"] else TEXT)

        def at(e):
            for row in rows:
                if row["x"] <= e.x < row["x"] + col_w and row["y"] <= e.y < row["y"] + self.ROW_H + self.ROW_GAP:
                    return row
            return None

        def paint(row, on):
            cv.itemconfigure(row["box"], fill=ROW_HI if on else ROW)

        def move(e):
            row = at(e)
            if row is state["hot"] or row is None:
                return
            if state["hot"]:
                paint(state["hot"], False)
            paint(row, True)
            state["hot"] = row
            if self.nav:
                self.nav["focus"] = rows.index(row)

        def leave(_):
            if state["hot"]:
                paint(state["hot"], False)
                state["hot"] = None

        def done(key):
            row = state["wait"]
            state["wait"] = None
            for seq in ("<Key>", "<MouseWheel>", "<Button-2>"):
                self.unbind(seq)
            if row is not None and key is not None:
                self.s.set_key(row["aid"], key)
            refresh()

        def capture(row):
            state["wait"] = row
            refresh()
            def key(ev):
                done(None if ev.keysym == "Escape" else "" if ev.keysym == "BackSpace" else
                     TK_KEYS.get(ev.keysym, ev.keysym.upper() if ev.keysym.upper() in KEY_VK else None))
                return "break"                  # Tab must not also move the focus
            self.bind("<Key>", key)
            self.bind("<MouseWheel>", lambda ev: done("MouseWheelUp" if ev.delta > 0 else "MouseWheelDown"))
            self.bind("<Button-2>", lambda ev: done("MiddleMouse"))
            self.help.set("Press the key for this action (or turn the mouse wheel). Esc or B cancels, Backspace clears.")

        def click(e):
            row = at(e)
            if row:
                capture(row)

        def act(row, how):
            if how == "a":
                capture(row)
            elif how == "b" and state["wait"]:
                done(None)

        cv.bind("<Motion>", move)
        cv.bind("<Leave>", leave)
        cv.bind("<Button-1>", click)
        self.nav = dict(rows=rows, focus=-1, paint=paint, act=act, half=half, state=state)

    pad_player = 1

    def _pad_list(self):
        """Player selector and three options (full width), then the 16 controls in two columns. Mouse, keyboard
        or controller; while a row waits for a button, pad_poll hands every press to it."""
        RH, GAP = 29, 3
        step = RH + GAP
        col_w, cgap = (self.LIST_W - 16) // 2, 16
        n_top = 1 + len(PAD_OPTIONS)
        half = (len(PAD_ACTIONS) + 1) // 2
        top_h = n_top * step + 8
        cv = tk.Canvas(self.body, bg=BG, width=self.LIST_W, height=top_h + half * step, highlightthickness=0, bd=0)
        cv.pack(anchor="nw")
        x_left, x_val, x_right = self.LIST_W - 300, self.LIST_W - 160, self.LIST_W - 20
        rows = []
        for i in range(n_top):
            y = i * step; my = y + RH // 2
            label = "Player" if i == 0 else PAD_OPTIONS[i - 1][1]
            rows.append(dict(kind="opt", i=i, x=0, y=y, w=self.LIST_W,
                             box=cv.create_rectangle(0, y, self.LIST_W, y + RH, fill=ROW, width=0),
                             lab=cv.create_text(14, my, text=label, fill=TEXT, font=FONT, anchor="w"),
                             left=cv.create_polygon(x_left + 5, my - 5, x_left + 5, my + 5, x_left - 4, my, fill=TEXT),
                             val=cv.create_text(x_val, my, text="", fill=TEXT, font=FONT),
                             right=cv.create_polygon(x_right - 5, my - 5, x_right - 5, my + 5, x_right + 4, my, fill=TEXT)))
        for n, (xbox, label) in enumerate(PAD_ACTIONS):
            x = 0 if n < half else col_w + cgap
            y = top_h + (n % half) * step; my = y + RH // 2
            rows.append(dict(kind="act", i=n, x=x, y=y, w=col_w,
                             box=cv.create_rectangle(x, y, x + col_w, y + RH, fill=ROW, width=0),
                             lab=cv.create_text(x + 14, my, text=f"{label}  ({xbox})", fill=TEXT, font=FONT, anchor="w"),
                             val=cv.create_text(x + col_w - 20, my, text="", fill=TEXT, font=FONT, anchor="e")))
        state = dict(hot=None, wait=None)

        def refresh():
            cfg = self.s.pad(self.pad_player)
            for r in rows:
                if r["kind"] == "opt":
                    if r["i"] == 0:
                        text = f"Player {self.pad_player}"
                    else:
                        key, _, choices, _, _ = PAD_OPTIONS[r["i"] - 1]
                        text = dict(choices)[cfg[key]]
                    cv.itemconfigure(r["val"], text=text)
                else:
                    waiting = r is state["wait"]
                    cv.itemconfigure(r["val"], text="press a button..." if waiting else
                                     PAD_SOURCES[int(cfg["map"][r["i"]], 16)], fill=GOLD_TX if waiting else TEXT)

        def paint(r, on):
            cv.itemconfigure(r["box"], fill=ROW_HI if on else ROW)
            if r["kind"] == "opt":
                cv.itemconfigure(r["left"], fill=GOLD if on else TEXT)
                cv.itemconfigure(r["right"], fill=GOLD if on else TEXT)

        def help_for(r):
            if r["kind"] == "opt":
                self.help.set("Which player's controller these settings are for (players 1 to 4, in the order the "
                              "controllers are connected)." if r["i"] == 0 else PAD_OPTIONS[r["i"] - 1][4])
            else:
                xbox, label = PAD_ACTIONS[r["i"]]
                self.help.set(f"The Xbox pad's {xbox}: {label}. Click, then press the button for it on any controller. "
                              "A button another action had is swapped with it.")

        def at(e):
            for r in rows:
                if r["x"] <= e.x < r["x"] + r["w"] and r["y"] <= e.y < r["y"] + step:
                    return r
            return None

        def show(r, on):
            paint(r, on)
            if on:
                if state["hot"] is not None and state["hot"] is not r:
                    paint(state["hot"], False)
                state["hot"] = r
                help_for(r)

        def move(e):
            r = at(e)
            if r is None or r is state["hot"]:
                return
            show(r, True)
            if self.nav:
                self.nav["focus"] = rows.index(r)

        def leave(_):
            if state["hot"]:
                paint(state["hot"], False)
                state["hot"] = None

        def change(r, d):
            if r["i"] == 0:
                self.pad_player = (self.pad_player - 1 + d) % 4 + 1
            else:
                key, _, choices, _, _ = PAD_OPTIONS[r["i"] - 1]
                vals = [c for c, _ in choices]
                cur = self.s.pad(self.pad_player)[key]
                self.s.set_pad(self.pad_player, key, vals[(vals.index(cur) + d) % len(vals)])
            refresh()

        def done(source):
            r = state["wait"]
            state["wait"] = None
            self.pad_capture = None
            self.unbind("<Key>")
            if r is not None and source is not None:
                self.s.set_pad_button(self.pad_player, r["i"], source)
            refresh()

        def capture(r):
            state["wait"] = r
            refresh()
            self.pad_capture = dict(done=done, armed=False, until=__import__("time").time() + 8)
            self.bind("<Key>", lambda ev: (done(None) if ev.keysym == "Escape" else None, "break")[1])
            self.help.set("Press the button for this action on any controller. Esc cancels (or wait 8 seconds).")

        def click(e):
            r = at(e)
            if r is None:
                return
            if r["kind"] == "opt":
                if e.x >= x_left - 24:
                    change(r, -1 if e.x < x_val else 1)
            else:
                capture(r)

        def act(r, how):
            if r["kind"] == "opt" and how in ("left", "right", "a"):
                change(r, -1 if how == "left" else 1)
            elif r["kind"] == "act" and how == "a":
                capture(r)
            elif how == "b" and state["wait"]:          # Esc (the launcher's "back") cancels a capture
                done(None)

        def nav_move(b):
            """Up/down through the options and then the two columns; left/right change an option or column."""
            f = self.nav["focus"]
            if f < 0:
                f = 0
            elif b in ("left", "right") and rows[f]["kind"] == "opt":
                act(rows[f], b)
                return
            elif b in ("left", "right"):
                k = f - n_top
                if b == "right" and k < half and k + half < len(PAD_ACTIONS): f += half
                elif b == "left" and k >= half: f -= half
            elif b == "up":
                k = f - n_top
                f = f - 1 if f < n_top or k % half else (n_top - 1)
                f = max(0, f)
            elif b == "down":
                k = f - n_top
                if f < n_top - 1: f += 1
                elif f == n_top - 1: f = n_top
                elif k % half < half - 1 and f + 1 < len(rows): f += 1
            if f != self.nav["focus"]:
                if 0 <= self.nav["focus"] < len(rows):
                    paint(rows[self.nav["focus"]], False)
                self.nav["focus"] = f
                show(rows[f], True)

        cv.bind("<Motion>", move)
        cv.bind("<Leave>", leave)
        cv.bind("<Button-1>", click)
        refresh()
        self.nav = dict(rows=rows, focus=-1, paint=show, act=act, half=0, state=state, move=nav_move)

    # The options are drawn on one canvas at fixed coordinates. Hovering only
    # recolours a row: nothing is laid out again, so nothing can move or resize.
    ROW_H, ROW_GAP, LIST_W = 34, 4, 884

    def _option_list(self, opts):
        cv = tk.Canvas(self.body, bg=BG, width=self.LIST_W, height=len(opts) * (self.ROW_H + self.ROW_GAP),
                       highlightthickness=0, bd=0)
        cv.pack(anchor="nw")
        x_left, x_val, x_right = self.LIST_W - 300, self.LIST_W - 160, self.LIST_W - 20
        rows = []
        for n, opt in enumerate(opts):
            sec, key, label, choices, default, helptext = opt
            values = [v for v, _ in choices]
            cur = self.s.get(sec, key, default)
            idx = tk.IntVar(value=values.index(cur if cur in values else default))
            self.vars[(sec, key)] = (idx, choices)
            y = n * (self.ROW_H + self.ROW_GAP)
            my = y + self.ROW_H // 2
            rows.append(dict(
                opt=opt, idx=idx, y=y,
                box=cv.create_rectangle(0, y, self.LIST_W, y + self.ROW_H, fill=ROW, width=0),
                lab=cv.create_text(14, my, text=label, fill=TEXT, font=FONT, anchor="w"),
                left=cv.create_polygon(x_left + 5, my - 5, x_left + 5, my + 5, x_left - 4, my, fill=TEXT),
                val=cv.create_text(x_val, my, text=choices[idx.get()][1], fill=TEXT, font=FONT),
                right=cv.create_polygon(x_right - 5, my - 5, x_right - 5, my + 5, x_right + 4, my, fill=TEXT)))
            self.s.set(sec, key, choices[idx.get()][0])
        state = dict(hot=None)

        def paint(row, on):
            cv.itemconfigure(row["box"], fill=ROW_HI if on else ROW)
            cv.itemconfigure(row["left"], fill=GOLD if on else TEXT)
            cv.itemconfigure(row["right"], fill=GOLD if on else TEXT)

        def at(y):
            n = int(y) // (self.ROW_H + self.ROW_GAP)
            return rows[n] if 0 <= n < len(rows) else None

        def move(e):
            row = at(e.y)
            if row is state["hot"] or row is None:      # the gaps keep the row above lit
                return
            if state["hot"]:
                paint(state["hot"], False)
            paint(row, True)
            state["hot"] = row
            self.help.set(row["opt"][5])
            if self.nav:
                self.nav["focus"] = rows.index(row)

        def leave(_):
            if state["hot"]:
                paint(state["hot"], False)
                state["hot"] = None

        def change(row, d):
            sec, key, _, choices, _, _ = row["opt"]
            row["idx"].set((row["idx"].get() + d) % len(choices))
            cv.itemconfigure(row["val"], text=choices[row["idx"].get()][1])
            self.s.set(sec, key, choices[row["idx"].get()][0])

        def click(e):
            row = at(e.y)
            if not row or e.x < x_left - 24:
                return
            change(row, -1 if e.x < x_val else 1)

        def act(row, how):
            if how in ("left", "right", "a"):
                change(row, -1 if how == "left" else 1)

        def show(row, on):
            paint(row, on)
            if on:
                state["hot"] = row
                self.help.set(row["opt"][5])

        cv.bind("<Motion>", move)
        cv.bind("<Leave>", leave)
        cv.bind("<Button-1>", click)
        self.nav = dict(rows=rows, focus=-1, paint=show, act=act, half=0, state=state)

    # ---- the controller ---------------------------------------------------------
    def pad_focused(self):
        """Only the launcher in front takes the pad: not while the game (or anything else) is."""
        try:
            return self.focus_get() is not None
        except (KeyError, tk.TclError):
            return False

    pad_capture = None

    def pad_poll(self):
        import time
        now = time.time()
        cap = self.pad_capture
        if cap is not None:
            # The Pads tab waits for a button: first every control let go (the A that started it), then the
            # first one pressed on any controller is the answer. Nothing else sees these presses.
            held = set()
            for gp in (self.pad.read_all() if self.pad_focused() else []):
                held |= XPad.held_sources(gp)
            if not cap["armed"]:
                cap["armed"] = not held
            elif held:
                self.pad_state = {n: now + 0.4 for n in XPad.BUTTONS.values()}   # no menu action from it
                cap["done"](min(held))
            if self.pad_capture is cap and now > cap["until"]:
                cap["done"](None)
            self.after(33, self.pad_poll)
            return
        gp = self.pad.read() if self.pad_focused() else None
        if gp is not None:
            held = {name for bit, name in XPad.BUTTONS.items() if gp.buttons & bit}
            # The left stick works as the D-pad, except in the manual, where it moves the page.
            if not (self.tab == "Manual" and self.manual):
                if gp.ly > 16000: held.add("up")
                if gp.ly < -16000: held.add("down")
                if gp.lx < -16000: held.add("left")
                if gp.lx > 16000: held.add("right")
            for name in held:
                t = self.pad_state.get(name)
                if t is None:
                    self.pad_state[name] = now + 0.4          # first repeat after 0.4 s
                    self.on_pad(name)
                elif name in ("up", "down", "left", "right") and now >= t:
                    self.pad_state[name] = now + 0.11
                    self.on_pad(name)
            for name in list(self.pad_state):
                if name not in held:
                    del self.pad_state[name]
            if self.tab == "Manual" and self.manual and self.manual.winfo_exists():
                dz = lambda v: 0 if abs(v) < 7000 else (v - 7000 * (1 if v > 0 else -1)) / 25768  # noqa: E731
                lx, ly, ry = dz(gp.lx), dz(gp.ly), dz(gp.ry)
                if lx or ly:
                    self.manual.pan(lx * 22, -ly * 22)
                zoom = ry * 0.05 + (gp.rt - gp.lt) / 255 * 0.05
                if abs(zoom) > 0.004:
                    self.manual.zoom_by(1 + zoom)
        else:
            self.pad_state.clear()
        self.after(33, self.pad_poll)

    def on_pad(self, b):
        if self.working:
            return
        if not os.path.exists(EXE):                       # the setup screen
            if b == "a" and getattr(self, "btn_iso", None):
                self.pick_iso()
            return
        if b in ("lb", "rb"):
            i = self.TABS.index(self.tab) if self.tab in self.TABS else 0
            self.show_tab(self.TABS[(i + (1 if b == "rb" else -1)) % len(self.TABS)])
            return
        if b == "start":
            self.play()
            return
        if self.tab == "Manual":
            m = self.manual
            if b == "b":
                self.show_tab(self.last_tab)
            elif m and b in ("left", "right"):
                m.go(1 if b == "right" else -1)
            elif m and b in ("up", "down"):
                m.pan(0, -60 if b == "up" else 60)
            elif m and b == "a":
                m.toggle_zoom()
            elif m and b == "x":
                self.change_manual()
            elif not m and b == "a":
                self.pick_manual()
            elif not m and b == "x":
                self.pick_manual_folder()
            return
        if b == "b" and self.nav:
            self.nav["act"](self.nav["rows"][max(0, self.nav["focus"])], "b")
            return
        if b == "x":
            self.save()
        elif b == "y":
            self.reset()
        elif self.nav and self.nav.get("move") and b in ("up", "down", "left", "right"):
            self.nav["move"](b)
        elif self.nav:
            nav, rows = self.nav, self.nav["rows"]
            f = nav["focus"]
            if b in ("up", "down", "left", "right") and f < 0:
                f = 0
            elif b in ("up", "down"):
                half = nav["half"] or len(rows)
                col, i = divmod(f, half)
                i = max(0, min(half - 1, i + (1 if b == "down" else -1)))
                f = min(len(rows) - 1, col * half + i)
            elif b in ("left", "right") and nav["half"]:
                f = f + nav["half"] if b == "right" and f + nav["half"] < len(rows) else (
                    f - nav["half"] if b == "left" and f - nav["half"] >= 0 else f)
            elif f >= 0:
                nav["act"](rows[f], b)
                return
            if f != nav["focus"]:
                if 0 <= nav["focus"] < len(rows):
                    nav["paint"](rows[nav["focus"]], False)
                nav["focus"] = f
                nav["paint"](rows[f], True)
                if nav["state"].get("hot") is not None and nav["state"]["hot"] is not rows[f]:
                    nav["state"]["hot"] = rows[f]

    # setup screen
    def show_setup(self):
        self.clear_body()
        self.show_footer(False, True)   # nothing to save or play yet, and PLAY here restarted this screen
        self.working = False
        for b in self.tabs.values():
            b.configure(fg=DIM, bg=PANEL)
        tk.Label(self.body, text="First-time setup", fg=GOLD_TX, bg=BG, font=("Segoe UI", 18, "bold")).pack(anchor="w")
        text = ("Choose your own Unreal Championship disc image (.iso or .xiso) of the original Xbox. This program checks it, "
                "copies the game's files and builds the PC game on this computer. No game content comes with this project.")
        if RELEASE:
            text += "\n\nNothing else to install. It needs about 3 GB of free space and takes from 10 to 40 minutes, only this once."
        else:
            text += ("\n\nFrom the source code it needs Git, Python 3.12 and Visual Studio 2022 (C++ workload), "
                     "and the first build takes up to an hour.")
        tk.Label(self.body, fg=TEXT, bg=BG, font=("Segoe UI", 11), justify="left", wraplength=self.LIST_W - 14, anchor="w",
                 text=text).pack(anchor="w", pady=(6, 10))
        self.btn_iso = self._button(self.body, "Choose disc image...", self.pick_iso, primary=True)
        self.btn_iso.pack(anchor="w", pady=(0, 10))
        self.bar = tk.Canvas(self.body, height=22, bg=PANEL, highlightthickness=0)
        self.bar.pack(fill="x")
        self.logbox = tk.Text(self.body, height=9, bg=PANEL, fg=TEXT, font=("Consolas", 10), relief="flat", padx=10, pady=8)
        self.logbox.pack(fill="both", expand=True, pady=8)
        self.help.set("Setup: pick your disc image to begin.")

    # What each part of the setup takes of the whole bar, about as long as it lasts.
    PARTS = {"extract": (0.0, 0.03, "Copying the game's files"), "translate": (0.03, 0.80, "Translating the game's code"),
             "compile": (0.80, 1.0, "Compiling the game")}

    def set_bar(self, part=None, frac=None):
        """Also once a second with nothing new, for the clock: the analysis goes minutes without a step."""
        import time
        if part:
            self.bar_at = (part, frac)
        if not getattr(self, "bar_at", None) or not self.working or not self.bar.winfo_exists():
            return
        part, frac = self.bar_at
        a, b, name = self.PARTS[part]
        done = a + (b - a) * frac
        secs = int(time.time() - self.started)
        w = self.bar.winfo_width()
        self.bar.delete("all")
        self.bar.create_rectangle(0, 0, w * done, 22, fill=GOLD, width=0)
        self.bar.create_text(w / 2, 11, text=f"{name}   {done * 100:.0f}%   ({secs // 60}:{secs % 60:02d})", fill=TEXT, font=FONT)

    def tick(self):
        if self.working:
            self.set_bar()
            self.after(1000, self.tick)

    def pick_iso(self):
        if self.working:
            return
        path = filedialog.askopenfilename(title="Unreal Championship disc image",
                                          filetypes=[("Xbox disc image", "*.iso *.xiso"), ("All files", "*.*")])
        if path:
            self.start_setup(path)

    def start_setup(self, path):
        import time
        self.working = True
        self.started = time.time()
        self.bar_at = ("extract", 0.0)
        self.after(1000, self.tick)
        self.btn_iso.configure(text="Working...", bg=PANEL, cursor="arrow")
        for ev in ("<Enter>", "<Leave>"):
            self.btn_iso.unbind(ev)
        self.help.set("You can keep using the PC. If you close this window, next time it goes on where it stopped.")
        os.makedirs(os.path.dirname(SETUP_LOG), exist_ok=True)

        def log(m):
            with open(SETUP_LOG, "a", encoding="utf-8") as f:
                f.write(m + "\n")
            self.q.put(("log", m))

        def work():
            try:
                run_setup(path, log, lambda part, frac: self.q.put(("bar", (part, frac))), lambda: self.closing)
                self.q.put(("done", None))
            except SetupError as e:
                log(str(e))
                self.q.put(("error", str(e)))
            except Exception as e:  # noqa: BLE001
                import traceback
                with open(SETUP_LOG, "a", encoding="utf-8") as f:
                    f.write(traceback.format_exc())
                self.q.put(("error", f"The setup stopped:\n\n{str(e)[-900:]}\n\nThe details are in\n{SETUP_LOG}\n\n"
                                     "Run it again to go on from where it stopped."))
        threading.Thread(target=work, daemon=True).start()

    def close(self):
        if self.working and not messagebox.askokcancel(
                "Setup", "The setup is still working. Close it anyway?\n\nNext time it goes on where it stopped."):
            return
        self.closing = True
        if self.working and CHILD:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(CHILD[-1])], capture_output=True, creationflags=NO_WINDOW)
        self.destroy()

    def _poll(self):
        try:
            while True:
                kind, msg = self.q.get_nowait()
                if kind == "log":
                    self.logbox.insert("end", msg + "\n")
                    self.logbox.see("end")
                elif kind == "manual_progress":
                    if self.tab == "Manual" and getattr(self, "btn_pdf", None) and self.btn_pdf.winfo_exists():
                        self.btn_pdf.configure(text=f"Preparing the manual...  {msg}%")
                elif kind == "manual_error":
                    self.manual_busy = False
                    messagebox.showerror("Manual", msg)
                    if self.tab == "Manual":
                        self.show_tab("Manual")
                elif kind == "manual":
                    self.manual_busy = False
                    if self.tab == "Manual":
                        self.show_tab("Manual")
                elif kind == "bar":
                    self.set_bar(*msg)
                elif kind == "error":
                    self.show_setup()
                    messagebox.showerror("Setup", msg)
                elif kind == "done":
                    self.working = False
                    self.set_icon()
                    self.show_tab("Video")
                    if RELEASE:
                        self.help.set('Ready! From now on open the game with "Unreal Championship.exe", next to Setup.exe.')
        except queue.Empty:
            pass
        self.after(150, self._poll)

    # actions
    def reset(self):
        if self.tab == "Pads":
            self.s.reset_pad(self.pad_player)
            self.show_tab("Pads")
            return
        if self.tab == "Keys":
            self.s.launch["keys"] = {}
            self.show_tab("Keys")
            return
        for (sec, key), (idx, choices) in self.vars.items():
            for opt in VIDEO + CONTROLS + GAME:
                if opt[0] == sec and opt[1] == key:
                    self.s.set(sec, key, opt[4])
        self.show_tab(self.tab or "Video")

    def save(self):
        self.s.save()
        patch_all_inis()
        self.help.set("Settings saved.")

    def play(self):
        if self.working:                # F5 during the setup
            return
        if not os.path.exists(EXE):
            self.show_setup()
            return
        self.s.save()
        patch_all_inis()
        ensure_sound_cache()
        g = lambda k, d: self.s.get("launcher", k, d)  # noqa: E731
        env = dict(os.environ)
        env.update({
            "RECOMP_EXT_VMA": "1", "RECOMP_AC97_READY": "1", "RECOMP_PB_EXEC": "1", "RECOMP_VBLANK": "paced",
            "RECOMP_PB_WALK": "dma", "RECOMP_GUEST_CPUS": "2", "RECOMP_HEAP_RECLAIM": "1",
            "RECOMP_DISPATCH_GATE": "1", "RECOMP_FB_WINDOW": "1", "RECOMP_USB": "1", "RECOMP_KEYBOARD": "1",
            "RECOMP_D3D_PRESENT": "1", "RECOMP_LOG": os.path.join(ROOT, "play_log.txt"),
            "RECOMP_SKIP_INTRO": g("skip_intro", "1"),

            "RECOMP_MKB": g("mkb", "1"),
            "RECOMP_UC_KEYS": uc_keys_env(self.s.keys()) if g("mkb", "1") == "1" else "",
            # The mouse turns the view directly (src/recomp_manual.c, uc_mouse_rotate);
            # the stick emulation's dead-zone floor only matters with RECOMP_UC_MOUSE_MODE=stick.
            "RECOMP_MKB_DZ": "0.42",
            "RECOMP_UC_MOUSE_SENS": g("mouse_sens", "1.00"),
            "RECOMP_UC_MOUSE_INVERT": g("mouse_invert", "0"),
            "RECOMP_PS_PADS": g("pad", "1") if g("pad", "1") in ("0", "1", "2") else "1",
            # Four controllers on the console's ports, as with four pads plugged in: the game's split screen
            # (another player presses START in a match) needs the others there. Without, only player 1 had one.
            "RECOMP_USB_PADS": "4",
            **{f"RECOMP_PAD{n}": pad_env(self.s.pad(n)) for n in range(1, 5)},
            "RECOMP_PADS_FROM": "2" if g("pads_from", "1") == "2" and g("mkb", "1") == "1" else "1",
            "RECOMP_WINDOW_SCALE": g("window_scale", "2"),
            "RECOMP_FULLSCREEN": "1" if g("display", "borderless") == "borderless" else "0",
            "RECOMP_CRT": g("crt", "off"),
            "RECOMP_NET": g("lan", "0"),
            # All mixbins (effects live in bins 2+); the runtime now leaves out
            # the bin that carries no audio (it was a full-scale square wave).
            "RECOMP_APU_MIXDOWN_ALL": "1",
        })
        env.pop("RECOMP_RELAUNCH_PAGE", None)
        env.pop("RECOMP_RELAUNCH_COUNT", None)
        env.pop("RECOMP_LOG_BASE", None)
        for old in os.listdir(ROOT):            # logs of the previous session's relaunches
            if old.startswith("play_log.") and old.endswith(".txt"):
                try:
                    os.remove(os.path.join(ROOT, old))
                except OSError:
                    pass
        # The runtime plays any .wmv the game opens; the game also opens them
        # just to copy them to its cache, so only with the intros wanted.
        env.pop("RECOMP_FMV_HOST", None)
        if g("skip_intro", "1") == "0":
            env["RECOMP_FMV_HOST"] = "1"
        for k in ("TCL_LIBRARY", "TK_LIBRARY"):
            env.pop(k, None)
        subprocess.Popen([EXE], cwd=ROOT, env=env)
        self.help.set("Game started. Settings can also be changed in game with F1.")


if __name__ == "__main__":
    Launcher().mainloop()
