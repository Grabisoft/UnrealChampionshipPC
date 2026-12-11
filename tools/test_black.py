"""Walk every map in the background looking for black textures.
   test_black.py outdir MAP...: 14 views per map; prints the share of pure black, saves the worst views."""
import sys, time, random; sys.path.insert(0, 'tools')
from vpad import *
import numpy as np
GT = {'DM': 'XGame.xDeathMatch', 'CTF': 'XGame.xCTFGame', 'BR': 'XGame.xBombingRun', 'DOM': 'XGame.xDoubleDom', 'TUT': 'XGame.xDeathMatch'}
src = (ROOT / 'build/antalus_page.bin').read_bytes(); out = ROOT / sys.argv[1]; out.mkdir(parents=True, exist_ok=True)


def black(im):
    """Share of the world area (no HUD, no weapon) that is black, by pixels and by whole 16x16 blocks.
    The game's gamma ramp puts black at 13, so that is what black measures on screen."""
    a = np.asarray(im.convert('RGB')).max(2); h, w = a.shape; a = a[h // 8:h * 3 // 4, w // 20:w * 19 // 20]
    b = a <= 14; H, W = b.shape; g = b[:H // 16 * 16, :W // 16 * 16].reshape(H // 16, 16, W // 16, 16).all((1, 3))
    return b.mean(), g.mean()


for mp in sys.argv[2:]:
    c = src[0x400:src.index(b'\0', 0x400)].decode().replace('DM-Antalus', mp).replace('XGame.xDeathMatch', GT.get(mp.split('-')[0].upper(), GT['DM']))
    b = bytearray(src); b[0x400:0x1000] = c.encode().ljust(0xC00, b'\0'); (ROOT / 'build/black_page.bin').write_bytes(b)
    g = Game(page='build/black_page.bin'); t = time.time(); r = random.Random(3); views = []
    while time.time() - t < 24 and g.alive(): time.sleep(1)
    for _ in range(3): g.tap(rt=1.0); time.sleep(1.0)
    for k in range(14):
        g.set(rx=.75, ly=.9 if k % 2 else 0); time.sleep(.55); g.set(rx=0, ry=r.choice((0, 0, -.5, .4)), ly=1); time.sleep(.7); g.rest(); time.sleep(.25)
        if k % 4 == 3: g.tap(A)
        im = g.image() if g.alive() else None
        if im: im.save(out / f'{mp}_{k:02d}.jpg', quality=90); views.append((im, *black(im)))
    al = g.alive(); g.close()
    views.sort(key=lambda v: -v[2])
    print(f'{mp:20s} alive {al} views {len(views)} black mean {100 * sum(v[1] for v in views) / max(1, len(views)):.1f}% worst blocks {[round(100 * v[2]) for v in views[:5]]}', flush=True)
    if views: sheet([(f'{mp} {100 * v[2]:.0f}%', v[0]) for v in views[:4] + views[-2:]], str(out / f'{mp}.png'), cols=3, w=480)
