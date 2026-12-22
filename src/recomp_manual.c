/**
 * Unreal Championship (Xbox, IG-036): hand-written overrides and ICALL diagnostics.
 *
 * Bring-up version: no title-specific overrides yet. Generic parts (ICALL logging,
 * untranslated-instruction reporting) are taken from ClydeyEXE/uc2-recomp
 * src/recomp_manual.c (MIT, Copyright (c) 2026 ClydeyEXE). UC2's address-specific
 * hooks (GPU fence, D3D software-method fixups, C++ exceptions, x87 CRT cases,
 * widescreen) must be re-found in UC1's XBE before porting; see STATUS.md.
 */
#include <windows.h>
#include <stdio.h>
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

typedef void (*recomp_func_t)(void);

extern volatile uint32_t g_icall_trace[16];
extern volatile uint32_t g_icall_trace_idx;
extern volatile uint64_t g_icall_count;
extern __declspec(thread) uint32_t g_eax;
extern __declspec(thread) uint32_t g_esp;
extern ptrdiff_t g_xbox_mem_offset;

/* ── GPU semaphore (D3D fence) ──────────────────────────────────────────
 *
 * UC1's D3D (XDK 4928), found by disassembly:
 *   0x002DAE28  global pointer to the D3D device
 *   device+0x30 next fence value to issue (incremented by 2 per fence)
 *   device+0x34 pointer to the semaphore word the GPU releases into
 *   sub_002D2110 fence insert: pushes SEMAPHORE_RELEASE (method 0x1D70)
 *   sub_002D21C0 BlockOnTime: spins until *semaphore reaches the fence
 *
 * The executor drops semaphore releases until it knows where the word is, so
 * without this the first BlockOnTime spins forever (first boot: 0 flips). Same
 * fix as UC2's sub_00386840_enter, with UC1's addresses.
 */
extern void nv2a_pb_set_semaphore_target(uint32_t guest_va);

#define UC_D3D_DEVICE_PTR_VA     0x002DAE28u
#define UC_D3D_DEV_SEMAPHORE_PTR 0x34u

void sub_002D2110_enter(void)
{
    static uint32_t current;
    const char *mem = (const char *)g_xbox_mem_offset;
    uint32_t dev = *(const uint32_t *)(mem + UC_D3D_DEVICE_PTR_VA);
    uint32_t sem;

    if (!dev)
        return;
    sem = *(const uint32_t *)(mem + dev + UC_D3D_DEV_SEMAPHORE_PTR);
    if (sem != current) {
        current = sem;
        nv2a_pb_set_semaphore_target(sem);
        fprintf(stderr, "[D3D] GPU semaphore at 0x%08X\n", sem);
    }
}

/*
 * D3D's fence wait, BlockOnTime(fence, flags) at sub_002D21C0 (stdcall, ret 8),
 * replacing the generated body. Port of UC2's sub_00386B30.
 *
 * The original's "GPU far behind" path patches software method 5 into the
 * pushbuffer and sleeps on an event the GPU interrupt sets; the runtime does not
 * deliver that interrupt, so the relaunched attract-mode map froze after one flip
 * right after "software method code 5". This keeps what the wait means: insert the
 * fence if it is the newest, kick if the GPU makes no progress, wait for the real
 * semaphore, and give up only when GET has not moved for a while.
 *
 * UC1 device fields (XDK 4928): +0x00 put, +0x08 flags (4: put at +0x35C,
 * 0x2000: suspended), +0x30 next fence, +0x34 semaphore ptr, +0x23BC USER regs.
 */
extern void sub_002D2110(void);
extern volatile uint32_t *xbox_Nv2aRegPtr(uint32_t offset);

#define UC_D3D_DEV_WRITE_SEQ  0x30u
#define UC_D3D_DEV_FLAGS      0x08u
#define UC_D3D_DEV_ALT_PUT    0x00000004u
#define UC_D3D_DEV_SUSPENDED  0x00002000u
#define UC_D3D_DEV_REGISTERS  0x23BCu
#define UC_NV2A_USER_DMA_GET  0x800044u
#define UC_FENCE_WAIT_MS      250u

void sub_002D21C0(void)
{
    char *mem = (char *)g_xbox_mem_offset;
    uint32_t fence = *(const uint32_t *)(mem + g_esp + 4);
    uint32_t dev = *(const uint32_t *)(mem + UC_D3D_DEVICE_PTR_VA);
    const volatile uint32_t *seq = (const volatile uint32_t *)(mem + dev + UC_D3D_DEV_WRITE_SEQ);
    const volatile uint32_t *sem = (const volatile uint32_t *)
        (mem + *(const uint32_t *)(mem + dev + UC_D3D_DEV_SEMAPHORE_PTR));
    const volatile uint32_t *get = xbox_Nv2aRegPtr(UC_NV2A_USER_DMA_GET);
    uint32_t last_get = get ? *get : 0;
    ULONGLONG start = 0;
    int kicked = 0;

    if (fence == *seq) {
        g_esp -= 4; *(uint32_t *)(mem + g_esp) = 0;            /* flags: kick */
        g_esp -= 4; *(uint32_t *)(mem + g_esp) = 0x002D21EFu;  /* return address */
        sub_002D2110();                                        /* ret 4 */
    }
    while (*seq - fence < *seq - *sem) {
        if (get && *get != last_get) {
            last_get = *get;
            start = 0;
        }
        if (!start) {
            start = GetTickCount64();
        } else if (!kicked && GetTickCount64() - start >= 2) {
            /* D3D's KickOff (sub_002D2020) less its PFB flush and idle wait. */
            uint32_t flags = *(const uint32_t *)(mem + dev + UC_D3D_DEV_FLAGS);
            kicked = 1;
            if (!(flags & UC_D3D_DEV_SUSPENDED)) {
                uint32_t put = *(const uint32_t *)(mem + dev + ((flags & UC_D3D_DEV_ALT_PUT) ? 0x35Cu : 0u));
                uint32_t regs = *(const uint32_t *)(mem + dev + UC_D3D_DEV_REGISTERS);
                *(volatile uint32_t *)(mem + regs + 0x40) = put & 0x0FFFFFFFu;
            }
        } else if (GetTickCount64() - start >= UC_FENCE_WAIT_MS) {
            static unsigned timeouts;
            if (timeouts++ < 8)
                fprintf(stderr, "[D3D] fence 0x%X: no GPU progress in %u ms (semaphore 0x%X)\n",
                        fence, UC_FENCE_WAIT_MS, *sem);
            break;
        }
        SwitchToThread();
    }
    g_esp += 12;                                               /* ret 8 */
}

/* D3D's PFB flush before a kick (sub_002D1FF0): sets a bit in 0x100410 and
 * spins until the hardware clears it. Guest writes are already visible to the
 * executor, so there is nothing to flush (UC2: sub_00386FA0). */
void sub_002D1FF0(void)
{
    g_esp += 4;                                                /* ret */
}

