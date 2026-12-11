"""Boot maps one after another in the background and tile a few views of each.
   test_maps.py out.png MAP [MAP ...]      e.g. DM-Antalus CTF-Chrome"""
import sys, time, re
sys.path.insert(0, 'tools')
from vpad import *
GT = {'DM': 'XGame.xDeathMatch', 'CTF': 'XGame.xCTFGame', 'BR': 'XGame.xBombingRun', 'DOM': 'XGame.xDoubleDom', 'TUT': 'XGame.xDeathMatch'}
src = (ROOT / 'build/antalus_page.bin').read_bytes(); rows = []
for mp in sys.argv[2:]:
    cmd = src[0x400:src.index(b'\0', 0x400)].decode()
    cmd = cmd.replace('DM-Antalus', mp).replace('XGame.xDeathMatch', GT.get(mp.split('-')[0].upper(), GT['DM']))
    page = bytearray(src); page[0x400:0x1000] = cmd.encode().ljust(0xC00, b'\0'); pf = ROOT / 'build/map_page.bin'; pf.write_bytes(page)
    g = Game(page='build/map_page.bin'); t = time.time(); ims = []
    while g.alive() and time.time() - t < 70 and 'frame' not in locals().get('_x', ''):
        time.sleep(1)
        if time.time() - t > 24: break
    ims.append((mp, g.image() if g.alive() else None))
    for _ in range(3): g.tap(rt=1.0); time.sleep(1.2)
    for k in range(4):
        g.set(rx=0.8, ly=0.6); time.sleep(0.7); g.rest(); time.sleep(0.3)
        g.tap(rt=1.0); ims.append((f'{mp} {k}', g.image() if g.alive() else None))
    txt = g.text(); alive = g.alive(); g.close()
    cr = len(re.findall(r'\[CRASH\]', txt)); ic = sorted(set(re.findall(r'Failed to resolve VA (0x\w+)', txt)))
    un = sorted(set(re.findall(r'\[UNIMPL\][^\n]*`(\w+)` at (0x\w+)', txt)) - {('cli', '0x003A9DDB'), ('sti', '0x003A9DEC')})
    fps = re.findall(r'\(([\d.]+) fps\)', txt)
    print(f'{mp:22s} alive {alive} crash {cr} icall {ic} unimpl {un} fps {fps[-1:]} ', flush=True)
    rows += [(n, i) if i else (n + ' DEAD', ims[0][1]) for n, i in ims]

sheet(rows, sys.argv[1], cols=5, w=400)
