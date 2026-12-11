/* Setup.exe and "Unreal Championship.exe": a small program that starts the
 * launcher (tools/launcher/uc_launcher.py) with the Python that came in the
 * download. The second one is built on the player's PC by the setup, with the
 * icon taken from the player's own disc. */
#include <windows.h>
#include <wchar.h>

static int exists(const wchar_t *p) { return GetFileAttributesW(p) != INVALID_FILE_ATTRIBUTES; }

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, LPWSTR args, int show)
{
    static wchar_t dir[4096], py[4096], script[4096], cmd[16384];
    STARTUPINFOW si = { sizeof si };
    PROCESS_INFORMATION pi;
    wchar_t *slash;

    (void)inst; (void)prev; (void)show;
    GetModuleFileNameW(NULL, dir, 4000);
    slash = wcsrchr(dir, L'\\');
    if (slash) *slash = 0;
    _snwprintf(py, 4095, L"%ls\\files\\runtime\\python\\pythonw.exe", dir);
    _snwprintf(script, 4095, L"%ls\\files\\tools\\launcher\\uc_launcher.py", dir);
    if (!exists(py) || !exists(script)) {
        /* A copy of the source code (git clone): its own Python, made by the first setup. */
        _snwprintf(py, 4095, L"%ls\\build\\venv\\Scripts\\pythonw.exe", dir);
        _snwprintf(script, 4095, L"%ls\\tools\\launcher\\uc_launcher.py", dir);
    }
    if (!exists(py) || !exists(script)) {
        MessageBoxW(NULL, L"The \"files\" folder is missing next to this program.\n\n"
                          L"Extract the whole zip to a folder first, then run this again from there.",
                    L"Unreal Championship", MB_ICONWARNING);
        return 1;
    }
    _snwprintf(cmd, 16383, L"\"%ls\" \"%ls\" %ls", py, script, args ? args : L"");
    if (!CreateProcessW(py, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
        MessageBoxW(NULL, L"Could not start the launcher (files\\runtime\\python).", L"Unreal Championship", MB_ICONERROR);
        return 1;
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
