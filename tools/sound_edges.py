"""edge.py wav...: are jumps more common at block borders? ratio 1.0 = no"""
import sys,numpy as np
for p in sys.argv[1:]:
    d=open(p,'rb').read(); i=d.find(b'data')+8; x=np.frombuffer(d[i:i+(len(d)-i)//4*4],np.int16).reshape(-1,2).astype(float)
    for ch in (0,1):
        y=x[:,ch]; j=np.abs(y[2:-1]-2*y[1:-2]+y[:-3]); k=np.abs(y[3:]-3*y[2:-1]+3*y[1:-2]-y[:-3]); pos=np.arange(len(k))+2
        loc=np.convolve(k,np.ones(64)/64,'same')+3; big=np.flatnonzero((k>8*loc)&(k>400)); o=[]
        for M in (32,256): 
            h=np.bincount(pos[big]%M,minlength=M); o.append(f'mod{M}: n={len(big)} top phases {[(int(a),int(h[a])) for a in np.argsort(-h)[:4]]} mean {h.mean():.1f}')
        print(p.split("_")[-1],ch,' | '.join(o))