/* ── Mouse aim (PC style) ───────────────────────────────────────────────
 *
 * sub_0002DEB0 is UViewport::UpdateInput for one pad (thiscall, this = viewport,
 * args: client, pad index, DeltaTime; ret 0xC). For each stick axis it calls
 * Client->Engine->InputEvent(Viewport, IK_Joy*, IST_Axis, value) (engine vtable
 * +0x84, engine at client+0x2C) and falls back to Viewport->Input->DirectAxis.
 *
 * With RECOMP_MKB=1 this wrapper also sends the raw mouse movement as IK_MouseX
 * (0xE4) and IK_MouseY (0xE5), exactly as UE2's Windows viewport does, so the
 * game's own PlayerInput (aMouseX/aMouseY, MouseSensitivity, bInvertMouse,
 * mouse smoothing -- all present in XBoxGame.umd) turns the view directly.
 * Needs "MouseX=Count bXAxis | Axis aMouseX Speed=6.0" (and MouseY) in
 * [Engine.Input] of System/DefUser.ini (the launcher writes them).
 */
extern __declspec(thread) uint32_t g_ecx;
extern recomp_func_t recomp_lookup(uint32_t xbox_va);
extern void sub_0002DEB0_gen(void);
extern int  mkb_enabled(void);
extern void mkb_set_direct_aim(int on);
extern int  mkb_take_mouse(long *dx, long *dy);

static int engine_input_action(uint32_t engine, uint32_t viewport, uint32_t key, uint32_t action, float value);
static int engine_input_event(uint32_t engine, uint32_t viewport, uint32_t key, float value)
{
    return engine_input_action(engine, viewport, key, 4, value);    /* IST_Axis */
}

/* UEngine::InputEvent(Viewport, Key, Action, Delta): IST_Press 1, IST_Release 3, IST_Axis 4. */
static int engine_input_action(uint32_t engine, uint32_t viewport, uint32_t key, uint32_t action, float value)
{
    char *mem = (char *)g_xbox_mem_offset;
    uint32_t vtbl = *(const uint32_t *)(mem + engine);
    uint32_t fn_va = *(const uint32_t *)(mem + vtbl + 0x84);
    recomp_func_t fn = recomp_lookup(fn_va);
    uint32_t v;

    if (!fn)
        return 0;
    memcpy(&v, &value, 4);
    g_esp -= 4; *(uint32_t *)(mem + g_esp) = v;          /* Delta */
    g_esp -= 4; *(uint32_t *)(mem + g_esp) = action;
    g_esp -= 4; *(uint32_t *)(mem + g_esp) = key;
    g_esp -= 4; *(uint32_t *)(mem + g_esp) = viewport;
    g_esp -= 4; *(uint32_t *)(mem + g_esp) = 0x0002E1CDu;  /* return address */
    g_ecx = engine;
    fn();                                                /* thiscall, ret 0x10 */
    return (int)g_eax;
}

/* Viewport->Input->DirectAxis(key, value, DeltaTime): input vtable +0x70,
 * thiscall, ret 0xC. The path the stick axes take when InputEvent declines. */
static void input_direct_axis(uint32_t viewport, uint32_t key, float value, uint32_t dt_bits)
{
    char *mem = (char *)g_xbox_mem_offset;
    uint32_t input = *(const uint32_t *)(mem + viewport + 0x74);
    uint32_t vtbl, v;
    recomp_func_t fn;

    if (!input)
        return;
    vtbl = *(const uint32_t *)(mem + input);
    fn = recomp_lookup(*(const uint32_t *)(mem + vtbl + 0x70));
    if (!fn)
        return;
    memcpy(&v, &value, 4);
    g_esp -= 4; *(uint32_t *)(mem + g_esp) = dt_bits;
    g_esp -= 4; *(uint32_t *)(mem + g_esp) = v;
    g_esp -= 4; *(uint32_t *)(mem + g_esp) = key;
    g_esp -= 4; *(uint32_t *)(mem + g_esp) = 0x0002E1EAu;    /* return address */
    g_ecx = input;
    fn();
}

static int uc_readable(uint32_t a);
/* RECOMP_UC_EVENTS=1: once a second, every gate between the USB report and the
 * engine. what=0: sub_0002E340 (viewport: picks the pad); 1: UpdateInput. */
static void uc_input_trace(int what, uint32_t client, uint32_t pad)
{
    static int on = -1;
    static unsigned calls[2], shown;
    /* Once a second for each viewport (split screen has up to four) and each pad. */
    static uint32_t key[16];
    static DWORD last[16];
    const char *mem = (const char *)g_xbox_mem_offset;
    DWORD now = GetTickCount();
    uint32_t k;
    int slot;
    if (on < 0) on = getenv("RECOMP_UC_EVENTS") != NULL;
    if (!on) return;
    calls[what]++;
    k = what == 0 ? g_ecx : 0x100u + pad;
    for (slot = 0; slot < 16 && key[slot] && key[slot] != k; slot++) ;
    if (slot == 16) return;
    key[slot] = k;
    if (now - last[slot] < 1000) return;
    last[slot] = now;
    if (what == 0) {
        uint32_t vp = g_ecx, actor = *(const uint32_t *)(mem + vp + 0x34), input = *(const uint32_t *)(mem + vp + 0x74);
        fprintf(stderr, "[INP] t=%lu viewport %08X calls %u actor %08X padId %d vp.pad %d input %08X enabled %08X\n", now, vp, calls[0],
                actor, actor ? *(const int *)(mem + actor + 0x458) : -99, *(const int *)(mem + vp + 0x54), input,
                input ? *(const uint32_t *)(mem + input + 0xEA4) : 0);
    } else {
        uint32_t h = *(const uint32_t *)(mem + client + 0xE4 + pad * 0xAC);
        if (h && uc_readable(h)) {
            uint32_t dev = *(const uint32_t *)(mem + h);
            fprintf(stderr, "[INP] t=%lu update calls %u pad %u handle %08X dev %08X flags %02X packet %u report", now, calls[1], pad, h, dev,
                    dev ? *(const uint8_t *)(mem + dev + 4) : 0xEE, *(const uint32_t *)(mem + h + 8));
            for (unsigned i = 0; i < 18; i++) fprintf(stderr, " %02X", *(const uint8_t *)(mem + h + 0x14 + i));
            fprintf(stderr, " | raw");
            for (unsigned i = 0; i < 20; i++) fprintf(stderr, " %02X", *(const uint8_t *)(mem + h + 0x32 + i));
            fprintf(stderr, " | urb len %u buf %08X status %08X max %u st %02X hflags %02X\n", *(const uint32_t *)(mem + h + 0x66),
                    *(const uint32_t *)(mem + h + 0x6A), *(const uint32_t *)(mem + h + 0x56), dev ? *(const uint8_t *)(mem + dev + 0xC) : 0,
                    dev ? *(const uint8_t *)(mem + dev + 4) : 0, *(const uint8_t *)(mem + h + 0xA2));
        } else
            fprintf(stderr, "[INP] t=%lu update calls %u pad %u handle %08X (none)\n", now, calls[1], pad, h);
    }
    (void)shown;
}
void sub_0002E340_enter(void) { uc_input_trace(0, 0, 0); }

/* ── PC keys (weapons by number, wheel, crouch, use...) ─────────────────
 *
 * The keys listed in RECOMP_UC_KEYS ("0x31,0x11,wheel,middle", written by the
 * launcher from its key settings) go to the engine as key presses, as on a PC:
 * the game's own [Engine.Input] bindings (User.ini, also written by the
 * launcher) turn them into SwitchWeapon 3, Duck, Use... They stop acting as pad
 * buttons (mkb_reserve_keys). RECOMP_UC_KEYTEST="0x33,0x34": a test that presses
 * those keys in turn, one every 3 s, with no keyboard. */
