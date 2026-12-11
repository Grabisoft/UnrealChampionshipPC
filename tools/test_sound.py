"""test_sound.py seconds MAP...: plays in the background and records what the speakers get (build/snd_<map>.wav, .log).
   Then tools/sound_edges.py tells whether jumps pile up at block borders (a fault of the mixer)."""
import sys,time,random; sys.path.insert(0,'tools')
from vpad import *
src=(ROOT/'build/antalus_page.bin').read_bytes(); GT={'DM':'XGame.xDeathMatch','CTF':'XGame.xCTFGame','BR':'XGame.xBombingRun','DOM':'XGame.xDoubleDom'}
secs=int(sys.argv[1])
for mp in sys.argv[2:]:
    c=src[0x400:src.index(b'\0',0x400)].decode().replace('DM-Antalus',mp).replace('XGame.xDeathMatch',GT[mp.split('-')[0]])
    b=bytearray(src); b[0x400:0x1000]=c.encode().ljust(0xC00,b'\0'); (ROOT/'build/rec_page.bin').write_bytes(b)
    w=(ROOT/f'build/snd_{mp}.wav').resolve(); g=Game(page='build/rec_page.bin',RECOMP_AUDIO_WAV=str(w),RECOMP_APU_HOLES=1,RECOMP_APU_CLICKS=1); time.sleep(20); t=time.time(); r=random.Random(5); k=0
    while time.time()-t<secs and g.alive():
        k+=1; g.set(ly=r.choice((1,1,1,-1)),lx=r.choice((0,0,.8,-.8)),rx=r.uniform(-.9,.9)); time.sleep(.4); g.set(lx=0,rx=0)
        for _ in range(3): g.tap(rt=1.0,ms=120)
        if k%4==0: g.tap(A)
        if k%7==0: g.tap(lt=1.0,ms=200)
        if k%11==0: g.tap(Y)
    al=g.alive(); txt=g.text(); g.close(); (ROOT/f'build/snd_{mp}.log').write_text(txt,encoding='utf-8'); print(mp,'alive',al,w.stat().st_size//192000,'s',flush=True)
