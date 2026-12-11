# Third-party code

- `CMakeLists.txt`, `src/main.c`, `src/gpu_d3d11.c`, `tools/build.cmd`, `tools/version.cmake`,
  `tools/xboxkrnl.exe.def`, `tools/add_eh_entries.py`, `patches/xboxrecomp-*.patch`:
  from ClydeyEXE/uc2-recomp, MIT License, Copyright (c) 2026 ClydeyEXE.
- `tools/xboxrecomp`: sp00nznet/xboxrecomp, MIT License, Copyright (c) 2026 sp00nz, with this project's changes
  (`patches/uc-runtime-local.patch`). Its sound and graphics parts come from xemu under the LGPL 2.1 or later:
  see `tools/xboxrecomp/LICENSES`.
- `patches/net-from-CounterStrikeXB/`: Copyright (c) 2026 dalves408, MIT License (see its README.txt).

In the release download only, under `files/runtime`, unmodified:

- `llvm-mingw`: LLVM (Apache 2.0 with LLVM exceptions) and mingw-w64 (several free licenses); see its `LICENSE.TXT`
  and https://github.com/mstorsjo/llvm-mingw.
- `python`: Python 3.12 (PSF License, `LICENSE.txt`), Tcl/Tk (`tcl/tcl8.6/license.terms` and the Tcl/Tk license),
  Capstone (BSD, `site/capstone-*.dist-info`), Pillow (MIT-CMU) and pypdfium2 with PDFium (Apache 2.0 / BSD),
  which read the player's own manual PDF for the MANUAL viewer.

No game code or data is included. Unreal Championship is (c) Epic Games / Digital Extremes / Infogrames.