extern void mkb_reserve_keys(const char *list);
extern int  mkb_key_down(int vk);
extern int  mkb_middle_down(void);
extern int  mkb_take_wheel(void);

static void uc_pc_keys(uint32_t engine, uint32_t viewport)
{
    static int init, n, test_n, middle;
    static uint32_t vk[64], test[16];
    static uint8_t was[256], middle_was;
    char *p;
    if (!init) {
        const char *e = getenv("RECOMP_UC_KEYS"), *t = getenv("RECOMP_UC_KEYTEST");
        init = 1;
        if (e && *e && mkb_enabled()) {
            mkb_reserve_keys(e);
            for (p = (char *)e; *p && n < 64;) {
                while (*p == ',' || *p == ' ') p++;
                if (!_strnicmp(p, "middle", 6)) middle = 1;
                else if (*p >= '0' && *p <= '9') { uint32_t k = strtoul(p, NULL, 0); if (k && k < 256) vk[n++] = k; }
                while (*p && *p != ',') p++;
            }
            fprintf(stderr, "[UC] PC keys to the game's bindings: %s\n", e);
        }
        for (p = (char *)(t ? t : ""); *p && test_n < 16;) {
            while (*p == ',' || *p == ' ') p++;
            if (*p) test[test_n++] = strtoul(p, NULL, 0);
            while (*p && *p != ',') p++;
        }
    }
    for (int i = 0; i < n; i++) {
        int d = mkb_key_down((int)vk[i]);
        if (d != was[vk[i]]) {
            was[vk[i]] = (uint8_t)d;
            engine_input_action(engine, viewport, vk[i], d ? 1 : 3, 0.0f);
        }
    }
    if (middle) {
        int d = mkb_middle_down();
        if (d != middle_was) { middle_was = (uint8_t)d; engine_input_action(engine, viewport, 0x04, d ? 1 : 3, 0.0f); }
    }
    for (int w = mkb_take_wheel(); w; w += w > 0 ? -1 : 1) {
        uint32_t k = w > 0 ? 0xEC : 0xED;                 /* IK_MouseWheelUp / Down */
        engine_input_action(engine, viewport, k, 1, 0.0f);
        engine_input_action(engine, viewport, k, 3, 0.0f);
    }
    if (test_n) {
        static DWORD next;
        static int at;
        DWORD now = GetTickCount();
        if (!next) next = now + 3000;
        static int held = -1;
        if (held >= 0 && (LONG)(now - next) >= -1500) {          /* held 1.5 s */
            engine_input_action(engine, viewport, test[held], 3, 0.0f);
            held = -1;
        }
        if ((LONG)(now - next) >= 0 && at < test_n) {
            int r = engine_input_action(engine, viewport, test[at], 1, 0.0f);
            fprintf(stderr, "[UC] key test: %02X -> InputEvent %d\n", test[at], r);
            held = at++;
            next = now + 3000;
        }
    }
}

static const char *uc_name(uint32_t idx);

/* ── Direct mouse aim (default with mouse + keyboard) ───────────────────
 *
 * The mouse turns the view itself, as on a PC: its counts are added to the
 * PlayerController's Rotation (Actor.Rotation, an FRotator of ints) before the
 * controller ticks. xPlayer.UpdateRotation then starts from it (ViewRotation =
 * Rotation), adds whatever the pad stick gives, clamps the pitch (LimitPitch)
 * and sets it back, and the pawn faces it. No stick emulation: no dead zone,
 * no console turn-rate cap, no acceleration curve, no lag.
 *
 * Offsets come from the script's own properties, looked up by name once:
 * UField SuperField +0x2C / Next +0x30, UStruct Children +0x40,
 * UProperty Offset +0x4C (Actor.Rotation was 0x1E4, PitchUpLimit 0x430).
 * RECOMP_UC_MOUSE_SENS scales it: 1.0 = 8 rotation units (0.044 degrees) per
 * count, so 800 dpi turns 360 degrees in about 26 cm; zoomed in, slower in
 * proportion to the field of view. Not while paused.
 * RECOMP_UC_MOUSE_MODE=stick|engine picks the old paths (tests). */
/* The UProperty named `name` in the class or its parents, or 0. */
static uint32_t uc_prop_find(uint32_t cls, const char *name)
{
    const char *mem = (const char *)g_xbox_mem_offset;
    for (int depth = 0; cls && uc_readable(cls) && depth < 32; cls = *(const uint32_t *)(mem + cls + 0x2C), depth++)
        for (uint32_t f = *(const uint32_t *)(mem + cls + 0x40), n = 0; f && uc_readable(f) && n < 4000;
             f = *(const uint32_t *)(mem + f + 0x30), n++) {
            uint32_t c;
            if (strcmp(uc_name(*(const uint32_t *)(mem + f + 0x20)), name)) continue;
            c = *(const uint32_t *)(mem + f + 0x24);
            if (c && uc_readable(c) && strstr(uc_name(*(const uint32_t *)(mem + c + 0x20)), "Property"))
                return f;
        }
    return 0;
}
static uint32_t uc_prop_offset(uint32_t cls, const char *name)
{
    uint32_t f = uc_prop_find(cls, name);
    return f ? *(const uint32_t *)((const char *)g_xbox_mem_offset + f + 0x4C) : 0;
}

static int uc_single_bit(uint32_t v) { return v && !(v & (v - 1)); }

