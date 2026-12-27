# Unreal Championship (Xbox, 2002) — PC static recomp

Goal: native Windows x64 port, same model as dalves408's recomps (CounterStrikeXB,
halo2-recomp, nhlhitz2003recomp…) built on https://github.com/sp00nznet/xboxrecomp.
The project ships **no game content**: a launcher asks for the user's ISO and extracts it.

Launcher/settings wanted: modern resolutions + render scale, windowed / borderless /
fullscreen, FPS cap, VSync, auto-detect Xbox One (XInput) and PS4 (SDL3) pads,
keyboard + mouse, anisotropic filtering, MSAA, **CRT / scanline filters (toggleable)**.

## Stage 1 — DONE (2026-12-08): disc + XBE analysis

Tools written (in `tools/`, no dependencies):
- `tools/xiso.py list|extract <iso> <out>` — XDVDFS reader. Redump ISO game partition
  is at 0x18300000 (XGD1).
- `tools/xbe_info.py <xbe>` — headers, sections, XDK libs, kernel imports.

Game data is in `extracted/` (459 files, 708.6 MiB). **Never commit `extracted/` or the ISO.**

### Disc contents
- `default.xbe` 4.1 MiB (the game). Also `update.xbe`, `downloader.xbe`, `dashupdate.xbe` (not needed).
- `System/XBoxGame.umd` 98 MiB — Xbox UE2 package bundle (scripts/classes).
- `System/*.lin` 35 files, 171 MiB — per-map "linear" load bundles (Xbox UE2 format).
- `System/*.int|det|est|frt|itt` — localization (En/De/Es/Fr/It).
- `Sounds/*.xwb` + `*.xsb` — XACT wavebanks (MUSIC.xwb 172 MiB). `*.wmv` intro videos.
- `System/Build.ini` = 2002.11.01.09.38; Default.ini: D3DDrv render device,
  XBoxAudio, IpDrv.TcpNetDriver, XboxDrv.XboxClient, game class XGame.

### default.xbe
- Title "Unreal Championship", Title ID 49470024 (IG-036), version 0x505, retail, regions 0x5.
- Base 0x10000, entry 0x0021C13B, 5.75 MiB image, executable code 5.71 MiB
  (.text 2.7 MiB = UE2 engine + game native code).
- XDK **4928** for every library (XAPILIB, D3D8, D3DX8, XGRAPHC, DSOUND, XACTENG,
  XONLINES, XVOICE, WMVDEC, LIBC/LIBCP).
- Sections of note: XONLINE + XNET (Xbox Live — stub/disable first), WMVDEC (intro
  videos), XACTENG/DSOUND/DOLBY/dspimage (audio DSP), D3D/D3DX/XGRPH.
- 144 kernel imports.

### Difficulty notes
- Big title: UE2 engine, multithreaded, Xbox Live. Harder than CS/NHL Hitz, similar
  class to Halo 2. Expect long boot-debug phase.
- UnrealScript is interpreted by the recompiled engine and read from disc packages —
  nothing to recompile there.
- References for the same engine family: UC2 recomps `ClydeyEXE/uc2-recomp`,
  `linuxopt/uc2-linux`, `soltros/uc2-recomp`, `Avaris-dev/Avaris` (UC2 decomp).
- Check whether xboxrecomp already has XDK 4928 library signatures (func_id).

## Pipeline result (2026-12-08)
Full pipeline OK (disasm 199 s). 19,994 functions, **19,993 translated, 1 failed**,
2 unresolved stubs, 3.1 M lines of C in 80 chunks (`src/recomp/gen/`, 124 MB).
2,652 thiscall functions detected. First build started: `tools\build.cmd` → `build\build.log`.
Build issue found: `recomp_0071.c` compiled >1 h (MSVC /d2OptimizeHugeFunctions on
sub_00318D8E, 38k lines, XGRPH lib). Fix: `prepare.py` now wraps generated functions over
20,000 lines in `#pragma optimize("", off)` after the recompile stage
(`python scripts/prepare.py --deopt-only` re-applies it to existing gen/). Build resumed.

## Stage 3 — boot debugging (started 2026-12-08)
- **First successful build**: `build/game/uc_recomp.exe` (32 MB). `src/recomp_manual.c` is a
  minimal UC1 version (generic ICALL/UNIMPL logging from UC2, no overrides,
  software-method handler only logs).
- `assets/` is now a **junction to `extracted/`** (runtime reads game data from `assets/`,
  see main.c YOUR_GAME_DIR). `default_analysis.json` moved to `build/`.
- `Play.cmd` + `tools/play.ps1` (from UC2) set the RECOMP_* env vars and write `play_log.txt`.
- **First boot (60 s run)**: kernel 144/144 thunks bridged; creates save dirs TDATA/UDATA
  49470024; reads `D:\System\Default.ini`, `xboxgame.umd`, `MenuLevel.Lin`, `copyright.tga`;
  USB/OHCI pad found; DirectSound + XAudio2 up; D3D11 up on RTX 4060; window 640x480 opens.
  Z:\ (Partition5 cache) misses are normal fallbacks to D:.
- **Where it stops**: 0 flips, 0 draws. After D3D init the guest loops on kernel ordinals
  119 and 145 (~3,400 each per 10 s). D3D software-method codes **8 and 9** appear and are
  unhandled (UC2 only needed 12-14). One-time `cli`/`sti` UNIMPL at 0x003A9DDB/0x003A9DEC
  (harmless). 223 unhandled NV2A methods (140 distinct) on the first frame.
