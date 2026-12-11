/*
 * ps_pad.c -- PlayStation controllers (DualShock 4, DualSense) read straight
 * from Windows HID, no drivers or extra libraries, presented to the runtime as
 * XInput pads. Written for this project.
 *
 * The runtime asks for pad N through XInput first; when XInput has no pad on a
 * port it asks this source (xbox_set_extra_pad_source). "Auto": PlayStation
 * pads are used only while no XInput pad is connected at all, so a pad that
 * Steam Input or DS4Windows already shows as an Xbox pad is not counted twice.
 * RECOMP_PS_PADS=0 turns them off, =2 uses them even next to XInput pads.
 *
 * Reports (USB and Bluetooth "simple" report 0x01 share the first bytes):
 *   DS4      0x01: [1]LX [2]LY [3]RX [4]RY [5]hat|face [6]shoulders/menu [7]PS [8]L2 [9]R2
 *   DS4 BT   0x11: the same at +2
 *   DualSense USB 0x01 / BT 0x31 (+1): [1..4] sticks [5]L2 [6]R2 [8]hat|face [9]shoulders/menu [10]PS
 */
#include <windows.h>
#include <setupapi.h>
#include <hidsdi.h>
#include <xinput.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#pragma comment(lib, "hid.lib")
#pragma comment(lib, "setupapi.lib")

#define MAX_PADS 4

typedef struct {
    HANDLE h;
    int dualsense;
    volatile LONG connected;
    CRITICAL_SECTION cs;
    XINPUT_GAMEPAD g;
    DWORD packet;
    char path[512];
} PsPad;

static PsPad s_pads[MAX_PADS];
static int s_mode = -1;                 /* 0 off, 1 auto, 2 always */
static volatile LONG s_started;

static BYTE stick(BYTE v) { return v; }
static SHORT axis(BYTE v, int invert)
{
    int c = (int)v - 128;
    int r = c * 32767 / 127;
    if (r > 32767) r = 32767;
    if (r < -32768) r = -32768;
    return (SHORT)(invert ? -r : r);
}

static void decode(PsPad *p, const BYTE *r, DWORD n)
{
    const BYTE *b;
    BYTE face, mid, ps, l2, r2, lx, ly, rx, ry;
    XINPUT_GAMEPAD g;
    static const WORD hat[8] = {
        XINPUT_GAMEPAD_DPAD_UP, XINPUT_GAMEPAD_DPAD_UP | XINPUT_GAMEPAD_DPAD_RIGHT,
        XINPUT_GAMEPAD_DPAD_RIGHT, XINPUT_GAMEPAD_DPAD_DOWN | XINPUT_GAMEPAD_DPAD_RIGHT,
        XINPUT_GAMEPAD_DPAD_DOWN, XINPUT_GAMEPAD_DPAD_DOWN | XINPUT_GAMEPAD_DPAD_LEFT,
        XINPUT_GAMEPAD_DPAD_LEFT, XINPUT_GAMEPAD_DPAD_UP | XINPUT_GAMEPAD_DPAD_LEFT };

    if (n < 10)
        return;
    if (!p->dualsense) {
        if (r[0] == 0x11 && n >= 12) b = r + 2;
        else if (r[0] == 0x01) b = r;
        else return;
        lx = b[1]; ly = b[2]; rx = b[3]; ry = b[4];
        face = b[5]; mid = b[6]; ps = b[7]; l2 = b[8]; r2 = b[9];
    } else {
        if (r[0] == 0x31 && n >= 12) b = r + 1;
        else if (r[0] == 0x01 && n >= 11 && n > 20) b = r;      /* USB full report */
        else if (r[0] == 0x01) {                                 /* BT simple report */
            lx = r[1]; ly = r[2]; rx = r[3]; ry = r[4];
            face = r[5]; mid = r[6]; ps = r[7]; l2 = r[8]; r2 = r[9];
            goto have;
        } else return;
        lx = b[1]; ly = b[2]; rx = b[3]; ry = b[4];
        l2 = b[5]; r2 = b[6]; face = b[8]; mid = b[9]; ps = b[10];
    }
have:
    memset(&g, 0, sizeof g);
    if ((face & 0x0F) < 8) g.wButtons |= hat[face & 0x0F];
    if (face & 0x10) g.wButtons |= XINPUT_GAMEPAD_X;        /* Square   */
    if (face & 0x20) g.wButtons |= XINPUT_GAMEPAD_A;        /* Cross    */
    if (face & 0x40) g.wButtons |= XINPUT_GAMEPAD_B;        /* Circle   */
    if (face & 0x80) g.wButtons |= XINPUT_GAMEPAD_Y;        /* Triangle */
    if (mid & 0x01) g.wButtons |= XINPUT_GAMEPAD_LEFT_SHOULDER;
    if (mid & 0x02) g.wButtons |= XINPUT_GAMEPAD_RIGHT_SHOULDER;
    if (mid & 0x10) g.wButtons |= XINPUT_GAMEPAD_BACK;      /* Share / Create */
    if (mid & 0x20) g.wButtons |= XINPUT_GAMEPAD_START;     /* Options */
    if (mid & 0x40) g.wButtons |= XINPUT_GAMEPAD_LEFT_THUMB;
    if (mid & 0x80) g.wButtons |= XINPUT_GAMEPAD_RIGHT_THUMB;
    if (ps & 0x02) g.wButtons |= XINPUT_GAMEPAD_BACK;       /* touchpad click */
    g.bLeftTrigger = stick(l2);
    g.bRightTrigger = stick(r2);
    g.sThumbLX = axis(lx, 0);
    g.sThumbLY = axis(ly, 1);
    g.sThumbRX = axis(rx, 0);
    g.sThumbRY = axis(ry, 1);
    EnterCriticalSection(&p->cs);
    p->g = g;
    p->packet++;
    LeaveCriticalSection(&p->cs);
}

