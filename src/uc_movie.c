/*
 * uc_movie.c -- the intro movies, played by Windows (Media Foundation MFPlay:
 * picture and sound) in a borderless window kept over the game's, instead of
 * the game's own WMV player (whose picture the runtime does not show).
 * Enter, Esc, Space, a click or A / B / Start skips. Written for this project.
 *
 *   int uc_play_movie(const char *path)  -- blocks until the movie ends or is
 *                                            skipped; 0 when it played.
 */
#define COBJMACROS
#include <windows.h>
#include <mfplay.h>
#include <mferror.h>
#include <xinput.h>
#include <stdio.h>

#pragma comment(lib, "mfplay.lib")
#pragma comment(lib, "mfplat.lib")
#pragma comment(lib, "mfuuid.lib")
#pragma comment(lib, "xinput.lib")

static LRESULT CALLBACK mv_wndproc(HWND h, UINT m, WPARAM w, LPARAM l)
{
    if (m == WM_ERASEBKGND) {
        RECT r;
        GetClientRect(h, &r);
        FillRect((HDC)w, &r, (HBRUSH)GetStockObject(BLACK_BRUSH));
        return 1;
    }
    return DefWindowProcA(h, m, w, l);
}

static BOOL CALLBACK mv_find_game(HWND h, LPARAM out)
{
    DWORD pid = 0;
    char cls[64];
    GetWindowThreadProcessId(h, &pid);
    if (pid != GetCurrentProcessId() || !IsWindowVisible(h))
        return TRUE;
    GetClassNameA(h, cls, sizeof cls);
    if (!strcmp(cls, "UcMovie") || !strcmp(cls, "XboxRecompVideo"))
        return TRUE;
    *(HWND *)out = h;
    return FALSE;
}

static void mv_follow(HWND w, HWND game)
{
    RECT r;
    POINT o = {0, 0};
    if (game && IsWindow(game) && GetClientRect(game, &r) && ClientToScreen(game, &o)) {
        SetWindowPos(w, HWND_TOP, o.x, o.y, r.right - r.left, r.bottom - r.top,
                     SWP_NOACTIVATE | SWP_SHOWWINDOW);
    } else {
        /* No game window yet (the first logo plays during boot): centred 4:3. */
        int sw = GetSystemMetrics(SM_CXSCREEN), sh = GetSystemMetrics(SM_CYSCREEN);
        int hh = sh * 2 / 3, ww = hh * 4 / 3;
        SetWindowPos(w, HWND_TOPMOST, (sw - ww) / 2, (sh - hh) / 2, ww, hh, SWP_NOACTIVATE | SWP_SHOWWINDOW);
    }
}

static int mv_skip_pressed(int *armed)
{
    static const int keys[] = { VK_RETURN, VK_ESCAPE, VK_SPACE, VK_LBUTTON };
    int down = 0, i;
    DWORD pid = 0;
    HWND fg = GetForegroundWindow();

    if (fg)
        GetWindowThreadProcessId(fg, &pid);
    if (pid == GetCurrentProcessId())
        for (i = 0; i < 4; i++)
            if (GetAsyncKeyState(keys[i]) & 0x8000)
                down = 1;
    for (i = 0; i < 4 && !down; i++) {
        XINPUT_STATE st;
        if (XInputGetState(i, &st) == ERROR_SUCCESS &&
            (st.Gamepad.wButtons & (XINPUT_GAMEPAD_A | XINPUT_GAMEPAD_B | XINPUT_GAMEPAD_START)))
            down = 1;
    }
    if (!down) {
        *armed = 1;
        return 0;
    }
    if (!*armed)
        return 0;
    *armed = 0;
    return 1;
}

