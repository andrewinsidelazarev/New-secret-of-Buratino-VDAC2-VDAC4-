"""Bake Unity legacy transform keys into display-list fragments indexed by Z80 coordinates."""
import json
import math
from pathlib import Path
from PIL import ImageOps

clips=json.loads(Path('assets/animations/curves.json').read_text())

def sample(clip,path,channel,t):
    keys=clips[clip][path][channel]
    t%=keys[-1][0]
    for a,b in zip(keys,keys[1:]):
        if t<=b[0]:
            dt=b[0]-a[0]
            x=(t-a[0])/dt
            f=x*x*(3-2*x)
            return tuple(p+(q-p)*f+dt*x*(1-x)*((1-x)*m-x*n)
                         for p,q,m,n in zip(a[1],b[1],a[3],b[2]))
    raise ValueError(t)

def bake(hero,legs,cell,alloc,words,size,quant):
    # UpdateUnit sets the body texture from X before UpdatePositionAndDirection.
    # UpdateVisualization then evaluates the clip at X, -X or 4*Y.
    Path('Build/body.bin').write_bytes(bytes(int((x/256*1.7769999504089355)%3)
                                           for x in range(64*256)))
    bodies=bytearray()
    pages=bytearray()
    def vertex(cx,cy,width):
        x=round(cx*2)-width
        y=round(cy*2)-width
        return words(0x40000000 | ((x&32767)<<15) | (y&32767))
    def transform(flip,angle):
        # Inverse mapping from the 64x64 physical quad to the original
        # 16x16 leg. Rotate around its centre, mirroring in screen space.
        c=round(64*math.cos(math.radians(angle)))
        s=round(64*math.sin(math.radians(angle)))
        a,b,d,e=(-c if flip else c),-s,(-s if flip else s),c
        tx,ty=2048-round(31.5*(a+b)),2048-round(31.5*(d+e))
        return words(0x15000000|(a&0x1ffff),0x16000000|(b&0x1ffff),
                     0x17000000|(tx&0xffffff),0x18000000|(d&0x1ffff),
                     0x19000000|(e&0x1ffff),0x1a000000|(ty&0xffffff))

    textures=bytearray()
    for n in range(16):
        leg=quant(cell(legs,n,32),n>=8)
        desc=alloc(leg)
        assert desc[-8:]==words(0x15000040,0x19000040)
        textures.extend(desc[:8])

    for skin in (0,1):
        for n in (0,-1,1,2,3,-2,-3,-4,4,5,6,7):
            pic=quant(cell(hero,36*skin+(n if n>=0 else -n-1),80),skin)
            bodies.extend(alloc(ImageOps.mirror(pic) if n<0 else pic))

        def record(page,i):
            left=page>=7 or (page==0 and i==1)
            y=0
            lift=0
            parts=[]
            if page==0:
                parts=[(0,-.125,-.3,True,0),(0,.125,-.3,False,0)]
            elif page<3:
                y=(i-256 if i>128 or (page==1 and i==128) else i)/256
                clip='bur_up' if page==1 else 'bur_down'
                for side in ('L','R'):
                    x0,y0,_=sample(clip,'Legs Root/buhero_leg_'+side,'position',4*y)
                    parts.append((2+page,x0,y0,side=='R',0))
            else:
                # The animation component advances one 30 Hz sample after
                # UpdateVisualization sets the walk time, in both directions.
                t=(page-3+i/256)*(-1 if left else 1)+1/30
                lift=sample('bur_right','body','position',t)[1]
                for n,path in [(2,'buhero_leg_behind'),(1,'buhero_leg')]:
                    path='Legs Root/'+path
                    x0,y0,_=sample('bur_right',path,'position',t)
                    _,_,z,w=sample('bur_right',path,'rotation',t)
                    angle=math.degrees(2*math.atan2(z,w))
                    parts.append((n,x0+.05,y0,False,angle))
            data=b''
            for n,x0,y0,flip,angle in parts:
                data+=bytes([n+skin*8])+transform(flip^left,angle)
                data+=vertex(256+(-64 if left else 64)*x0,192-64*(y+y0),32)
            data+=bytes(2)+vertex(256,192-64*(y+lift),80)
            assert len(data)==64
            return data
        for page in range(11):
            for i in range(256):
                pages.extend(record(page,i) if page or i<=1 else bytes(64))
    Path('Build/motion.bin').write_bytes(pages)
    return bytes(bodies),bytes(textures)

