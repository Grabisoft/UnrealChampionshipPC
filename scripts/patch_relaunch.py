"""Add self-relaunch support to the xboxrecomp runtime (kernel_bridge.c).

Unreal Championship reboots into its own XBE (XLaunchNewImage + HalReturnToFirmware(2))
with launch data naming the map to load. This makes the runtime save the launch data
page to a file, start this program again with RECOMP_RELAUNCH_PAGE=<file>, and restore
the page at startup. Idempotent: run after checking out / updating tools/xboxrecomp.
"""
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "tools/xboxrecomp/src/kernel/kernel_bridge.c"
MARK = "RECOMP_RELAUNCH_PAGE"

START_OLD = '''        const char *cmdline = getenv("RECOMP_CMDLINE");

        if (cmdline && *cmdline) {'''
START_NEW = r'''        const char *cmdline = getenv("RECOMP_CMDLINE");
        const char *relaunch = getenv("RECOMP_RELAUNCH_PAGE");

        /* A title that relaunched itself (XLaunchNewImage of its own XBE): the
         * previous process saved the whole launch data page to this file (see
         * bridge_HalReturnToFirmware). Unreal Championship reboots into itself
         * this way to load every map. */
        if (relaunch && *relaunch) {
            FILE *f = fopen(relaunch, "rb");
            uint32_t page = f ? xbox_HeapAlloc(0x1000, 4096) : 0;

            if (page) {
                size_t got = fread((uint8_t *)g_xbox_mem_offset + page, 1, 0x1000, f);
                BRIDGE_MEM32(XBOX_KERNEL_DATA_BASE + KDATA_LAUNCH_DATA_PAGE) = page;
                fprintf(stderr, "  Launch data: restored %u bytes from %s (type %u)\n",
                        (unsigned)got, relaunch, BRIDGE_MEM32(page));
            } else {
                BRIDGE_MEM32(XBOX_KERNEL_DATA_BASE + KDATA_LAUNCH_DATA_PAGE) = 0;
            }
            if (f)
                fclose(f);
        } else if (cmdline && *cmdline) {'''

EXIT_ANCHOR = '    xbox_PeekSample("exit peek");\n'
EXIT_NEW = r'''    /* Relaunch into the same XBE: save the launch data page and start this
     * program again with RECOMP_RELAUNCH_PAGE pointing at it. */
    if (routine == 2) {
        uint32_t page = BRIDGE_MEM32(XBOX_KERNEL_DATA_BASE + KDATA_LAUNCH_DATA_PAGE);
        char path[64];
        uint32_t i = 0;

        for (; page && i < sizeof(path) - 1; i++) {
            uint8_t c = BRIDGE_MEM8(page + 8 + i);
            if (!c) break;
            path[i] = (char)c;
        }
        path[i] = 0;
        if (page && strlen(path) >= 11 &&
            !_stricmp(path + strlen(path) - 11, "default.xbe")) {
            char file[MAX_PATH], exe[MAX_PATH];
            STARTUPINFOA si;
            PROCESS_INFORMATION pi;
            FILE *f;

            GetTempPathA(MAX_PATH, file);
            strcat_s(file, MAX_PATH, "xboxrecomp_launch_page.bin");
            f = fopen(file, "wb");
            if (f) {
                fwrite((const uint8_t *)g_xbox_mem_offset + page, 1, 0x1000, f);
                fclose(f);
                SetEnvironmentVariableA("RECOMP_RELAUNCH_PAGE", file);
                SetEnvironmentVariableA("RECOMP_CMDLINE", NULL);
                GetModuleFileNameA(NULL, exe, MAX_PATH);
                ZeroMemory(&si, sizeof si);
                si.cb = sizeof si;
                fprintf(stderr, "  [KERNEL] relaunching %s into itself (launch page in %s)\n",
                        path, file);
                fflush(stderr);
                if (CreateProcessA(exe, GetCommandLineA(), NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) {
                    CloseHandle(pi.hThread);
                    CloseHandle(pi.hProcess);
                } else {
                    fprintf(stderr, "  [KERNEL] relaunch failed: %lu\n", GetLastError());
                }
            }
        }
    }

'''


def main():
    s = P.read_text(encoding="utf-8")
    if MARK in s:
        print("relaunch patch already applied")
        return
    assert s.count(START_OLD) == 1, "startup anchor not found"
    assert s.count(EXIT_ANCHOR) == 1, "exit anchor not found"
    s = s.replace(START_OLD, START_NEW).replace(EXIT_ANCHOR, EXIT_NEW + EXIT_ANCHOR)
    P.write_text(s, encoding="utf-8")
    print("relaunch patch applied")


if __name__ == "__main__":
    main()
