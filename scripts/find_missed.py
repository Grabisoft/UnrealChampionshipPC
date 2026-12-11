"""Function starts the disassembler missed: 16-aligned (or ret/nop-preceded) code
in no known function, and code addresses used as immediates. Prints JSON seeds."""
import json, struct, bisect, sys
import capstone
from capstone import x86
d = open('assets/default.xbe', 'rb').read()
secs = [(s['name'], int(s['virtual_addr'], 16), int(s['raw_addr'], 16), s['raw_size']) for s in json.load(open('build/default_analysis.json'))['sections']]
fs = json.load(open('tools/xboxrecomp/tools/disasm/output/functions.json'))
iv = sorted((int(f['start'], 16), int(f.get('end') or f['start'], 16)) for f in fs); st = [a for a, _ in iv]; S = set(st)
CODE = [(n, a, r, l) for n, a, r, l in secs if n in ('.text', 'D3D', 'D3DX', 'XGRPH', 'DSOUND', 'XACTENG', 'XPP', 'XNET', 'XONLINE')]
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32); md.detail = True
def sec(v):
    for n, a, r, l in CODE:
        if a <= v < a + l: return n, a, r, l
def off(v): n, a, r, l = sec(v); return r + v - a
def inside(v):
    k = bisect.bisect_right(st, v) - 1
    return k >= 0 and iv[k][0] < v < iv[k][1]
def table(v):
    """inside or at a switch table: dwords that are code addresses (or its byte index)"""
    o = off(v)
    for k in range(-8, 5):
        w = struct.unpack_from('<2I', d, o + k)
        if sec(w[0]) and sec(w[1]) and abs(w[0] - v) < 0x4000 and abs(w[1] - v) < 0x4000: return True
    return False
def looks(v):
    """a plausible body: decodes to a ret or jmp with only calls/branches into code"""
    if table(v): return False
    o = off(v); n = 0
    for i in md.disasm(d[o:o + 600], v):
        n += 1
        if i.mnemonic in ('int3', 'hlt', 'in', 'out', 'arpl', 'insb', 'outsb', 'into', 'bound', 'les', 'lds', 'aaa', 'aas', 'daa', 'das', 'salc'): return False
        if i.mnemonic.startswith('ret') or i.mnemonic == 'jmp': return True
        if n > 150: return True
    return False
PAD = (0x90, 0xCC)
found = {}
# 1. immediates in known code
for a, e in iv:
    s = sec(a)
    if not s or e <= a: continue
    for i in md.disasm(d[off(a):off(a) + (e - a)], a):
        if i.mnemonic.startswith('j') or i.mnemonic == 'call': continue
        for op in i.operands:
            if op.type == x86.X86_OP_IMM:
                v = op.imm & 0xFFFFFFFF; t = sec(v)
                if t and v not in S:
                    o = off(v)
                    if inside(v):
                        # swallowed by its neighbour: only after a ret and padding, on a 16-byte boundary
                        q = o
                        while d[q - 1] in PAD: q -= 1
                        if v % 16 or q == o or not (d[q - 1] == 0xC3 or d[q - 3] == 0xC2 or d[q - 5] == 0xE9 or d[q - 2] == 0xEB): continue
                    if (d[o - 1] in PAD or d[o - 1] == 0xC3 or d[o - 3] == 0xC2) and d[o] not in PAD and looks(v): found[v] = 'immediate at %#x' % i.address
# 2. gaps
for (a, e), (b, _) in zip(iv, iv[1:]):
    s = sec(a)
    if not s or b - e < 2 or b - e > 0x4000 or sec(b) != s: continue
    o = off(e); end = off(b); p = o
    while p < end:
        while p < end and d[p] in PAD: p += 1
        v = p - s[2] + s[1]
        if p >= end: break
        if (p > o or d[p - 1] == 0xC3 or d[p - 3] == 0xC2) and v % 16 == 0 and looks(v): found.setdefault(v, 'gap')
        # next padding run
        q = p
        for i in md.disasm(d[p:end], v):
            q = i.address - s[1] + s[2] + i.size
            if i.mnemonic.startswith('ret') or i.mnemonic == 'jmp': break
        p = q if q > p else p + 1
if __name__ == '__main__':
    import collections
    print(len(found), collections.Counter(sec(v)[0] for v in found), collections.Counter(x.split()[0] for x in found.values()), file=sys.stderr)
    for v in sorted(found)[:40]: print(hex(v), sec(v)[0], found[v], file=sys.stderr)
    json.dump([{'start': '0x%08X' % v, 'note': found[v]} for v in sorted(found)], open('build/seeds_found.json', 'w'), indent=0)