static void uc_mouse_rotate(uint32_t actor, long dx, long dy)
{
    char *mem = (char *)g_xbox_mem_offset;
    static uint32_t cls_seen, off_rot, off_up, off_down, off_dfov, off_ddfov, off_level, off_pauser, off_bools, bool_clear;
    static float sens = -1.0f, fx, fy;
    static int invert = -1;
    uint32_t cls;
    int32_t *rot, pitch, yaw, up, down, step;
    float vx, vy, zoom = 1.0f;

    if (!actor || !uc_readable(actor)) return;
    cls = *(const uint32_t *)(mem + actor + 0x24);
    if (cls != cls_seen) {                          /* once per controller class */
        uint32_t ps = 0, pc = 0, pl = 0, k;
        cls_seen = cls;
        off_rot = uc_prop_offset(cls, "Rotation");
        off_up = uc_prop_offset(cls, "PitchUpLimit");
        off_down = uc_prop_offset(cls, "PitchDownLimit");
        off_dfov = uc_prop_offset(cls, "DesiredFOV");
        off_ddfov = uc_prop_offset(cls, "DefaultFOV");
        off_level = uc_prop_offset(cls, "Level");
        off_pauser = 0;
        /* bLookUpStairs, bSnapToLevel and bCenterView share one dword; each
         * UBoolProperty holds its bit mask in a word after Offset, found as
         * the one slot where the three are distinct single bits. */
        off_bools = bool_clear = 0;
        pl = uc_prop_find(cls, "bLookUpStairs"); ps = uc_prop_find(cls, "bSnapToLevel"); pc = uc_prop_find(cls, "bCenterView");
        if (pl && ps && pc && *(const uint32_t *)(mem + pl + 0x4C) == *(const uint32_t *)(mem + pc + 0x4C)
            && *(const uint32_t *)(mem + ps + 0x4C) == *(const uint32_t *)(mem + pc + 0x4C))
            for (k = 0x50; k < 0x80; k += 4) {
                uint32_t ml = *(const uint32_t *)(mem + pl + k), ms = *(const uint32_t *)(mem + ps + k), mc = *(const uint32_t *)(mem + pc + k);
                if (uc_single_bit(ml) && uc_single_bit(ms) && uc_single_bit(mc) && ml < ms && ms < mc) {
                    off_bools = *(const uint32_t *)(mem + pc + 0x4C);
                    bool_clear = ml | ms | mc;
                    break;
                }
            }
        fprintf(stderr, "[UC] mouse aim: %s Rotation +%X pitch limits +%X/+%X FOV +%X/+%X Level +%X look bools +%X mask %X\n",
                uc_name(*(const uint32_t *)(mem + cls + 0x20)), off_rot, off_up, off_down, off_dfov, off_ddfov, off_level,
                off_bools, bool_clear);
    }
    if (!off_rot || off_rot > 0x4000) return;

    /* Not while the game is paused: the world stands still, so should the view. */
    if (off_level && off_level < 0x4000) {
        uint32_t level = *(const uint32_t *)(mem + actor + off_level);
        if (level && uc_readable(level)) {
            static uint32_t lcls;
            uint32_t c = *(const uint32_t *)(mem + level + 0x24);
            if (c != lcls) { lcls = c; off_pauser = uc_prop_offset(c, "Pauser"); }
            if (off_pauser && off_pauser < 0x4000 && *(const uint32_t *)(mem + level + off_pauser))
                return;
        }
    }
    /* The script's own pitch overrides would fight the mouse: look up/down
     * stairs, snap to level, and the centre-view latch (set by the pad's
     * right-stick click; only the stick's vertical axis cleared it). */
    if (off_bools && off_bools < 0x4000)
        *(uint32_t *)(mem + actor + off_bools) &= ~bool_clear;

    if (sens < 0) { const char *e = getenv("RECOMP_UC_MOUSE_SENS"); sens = e && *e ? (float)atof(e) : 1.0f; if (!(sens > 0)) sens = 1.0f; }
    if (invert < 0) { const char *e = getenv("RECOMP_UC_MOUSE_INVERT"); invert = e && *e == '1'; }
    /* Zoomed (the sniper rifle's scope), the view turns slower in proportion. */
    if (off_dfov && off_ddfov && off_dfov < 0x4000 && off_ddfov < 0x4000) {
        float f, d;
        memcpy(&f, mem + actor + off_dfov, 4);
        memcpy(&d, mem + actor + off_ddfov, 4);
        if (f > 0.5f && d > 1.0f && f < d) zoom = f / d;
    }

    /* 8 rotation units (0.044 degrees) per count at 1.0; fractions are kept,
     * so slow movements at low sensitivity are not lost. */
    vx = fx + (float)dx * 8.0f * sens * zoom;
    vy = fy + (float)(invert ? dy : -dy) * 8.0f * sens * zoom;     /* mouse forward (dy < 0) looks up */
    fx = vx - (float)(int32_t)vx;
    fy = vy - (float)(int32_t)vy;

    rot = (int32_t *)(mem + actor + off_rot);
    yaw = rot[1] + (int32_t)vx;
    rot[1] = yaw;

    step = (int32_t)vy;
    if (step > 16000) step = 16000;                 /* a hitch never jumps the pitch across its limits */
    if (step < -16000) step = -16000;
    if (step) {
        up = off_up ? *(const int32_t *)(mem + actor + off_up) : 18000;
        down = off_down ? *(const int32_t *)(mem + actor + off_down) : 49152;
        if (up <= 0 || up >= 32768) up = 18000;
        if (down <= 32768 || down >= 65536) down = 49152;
        pitch = (rot[0] + step) & 65535;
        if (pitch > up && pitch < down)                       /* the script's LimitPitch */
            pitch = step > 0 ? up : down;
        rot[0] = pitch;
    }
}

