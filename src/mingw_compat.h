/* Forced into every C file when building with llvm-mingw (the compiler the
 * player's setup uses). MinGW's C headers make __forceinline "extern inline
 * gnu_inline", which cannot be combined with the "static" MSVC code puts
 * before it. Windows's own headers are read first, with the definition they
 * expect: with ours their inline functions would be emitted in every object. */
#ifndef UC_MINGW_COMPAT_H
#define UC_MINGW_COMPAT_H
#ifndef RC_INVOKED
#include <winsock2.h>
#include <windows.h>
#include <intrin.h>
#undef __forceinline
#define __forceinline __inline__ __attribute__((__always_inline__))
#endif
#endif