static DWORD WINAPI reader(LPVOID arg)
{
    PsPad *p = (PsPad *)arg;
    BYTE buf[128];
    DWORD got;

    for (;;) {
        if (!ReadFile(p->h, buf, sizeof buf, &got, NULL)) {
            fprintf(stderr, "[PAD] PlayStation controller disconnected\n");
            InterlockedExchange(&p->connected, 0);
            CloseHandle(p->h);
            p->h = INVALID_HANDLE_VALUE;
            p->path[0] = 0;
            return 0;
        }
        decode(p, buf, got);
    }
}

static int known_path(const char *path)
{
    int i;
    for (i = 0; i < MAX_PADS; i++)
        if (s_pads[i].connected && !strcmp(s_pads[i].path, path))
            return 1;
    return 0;
}

static void scan(void)
{
    GUID hid;
    HDEVINFO set;
    SP_DEVICE_INTERFACE_DATA ifd;
    DWORD i;

    HidD_GetHidGuid(&hid);
    set = SetupDiGetClassDevsA(&hid, NULL, NULL, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE);
    if (set == INVALID_HANDLE_VALUE)
        return;
    ifd.cbSize = sizeof ifd;
    for (i = 0; SetupDiEnumDeviceInterfaces(set, NULL, &hid, i, &ifd); i++) {
        char raw[sizeof(SP_DEVICE_INTERFACE_DETAIL_DATA_A) + 512];
        SP_DEVICE_INTERFACE_DETAIL_DATA_A *det = (SP_DEVICE_INTERFACE_DETAIL_DATA_A *)raw;
        HIDD_ATTRIBUTES at;
        HANDLE h;
        int slot, ds;

        det->cbSize = sizeof *det;
        if (!SetupDiGetDeviceInterfaceDetailA(set, &ifd, det, sizeof raw, NULL, NULL))
            continue;
        if (known_path(det->DevicePath))
            continue;
        h = CreateFileA(det->DevicePath, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                        NULL, OPEN_EXISTING, 0, NULL);
        if (h == INVALID_HANDLE_VALUE)
            continue;
        at.Size = sizeof at;
        if (!HidD_GetAttributes(h, &at) || at.VendorID != 0x054C) {
            CloseHandle(h);
            continue;
        }
        ds = at.ProductID == 0x0CE6 || at.ProductID == 0x0DF2;
        if (!ds && at.ProductID != 0x05C4 && at.ProductID != 0x09CC && at.ProductID != 0x0BA0) {
            CloseHandle(h);
            continue;
        }
        for (slot = 0; slot < MAX_PADS && s_pads[slot].connected; slot++)
            ;
        if (slot == MAX_PADS) {
            CloseHandle(h);
            break;
        }
        {
            /* DS4 over Bluetooth sends full reports only after feature report
             * 0x02 has been read; harmless over USB. */
            BYTE feat[64] = { ds ? 0x05 : 0x02 };
            HidD_GetFeature(h, feat, sizeof feat);
        }
        s_pads[slot].h = h;
        s_pads[slot].dualsense = ds;
        strncpy(s_pads[slot].path, det->DevicePath, sizeof s_pads[slot].path - 1);
        memset(&s_pads[slot].g, 0, sizeof s_pads[slot].g);
        InterlockedExchange(&s_pads[slot].connected, 1);
        fprintf(stderr, "[PAD] %s connected as player %d\n", ds ? "DualSense" : "DualShock 4", slot + 1);
        CloseHandle(CreateThread(NULL, 0, reader, &s_pads[slot], 0, NULL));
    }
    SetupDiDestroyDeviceInfoList(set);
}

static DWORD WINAPI watcher(LPVOID arg)
{
    (void)arg;
    for (;;) {
        scan();
        Sleep(2000);
    }
}

static int any_xinput(void)
{
    static DWORD last;
    static int cached;
    DWORD now = GetTickCount(), i;
    XINPUT_STATE st;

    if (now - last < 1000)
        return cached;
    last = now;
    cached = 0;
    for (i = 0; i < 4; i++)
        if (XInputGetState(i, &st) == ERROR_SUCCESS)
            cached = 1;
    return cached;
}

/* The runtime's extra pad source: 1 and *out filled when a PlayStation pad
 * plays as this port. */
static int ps_pad_get(DWORD port, XINPUT_STATE *out)
{
    PsPad *p;
    if (port >= MAX_PADS || s_mode == 0)
        return 0;
    if (s_mode == 1 && any_xinput())
        return 0;
    p = &s_pads[port];
    if (!p->connected)
        return 0;
    EnterCriticalSection(&p->cs);
    out->dwPacketNumber = p->packet;
    out->Gamepad = p->g;
    LeaveCriticalSection(&p->cs);
    return 1;
}

void ps_pad_install(void)
{
    extern void xbox_set_extra_pad_source(int (*fn)(DWORD port, XINPUT_STATE *out));
    const char *e = getenv("RECOMP_PS_PADS");
    int i;

    if (InterlockedExchange(&s_started, 1))
        return;
    s_mode = e && *e ? atoi(e) : 1;
    if (s_mode == 0)
        return;
    for (i = 0; i < MAX_PADS; i++) {
        InitializeCriticalSection(&s_pads[i].cs);
        s_pads[i].h = INVALID_HANDLE_VALUE;
    }
    xbox_set_extra_pad_source(ps_pad_get);
    CloseHandle(CreateThread(NULL, 0, watcher, NULL, 0, NULL));
}