void sub_0002DEB0(void)
{
    char *mem = (char *)g_xbox_mem_offset;
    uint32_t viewport = g_ecx;
    uint32_t client = *(const uint32_t *)(mem + g_esp + 4);
    uint32_t pad = *(const uint32_t *)(mem + g_esp + 8);
    uint32_t dt_bits = *(const uint32_t *)(mem + g_esp + 12);
    static int direct = -1;
    long dx, dy;

    uc_input_trace(1, client, pad);
    sub_0002DEB0_gen();

    if (pad == 0 && client) {
        uint32_t engine = *(const uint32_t *)(mem + client + 0x2C);
        uint32_t save_eax = g_eax, save_ecx = g_ecx;
        if (engine)
            uc_pc_keys(engine, viewport);
        g_eax = save_eax; g_ecx = save_ecx;
    }

    if (direct < 0) {
        /* 2 = direct rotation (default), 1 = IK_MouseX/Y to the engine (old test
         * path: in UC1 it turned one way only), 0 = the runtime's stick emulation. */
        const char *mode = getenv("RECOMP_UC_MOUSE_MODE"), *me = getenv("RECOMP_UC_MOUSE_ENGINE");
        direct = 2;
        if ((mode && !_stricmp(mode, "engine")) || (me && *me == '1')) direct = 1;
        else if (mode && !_stricmp(mode, "stick")) direct = 0;
        if (!mkb_enabled()) direct = 0;
        if (direct) mkb_set_direct_aim(1);
        fprintf(stderr, "[UC] mouse aim: %s\n", direct == 2 ? "direct rotation" : direct == 1 ? "IK_MouseX/IK_MouseY to the engine" : "stick emulation");
    }
    if (direct == 2 && pad == 0 && client && mkb_take_mouse(&dx, &dy)) {
        uint32_t actor = *(const uint32_t *)(mem + viewport + 0x34);
        __try { uc_mouse_rotate(actor, dx, dy); } __except (1) { }
    }
    {
        /* RECOMP_UC_MOUSETEST=1 (background tests, no mouse needed): from 25 s on,
         * counts as if the mouse moved: 2 s right, 2 s left, 1 s forward (up),
         * 2 s back (down), 300 counts a second each; the Rotation is logged. */
        static int on = -1;
        static DWORD t0;
        if (on < 0) { on = getenv("RECOMP_UC_MOUSETEST") != NULL; t0 = GetTickCount(); }
        if (on && pad == 0 && client) {
            static DWORD last, logged;
            DWORD now = GetTickCount(), t = now - t0, el = last ? now - last : 0;
            uint32_t actor = *(const uint32_t *)(mem + viewport + 0x34);
            long c = (long)(el * 300 / 1000);
            last = now;
            if (t >= 40000 && t < 60000 && actor && uc_readable(actor)) {
                /* then the pawn's speed, ten times a second (the dodge test) */
                static uint32_t off_pawn;
                static DWORD vlog;
                if (!off_pawn) off_pawn = uc_prop_offset(*(const uint32_t *)(mem + actor + 0x24), "Pawn");
                if (off_pawn && now - vlog >= 100) {
                    uint32_t pawn = *(const uint32_t *)(mem + actor + off_pawn);
                    vlog = now;
                    if (pawn && uc_readable(pawn)) {
                        const float *v = (const float *)(mem + pawn + 0x1F0);      /* Actor.Velocity */
                        fprintf(stderr, "[MOUSETEST] t=%lu speed %.0f\n", (unsigned long)t, sqrt(v[0] * v[0] + v[1] * v[1]));
                    }
                }
            }
            if (t >= 25000 && t < 40000 && actor && uc_readable(actor)) {
                long mx = t < 27000 ? c : t < 29000 ? -c : 0, my = t < 29000 || t >= 32000 ? 0 : t < 30000 ? -c : c;
                __try {
                    uc_mouse_rotate(actor, mx, my);
                    if (now - logged >= 500) {
                        static uint32_t off;
                        const int32_t *r;
                        if (!off) off = uc_prop_offset(*(const uint32_t *)(mem + actor + 0x24), "Rotation");
                        r = (const int32_t *)(mem + actor + off);
                        logged = now;
                        fprintf(stderr, "[MOUSETEST] t=%lu pitch %d yaw %d\n", (unsigned long)t, r[0], r[1]);
                    }
                } __except (1) { }
            }
        }
    }
    if (direct == 1 && pad == 0 && client && mkb_take_mouse(&dx, &dy)) {
        uint32_t engine = *(const uint32_t *)(mem + client + 0x2C);
        uint32_t save_eax = g_eax, save_ecx = g_ecx;
        if (engine) {
            static int logged;
            int rx = 0, ry = 0;
            /* UC1's PlayerInput does not use aMouseX/aMouseY, so the mouse keys
             * are bound to the stick's axes (aBaseX/aBaseZ) with no dead zone
             * (System/DefUser.ini / User.ini, written by the launcher). The axis
             * is a rate, so counts are divided by the frame time: the total turn
             * follows total mouse travel at any frame rate.
             * RECOMP_UC_MOUSE_SENS scales it (default 1.0). */
            static float sens = -1.0f;
            float dt, k;
            memcpy(&dt, &dt_bits, 4);
            static int invert = -1;
            if (sens < 0) { const char *e = getenv("RECOMP_UC_MOUSE_SENS"); sens = e && *e ? (float)atof(e) : 1.0f; }
            if (invert < 0) { const char *e = getenv("RECOMP_UC_MOUSE_INVERT"); invert = e && *e == '1'; }
            if (invert) dy = -dy;
            if (!(dt > 0.0005f && dt < 0.25f)) dt = 1.0f / 60.0f;
            k = 0.05f * sens / (dt * 60.0f);
            {
                /* RECOMP_UC_MOUSE_XKEY=0xE8 sends X as the stick's IK_JoyU through
                 * DirectAxis (test; see the Y axis below). */
                static uint32_t xkey;
                if (!xkey) {
                    const char *e = getenv("RECOMP_UC_MOUSE_XKEY");
                    xkey = e && *e ? strtoul(e, NULL, 0) : 0xE4;
                }
                if (dx && xkey == 0xE4) {
                    rx = engine_input_event(engine, viewport, 0xE4, (float)dx * k);
                    if (!rx) input_direct_axis(viewport, 0xE4, (float)dx * k, dt_bits);
                } else if (dx) {
                    input_direct_axis(viewport, xkey, (float)dx * k, dt_bits);
                    rx = 2;
                }
            }
            /* Vertical look: the MouseY->aBaseZ binding through InputEvent pinned
             * the view at the top (user report). Default now: the right stick's
             * own key (IK_JoyV 0xE9) through DirectAxis, the path the pad uses.
             * RECOMP_UC_MOUSE_YKEY / RECOMP_UC_MOUSE_YSIGN override for tests. */
            {
                static uint32_t ykey;
                static float ysign;
                if (!ykey) {
                    const char *e = getenv("RECOMP_UC_MOUSE_YKEY");
                    ykey = e && *e ? strtoul(e, NULL, 0) : 0xE9;
                    e = getenv("RECOMP_UC_MOUSE_YSIGN");
                    ysign = e && *e ? (float)atof(e) : -1.0f;
                }
                if (dy) {
                    float v = (float)dy * ysign * k;
                    if (ykey == 0xE5) {
                        ry = engine_input_event(engine, viewport, ykey, v);
                        if (!ry) input_direct_axis(viewport, ykey, v, dt_bits);
                    } else {
                        input_direct_axis(viewport, ykey, v, dt_bits);
                        ry = 2;
                    }
                }
            }
            if (logged < 12) {
                logged++;
                fprintf(stderr, "[UC] mouse dx %ld dy %ld -> InputEvent %d/%d (engine %08X viewport %08X)\n",
                        dx, dy, rx, ry, engine, viewport);
            }
        }
        g_eax = save_eax; g_ecx = save_ecx;
    }
}

/* ── Widescreen (Hor+) ──────────────────────────────────────────────────
 *
 * sub_00149D60 is FPerspectiveMatrix(halfFovX, halfFovY, mult, ...) (thiscall,
 * this = the matrix, ret 0x18), found as a caller of appTan (sub_0004DBD0).
 * M[0][0] = mult / tan(halfFovX). With the settings panel's "16:9 (wider view)"
 * the picture is stretched to 16:9, so for 4:3 views M[0][0] is scaled by 3/4:
 * the horizontal field of view widens and the vertical stays (Hor+), as UC2's
 * sub_001379C0 hook does. RECOMP_WIDE_VIEW / F1 "Aspect" turns it on.
 */
extern int gpu_wide_view(void);
extern void sub_00149D60_gen(void);

void sub_00149D60(void)
{
    /* UE2 FPerspectiveMatrix(FOVX, FOVY, MultFOVX, MultFOVY, MinZ, MaxZ):
     * M[0][0] = MultFOVX / tan(FOVX), M[1][1] = MultFOVY / tan(FOVY). UC1 passes
     * the same half angle for both and the aspect in MultFOVY / MultFOVX. */
    const float *arg = (const float *)((char *)g_xbox_mem_offset + g_esp + 4);
    float fx = arg[0], fy = arg[1], mx = arg[2], my = arg[3];
    static float seen[16];
    static int nseen;
    int i;

    for (i = 0; i < nseen && seen[i] != fx + my; i++)
        ;
    if (i == nseen && nseen < 16) {
        seen[nseen++] = fx + my;
        fprintf(stderr, "[WIDE] perspective: half FOV %.2f x %.2f deg, mult %.3f x %.3f\n",
                fx * 57.29578f, fy * 57.29578f, mx, my);
    }
    sub_00149D60_gen();
    if (gpu_wide_view() && mx > 0.0f) {
        float r = my / mx;                 /* 4:3 views: about 1.33 (times the pixel shape) */
        if (r > 1.15f && r < 1.55f)
            *(float *)((char *)g_xbox_mem_offset + g_eax) *= 0.75f;
    }
}

/* ── CRT memcpy (MMX/SSE "fast_memcpy") ─────────────────────────────────
 *
 * sub_000125C0 is cdecl memcpy(dst, src, n). Its head and tail copies jump into
 * the middle of unrolled runs of movsb/movsd (computed `jmp ecx`, Duff's device),
 * which the lifter cannot follow: run 2 logged ICALL failures to 0x0001278D/F and
 * then crashed on garbage pointers. Replaced by a native copy. memmove because
 * the original's rep movs fallback tolerated overlap in practice.
 */