- **FIXED hang #1 (GPU semaphore)**: `tools/stacks.py <pid>` (new native stack sampler,
  resolves names via `build/game/uc_recomp.map`, linker /MAP added in CMakeLists) showed the
  guest thread spinning in D3D BlockOnTime sub_002D21C0. UC1 D3D layout: device ptr global
  0x002DAE28, device+0x30 next fence, device+0x34 semaphore ptr, fence insert sub_002D2110
  (pushes 0x1D70). Added `sub_002D2110_enter` hook in recomp_manual.c calling
  nv2a_pb_set_semaphore_target (same idea as UC2's sub_00386840_enter).
  prepare.py now keeps timestamps of unchanged generated files → incremental rebuilds take seconds.
- **Run 2 result**: 2 flips, loads *.int, *.ka, common.lin, Build.ini; then ICALL failures to
  0x0001278F / 0x0001278D (odd addresses, likely mid-function / bad vtable) and
  **CRASH access violation (write) fault 0xC7D21B60**. Next: find who makes those ICALLs.
- **FIXED crash (memcpy)**: sub_000125C0 is CRT fast memcpy with computed jumps into
  unrolled movsb/movsd runs (lifter can't follow → ICALL fail 0x1278D/F → crash).
  Replaced natively in recomp_manual.c (cdecl, `g_esp += 4` on return like generated `ret`).
- **Intro videos**: user heard the intro audio (game's own WMV decoder + audio work; video
  frames not displayed yet). Boot sub_00038310 plays D:/atari.wmv via sub_000320E0 (cdecl,
  2 args), then thread sub_0002F000 plays D:/ucintro.wmv while loading; main later waits
  INFINITE on that thread handle [0x00412AB8]. Added `RECOMP_SKIP_INTRO` (default skip,
  =0 plays) hooking both. Disasm has a bogus function start at 0x2F088 inside sub_0002F000 —
  check it when enabling video display.
- **MENU RENDERS**: with intros skipped the game draws ~800 fps, ~7,000 draws/frame.
- **Next blocker: self-relaunch.** After idling in the menu the game starts attract mode with
  XLaunchNewImage('\Device\CdRom0;DEFAULT.xbe'), launch data
  'DM-Curse3?SpectatorOnly=True?Rol...' → HalReturnToFirmware(2) → our process exits.
  UC1 reboots itself to load maps, so this is needed for any match. Plan: when the relaunch
  target is DEFAULT.xbe, save the launch data page to a file and restart the exe, then
  restore LaunchDataPage at startup (kernel_bridge.c ~1765, kernel_xbox.c g_launch_data_page).
- **FIXED self-relaunch**: `scripts/patch_relaunch.py` patches the runtime (kernel_bridge.c,
  idempotent — re-run after any toolkit checkout). On HalReturnToFirmware(2) to DEFAULT.xbe it
  saves the launch page to %TEMP%\xboxrecomp_launch_page.bin and restarts the exe with
  RECOMP_RELAUNCH_PAGE=<file>; startup restores the page. Full toolkit diff also saved as
  `patches/uc-runtime-local.patch` (includes UC2's 3 patches + relaunch).
  Tip: set RECOMP_RELAUNCH_PAGE to that file to boot straight into the attract map.
- **FIXED attract-map freeze**: replaced D3D BlockOnTime `sub_002D21C0` (port of UC2's
  sub_00386B30: insert/kick/wait on semaphore, 250 ms no-progress timeout) and PFB flush
  `sub_002D1FF0` (no-op). UC1 device: +0 put, +8 flags (4 alt put at +0x35C, 0x2000
  suspended), +0x30 seq, +0x34 sem ptr, +0x23BC regs.
- ✅ **2026-12-08 21:40: TITLE SCREEN WORKS** — UC logo, attract-mode match running behind
  (DM map, bots), "PLEASE PRESS START TO BEGIN.", ~215 fps, 640x480. Screenshot
  build/map40s.png.
- ✅ **Menus + keyboard input work**: Enter (Start) → 'WELCOME / YOU MUST CREATE A PROFILE' → Enter → 'SELECT PROFILE < NEW >' (~800 fps). Keyboard map (UC2 runtime): Enter=Start, Z/X/C/V=A/B/X/Y, arrows=D-pad, WASD/IJKL sticks. Test automation: PowerShell WScript.Shell AppActivate(pid) + SendKeys, screenshots via System.Drawing (see session history).
- ✅ **2026-12-08 ~22:00: FIRST PLAYABLE MATCH.** Path: Start → profile NEW (name MEMPHIS
  OK) → team name OK → pick 5 teammates (RIGHT+z x4, DOWN, z = FINISH) → Deathmatch Ladder
  game 1/7 TDM → Game Rules → z → game relaunches into the map (relaunch works) →
  "PRESS FIRE TO BEGIN" (fire = key `3`, right trigger) → in match: HUD, shooting (ammo
  12→10), taking damage (190→182), hints. ~190-280 fps.
  `tools/drive.ps1` automates key sequences + screenshots; `-Page build\match_page.bin`
  boots straight into that match (saved launch page).
- ✅ **FIXED half-screen bug**: UC1 renders to a 1280x480 "2x1" anti-aliased surface (SET_SURFACE_FORMAT
  AA bits) and clears with CLEAR_RECT 0..639 in logical pixels; `src/gpu_d3d11.c`
  d3d11_clear_inner now scales the clear rect by s->aa_sx/aa_sy (as xemu). Matches render
  full-screen correctly: weapon, HUD, blood, death → spectator cam → respawn (175-425 fps).
- ✅ **Supersampling + F1 panel work**: RECOMP_RES_SCALE=3 → internal 3840x1440 (1280 AA width
  ×3), ~210 fps in match, much sharper. UC2's F1 overlay (resolution, aspect, frame limit,
  vsync, scaling, anisotropic, FPS counter, boot waits) works in-game; label renamed uc-recomp.

## Mouse + keyboard (in progress)
- Runtime has `RECOMP_MKB=1` (tools/xboxrecomp/src/input/mkb_input.c): raw-input mouse → right
  stick, LMB=RT fire, RMB=LT, Space=A, R=X, E=B, Q/F=white/black, wheel/MMB=Y, Enter/Esc=Start,
  Tab=Back, WASD move, F9 releases capture. Config: env RECOMP_MKB_SENS/DZ/ACC/FULL/INVERT_Y or
  mkb.ini beside the exe.
- FIXED runtime bug: mkb_merge cleared s_mouse_btn every poll (held trigger lasted one poll,
  clicks were lost). Now held state is kept + a down-latch for short clicks. Click-to-fire works.
- ✅ **Real mouse aim works** (2026-12-08): `sub_0002DEB0` = UViewport::UpdateInput(client, pad, dt)
  (thiscall, ret 0xC; engine = client+0x2C, Input = viewport+0x74). Wrapper in recomp_manual.c
  injects IK_MouseX/IK_MouseY (0xE4/0xE5) via Engine->InputEvent (vtbl+0x84), fallback
  Input->DirectAxis (vtbl+0x70). Runtime: mkb_set_direct_aim()/mkb_take_mouse() added to
  mkb_input.c (mouse deltas no longer go to the stick). UC1's PlayerInput ignores aMouseX, so
  the ini binds: `MouseX=Axis aBaseX SpeedBase=32768.0 DeadZone=0.0`,
  `MouseY=Axis aBaseZ SpeedBase=32768.0 DeadZone=0.0` ([Engine.Input]). Value = counts *
  0.05 * RECOMP_UC_MOUSE_SENS / (dt*60) → frame-rate independent.
  **The launcher must write these two lines into System/DefUser.ini at extraction** and into
  existing profile User.ini files (%LOCALAPPDATA%\xboxrecomp\UDATA\49470024\*\User.ini and
  Cache\System\*.ini). Done by hand for the dev profile.
  TODO: invert-Y option, check if the script clamps aBaseX for fast flicks, make RECOMP_MKB
  default on in the launcher, PC key defaults (WASD already; check jump/crouch map).
- (old) LIMIT: stick emulation turns slowly (console max turn rate) → mouse aim feels weak.
  Next: real mouse aim by feeding mouse deltas into the engine's view rotation (UE2
  PlayerInput aTurn/aLookUp or PlayerController.Rotation) instead of the stick. Find the native
  that applies pad look input (search UC1 .text for "aTurn"/"aLookUp" name refs, or hook
  UPlayerInput / APlayerController::UpdateRotation).
- drive.ps1 now supports `mouse:<dx>:<dy>:<n>` and `mouse:click` steps (mouse_event → raw input).

## Launcher (2026-12-08) — `Launcher.cmd` → tools/launcher/uc_launcher.py (Tkinter, our own design)
- Dark navy + gold look (inspired by CounterStrikeXB's menu, no code from it). Tabs Video /
  Controls / Game; rows "◀ value ▶" with help text at the bottom; Reset / Save / PLAY (F5 = Play).
- First run (no exe or no extracted/default.xbe): setup page → pick .iso/.xiso → checks
  default.xbe title id 49470024 → extracts to extracted/ (tools/xiso.py) → patches mouse binds
  in DefUser.ini → assets junction → venv + pip → submodule → `git apply
  patches/uc-runtime-local.patch` → scripts/prepare.py → tools/build.cmd. ✅ Setup tested end-to-end on a clean clone (2026-12-08): extract <1 s (cache), recompile
  ~5 min, build ~2 min, exe boots to the menu. Found+fixed: analysis json must stay beside the XBE.
- Writes %LOCALAPPDATA%\xboxrecomp\uc_video.ini ([video] height=480*scale, fps_limit, vsync,
  anisotropy, sharp, fps_counter; [game] skip_boot_waits) and uc_launcher.ini (display,
  window_scale, crt, mkb, mouse_sens, skip_intro). Play sets RECOMP_* env vars
  (RECOMP_FULLSCREEN, RECOMP_WINDOW_SCALE, RECOMP_MKB, RECOMP_UC_MOUSE_SENS, RECOMP_SKIP_INTRO,
  RECOMP_CRT) and starts build/game/uc_recomp.exe. Verified: Play starts the game with those
  settings; also re-patches profile User.ini mouse binds every launch.
- ✅ Retro filter implemented: RECOMP_CRT=scanlines|crt picks ps_scan / ps_crt in the present blit
  (src/gpu_d3d11.c s_blit_hlsl). Verified in a match (build/drive_crt_tiles.png).
- ✅ 5x/6x render scale: added 2400/2880 to s_heights in gpu_d3d11.c; 6x (3840x2880 logical,
  7680x2880 AA target) runs locked 60 fps on RTX 4060 laptop with ~13 ms idle per frame.
- TODO:
  invert-Y option; test setup on a clean clone.

## Controllers (2026-12-08)
- Invert mouse Y: RECOMP_UC_MOUSE_INVERT=1 (launcher Controls tab).
- PlayStation pads: `src/ps_pad.c` (our own) reads DualShock 4 (054C:05C4/09CC/0BA0) and
  DualSense/Edge (0CE6/0DF2) via Windows HID (setupapi + hid.lib), USB and Bluetooth, maps to
  XInput layout (Cross=A, Circle=B, Square=X, Triangle=Y, L1/R1, Options=Start, Share/touchpad=
  Back, L3/R3, hat=d-pad, L2/R2 analog). Runtime hook added in xinput_device.c:
  `xbox_set_extra_pad_source()` asked when XInput has no pad on a port. RECOMP_PS_PADS=0 off,
  1 auto (only when no XInput pad is connected — avoids Steam/DS4Windows double count), 2 always.
  Installed from recomp_manual_gpu_init. **Not tested with a real PS pad yet** (none connected);
  boot smoke test OK. No rumble/lightbar yet.

## Widescreen (2026-12-08)
- ✅ Hor+ 3D: hook `sub_00149D60` = UE2 FPerspectiveMatrix(FOVX, FOVY, MultFOVX, MultFOVY, ...)
  (thiscall, ret 0x18; found as caller of appTan sub_0004DBD0). UC1 passes half FOV 42.5 (scene)
  / 30.0 (weapon), mult 1.0 x 1.333. With gpu_wide_view() and MultFOVY/MultFOVX≈4:3,
  M[0][0] *= 0.75. Renderer stretches to 16:9 (RECOMP_WIDESCREEN=1 + RECOMP_WIDE_VIEW=1, or
  F1 Aspect, or launcher "Aspect ratio" which writes widescreen/wide_view in uc_video.ini).
- Tried: renderer-side squeeze of pre-transformed (rhw==1) batches in gpu_d3d11.c wide_hud()
  (kept, RECOMP_WIDE_HUD=0 disables) — does NOT affect UC1's HUD: its canvas draws go through
  vertex programs. Options next: (a) find UC1's UCanvas update (UC2 sub_00099350: canvas+0x40/
  0x44 ClipX/Y floats, +0x68/0x6C SizeX/Y, util +0xB4 with canvas→screen matrix at util+0x60,
  c2s[0]=2/ClipX) and set c2s[0]=2/853.3, c2s[12]=-0.75 (centred 4:3 HUD); candidate search by
  offsets gave ~20 functions, sub_00082E70 checked = not it. (b) renderer: identify the canvas
  vertex-program hashes and shrink the viewport to the centre 3/4 for those draws.
- TODO: HUD/crosshair are stretched in 16:9 (2D canvas). UC2 fixes it with canvas hooks
  (its recomp_manual.c ~line 1685 "util size 640x480" and ~1800 "WIDE_CANVAS_W") — find UC1's
  UCanvas / HUD draw scaling and squeeze 2D by 0.75 around the centre / anchor to edges.

## LAN / System Link (2026-12-08)
- Applied CounterStrikeXB's MIT toolkit patches 0020, 0027 (NIC model nvnet.c + UDP link
  nvnet_link.c), 0028 (XNet key exchange), 0035/0037 (Tailscale). 0027's kernel.h hunk failed
  (older toolkit): added XBOX_IRQ_NIC by hand + "nic" in kernel_hal.c s_irq_names. 0031 (log
  only) skipped. xbox_NvnetInit() is called from recomp_manual_gpu_init (CS calls it from its
  own main.c). RECOMP_NET=1 → `[NVNET] link: UDP port 30740 ... 192.168.1.255`, MAC
  00:50:F2:..., the game's XNet sends DHCP + ARP through it. Launcher Game tab "LAN play".
