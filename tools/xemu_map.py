"""xemu_map.py out gametype_downs map_downs [views]: a map in xemu (Instant Action), then look around.
   Waits for the main menu by reading its highlighted row; Start is P in build/xemu/xemu.toml."""
import sys; sys.path.insert(0,'tools')
from xemu_ref import *
import numpy as np
out,gt,mp=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]); n=int(sys.argv[4]) if len(sys.argv)>4 else 16
x=Xemu(); ims=[]
try:
    def title():
        i=x.image()
        if not i: return False
        a=np.asarray(i.convert('RGB').resize((320,240))).astype(int); logo=a[36:120,60:260]; text=a[205:219,90:230]
        return ((logo[...,0]>190)&(logo[...,1]>60)&(logo[...,1]<150)&(logo[...,2]<70)).mean()>.01 and (text.min(2)>170).mean()>.08
    def menu():
        i=x.image()
        if not i: return False
        a=np.asarray(i.convert('RGB').resize((320,240))).astype(int)[4:14,80:240]
        return ((a[...,0]>120)&(a[...,1]>40)&(a[...,1]<120)&(a[...,2]<60)).mean()>.15
    def menu_row():
        """The main menu's highlighted row (0 SINGLE PLAYER .. 5 SETTINGS), or None if it is not on screen."""
        i=x.image()
        if not i: return None
        a=np.asarray(i.convert('RGB').resize((320,240))).astype(int)
        box=a[95:167,240:260]; bg=(np.abs(box-np.array([58,32,17])).max(2)<14).mean()
        hi=[y for y in range(95,167) if a[y,230,0]>95 and 55<a[y,230,1]<90 and a[y,230,2]<40]
        if bg<.45 or not hi: return None
        return int(round((np.mean(hi)-101)/12))
    t=time.time(); row=None
    while time.time()-t<240:
        row=menu_row()
        if row is not None: break
        x.key('start'); time.sleep(2.5)
    print('menu after %.0f s, row %s'%(time.time()-t,row),flush=True)
    for _ in range(8):
        row=menu_row()
        if row is None or row==2: break
        x.key('down' if row<2 else 'up'); time.sleep(.8)
    print('row',menu_row(),flush=True); ims.append(('main',x.image()))
    x.key('a'); time.sleep(3)
    for _ in range(6): x.key('up'); time.sleep(.5)
    for _ in range(gt): x.key('down'); time.sleep(.7)
    x.key('a'); time.sleep(3)
    for _ in range(12): x.key('up'); time.sleep(.4)
    for _ in range(mp): x.key('down'); time.sleep(.7)
    ims.append(('menu',x.image())); x.key('a'); time.sleep(30); x.key('rt'); time.sleep(1.5); x.key('rt'); time.sleep(1)
    for k in range(n):
        x.key('lr',500); time.sleep(.2)
        if k%2: x.key('fwd',900)
        if k%5==4: x.key('rt'); 
        time.sleep(.2); i=x.image(); i and (ims.append((str(k),i)), i.save(f'build/{out}_{k:02d}.png'))
finally: x.close()
sheet(ims,f'build/{out}.png',cols=5,w=384)