void sub_000125C0(void)
{
    char *mem = (char *)g_xbox_mem_offset;
    uint32_t dst = *(const uint32_t *)(mem + g_esp + 4);
    uint32_t src = *(const uint32_t *)(mem + g_esp + 8);
    uint32_t n   = *(const uint32_t *)(mem + g_esp + 12);

    if (n)
        memmove(mem + dst, mem + src, n);
    g_eax = dst;
    g_esp += 4;                       /* ret: pop the return address (cdecl, caller pops args) */
}

/* ── Skip intro videos ──────────────────────────────────────────────────
 *
 * Boot (sub_00038310) plays D:\atari.wmv through sub_000320E0(cdecl, 2 args),
 * then starts a thread at sub_0002F000 that plays D:\ucintro.wmv while the
 * game loads, and later waits for that thread (WaitForSingleObject on the
 * handle at 0x00412AB8, INFINITE). Video frames are not shown yet (audio is),
 * so the boot sat behind the intro for minutes.
 *
 * RECOMP_SKIP_INTRO=0 plays them; anything else (default) skips both. This will
 * become the launcher's "Skip intro videos" option.
 */
extern void sub_000320E0_gen(void);
extern void sub_0002F000_gen(void);

static int skip_intro(void)
{
    static int on = -1;
    if (on < 0) {
        const char *e = getenv("RECOMP_SKIP_INTRO");
        on = !(e && *e == '0');
        fprintf(stderr, "[UC] intro videos: %s (RECOMP_SKIP_INTRO)\n", on ? "skipped" : "played");
    }
    return on;
}

extern int uc_play_movie(const char *path);   /* src/uc_movie.c: MFPlay, skippable */

/* Intro movies are played by Windows with picture and sound (the game's own
 * player's picture is not shown); RECOMP_UC_GAME_PLAYER=1 keeps the game's. */
static int game_player(void)
{
    /* Default: the game's own player (sound) + the runtime's host picture
     * (RECOMP_FMV_HOST); skipping ends both (xbox_MovieSkipAll). The MFPlay
     * path (RECOMP_UC_GAME_PLAYER=0) crashed inside Media Foundation here. */
    const char *e = getenv("RECOMP_UC_GAME_PLAYER");
    return !(e && *e == '0');
}

void sub_000320E0(void)            /* plays the Atari logo movie */
{
    if (!skip_intro()) {
        if (game_player()) {
            sub_000320E0_gen();
            return;
        }
        uc_play_movie("assets\\atari.wmv");
    }
    g_eax = 0;
    g_esp += 4;                    /* ret (cdecl) */
}

void sub_0002F000(void)            /* loading-movie thread: D:\ucintro.wmv */
{
    /* D:\ucintro.wmv (193 s) plays while the game loads, and skipping it left
     * the boot on a black screen (its thread waits on more than the movie --
     * see STATUS.md). Until that is solved it is not played even with the
     * intros on; RECOMP_UC_LOADING_MOVIE=1 plays it (not skippable). */
    const char *lm = getenv("RECOMP_UC_LOADING_MOVIE");
    if (!skip_intro() && lm && *lm == '1') {
        sub_0002F000_gen();
        return;
    }
    g_eax = 0;
    g_esp += 4;                    /* ret: the thread ends at once */
}

/* D3D pushes "software methods" (NV097 0x1D8C-style codes) that the CPU must handle.
 * UC2 applies D3D push-buffer fixups for codes 12-14 using its D3D globals; UC1's
 * equivalents are not located yet, so for now only log which codes appear. */
static void d3d_software_method(uint32_t param)
{
    static unsigned seen[32];
    if (!seen[param & 0x1F]++)
        fprintf(stderr, "[D3D] software method code %u first seen (value 0x%08X) -- UNHANDLED in UC1 yet\n",
                param & 0x1F, param);
}

void recomp_manual_gpu_init(void)
{
    extern void ps_pad_install(void);
    {
        /* Windows slows a process whose window is covered or not in front
         * (EcoQoS, and timers back to 15.6 ms): the game kept running but in
         * steps of up to half a second. Ask to be left at full speed. */
        PROCESS_POWER_THROTTLING_STATE t = { PROCESS_POWER_THROTTLING_CURRENT_VERSION,
            PROCESS_POWER_THROTTLING_EXECUTION_SPEED | 0x4 /* IGNORE_TIMER_RESOLUTION */, 0 };
        if (!SetProcessInformation(GetCurrentProcess(), ProcessPowerThrottling, &t, sizeof t)) {
            t.ControlMask = PROCESS_POWER_THROTTLING_EXECUTION_SPEED;   /* Windows 10 */
            SetProcessInformation(GetCurrentProcess(), ProcessPowerThrottling, &t, sizeof t);
        }
    }
    ps_pad_install();                   /* PlayStation pads over HID (src/ps_pad.c) */
    {
        /* System Link: the MCPX Ethernet model (patches/net-from-CounterStrikeXB),
         * on with RECOMP_NET=1. Frames go over UDP 30740 to the LAN. */
        extern void xbox_NvnetInit(void);
        xbox_NvnetInit();
    }
    extern void nv2a_pb_set_software_method(void (*handler)(uint32_t));
    nv2a_pb_set_software_method(d3d_software_method);
}

recomp_func_t recomp_lookup_manual(uint32_t xbox_va)
{
    (void)xbox_va;
    return (recomp_func_t)0;
}

/* ── ICALL failure logging ─────────────────────────────────── */

/*
 * Called when RECOMP_ICALL cannot resolve a target address.
 * This usually means one of:
 *   - A vtable dispatch to an address not in the dispatch table
 *   - A function pointer loaded from uninitialized or corrupt memory
 *   - A kernel thunk address that the bridge doesn't handle
 *
 * During early bring-up you will see many of these. Most are harmless
 * (the ICALL macro pops the dummy return address and continues).
 * Focus on the ones that cause crashes or incorrect behavior.
 */
void recomp_icall_fail_log(uint32_t va)
{
    fprintf(stderr, "[ICALL] Failed to resolve VA 0x%08X (total calls: %llu)\n",
            va, (unsigned long long)g_icall_count);

    /* Dump last 16 call targets from the ring buffer */
    fprintf(stderr, "  Recent ICALL targets:\n");
    for (int i = 0; i < 16; i++) {
        int idx = (g_icall_trace_idx - 16 + i) & 15;
        if (g_icall_trace[idx])
            fprintf(stderr, "    [%2d] 0x%08X\n", i, g_icall_trace[idx]);
    }
    fflush(stderr);
}

/* An indirect call whose target is not code: a null or wild function pointer.
 *
 * Skipping these is right -- calling a data address is worse -- but skipping
 * them *silently* is not. They almost always arrive inside a loop, so the
 * symptom is a hang with no output rather than a diagnosable null vtable call.
 *
 * Rate-limited per address: a spin can produce millions of these, and the
 * useful information is which addresses occur, not how often.
 */