- NOT tested yet: two instances finding each other (needs a 2nd PC, or two instances on one
  PC — port 30740 bind conflict likely; CS supports RECOMP_NET_PEERS for explicit peers).
- patches/uc-runtime-local.patch regenerated (now includes LAN).

## Intro videos with picture (2026-12-08)
- Runtime already plays a .wmv the title opens through Media Foundation when RECOMP_FMV_HOST=1
  (kernel_bridge.c NtCreateFile hook → video_pump.c). The game's own WMV decoder still plays
  the audio. Changed video_pump.c: the video window is now a borderless popup owned by and kept
  over the game window's client area (RECOMP_FMV_EMBED=0 for the old separate window); it waits
  hidden until the game window exists (the Atari logo starts before it). Verified: Atari and
  Epic logos play inside the game window. Launcher sets RECOMP_FMV_HOST=1 always; "Skip intro
  videos" Off plays them.
- TODO: skip a playing movie with a key/button; check the long D:/ucintro.wmv (plays while loading).

## Stability (2026-12-08)
- 5.5 min idle-in-match run and ~4.5 min active match (team score 8-10, weapon pickups, moving,
  firing): no crash, locked 60 fps (vsync), ~500 MB working set, no memory growth seen.
  Note: tutorial hints pause the game until A/X is pressed.

