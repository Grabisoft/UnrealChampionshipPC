"""Fight until the guest's pad report goes stale. Usage: freeze.py seconds [ENV=V ...]"""
import sys,time,re; sys.path.insert(0,'tools')
from vpad import *
secs=int(sys.argv[1]); env=dict(a.split('=',1) for a in sys.argv[2:])
env.setdefault('RECOMP_UC_EVENTS','1')
g=Game(page='build/antalus_page.bin',**env); time.sleep(30)
for _ in range(3): g.tap(rt=1.0); time.sleep(1)
t=time.time(); k=0; pos=0; hist=[]; frozen=None
pat=re.compile(r'report((?: [0-9A-F]{2}){18}) \| raw((?: [0-9A-F]{2}){20})')
while time.time()-t<secs and g.alive():
    k=(k+1)%60; mark=(k*16+8)/32767; g.set(ry=mark,ly=1.0,rx=0.5 if k%9 else -0.6); hist.append((time.time(),k)); time.sleep(0.35); g.set(ly=0,rx=0)
    for _ in range(3): g.tap(rt=1.0,ms=120)
    if k%5==0: g.tap(lt=1.0,ms=200)
    with open(g.log,'rb') as f: f.seek(pos); new=f.read(); pos+=len(new)
    m=pat.findall(new.decode('latin-1'))
    if m:
        got=[int(x[-5:-3],16)|int(x[-2:],16)<<8 for x in m[-1]]
        recent={h[1]*16+8 for h in hist[-6:]}
        ok=[any(abs(v-r)<=2 for r in recent) for v in got]
        if not ok[0] and k>4:
            print(f'STALE at {time.time()-t:.0f}s guest={got} recent={sorted(recent)} raw_ok={ok[1]}'); frozen=True; break
if not frozen: print('no freeze in',secs,'alive',g.alive())
time.sleep(1.5); g.shot('frozen'); g.close()