static int play_here(const char *path)
{
    static int registered;
    wchar_t wpath[MAX_PATH];
    char full[MAX_PATH];
    IMFPMediaPlayer *mp = NULL;
    HWND w, game = NULL;
    HRESULT hr;
    int armed = 0, started = 0, rc = -1;
    ULONGLONG t0;
    PROPVARIANT dur, pos;

    if (!GetFullPathNameA(path, MAX_PATH, full, NULL) || GetFileAttributesA(full) == INVALID_FILE_ATTRIBUTES) {
        fprintf(stderr, "[UC] movie %s not found\n", path);
        return -1;
    }
    MultiByteToWideChar(CP_ACP, 0, full, -1, wpath, MAX_PATH);
    CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    if (!registered) {
        WNDCLASSA wc = {0};
        wc.lpfnWndProc = mv_wndproc;
        wc.hInstance = GetModuleHandleA(NULL);
        wc.hCursor = LoadCursorA(NULL, IDC_ARROW);
        wc.lpszClassName = "UcMovie";
        RegisterClassA(&wc);
        registered = 1;
    }
    EnumWindows(mv_find_game, (LPARAM)&game);
    w = CreateWindowExA(WS_EX_NOACTIVATE, "UcMovie", "Unreal Championship", WS_POPUP,
                        0, 0, 640, 480, game, NULL, GetModuleHandleA(NULL), NULL);
    if (!w)
        goto out;
    mv_follow(w, game);
    hr = MFPCreateMediaPlayer(wpath, TRUE, 0, NULL, w, &mp);
    if (FAILED(hr) || !mp) {
        fprintf(stderr, "[UC] movie %s: MFPCreateMediaPlayer 0x%08lX\n", full, (unsigned long)hr);
        goto out;
    }
    IMFPMediaPlayer_SetAspectRatioMode(mp, MFVideoARMode_PreservePicture);
    fprintf(stderr, "[UC] movie %s playing (Enter/Esc/A skips)\n", full);
    PropVariantInit(&dur);
    PropVariantInit(&pos);
    t0 = GetTickCount64();
    mv_skip_pressed(&armed);
    for (;;) {
        MSG msg;
        MFP_MEDIAPLAYER_STATE st = MFP_MEDIAPLAYER_STATE_EMPTY;
        while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
            TranslateMessage(&msg);
            DispatchMessageA(&msg);
        }
        if (!game || !IsWindow(game)) {
            game = NULL;
            EnumWindows(mv_find_game, (LPARAM)&game);
            if (game)
                SetWindowLongPtrA(w, GWLP_HWNDPARENT, (LONG_PTR)game);
        }
        mv_follow(w, game);
        IMFPMediaPlayer_UpdateVideo(mp);
        if (mv_skip_pressed(&armed)) {
            fprintf(stderr, "[UC] movie skipped\n");
            break;
        }
        IMFPMediaPlayer_GetState(mp, &st);
        if (st == MFP_MEDIAPLAYER_STATE_PLAYING)
            started = 1;
        if (started && st != MFP_MEDIAPLAYER_STATE_PLAYING)
            break;                          /* ended (stopped) */
        if (started && dur.vt == VT_EMPTY)
            IMFPMediaPlayer_GetDuration(mp, &MFP_POSITIONTYPE_100NS, &dur);
        if (started && dur.vt == VT_UI8 &&
            SUCCEEDED(IMFPMediaPlayer_GetPosition(mp, &MFP_POSITIONTYPE_100NS, &pos)) &&
            pos.vt == VT_UI8 && pos.uhVal.QuadPart + 1000000 >= dur.uhVal.QuadPart) {
            Sleep(100);
            break;
        }
        if (!started && GetTickCount64() - t0 > 5000)
            break;                          /* never started */
        Sleep(15);
    }
    rc = 0;
out:
    if (mp) {
        IMFPMediaPlayer_Stop(mp);
        IMFPMediaPlayer_Shutdown(mp);
        IMFPMediaPlayer_Release(mp);
    }
    if (w)
        DestroyWindow(w);
    return rc;
}

/* The guest's threads are not ordinary Windows threads (the runtime's own TLS,
 * exception handling and IRQ gate), and Media Foundation crashed when called
 * on one. So the movie plays on a thread of its own and the guest waits. */
static DWORD WINAPI movie_thread(LPVOID arg)
{
    return (DWORD)play_here((const char *)arg);
}

int uc_play_movie(const char *path)
{
    DWORD rc = (DWORD)-1;
    HANDLE th = CreateThread(NULL, 0, movie_thread, (LPVOID)path, 0, NULL);
    if (!th)
        return -1;
    WaitForSingleObject(th, INFINITE);
    GetExitCodeThread(th, &rc);
    CloseHandle(th);
    return (int)rc;
}
