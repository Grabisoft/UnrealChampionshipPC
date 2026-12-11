import sys,time; sys.path.insert(0,'tools')
from lan2 import *
def row(g,n=7):
    i=g.image().convert('RGB'); w,h=i.size; v=[]
    for k in range(n):
        y=int(h*(98+12.4*k)/247); s=[i.getpixel((int(w*(123+j)/330),y+d)) for j in (0,2,4,130,134,138) for d in (-2,0,2)]
        v.append(sum(r-b for r,_,b in s))
    return v.index(max(v)), v
def main_menu(g,ims):
    for _ in range(6):
        g.tap(START,ms=260); time.sleep(1.6)
        i=g.image(); p=i.getpixel((int(i.width*.5),int(i.height*22/247)))     # the header bar
        if p[0]>p[2]+15: break
    time.sleep(1)
def goto(g,want):
    for _ in range(14):
        k,_v=row(g)
        if k==want: return True
        g.tap(DOWN if k<want else UP,ms=200); time.sleep(.8)
    return False
if __name__=='__main__':
    g=pair(sys.argv[1],broadcast=len(sys.argv)>3); ims=[]
    try:
        time.sleep(18)
        for n in 'AB': main_menu(g[n],ims); print(n,'system link row',goto(g[n],1)); ims.append((n+' menu',g[n].image()))
        steps(g,sys.argv[2],ims)
    finally:
        for x in g.values(): x.close()
    sheet(ims[-36:],'build/lan.png',cols=6,w=330)