## Fixes after first user test (2026-12-09)
- **No sound**: the game copies its sound banks to the Z: cache (Partition5 =
  %LOCALAPPDATA%/xboxrecomp/Cache) on first boot and then only reads z:/sounds/*.xsb/xwb; the
  first copy was cut short (killed run) and Cache/Sounds stayed empty -> silent forever.
  Launcher `ensure_sound_cache()` copies extracted/Sounds/* (except MUSIC.xwb, streamed from
  D:) into Cache/Sounds before every Play and at setup. Verified: menu music/SFX.
- **Boot hang after LAN patches**: with no NIC (RECOMP_NET unset) PhyGetLinkState said "link
  up" and XNet (sub_00361EC6, called from engine init sub_0004C4F0) waited forever.
  kernel_xbox.c: link follows RECOMP_NET unless RECOMP_PHY_LINK is set. Boots with LAN on/off.
- **"Skip intro" on but videos played**: the game opens atari.wmv to copy it to the cache and
  RECOMP_FMV_HOST plays any opened .wmv. Launcher sets RECOMP_FMV_HOST only when intros are on.
- **Skip movies with Enter/Esc/Space/click/A/B/Start**: video_pump.c skips the host picture and
  calls xbox_MovieSkipAll() (kernel_bridge.c): .wmv handles are remembered at NtCreateFile and
  their reads return STATUS_END_OF_FILE, so the game's own player (sound) ends too. Verified
  for the Atari/Epic/DE intro -> menu. The 193 s loading movie D:/ucintro.wmv (thread
  sub_0002F000) still hangs when skipped (spins in D3D overlay-off sub_002CDC40 waiting for
  PVIDEO_BUFFER +0x8700 to clear; a no-wait replacement broke normal boot, reverted) -> not
  played unless RECOMP_UC_LOADING_MOVIE=1.
- src/uc_movie.c (MFPlay player) exists but is unused (Media Foundation crashed in-process).
- Launcher help box has a fixed height (rows no longer jump while hovering).
- Each self-relaunch now logs to its own file: play_log.txt, play_log.1.txt, ... (kernel_bridge.c
  relaunch block, RECOMP_RELAUNCH_COUNT / RECOMP_LOG_BASE); the launcher deletes old ones.
- **OPEN BUG (important): "PRESS FIRE TO BEGIN" ignores input once sounds are loaded.** With
  Cache/Sounds filled, the Game Rules screen of the saved match page (build/match_page.bin,
  DM, profile MEMPHIS) never starts on fire (`3`, click, z, Enter; 200 ms holds; uncapped fps;
  PS pads off — all tried). Game loop keeps running (stacks show normal tick/render), keys reach
  the runtime ([KEY] down vk=0x33). Removing the whole sound cache once made it work (that run
  showed a *Team* DM hint, so it may also have been a different state). Removing only
  ANNOUNCERMAIN.xwb did not help. APU healthy (RECOMP_APU_TRACE: se_frames climbing, 0 traps).
  Not yet tested through the normal menu flow with the user's own profile — asked the user.
- **User report 2026-12-09 (second test, via launcher):**
  1. No sound once a map is loaded (menus have sound). Possibly linked to the "PRESS FIRE" bug.
  2. Mouse: the view drifts upward and cannot be moved down. Leads: MouseY is bound to aBaseZ
     (a *rate* axis like the stick) — check the sign we send (-dy) and whether InputEvent vs
     DirectAxis accumulates without reset; aBaseZ may also be clamped/asymmetric in UC's
     PlayerInput. Try: log values sent, test RECOMP_UC_MOUSE_INVERT, try MouseY→aLookUp/aMouseY,
     or send the Y axis through DirectAxis only.
  3. Antalus map: the floor renders completely black (renderer bug: likely a terrain material /
     combiner or texture format the D3D11 back end mishandles; capture with RECOMP_GPU_DRAWLOG).
  4. "Etc." — ask for more detail next session.
- **Session 2026-12-09 evening:**
  - FIXED in-map audio: output was a full-scale 24 kHz square wave (alternating ±32767) — the
    default RECOMP_APU_MIXDOWN_ALL=1 sums a garbage mixbin in maps. Launcher and drive.ps1 set
    RECOMP_APU_MIXDOWN_ALL=0 (menus keep their sound). User also says "sound effects all broken"
    — re-check with this fix (record WAV in a match and listen/inspect).
  - Launcher theme: silver background, black text, orange accents (user request).
  - "PRESS FIRE" works on the user's DM-Antalus page (build/antalus_page.bin); the earlier failure
    was specific to build/match_page.bin.
  - Mouse: user says any movement turns the view right and up regardless of direction (engine
    axis path treats values as unsigned?). Engine path now opt-in (RECOMP_UC_MOUSE_ENGINE=1, with
    RECOMP_UC_MOUSE_XKEY/YKEY/YSIGN test knobs); default back to the runtime MKB stick emulation.
    tools/view_shift.py measures view motion between screenshots, but in automated runs neither
    path moved the view with mouse_event input (possibly the test input, not the game) — needs a
    real-mouse check by the user, or a memory read of PlayerController rotation to measure.
  - Rendering: Antalus terrain is black. Drawlog: terrain base passes (prog 0x21, blend 0)
    have diffuse ≈0.16 and the additive layer passes (blend 1/1, ONE/ONE) have diffuse 0 → the
    terrain's lighting/layer modulation is missing (vertex colour or a texture stage/combiner
    input the back end drops). Same with CPU vertex programs (RECOMP_GPU_VSH=0) → not the GPU VSH
    path. User also reports many missing textures and possibly lighting/shader problems → the
    renderer (UC2's gpu_d3d11.c) needs real work for UC1's materials. Next: drawlog one frame,
    dump textures of the terrain passes (RECOMP_TEX_DUMP), check combiner inputs/texture stages.
- **Session 2026-12-09 midday (input + audio):**
  - Audio: 4 voices (64-67) ring at Nyquist in maps (unstable filter) → apu_vp.c mutes such a
    voice and resets its filter; full mixdown back on (effects are in bins 2+). User still hears
    "a strange beep in the background" — not found in WAV (dominant 38-61 Hz ambience); find it.
  - MKB fixes: mouse stick deflection held 40 ms (game missed 1-poll pulses); WASD single keys were
    1% throw (only diagonals cleared the game's 0.4 dead zone) → 100%; overlays (untitled/tool
    windows) don't steal mouse+keys; launcher sets RECOMP_MKB_DZ=0.42, RECOMP_MKB_TRACE=1,
    RECOMP_USB_STATS=1 (debugging).
  - **OPEN: player loses control after ~30 s, only with bots**, with Xbox pad AND with mouse+keys
    (user). Log shows USB reports keep flowing (~420/5 s), keys/pad still produce stick values,
    no sustained IRQL hold; the game stops sending rumble at that moment → game-side state.
    User also tied it once to using the scope (LT / right click) and once to killing a bot.
    Not reproduced here: no bots, easy bots (build/antalus_easybots.bin, NumBots=2 Difficulty=0),
    scope hold/toggle, 4 s fire — all keep control. Normal-difficulty bots kill the test player
    in seconds. Next: get a screenshot of the frozen state; check whether Start/pause still
    works (input reaching the game) and whether bots/HUD/timer keep moving.
  - Test pages in build/: antalus_page.bin (user's), antalus_nobots.bin, antalus_easybots.bin.
- Pending from the user test: "opens a CTF-like mode instead of press-start menu" (likely the
  attract demo after idling at the title), forfeit -> crash, mouse feels bad, launcher rows
  change size while scrolling.

## Roadmap from here (Stage 4: PC features), in order
1. PC controls: mouse aim + WASD defaults (UC1 is a console FPS; keyboard map today is pad-style).
   Look at how CounterStrikeXB describes mouse aim (README) — write our own (its code is PolyForm).
2. Widescreen test (F1 Aspect) — UC2 has HUD-aware widescreen hooks; UC1 needs its own.
3. Launcher: ISO picker → verify (title id 49470024 / XBE hash) → extract with tools/xiso.py →
   settings UI (display mode windowed/borderless/fullscreen, resolution, render scale 1x-6x,
   FPS cap, vsync, AF, MSAA, CRT/scanlines, skip intro) → launch. Writes uc_video.ini.
4. CRT/scanline post-process shader in gpu_d3d11.c present path.
5. WMV video display (intro/ending) — optional, intro skipped by default.
6. LAN System Link via patches/net-from-CounterStrikeXB.
7. XInput/PS4 pads: runtime already has XInput; check SDL3/DualShock support in toolkit.
- (was) **BUG: right half of the screen is stale** in matches (and on Game Rules screen):
  left ~half renders the 3D scene, right half keeps old layers / red damage tint. Earlier log
  showed render surface "1280x480 pitch 5120" — suspect UC1 uses a 2x-wide surface or a
  viewport/scissor split the D3D11 back end mishandles. Investigate with RECOMP_GPU_DRAWLOG
  (tools/play.ps1 -DrawLog) and compare clears/viewports per frame.
- Also seen: software method codes 1, 5, 8, 9 (1 = swap, 5 = fence wake, 8/9 unknown);
  `cli/sti` UNIMPL at 0x003A9DDB/DEC harmless.
- Next (was): press Start → main menu → start a match (another relaunch);
  check input, audio in-game; then video display for WMV, then settings/launcher work.
- (old) identify ordinals 119/145 and who calls them (return addresses), and what D3D
  (XDK 4928) expects from software methods 8/9 (likely fence / push-buffer callback);
  compare with UC2's sub_00386B30 fence wait.

## Feature request: settings menu look
User likes CounterStrikeXB's settings UI (F1 overlay + config.exe, tabs Video/Controls,
rows with ◀ value ▶, description line at bottom, Reset/Save/Close buttons, themed after
the game's manual). CounterStrikeXB is **PolyForm Strict** (no copying/modifying its code)
→ write our own menu from scratch in that layout, themed for Unreal Championship.
Starting point: UC2's F1 panel in `src/gpu_d3d11.c` (MIT). Add CRT/scanline options there.
Required video options (user list): render scale / **supersampling 1x–4x+ (5x/6x if VRAM
allows)**, i.e. render above the window size and downsample with a good filter
(box/bilinear, optionally sharpen) — UC2 already has RECOMP_RES_SCALE=1..4 (gpu_d3d11.c:3282),
extend the range and make the downsample path explicit; MSAA 2x/4x/8x; anisotropic 16x;
display mode windowed/borderless/fullscreen; resolution; FPS cap; VSync; widescreen;
CRT/scanlines; texture filtering. Show the effective internal resolution next to the scale.
Launcher/settings option **"Skip intro videos"** (go straight to the main menu): skip the 3
WMV intros (atari.wmv + 2 others on disc root) and splash/copyright TGA waits, like UC2's
"Boot waits: skip" (RECOMP_SKIP_BOOT_WAITS). Also useful early on since WMV playback is
not solved yet — implement skip first, real WMV playback later.

## Feature request: LAN multiplayer (System Link) — after the game is playable
User wants instances on the same LAN to find each other and play. UC1 has System Link
natively (Default.ini: IpDrv.TcpNetDriver, ServerActors=IpDrv.UdpBeacon for discovery).
**Best path:** `patches/net-from-CounterStrikeXB/` (MIT, see its README.txt) — title-agnostic
toolkit patches: 0027 emulates the MCPX Ethernet NIC (nvnet.c) and carries Ethernet frames
in UDP port 30740 to LAN broadcast + RECOMP_NET_PEERS, so the game's own XNet runs
unmodified; 0028 XNet key exchange; 0035 Tailscale peers. Enabled with RECOMP_NET=1.
They were made against a different toolkit commit: expect to rebase them.
Old plan (fallback): map the XNET socket layer to real Winsock (UDP broadcast for discovery, UDP game
traffic), skip XNet security/encryption between recomp instances, open Windows firewall
rule in installer. Reference: dalves408/CounterStrikeXB System Link (LAN, VPN/Tailscale
peer list). Later option: xemu/real-Xbox interop needs the console's System Link key (skip).

## Reusable from UC2's `src/recomp_manual.c` (port by pattern, not address)
UC1 also has Karma physics (Mcd*) and Qhull, like UC2. Candidate hooks to port:
GPU semaphore/fence wait, C++ exceptions (_CxxThrowException replacement, funclets,
unwind maps), CRT x87 special cases, native widescreen (#9), UObject reflection
helpers (UField/property offsets, LevelInfo). UC2 movie (XMV) converter does NOT
apply: UC1 uses WMV (WMVDEC). Find each UC1 address by matching byte patterns of
the XDK 4928 / engine function, not UC2's addresses.

## Local toolchain (checked)
Python 3.12 + capstone 5.0.9, CMake, Git, Visual Studio 2022 (cl via dev prompt). No `gh`.

## Stage 2 — IN PROGRESS (2026-12-08)
Decision: base the project on **ClydeyEXE/uc2-recomp** (MIT, same Unreal engine family,
small: `src/main.c`, `src/gpu_d3d11.c`, `src/recomp_manual.c`, CMake+Ninja, F1 settings
panel). Its `docs/BUILDING.md` lists the pipeline and the required `RECOMP_*` env vars.

Done:
- `git init` (branch main, nothing committed yet). `.gitignore` covers iso/extracted/assets/xbe/gen/build/ref.
- Submodule `tools/xboxrecomp` pinned to **343b6d89** (same as UC2) with UC2's 3 patches
  applied (copies in `patches/`). Re-apply after a fresh clone:
  `git -C tools/xboxrecomp apply ../../patches/xboxrecomp-<name>.patch`.
- `ref/` (gitignored) holds clones of `nhlhitz2003recomp` and `uc2-recomp` for reference.
- `build/venv` with capstone 5.0.7, unicorn, numpy, pillow.
- `assets/default.xbe` copied from `extracted/`.
- `scripts/prepare.py` runs stages parse→disasm→identify→abi→eh→recompile, logs in
  `build/prepare_<stage>.log`, resumable with `--from-stage X` (`--only` for one).
  Run with `build\venv\Scripts\python scripts/prepare.py`.
- `tools/add_eh_entries.py` copied from UC2. `src/recomp_manual.c` is EMPTY for now
  (UC2's version is address-specific to UC2; must be redone for UC1).
- parse stage OK (`assets/default_analysis.json`).

Next:
1. Check disasm→recompile results (logs above). Output C goes to `src/recomp/gen/`.
2. DONE: copied UC2's `CMakeLists.txt`, `src/main.c`, `src/gpu_d3d11.c`, `tools/build.cmd`,
   `tools/version.cmake`, `tools/xboxkrnl.exe.def`; renamed to `uc_recomp`, `UC_VERSION`,
   `uc_video.ini`, toolkit path `tools/xboxrecomp`, entry point 0x0021C13B in main.c.
   TODO: build with `tools\build.cmd` (log `build\build.log`) once gen/ exists.
3. Boot debugging with UC2's env vars (RECOMP_EXT_VMA=1, AC97_READY=1, PB_EXEC=1, VBLANK=paced,
   PB_WALK=dma, GUEST_CPUS=2, HEAP_RECLAIM=1, DISPATCH_GATE=1). Port needed hooks from UC2's
   recomp_manual.c by matching function signatures, not addresses.

Stage 3: debug until menus run. Stage 4: launcher (ISO picker + verify + extract),
settings UI/config.exe, CRT/scanline post-process shader.


## 2026-12-11: player control loss FIXED (USB DMA address, not the game)

Symptom: ~30 s into a match with bots the player froze walking / turning / firing; keyboard, mouse and pad all dead.
Cause: `bus_resolve()` in `tools/xboxrecomp/src/usb/ohci.c` took any physical address below the contiguous arena's
high-water mark for the 0x80000000 window. XAPI's pad report buffer is pool memory at 0x00F8160B. Once gore/weapon
textures pushed the mark past 15.5 MB, reports were written to 0x80F8160B and the title kept the last one for ever
(its packet counter still advanced). Fix: pages named through MmGetPhysicalAddress (`xbox_PhysRamNamedAt`) and thread
stacks are RAM. apu_core.c and nvnet.c already did this; nv2a_pb_exec.c `dma_resolve` still uses only the mark.
Checked: three 150 s fights without a freeze (before: frozen at 21 s and 40 s), mark at 17.5 MB.

The HUD number at top left is the gap to the leader, not a score: -1 is normal.

Test tools (do not touch the user's desktop, unlike drive.ps1, whose clicks land in whatever window is in front):
- `tools/vpad.py`: virtual pad over shared memory (RECOMP_VPAD=1), window opens behind, PrintWindow screenshots.
- RECOMP_UC_EVENTS=1: script events by name ([EVT]), key events ([KEY]), pad chain once a second ([INP]).
- RECOMP_USB_IN_TRACE=1: where each input report is written. `tools/ramdump.py`: dump guest memory.
- `XEMU/` (user's, git-ignored): emulator with the same game, as the reference for how it should look.

## 2026-12-11 (2): black terrain and flat lighting FIXED (fixed-function vertex unit)

UC draws terrain and static meshes with the NV2A's fixed-function unit (xfmode 4), not vertex programs. `ffp_vertex` /
`lit_color` in nv2a_pb_exec.c lacked three things, now added after xemu's vsh-ff:
- COLOR_MATERIAL emission/ambient source: UC's light map is the vertex colour routed to emission, with no light on.
  Terrain came out (0,0,0), static meshes a flat 0.16 ambient.
- Texture coordinate generation (SET_TEXGEN_*, planes) and the texture matrices: terrain layers have no UV stream.
- Fog coordinate from SET_FOG_GEN_MODE.
Checked on DM-Antalus: grass, baked light on rocks, 60 fps. Debug: RECOMP_GPU_DRAWLOG=<flag file> with
RECOMP_GPU_VSH=0 logs each draw's mean colour, UV range, texture dumps and ([ATTR]) vertex attribute sources.
Not compared side by side with xemu yet.

## 2026-12-11 (3): broken-up audio FIXED (Present blocked the game)

The 15-19 s "beep" in Antalus is real ambience (an animal call, voice 86, decodes clean). The broken-up sound was total
silence for 40-750 ms: every stream voice ran dry at once because the game thread, which hands them packets, stood
behind `Present`. Windows 11 shows a covered window 2-4 times a second and slows background processes. Fixes:
- gpu_d3d11.c: frame-latency waitable object, bounded wait, no drawing into the back buffer when there is no slot.
- recomp_manual.c: opts out of EcoQoS power throttling.
Checked: 60 s match behind other windows, no holes (before: 6 in 20 s). Debug: RECOMP_APU_HOLES=1 logs each silence
with every voice's state, the last APU commands and who refilled the streams.
The main menu's still background is how the original looks, says the user: not a bug.

## 2026-12-11 (4): no desktop flash when a map loads

UC relaunches itself for every map (new process). The old window's picture now stays up: fb_present.c hand-over
(old process saves its client area and waits; the new one shows it as a "curtain", waits for the old to exit, opens its
window at the same place/size and drops the curtain after its first frames). Checked with build/relaunch.py: some game
window was visible at every 10 ms sample from menu to match. `tools/vpad.py` can drive the whole menu.

## 2026-12-11 (5): launcher hover, map tour

Launcher: option rows are drawn on one canvas at fixed coordinates; hovering only recolours (user request: no zoom, no
font or size change). Window size fixed at 940x690. Debug traces (MKB_TRACE, USB_STATS) no longer set by PLAY.
Map tour with tools/test_maps.py (background): DM-Asbestos, Compressed, Curse3, Flux2, CTF-Chrome, Citadel, BR-Anubis,
Disclosure all load, play and look right at 60 fps, no crash, no unresolved call.

## 2026-12-11 (6): 93 missed functions, all 29 maps run, 16:9 HUD

scripts/find_missed.py lists function starts the disassembler missed (code used as an immediate, gaps, functions
swallowed by a neighbour); 93 went into scripts/seeds_manual.json. DM-Molten crashed on one (0x301F0). All 29 maps in
the game's own list now load and play without a crash (tools/test_maps.py; 22-60 s each, not full matches). DM-SG1..3
are not in that list and crash: leftovers. 16:9: gpu_d3d11.c `wide_canvas` keeps HUD/menu/text proportions.

## 2026-12-11 (7): fixed-function lighting checked against xemu's source

`lit_color` follows the rules in xemu's hw/xbox/nv2a/pgraph/glsl/vsh-ff.c (read as documentation, rewritten here):
vertex-sourced emission/ambient is scaled by SET_MATERIAL_EMISSION and ADDED to the scene ambient (step 2 had replaced
it: too dark), spot cones, specular with SEPARATE_SPECULAR and LOCALEYE, infinite-viewer texgen. Skinning is not
implemented; "[FFP] skinning mode" in the log would say a title needs it (UC did not in five maps).

## 2026-12-11 (8): compared with xemu; gamma ramp

- Files: 454 of 460 match the user's xemu disc image byte for byte. Ours `default.xbe` == its `default.xbe_orig`; its
  patched `default.xbe` differs in 4 certificate bytes only. DefUser.ini is our own mouse-bind patch.
- `tools/xemu_ref.py` drives xemu in the background with copies of config/EEPROM/HDD in build/xemu (key messages are
  posted to its window, pictures by PrintWindow). build/samespot.py boots ours until the same spawn point comes up.
- DM-Antalus, same spot: 0.98 correlation. The remaining tone difference was the gamma ramp: D3DDevice_SetGammaRamp
  (sub_002CB520) was dropped. Now taken there and applied in the final blit (0->13, 128->142, 255->255); ground mean
  32.2/32.5/24.3 against xemu's 32.1/32.9/24.2. RECOMP_GAMMA=0 turns it off.
- The title screen's still background is the same in xemu.
Next: LAN between two instances on one PC (needs a second virtual pad name, MAC and save folder); long matches per map.

## 2026-12-11 (9): System Link works between two instances on one PC

- Today's seed list had 31 entries that were switch tables, not code (9 in XNET): with LAN on the boot hung. Dropped;
  scripts/find_missed.py now rejects tables (`table()`), and takes gap seeds only on 16-byte boundaries. 66 seeds left.
- With RECOMP_NET=1 the main menu shows SYSTEM LINK. Host (X on the list), list, join and play checked on DM-Antalus:
  both instances in one match, join/leave messages on both. Discovery also works by LAN broadcast with no peer list.
  NOT tested between two PCs. Joining relaunches the client; the host then says "<name> left the game" once.
- tools/lan2.py: two instances (own disk via RECOMP_LOCALAPPDATA, MAC, pad, TEMP). Covered windows stall now and then
  and miss presses, so it retries; one instance gets 24 of 24.
- tools/test_long.py: long matches with stuck-input, crash, silence and fps checks.

## 2026-12-11 (10): heap table fix; the game builds with llvm-mingw (no Visual Studio)

- `heap_block_at` binary-searched a table whose empty slots broke the order, so a page named for a device was at times
  not found: pad reports (stuck input for seconds; 6 of 529 samples in DM-Molten, now 0 of 530) and sound voices read
  the wrong copy (bursts of noise). Empty slots are skipped and the table compacted.
- CMakeLists.txt supports llvm-mingw (clang 22): src/mingw_compat.h, -fms-extensions, -fno-strict-aliasing, 64 MB stack
  (1 MB overflowed at map load: exit 0xC00000FD). Full build 4.5 min here. Three 2-minute matches: 60 fps, no faults.
  UC_EXE=<path> makes tools/vpad.py test another exe.
- Launcher: credits window on the title.
Next: release 1.0.0 (see the plan in the assistant's memory): scripts/make_release.py, setup exe that asks for the disc
image, launcher exe with the icon from the player's own XBE ($$XTIMAGE), README, clean-folder test.

## 2026-12-11 (11): release package and one-exe setup

- tools/release/make_release.py --work <empty folder> makes UnrealChampionshipPC-<version>.zip (84 MB): Setup.exe
  (tools/setup/stub.c) + files/ (sources, trimmed llvm-mingw, embeddable Python with Tk and capstone). It stops if
  anything of the game, or the maintainer's user name or e-mail, is in it.
- Setup: checks the disc (xbe_digest: all sections; repacked images differ only in 4 header bytes), extracts to
  files/assets, scripts/prepare.py, scripts/build_clang.py (no CMake/Ninja), scripts/xbe_icon.py (icon from $$XTIMAGE),
  builds "Unreal Championship.exe". Goes on where it stopped.
- Clean test in a folder with spaces and accents: translation identical to the development one, game boots, new
  profile made with empty settings. UC_EXE + UC_CWD + RECOMP_LOCALAPPDATA test an installed copy with tools/vpad.py.
- Found on the way: the toolkit must be linked as a library (nv2a_pb_replay.c needs symbols nobody has); disasm copied
  the 2 MB section once per alias (18 min for that stage; cached now); prepare.py runs Python in UTF-8 mode.
Next: time the second clean run, look at the setup window, public history without personal data, publish.
Signing in to GitHub on this PC is the user's step: build\gh\gh.exe auth login --hostname github.com --git-protocol https --web

## 2026-12-11 (12): the random clicks in the sound

Recorded what the speakers get (RECOMP_AUDIO_WAV, tools/test_sound.py) and looked at where the jumps fall
(tools/sound_edges.py): 35 of 84 were exactly at a 32-sample block border, where chance gives 2 or 3. RECOMP_APU_CLICKS=1
names the voice and the reason: the game cuts a sound in mid wave about twice a second (VOICE_OFF when a weapon fires
again, footsteps...) and the wave fell to zero at once. apu_vp.c now:
- fades out in 2.7 ms whatever a stopped voice left (voice_tails, before the voices so multipass bins carry it right);
- plays the last partial block of a sound (it was dropped) and no longer skips the last sample of a segment or loop;
- a voice that comes back from a pause or an empty stream ramps in.
After: 6 and 7 at the border, no holes, no tones. What is left are the game's own recordings (same sound, same place).

## 2026-12-11 (13): black textures check on all maps; white flash at map loads

- tools/test_black.py walks each map (14 views, saved as jpg) and measures black. Black on screen is 13, not 0 (the
  game's gamma ramp), which a first version missed. All 29 maps: no black textures. The dark views, brightened, show
  their textures (shadowed corners in Osiris2, Smote, Geothermal, Endagra); Citadel's black is its night sky (stormy
  clouds when looking level). XEMU could not be driven to these maps this time (its Start key was ignored on the
  title; tools/xemu_ref.py now closes xemu itself instead of waiting forever).
- The title's attract demo plays maps like the original. At each map load the new window was white for a moment
  (16 of 152 captures in 75 s): its class had no background brush. Black now, 0 of 149.
- XEMU driven to maps again: Start on Enter collided with xemu's own UI, so the copy's config maps Start to P
  ([input.keyboard_controller_scancode_map] start = 19). tools/xemu_map.py presses Start until it reads the main
  menu's highlighted row, then walks the lists from the top. CTF-Citadel in xemu: the same night sky and black areas
  as ours, so that is the map. xemu does not always reach the menu (2 of 4 runs).

## 2026-12-11 (14): the setup window, start to end; long matches with the installed game

- UC_LAUNCHER_TEST=<disc image> puts the launcher off the screen and sets up from that image (build/guisetup.py captures
  it). Full setup from the zip: 6 min 43 s on this PC when idle (analysis 3 min, translation 2, compile 1).
- Fixed: PLAY/Save/Reset were on screen during the setup, and PLAY (or F5) restarted the setup screen mid-way. The bar
  is weighted by how long each stage takes and shows a clock.
- The installed (clang) game, with today's sound and window fixes, three 4-minute matches (DM-Gael, CTF-Orbital2,
  BR-Anubis): 60 fps, no crash, no silences, 0 of 530 pad reports misplaced.
Release state: ready. Waiting for the user to sign in to GitHub on this PC (build\gh\gh.exe auth login --web).
Publish plan: a new repository with one fresh commit (author GrabiSoft, the account's noreply e-mail), the
submodule and patches as here, the zip from tools/release/make_release.py as release v1.0.0 with its SHA-256.
- Checked for the public repository: the submodule's commit (343b6d8, xboxrecomp v0.17.0) is on GitHub, and
  patches/uc-runtime-local.patch (42 files, the LAN files included) applies cleanly to a fresh clone of it.

## 2026-12-11 (15): mouse pointer, Windows key, PC keys and the Keys tab

- The arrow showed over the game: ShowCursor on the input thread does nothing over a window another thread owns.
  fb_present.c hides it in WM_SETCURSOR while mkb_input.c says the mouse aims (g_mkb_cursor_hidden).
- The Windows key kept the mouse captured: the Start menu looked like an overlay (untitled, layered). Shell windows
  (class or process: explorer, StartMenuExperienceHost, SearchHost...) and a Windows key pressed in the last 400 ms
  now free it.
- PC keys: RECOMP_UC_KEYS lists keys that go to UEngine::InputEvent as presses/releases (src/recomp_manual.c,
  uc_pc_keys); the game's own [Engine.Input] bindings (written by the launcher into every User.ini) run them. Those
  keys stop acting as pad buttons (mkb_reserve_keys, also in keyboard.c). Defaults: 1-0 SwitchWeapon 1-10, wheel
  down/up NextWeapon/PrevWeapon, E Use, G ThrowWeapon. Checked with RECOMP_UC_KEYTEST (pressed with no keyboard,
  RECOMP_UC_EVENTS=1 shows xPlayer.SwitchWeapon / NextWeapon / PrevWeapon / Suicide running; weapons change on screen).
- No crouch: xPawn.bCanCrouch is off in UC1 and "set" is refused. Duck is not offered.
- Launcher: Keys tab (click an action, press a key; wheel and middle button too), finer mouse sensitivity (0.1-5).
- The manual is a tab of the launcher (ManualView), not a window. The launcher is driven by a controller as well
  (XPad: XInput through ctypes, read only while the launcher is the window in front): LB/RB tabs, D-pad/left stick
  rows and values, A select, B back/cancel, X save, Y reset, START play; in the manual D-pad pages, triggers/right
  stick zoom, left stick pans. Checked by simulating the pad off screen (build/padtest.py).

## 2026-12-11 (16): RAGDOLLS work (bodies froze, then faded)

UC1's xPawn.PlayDying (its source is in XBoxGame.umd) asks Karma for a ragdoll skeleton named Male2/Female2/
Alien2/Jugg2/Bot2 and sets PHYS_KarmaRagdoll. KInitSkeletonKarma (sub_0009BEE0) then looks the name up in the
Karma asset DB (sub_0029BBC0) and returned early every tick: the DB was empty. Karma fills it at init ("KARMA:
MEFILE") by listing Z:\*.ka, the cache root, which the game opens as "Z:\" = \Device\Harddisk0\Partition5\.
The runtime took a partition path with a trailing separator for the raw device, and a directory open of a
device image fell back to the folder holding PartitionN.img, so the listing looked in %LOCALAPPDATA%\xboxrecomp
instead of its Cache and found nothing (the boot-time cache check of each .ka also missed). kernel_path.c
xbox_partition_root_dir (after following links like Z:) + kernel_file.c: a directory open of a partition root
is that partition's directory. Now: lookups find Male2/Female2/Bot2, "KARMA: ASSET INSTANCE ... POST INIT SKEL",
ragdolls counted, and the body falls and slides with physics before the de-res (frames checked).
Debug: RECOMP_UC_RAGDOLL_LOG=1 ([RAG] lines), RECOMP_DIRLOG=1 ([DIR] opens and listings).
- Release candidate (rel8, c118489): clean install 6.5 min; installed game: DM-Antalus and BR-Anubis 90 s at 60 fps, ragdoll skeletons found (Alien2, Female2, Jugg2). Waiting for the user's check of ragdolls, mouse, keys, manual and pad before publishing.

## 2026-12-11 (17): PUBLISHED 1.0.0

- Public repository https://github.com/Grabisoft/UnrealChampionshipPC (fresh history, author GrabiSoft with the
  account's noreply e-mail; built from this tree with git archive + the toolkit gitlink 343b6d8).
- Release v1.0.0 https://github.com/Grabisoft/UnrealChampionshipPC/releases/tag/v1.0.0 with
  UnrealChampionshipPC-1.0.0.zip (95 MB, SHA-256 7f3847e0a34433bd0252a70b46ee5ed6488ca417d5fe5c8b8dfb9446a66d582e),
  downloaded back and checked. The zip has Setup.exe and the bundled compiler/Python; the game itself is built on
  the player's PC from their disc (shipping it compiled would be distributing the game's code).
- To publish changes: commit here, then copy the changed files into a clone of the public repository and push.

## 2026-12-11 (18): 1.0.1 — Tab and the pad's Scoreboard / Stats / Taunts on the keyboard

- The Keys tab refused Tab: it was not in KEY_VK (kept as the pad's Back button) and Tk's Tab also moved the focus.
  Tab can now be given to any action (the capture returns "break").
- New actions, the commands of the pad buttons in the game's DefUser.ini (manual page 8): Scoreboard = ShowScores
  (Black, default Tab), Stats = ShowPersonalStats (White, default Q), Taunts / orders = VoiceMenu (Y, default T; V is
  the menus' Y). Checked with RECOMP_UC_KEYTEST: Tab opens and closes the scoreboard, Q the statistics; T runs
  xPlayer.VoiceMenu, which in deathmatch is an automatic taunt (voice) and in team games opens the orders menu, as on
  the Xbox. Back (voice channels) is online only: not offered. The default DefUser.ini has Tab=type (unused).
- Published as v1.0.1 (public commit 23cb215; zip 95 MB, SHA-256 0b99164f2eaf775d6e74f6c616b054963e84876312672d5d8809b7286b73b6a4, downloaded back and checked).

## 2026-12-21 (19): environment restored; 1.0.2 — split screen for 2 to 4 players

- The old working folder was gone. Restored from UC-recomp-source-backup-2026-12-11.zip into
  Escritorio\UnrealChampionship\dev (the installed 1.0.1 sits beside it in ..\UnrealChampionship): venv (capstone
  5.0.7, unicorn 2.1.4, pillow 13.0.0, pypdfium2 5.15.2), extracted from the ISO, prepare.py, MSVC build: all OK.
  The README commit made after the backup was taken back from the public repository. build/*.bin test pages were
  lost: tools/make_pages.py makes them again from the attract demo's relaunch page.
- Report: players 2-4 had no controls in split screen. Two causes:
  1. Only one pad was on the emulated USB bus (RECOMP_USB_PADS defaulted to 1), so the game never saw a second
     controller. The launcher now plugs four (pads arrive one after another at boot; each is host pad n, idle
     when absent). Player 2 presses START in an Instant Action match, picks a profile, fires: joins.
  2. Every view drew over the whole screen: the NV2A window clip (SET_WINDOW_CLIP_TYPE/HORIZONTAL/VERTICAL,
     0x02B4/0x02C0/0x02E0) was ignored. Xbox D3D confines each viewport with rectangle 0, inclusive, logical
     pixels (split: 0-239 and 240-479 for two players). gpu_d3d11.c intersects it into the D3D11 scissor
     (times the AA factor and the render scale); RECOMP_WINCLIP=0 turns it off, RECOMP_WINCLIP_LOG=1 logs it.
- Launcher Controls: "Split screen players": pads are players 1-4 (default), or mouse + keyboard is player 1 and
  the pads are players 2-4 (RECOMP_PADS_FROM=2 in xinput_device.c; rumble shifted the same way).
- Checked: 2, 3 and 4 players join (4 logins), each pad turns only its own view (layout 1 top-left, 4 top-right,
  2 bottom-left, 3 bottom-right, the game's), menus from the title with four pads, two 90 s matches with bots.
  Frame rate at 4x: 1-2 players 60, 3 players ~59, 4 players ~40-52. Bound by "walker cpu" (16-21 ms/frame: the
  CPU side of the NV2A translation, fixed-function vertices are transformed on the CPU), D3D11 only ~2.5 ms, so
  the render scale costs nothing. Making 4 players hold 60 = move fixed-function vertex work to the GPU (next).
- The game itself only changes the HUD for small views and limits players per map (LevelInfo.MaxViewports).
- Tests: tools/vpad.py Game(pads=N) (or UC_PADS=N) drives players 2-4 through shared memory "<name>_2".."_4"
  (xinput_device.c), and every test now uses its own save disk build/test_appdata (RECOMP_LOCALAPPDATA) unless
  UC_REAL_APPDATA=1: earlier runs had made 7 profiles in the player's own folder (moved to
  build/test_profiles_moved). [INP] traces each viewport and pad (RECOMP_UC_EVENTS=1).
- A clean install from the first 1.0.2 zip failed: clang refuses snprintf without stdio.h (MSVC let it pass) in
  xinput_device.c. Fixed, whole game built with the players' clang (no errors), zip rebuilt; second clean install
  OK, the installed game ran two-player split screen at 60 fps.
- Published as v1.0.2 (public commit 0ad932e; zip 95 MB, SHA-256
  032f172ae8fbd543fbee76706cb8d9056cfb9293304a16b7ef90bdc81d59f2c0, downloaded back and checked). gh.exe
  (v2.108.0, checksum verified) is in build/gh again; the old sign-in was still in Windows' credential store.
Next ideas: 4-player frame rate (fixed-function vertex work to the GPU); launcher settings for pads 2-4.

## 2026-12-21 (20): 1.0.3 — controls per player, 4 players at 60 fps, title glint

- Pads tab in the launcher: per player (1-4) a button map (click an action or press A, then any button on any
  controller; the action that had it gets the old one), invert look, swap sticks, vibration. The runtime reads
  RECOMP_PAD1..4 ("map=<16 hex>,inv=1,swap=1,rumble=0"; xinput_device.c pad_cfg): map order A B X Y Black White LT RT
  Start Back LS RS Up Down Left Right, sources the same with LB/RB. Checked: player 2 with B as fire respawned with
  B, swapped+inverted looked down with the left stick while player 1 looked up; launcher capture simulated (swap,
  triggers as sources, Esc and timeout cancel, reset, player selector, pad navigation).
- 4-player frame rate: tools/profile.py (sampling profiler on tools/stacks.py) showed the walker thread 98% busy,
  half of it the fixed-function pipeline on the CPU (ffp_vertex, lit_color, ffp_texcoord, clipping), and the game
  thread waiting for it (sub_002D2020). Fixed-function batches now run on the GPU through the vertex-program
  pipeline: gpu_d3d11.c s_ffp_vsh is a vsh() that does what ffp_vertex/lit_color/ffp_texcoord/fog do (8 lights:
  infinite/point/spot, colour material, separate specular, local eye, texgen eye/object/sphere/normal/reflection,
  texture matrices, fog modes), reading the register mirror from cbuffer b3 (FfpConstants, uploaded when it changes).
  nv2a_pb_exec.c gpu_prog_batch(ffp). Result at 4x: 4 players 40-52 -> 60 fps (walker 16-21 -> ~6 ms/frame).
  RECOMP_GPU_FFP=0 keeps the CPU path; RECOMP_GPU_FFP_FLIP=<ms> alternates both in one run: pictures of the same
  spot on DM-Antalus, DM-Molten, CTF-Citadel, DOM-Frigid and BR-Anubis are identical but for animated things.
  HLSL note: a ?: evaluates both sides, so an out-of-range constant index on the unused side fails to compile.
- Launcher title: a glint (soft white band with a bright core, slanted like the italics) sweeps the letters
  every ~5 s (Pillow frames masked by the text, segoeuiz.ttf; the plain label stays if the font is missing).
- Tests: Game(fresh_appdata=True) gives a run its own empty save disk under build/test_appdata_runs (nothing is
  deleted; a removal of test profiles was refused by the safety check, so runs no longer need one).
- Checks before publishing: all 29 maps (tools/test_maps.py) load and play at 60 fps with no crash; two 2-minute
  matches with bots (no silences, no stuck pads); clang build clean; clean install from the zip, then the installed
  game with 4 players at 4x. 4-player frame rate depends on what else runs: with the owner's xash3d (Half-Life
  engine) processes busy, 40-55 fps; with them closed, 59.4-60. A higher walker priority was tried (RECOMP_WALKER_
  PRIORITY) and did not help: removed. Remaining wait with 4 views: the title spins on each D3D kickoff
  (sub_002D2020, 0x100410 bit 16) until the walker acks it (every 256 words or between passes).
- Published as v1.0.3 (public commit 9da7395; zip 95 MB, SHA-256
  2a79ac78ffc5095a6c350bd1ebcafc7a52a0cd23523fced83448c3061b8ee8b4, downloaded back and checked).

## 2026-12-22 (22): 1.0.4 — direct mouse aim, WASD dodge, the sound skipping on DM-Antalus

A player of 1.0.3 wrote: "mouse and keyboard controls need much more fine tuning and there is audio bugs on antalus
skipping". An independent audit (Fable 5.2 subagent, read-only) was run beside the work; most of its points are in.

Sound (reproduced with the game limited to some cpus: scratchpad slowsnd.py, SetProcessAffinityMask on the test
process, children inherit it; RECOMP_AUDIO_HOST=1 counts the silence the device really played, which the WAV tap
cannot show):
- 4 logical cpus (a 2-core / 4-thread PC), DM-Antalus, 60 s with bots: 1.0.3 lost 29 s of sound in 73 s (940 device
  underruns) at 32 fps. Cause: the guest-core reservation (kernel_thread.c guest_core_reserve) kept every other
  thread (GPU executor, D3D, APU frame thread, XAudio2, input) off the guest's whole physical core, so on such a PC
  they shared one core. Now the core is reserved only when 6 or more logical cpus are left for the rest
  ("[KERNEL] guest core shared: ..." in the log). That alone: 0.2 s lost, 59.4 fps.
- apu_core.c: the APU frame thread registers with MMCSS ("Pro Audio"; time-critical if avrt is missing;
  RECOMP_APU_PRIORITY=0 off). apu_xaudio2.c: 6 device buffers instead of 4 (64 ms max queued, pacing 1536..3072).
  Final, 4 cpus: 12 ms lost in 77 s (one blip), 60.0 fps flat. 2 cpus: 2.5 s instead of 22.6 s. All 16: 0, 60 fps.
- kernel_file.c: XACT opens its streaming banks unbuffered (FILE_NO_INTERMEDIATE_BUFFERING); every packet was a
  physical read on the game thread (a seek on a hard disk). Read-only opens now use the Windows cache with
  read-ahead (RECOMP_FILE_UNBUFFERED=1: the old way). Not measurable on this NVMe PC; from the audit.

Mouse (src/recomp_manual.c uc_mouse_rotate, default with mouse + keys; RECOMP_UC_MOUSE_MODE=stick|engine for the
old paths): the mouse no longer pretends to be the right stick (dead-zone floor, console turn-rate cap, exponential
curve, 40 ms hold). Its counts go straight into the PlayerController's Rotation before the controller ticks;
xPlayer.UpdateRotation starts from it. Offsets are looked up by name in the script's own properties (UField
SuperField +0x2C, Next +0x30, UStruct Children +0x40, UProperty Offset +0x4C; Rotation 0x1E4, PitchUp/DownLimit
0x430/0x434, DesiredFOV/DefaultFOV 0x494/0x498, Level 0xBC, LevelInfo.Pauser). 1.0 = 8 units (0.044 deg) a count;
slower in proportion when zoomed (sniper scope); still while paused; pitch clamped like the script's LimitPitch; the
look bools bLookUpStairs / bSnapToLevel / bCenterView (one dword at 0x788, UBoolProperty masks 1, 2, 0x20) are
cleared so nothing pulls the view level. Checked in a match with RECOMP_UC_MOUSETEST=1 (fake counts from 25 s):
turns both ways, up, down, stays put.

Keyboard (tools/xboxrecomp/src/input/mkb_input.c):
- W A S D are the d-pad, not the left stick: the script dodges on a double tap only past InputMax, which only the
  d-pad (Joy9-12, Speed 2) gives. Checked with vpad: d-pad double tap, pawn speed 594 (dodge); stick full 396.
- keyboard.c (the emulator-style layer, still on for menus: X = B back, Z = A) leaves W A S D, 1, 3, I J K L and
  Ctrl alone when mouse + keys is on: Ctrl was the right-stick click = CenterView, which pinned the view level.
- Short key taps are latched, so a press and release inside one frame still reaches the game (weapon keys).
- Launcher: help texts for direct aim, the dodge, the sensitivity scale.
- Checks before publishing: four 2-minute matches with bots (DM-Antalus, CTF-Citadel, BR-Anubis, DM-Molten: 60 fps,
  no crash, no silences, no stuck pad); clean install from the zip (6.8 min, "Done!"); the installed (clang) game on
  4 cpus on DM-Antalus: 0 ms of sound lost, 60.0 fps, mouse test turns.
- Published as v1.0.4 (public commit f2bb6ab; zip 95 MB, SHA-256
  4acb9a19f19f2da8af968ed015eebe1e01a4d88f1735dc9f743184187a628e59, downloaded back and checked). The public STATUS.md
  leaves out section (21) and "Ideas for later" (the owner's private plans).

## 2026-12-22 (23): the project's own logo as the icon

GrabiSoft drew the project's logo (a gold-rimmed black "U" on a grey ring). It is tools/launcher/logo.ico (made from
the drawing: centred on a square with 3 % margin, 256/128/64/48/40/32/24/20/16, light unsharp mask at 32 and below).
Setup.exe, the launcher (window and exe) and the game (exe and window) use it; the launcher takes custom\icon.ico
first if a player puts one there, and the disc's own icon only when the logo is missing. Clean install checked: the
three exes carry it (16/32/48/256 identical) and the game window shows it. Published inside the same v1.0.4 (the zip
asset replaced, SHA-256 4797f5dfec8ea661d10b9d7bf938408f8b52959cc8966f724fdb6ebe33b156bb).

## 2026-12-26 (24): 1.0.5 - the launcher's MANUAL tab, whole and with page images

- The last tab, MANUAL, was cut: the title and the tabs need 961 px and the fixed 940 px window left them 884, since
  "Pads" joined the row in 1.0.3. The window is now as wide as the header asks for; the option lists and the text follow
  that width. Checked on the six tabs and the setup screen at font scales 1.33, 1.6 and 2.0.
- Changing tab clears the help box (Video, Controls and Game kept the text of Keys or Pads).
- The manual can also be a folder of page images (p01.jpg, p02.jpg ...; "page 1.png" and "1.jpg" work too): the chosen
  folder is remembered in %LOCALAPPDATA%\xboxrecomp\uc_manual.txt and read in place. A folder called "manual" next to the
  launcher is used by itself. "Change manual (X)" in the viewer chooses another one.
- A page that cannot be opened shows its name instead of stopping the viewer; a PDF that cannot be read leaves the
  manual in use as it was.
- The game itself is the same as in 1.0.4.
