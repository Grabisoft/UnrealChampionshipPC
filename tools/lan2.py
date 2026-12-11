"""Two instances on this PC, joined over 127.0.0.1, each with its own hard disk,
MAC and virtual pad. lan2.py <dir with lanA, lanB> then steps "A:start A:w2 B:a ..." ."""
import sys, time; sys.path.insert(0, 'tools')
from vpad import *
BT = dict(a=A, b=B, x=X, y=Y, start=START, back=BACK, up=UP, down=DOWN, left=LEFT, right=RIGHT)
def pair(base, broadcast=False, **extra):
    """broadcast: no peer list, they must find each other as two PCs on a LAN do."""
    out = {}
    import glob, os
    for f in glob.glob('test_log_[AB]*.txt'): os.remove(f)
    for n, port, peer, mac in (('A', 30751, 30752, '00:50:F2:0A:0A:01'), ('B', 30752, 30751, '00:50:F2:0B:0B:02')):
        d = f'{base}/lan{n}'
        out[n] = Game(name=n, RECOMP_SKIP_INTRO=1, RECOMP_UC_EVENTS=1, RECOMP_NET=1, **({} if broadcast else dict(RECOMP_NET_PORT=port, RECOMP_NET_PEERS=f'127.0.0.1:{peer}')),
                      RECOMP_NET_TAILSCALE=0, RECOMP_XBOX_MAC=mac, RECOMP_LOCALAPPDATA=d, LOCALAPPDATA=d, **extra)
        time.sleep(1)
    return out
def presses(game):
    import glob, re
    base = str(game.log)[:-4]
    return sum(len(re.findall(r'\[KEY\][^\n]* action 1 [^\n]*Console', open(f, errors='replace').read())) for f in glob.glob(base + '*.txt'))
def steps(g, text, ims):
    for s in text.split():
        who, act = s.split(':', 1)
        for n in who:
            if act[0] == 'w': continue
            for _ in range(4):                  # two covered windows stall at times: retry a press the game missed
                seen = presses(g[n])
                g[n].tap(rt=1.0, ms=260) if act == 'fire' else g[n].tap(BT[act], ms=260)
                time.sleep(0.15)
                if presses(g[n]) > seen: break
        time.sleep(float(act[1:]) if act[0] == 'w' else 1.1)
        for n in who: ims.append((f'{n} {act}', g[n].image()))
if __name__ == '__main__':
    g = pair(sys.argv[1]); ims = []
    try: steps(g, sys.argv[2], ims)
    finally:
        for x in g.values(): x.close()
    sheet(ims[-30:], 'build/lan.png', cols=6, w=330)