void recomp_icall_not_code_log(uint32_t va)
{
    enum { SLOTS = 16 };
    static uint32_t seen[SLOTS];
    static uint64_t hits[SLOTS];
    static int count;
    int i;

    for (i = 0; i < count; i++)
        if (seen[i] == va)
            break;
    if (i == count) {
        if (count == SLOTS)
            return;
        seen[count] = va;
        hits[count] = 0;
        count++;
    }
    hits[i]++;
    /* Report at 1, 10, 100, 1000 ... rather than once. A single line says a
     * wild pointer was skipped; the progression says it is being skipped in a
     * loop, which is the difference between a curiosity and the reason the
     * title is hung. */
    {
        uint64_t n = hits[i];
        while (n >= 10 && n % 10 == 0)
            n /= 10;
        if (n != 1)
            return;
    }
    fprintf(stderr, "[ICALL] target 0x%08X is not code -- skipped %llu time(s) "
                    "(null or wild function pointer, at call #%llu)\n",
            va, (unsigned long long)hits[i],
            (unsigned long long)g_icall_count);
    fflush(stderr);
}

/* ── Untranslated instructions ───────────────────────────────────────────
 *
 * The lifter emits RECOMP_UNIMPL(text, va) at every instruction it has no
 * translation for, in place of the bare comment it used to leave. The
 * instruction is still a no-op; this only stops the omission being silent.
 * RECOMP_UNIMPL_TRAP=1 aborts at the first hit, at the guest address of the
 * cause rather than wherever the damage surfaces. */
#include <stdlib.h>
#include <string.h>
#include <math.h>

void recomp_unimpl(const char *text, uint32_t va)
{
    static int printed;
    const char *trap = getenv("RECOMP_UNIMPL_TRAP");
    int stop = trap && *trap && *trap != '0';

    if (printed < 50 || stop) {
        printed++;
        fprintf(stderr,
                "[UNIMPL] untranslated instruction REACHED: `%s` at 0x%08X"
                " (a no-op; set RECOMP_UNIMPL_TRAP=1 to stop here)\n",
                text, va);
        fflush(stderr);
    }
    if (stop) abort();
}

/* ── Diagnostics: invalid x87 float->int conversions ─────────────────────
 * recomp_fist() calls this when a value is NaN/inf/out of range. Each host
 * site is logged once (RVA in uc_recomp.exe -> resolve with the .map file),
 * with the guest return address on top of the guest stack, so a NaN that
 * freezes the player can be traced to the function that made it. */
#include <intrin.h>
void recomp_fist_invalid(double value)
{
    static void *sites[128];
    static LONG counts[128];
    static LONG nsites;
    void *site = _ReturnAddress();
    LONG i, n = nsites;
    for (i = 0; i < n; i++) {
        if (sites[i] == site) {
            LONG c = InterlockedIncrement(&counts[i]);
            if (c == 10 || c == 1000 || c == 100000)
                fprintf(stderr, "[FIST] site +0x%llX: %ld invalid conversions\n",
                        (unsigned long long)((char *)site - (char *)GetModuleHandleA(NULL)), c);
            return;
        }
    }
    if (n >= 128) return;
    i = InterlockedIncrement(&nsites) - 1;
    if (i >= 128) return;
    sites[i] = site; counts[i] = 1;
    {
        const char *mem = (const char *)g_xbox_mem_offset;
        uint32_t ret = *(const uint32_t *)(mem + g_esp);
        fprintf(stderr, "[FIST] t=%lu invalid float->int (%g) at host +0x%llX, guest ret 0x%08X\n",
                (unsigned long)GetTickCount(), value,
                (unsigned long long)((char *)site - (char *)GetModuleHandleA(NULL)), ret);
    }
}

/* UObject::ProcessEvent(UFunction*, void*): log native->script events by name.
 * FName::Names is the TArray at 0x4D74AC; an entry's text is at +12; an
 * object's Name is at +0x20 and its Class at +0x24. Frequent events are
 * dropped after 40 calls each so the rare ones stand out. */
static const char *uc_name(uint32_t idx)
{
    const char *mem = (const char *)g_xbox_mem_offset;
    uint32_t data = *(const uint32_t *)(mem + 0x4D74AC), num = *(const uint32_t *)(mem + 0x4D74B0), e;
    if (idx >= num || !data) return "?";
    e = *(const uint32_t *)(mem + data + 4 * idx);
    return e ? mem + e + 12 : "?";
}
static int uc_readable(uint32_t a)
{
    MEMORY_BASIC_INFORMATION m;
    const char *p = (const char *)g_xbox_mem_offset + a;
    return a >= 0x10000 && a < 0xF0000000u && VirtualQuery(p, &m, sizeof m) && m.State == MEM_COMMIT
           && !(m.Protect & (PAGE_NOACCESS | PAGE_GUARD))
           && (const char *)m.BaseAddress + m.RegionSize >= p + 0x28;
}
static void uc_event_log(uint32_t obj, uint32_t fn)
{
    static uint16_t seen[32768];
    static LONG total;
    const char *mem = (const char *)g_xbox_mem_offset;
    uint32_t cls, fname;
    const char *cn, *fnm;
    int keep;
    if (fn < 0x10000 || obj < 0x10000) return;
    fname = *(const uint32_t *)(mem + fn + 0x20);
    cls = *(const uint32_t *)(mem + obj + 0x24);
    cn = cls > 0x10000 ? uc_name(*(const uint32_t *)(mem + cls + 0x20)) : "?";
    fnm = uc_name(fname);
    /* The human player's controller and the console are kept, except their
     * per-frame events; any other event stops after 40 calls. */
    keep = (!strcmp(cn, "xPlayer") || strstr(cn, "Console") || strstr(cn, "Fire") || strstr(cn, "Rifle")
            || strstr(cn, "Attachment") || !strcmp(cn, "xPawn"))
           && strcmp(fnm, "BaseChange") && strcmp(fnm, "HeadVolumeChange") && strcmp(fnm, "Touch")
           && strcmp(fnm, "UnTouch") && strcmp(fnm, "Bump")
           && strcmp(fnm, "ModeTick") && strcmp(fnm, "UpdateEyeHeight")
           && strcmp(fnm, "PlayerTick") && strcmp(fnm, "ClientHearSound") && strcmp(fnm, "PlayerCalcView")
           && strcmp(fnm, "Tick") && !strstr(fnm, "Render") && strcmp(fnm, "Process_KeyEvent");
    if (!keep && fname < 32768) { if (seen[fname] >= 40) return; seen[fname]++; }
    if (InterlockedIncrement(&total) > 20000) return;
    {
        /* Current state: the StateFrame (+0xC) holds the UState; its offset in
         * the frame is found by looking for an object whose class is "State". */
        const char *sn = "-";
        if (keep) {
            __try {
                uint32_t sf = *(const uint32_t *)(mem + obj + 0xC), k;
                for (k = 4; sf > 0x10000 && sf < 0xF0000000u && k <= 0x28; k += 4) {
                    uint32_t p = *(const uint32_t *)(mem + sf + k), c;
                    if ((p & 3) || !uc_readable(p)) continue;
                    c = *(const uint32_t *)(mem + p + 0x24);
                    if ((c & 3) || !uc_readable(c)) continue;
                    if (!strcmp(uc_name(*(const uint32_t *)(mem + c + 0x20)), "State")) {
                        sn = uc_name(*(const uint32_t *)(mem + p + 0x20));
                        break;
                    }
                }
            } __except (1) { sn = "?"; }
        }
        fprintf(stderr, "[EVT] t=%lu %s.%s obj %08X state %s\n", (unsigned long)GetTickCount(), cn, fnm, obj, sn);
    }
}

