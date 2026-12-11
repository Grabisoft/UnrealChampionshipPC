"""Long matches in the background: plays, and reports a stuck pad report, crash, unresolved call, low fps.
   test_long.py seconds MAP [MAP ...]"""
import sys, time, re, random; sys.path.insert(0, 'tools')
from vpad import *
GT = {'DM': 'XGame.xDeathMatch', 'CTF': 'XGame.xCTFGame', 'BR': 'XGame.xBombingRun', 'DOM': 'XGame.xDoubleDom'}
src = (ROOT / 'build/antalus_page.bin').read_bytes(); secs = int(sys.argv[1]); ims = []
for mp in sys.argv[2:]:
    c = src[0x400:src.index(b'\0', 0x400)].decode().replace('DM-Antalus', mp).replace('XGame.xDeathMatch', GT[mp.split('-')[0]])
    b = bytearray(src); b[0x400:0x1000] = c.encode().ljust(0xC00, b'\0'); (ROOT / 'build/long_page.bin').write_bytes(b)
    g = Game(page='build/long_page.bin', RECOMP_UC_EVENTS=1, RECOMP_APU_HOLES=1, RECOMP_USB_IN_TRACE=1); time.sleep(28); t = time.time(); stale = None; pos = 0; k = 0; hist = []
    rnd = random.Random(mp); shot = 0; bad = 0
    while time.time() - t < secs and g.alive() and not stale:
        k = k % 60 + 1; hist.append(k * 16 + 8)
        g.set(ry=(k * 16 + 8) / 32767, ly=rnd.choice((1, 1, 1, -1)), lx=rnd.choice((0, 0, .8, -.8)), rx=rnd.uniform(-.9, .9)); time.sleep(.4)
        g.set(lx=0, rx=0)
        for _ in range(3): g.tap(rt=1.0, ms=120)
        if k % 4 == 0: g.tap(A)
        if k % 7 == 0: g.tap(lt=1.0, ms=200)
        if k % 11 == 0: g.tap(Y)
        with open(g.log, 'rb') as f: f.seek(pos); new = f.read(); pos += len(new)
        m = re.findall(r'report(?: [0-9A-F]{2}){16} ([0-9A-F]{2}) ([0-9A-F]{2}) \| raw', new.decode('latin-1'))
        if m and k > 8 and len(hist) > 12:
            v = int(m[-1][0], 16) | int(m[-1][1], 16) << 8
            bad = 0 if any(abs(v - h) <= 2 for h in hist[-8:]) else bad + 1
            if bad:                             # say what the game holds; three readings in a row make it stuck
                print(f'  {mp} {time.time() - t:.0f}s: game has {v}, sent {hist[-8:]}', flush=True)
                print('   ', [l[:190] for l in new.decode('latin-1').splitlines() if '[INP]' in l and 'report' in l][-1:], flush=True)
            if bad >= 3: stale = f'{time.time() - t:.0f}s'
        if time.time() - t > (shot + 1) * secs / 4: shot += 1; ims.append((f'{mp} {time.time() - t:.0f}s', g.image()))
    txt = g.text(); al = g.alive(); dur = time.time() - t; g.close()
    fps = [float(x) for x in re.findall(r'\(([\d.]+) fps\)', txt)][3:]
    holes = len(re.findall(r'\[HOLE\] silent', txt)); kills = len(re.findall(r'xPlayer\.BeginState[^\n]*state Dead', txt))
    print(f'{mp:18s} played {dur:.0f}s alive {al} stuck {stale} crash {txt.count("[CRASH]")} unresolved {sorted(set(re.findall(r"resolve VA (0x[0-9A-F]+)", txt)))} '
          f'deaths {kills} silences {holes} fps min {min(fps or [0]):.0f} mean {sum(fps) / max(1, len(fps)):.0f}', flush=True)
sheet(ims, 'build/long.png', cols=4, w=480)