/* Wrapper: logs events (RECOMP_UC_EVENTS=1) and, for InteractionMaster's
 * Process_KeyEvent(array<Interaction>, out Key, out Action, Delta) -- parms:
 * TArray at 0, Key byte at 12, Action byte at 13, Delta at 16, bool return at
 * 20 -- every press/release and whether an interaction swallowed it. */
extern void sub_0005BCA0_gen(void);
void sub_0005BCA0(void)
{
    static int on = -1;
    static LONG keys;
    const char *mem = (const char *)g_xbox_mem_offset;
    uint32_t obj = g_ecx, fn = *(const uint32_t *)(mem + g_esp + 4), parms = *(const uint32_t *)(mem + g_esp + 8);
    int is_key = 0;
    if (on < 0) on = getenv("RECOMP_UC_EVENTS") != NULL;
    if (on && fn >= 0x10000) {
        uc_event_log(obj, fn);
        is_key = !strcmp(uc_name(*(const uint32_t *)(mem + fn + 0x20)), "Process_KeyEvent");
    }
    sub_0005BCA0_gen();
    if (is_key && parms >= 0x10000) {
        uint8_t key = *(const uint8_t *)(mem + parms + 12), act = *(const uint8_t *)(mem + parms + 13);
        uint32_t ret = *(const uint32_t *)(mem + parms + 20) & 1;
        if (act != 4 && InterlockedIncrement(&keys) < 6000) {
            uint32_t arr = *(const uint32_t *)(mem + parms), num = *(const uint32_t *)(mem + parms + 4), i;
            fprintf(stderr, "[KEY] t=%lu key 0x%02X action %u swallowed %u by [", (unsigned long)GetTickCount(), key, act, ret);
            for (i = 0; i < num && i < 6; i++) {
                uint32_t it = *(const uint32_t *)(mem + arr + 4 * i), c = it ? *(const uint32_t *)(mem + it + 0x24) : 0;
                fprintf(stderr, "%s ", c ? uc_name(*(const uint32_t *)(mem + c + 0x20)) : "?");
            }
            fprintf(stderr, "]\n");
        }
    }
}

/* ── Gamma ramp ─────────────────────────────────────────────────────────
 * sub_002CB520 is D3DDevice_SetGammaRamp(Flags, pRamp) (stdcall; a ramp is 256
 * bytes each of red, green, blue). D3D only notes it and loads the DAC palette
 * from its flip interrupt (sub_002D4490), which the runtime's own flip handling
 * does not go through, so the ramp is taken here. The back end applies it as
 * the frame is shown. */
extern void gpu_set_gamma_ramp(const uint8_t *rgb);
void sub_002CB520_enter(void)
{
    const char *mem = (const char *)g_xbox_mem_offset;
    uint32_t ramp = *(const uint32_t *)(mem + g_esp + 8);
    if (uc_readable(ramp))
        gpu_set_gamma_ramp((const uint8_t *)mem + ramp);
}

/* ── Ragdolls (RECOMP_UC_RAGDOLL_LOG=1) ─────────────────────────────────
 * sub_000982A0 is AActor::execKIsRagdollAvailable: XLevel (actor+0xB0)->Ragdolls
 * (TArray at +0x116C, count +0x1170) against LevelInfo (actor+0xBC)->MaxRagdolls
 * (+0x32C). sub_001A8DA0 holds physKarmaRagdoll's stat scope. */
extern void sub_000982A0_gen(void);
extern void sub_001A8DA0_gen(void);
static int uc_ragdoll_log(void)
{
    static int on = -1;
    if (on < 0) on = getenv("RECOMP_UC_RAGDOLL_LOG") != NULL;
    return on;
}
void sub_000982A0(void)
{
    const char *mem = (const char *)g_xbox_mem_offset;
    uint32_t actor = g_ecx, result = *(const uint32_t *)(mem + g_esp + 8);
    sub_000982A0_gen();
    if (uc_ragdoll_log()) {
        uint32_t xl = *(const uint32_t *)(mem + actor + 0xB0), li = *(const uint32_t *)(mem + actor + 0xBC);
        fprintf(stderr, "[RAG] KIsRagdollAvailable -> %u (ragdolls %d, max %d)\n", *(const uint32_t *)(mem + result),
                xl ? *(const int *)(mem + xl + 0x1170) : -1, li ? *(const int *)(mem + li + 0x32C) : -1);
    }
}
void sub_001A8DA0(void)
{
    static LONG n;
    static DWORD last;
    sub_001A8DA0_gen();
    if (uc_ragdoll_log()) {
        LONG k = InterlockedIncrement(&n);
        if (GetTickCount() - last > 1000) {
            last = GetTickCount();
            fprintf(stderr, "[RAG] sub_001A8DA0 calls so far %ld\n", k);
        }
    }
}
/* sub_00096890 calls sub_0009BEE0 (KInitSkeletonKarma: markers "KARMA: ASSET INSTANCE", "KARMA: SKEL BONE
 * HOOKUP", "RAGDOLL TRILIST", "KARMA: POST INIT SKEL") through sub_0009DD30 (copies the marker to KGData). */
extern void sub_00096890_gen(void);
extern void sub_0009BEE0_gen(void);
void sub_00096890(void)
{
    static LONG n;
    static DWORD last;
    sub_00096890_gen();
    if (uc_ragdoll_log()) {
        LONG k = InterlockedIncrement(&n);
        if (GetTickCount() - last > 1000) { last = GetTickCount(); fprintf(stderr, "[RAG] sub_00096890 calls %ld\n", k); }
    }
}
void sub_0009BEE0(void)
{
    const char *mem = (const char *)g_xbox_mem_offset;
    uint32_t arg = *(const uint32_t *)(mem + g_esp + 4);
    if (uc_ragdoll_log()) fprintf(stderr, "[RAG] KInitSkeletonKarma(%08X) enter\n", arg);
    sub_0009BEE0_gen();
    if (uc_ragdoll_log()) fprintf(stderr, "[RAG] KInitSkeletonKarma(%08X) back, eax %08X\n", arg, g_eax);
}
void sub_0009DD30_enter(void)
{
    const char *mem = (const char *)g_xbox_mem_offset;
    uint32_t s = *(const uint32_t *)(mem + g_esp + 4);
    if (uc_ragdoll_log() && uc_readable(s)) {
        char a[64]; int i;
        const uint16_t *w = (const uint16_t *)(mem + s);
        for (i = 0; i < 63 && w[i]; i++) a[i] = (char)w[i];
        a[i] = 0;
        fprintf(stderr, "[RAG]   marker %s\n", a);
    }
}
/* sub_0029BBC0(assetDB, name): the Karma asset lookup of a ragdoll skeleton by name. */
extern void sub_0029BBC0_gen(void);
void sub_0029BBC0(void)
{
    const char *mem = (const char *)g_xbox_mem_offset;
    uint32_t db = *(const uint32_t *)(mem + g_esp + 4), name = *(const uint32_t *)(mem + g_esp + 8);
    sub_0029BBC0_gen();
    if (uc_ragdoll_log()) {
        static int n;
        if (n++ < 40)
            fprintf(stderr, "[RAG] asset lookup db %08X \"%.40s\" -> %08X\n", db, uc_readable(name) ? mem + name : "?", g_eax);
    }
}
