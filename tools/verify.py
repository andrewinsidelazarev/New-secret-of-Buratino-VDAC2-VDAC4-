"""Regression test of Z80 code, input sources, scenario and FT812 scanline cost."""
from check import Machine, sym
import story
from pathlib import Path
import struct
import json

class Budget:
    def __init__(self):
        self.worst=0
        self.maxdl=0
        self.frames=0
        self.highest=[0]*768
    def measure(self,data,source):
        assert len(data)%4==0 and 0<len(data)<=3072
        words=struct.unpack('<'+'I'*(len(data)//4),data)
        assert words[-1]==0 and 0 not in words[:-1]
        # All geometry uses one bitmap handle. Charge four palette taps
        # per filtered pixel, including the first/last rows of the HUD.
        # Full width is charged even when the sprite crosses a viewport edge.
        delta=[0]*769
        def add(y,h,w,filtered=False):
            start=max(0,y)
            stop=min(768,y+h)
            if stop>start:
                clocks=(w+1)//2 if filtered else (w+7)//8
                delta[start]+=clocks
                delta[stop]-=clocks
        wh=hh=cell=bx=dy=tx=ty=0
        for word in words:
            op=word>>24
            if op==0x26:add(0,768,1024)
            elif op==0x29:wh=(word>>2)&3; hh=word&3
            elif op==0x08:
                assert not word&0xc0000
                filtered=bool(word&0x100000)
                w=wh*512+((word>>9)&511)
                h=hh*512+(word&511)
            elif op==0x01:addr=word&0x3fffff
            elif op==0x06:cell=word&127
            elif op==0x07:
                assert word>>19&31 in (14,15)
                stride=(word>>9)&1023
                rows=word&511
            elif op==0x15:sx=((word&0x1ffff)^65536)-65536
            elif op==0x16:bx=((word&0x1ffff)^65536)-65536
            elif op==0x17:tx=((word&0xffffff)^8388608)-8388608
            elif op==0x18:dy=((word&0x1ffff)^65536)-65536
            elif op==0x19:sy=((word&0x1ffff)^65536)-65536
            elif op==0x1a:ty=((word&0xffffff)^8388608)-8388608
            elif op==0x27:assert word&7==0
            elif op==0x1f:assert word&15==1
            elif word>>30==1:
                y=word&32767
                if y>=16384:y-=32768
                assert addr+(cell+1)*stride*rows<=sym['VideoPages']*16384
                assert not filtered
                if (stride,rows)==(256,192):
                    assert sx==sy==64 and bx==dy==0
                    assert 0<=tx<=65536-w*64 and 0<=ty<=49152-h*64
                elif bx or dy or tx or ty:
                    assert cell==0
                    if (stride,rows)==(56,72):
                        assert (sx,bx,tx,dy,sy,ty)==(-64,0,14304,0,64,0)
                    else:
                        assert (stride,rows,w,h)==(16,16,64,64)
                        assert abs(sx*sx+bx*bx-4096)<=92 and sx*dy+bx*sy==0
                        assert tx+round(31.5*(sx+bx))==ty+round(31.5*(dy+sy))==2048
                elif sx==sy==0:
                    assert stride==rows==1 and cell==0
                else:
                    assert stride*256==w*sx and rows*256==h*sy,(stride,w,sx,rows,h,sy,source)
                add(y,h,w,filtered)
            else:assert op in [0x00,0x02,0x04,0x2a],hex(word)
        cost=len(words)
        for y in range(768):
            cost+=delta[y]
            self.highest[y]=max(self.highest[y],cost)
            if cost>self.worst:
                self.worst=cost
                self.example=[source,y,len(words)]
        self.maxdl=max(self.maxdl,len(data))
        self.frames+=1
        assert self.worst<=1344,(self.example,self.worst)
    def report(self,m):
        # Bound all reachable scenes independently of the sweep, including every
        # visible star and every actor on its street, even beyond the viewport.
        actors=[[] for _ in range(32)]
        addr=sym['spawns']
        while m.m[addr]!=255:
            row=m.m[addr]
            actors[row].append(28 if m.m[addr+3] in (9,12,22,29) else 20)
            addr+=7
        star_cost={}
        for name,vertices,*_ in story.star_data():
            ys=[((word&32767)^16384)-16384 for word in vertices]
            peak=max(sum(y-31<=top<=y for top in ys) for y in range(768))
            star_cost[name]=(len(ys)+9,peak*4)
        worst_bound=0
        for row,kinds in enumerate(actors):
            assert len(kinds)<=6
            for zone in {story.zone(row,c) for c in range(64)}:
                sky={0:'Common',1:'Common',4:'Club',5:'Theater'}.get(zone)
                sky_dl,sky_pixels=star_cost.get(sky,(0,0))
                bg=zone not in (4,5) or (zone==5 and row<18)
                # Header + tint, background, tiles, NPCs, white, hero and DISPLAY.
                # Longest panel = font + colour + 4*30 glyphs + colour + 6 glyphs.
                panel=5+1+2*120+1+2*6
                base=6+sky_dl+16*bg+3+36*5+11*len(kinds)+2+32+1
                commands=base+panel
                assert commands*4<3072
                playfield=128+sky_pixels+256*bg+9*16+sum(kinds)+20+2*8
                # Below Y=512, backdrop and tiles are finished. HUD captions,
                # inventory and dialog panels are mutually exclusive.
                bottom=128+30*4+sum(kinds)+20+2*8
                hud=128+128+3*8+16+5*8+sum(kinds)+20+2*8
                worst_bound=max(worst_bound,commands+max(playfield,bottom),base+108+hud)
        assert worst_bound<=1344,(worst_bound,self.maxdl)
        stats=dict(limit=1344,screen=[1024,768],frames=self.frames,max_dl_bytes=self.maxdl,
                   max_scanline_cycles=self.worst,worst=self.example,conservative_bound=worst_bound)
        print(stats)
        Path('Build/budget.json').write_text(json.dumps({**stats,'cycles_by_line':self.highest},indent=2))

def input_test(m):
    for port,mask,result in [(0xdffe,1,1),(0xdffe,2,2),(0xfbfe,1,8),(0xfdfe,1,4),(0x7ffe,1,16),(0xbffe,1,16),(0xeffe,1,16),(0xfefe,1,32),(0xdffe,4,64)]:
        m.keys={port:255^mask}
        m.call('scan')
        assert m.val('held')==result,(hex(port),mask,m.val('held'),result)
    # An arrow key is Caps Shift + 5..8 in the matrix and must not run.
    for port,mask,result in [(0xf7fe,16,2),(0xeffe,16,4),(0xeffe,8,8),(0xeffe,4,1)]:
        m.keys={0xfefe:254,port:255^mask}
        m.call('scan')
        assert m.val('held')==result,('arrow',hex(port),mask,m.val('held'),result)
    for port,mask,result in [(0xfdfe,2,1),(0xbffe,2,2)]:
        m.keys={port:255^mask}
        m.call('scan')
        assert m.val('extraHeld')==result,(hex(port),mask,m.val('extraHeld'),result)
    m.keys={}
    for code,mask in [(0x75,8),(0x72,4),(0x6b,2),(0x74,1),(0x11,32),(0x5a,16),(0x29,16)]:
        for ps,expected in [([224,code],mask),([224,240,code],0)]:
            m.ps=ps
            m.call('scan')
            assert m.val('held')==expected
    for ps,expected in [([0x12],32),([240,0x12],0),
                        # NumLock arrows: fake Shift E0 12 around E0 74.
                        ([224,0x12,224,0x74],1),([224,240,0x74,224,240,0x12],0),
                        ([0x12,224,0x12,224,0x6b],34),([224,240,0x6b,240,0x12],0)]:
        m.ps=ps
        m.call('scan')
        assert m.val('held')==expected,('ps',ps,m.val('held'),expected)
    for code,mask in [(0x1b,1),(0x4b,2)]:
        for ps,expected in [([code],mask),([240,code],0)]:
            m.ps=ps
            m.call('scan')
            assert m.val('extraHeld')==expected
    for msk in [0,1,2,4,8,16,32,64,128,255,0]:
        m.joy=msk
        m.call('scan')
        assert m.val('held')==(msk if msk!=255 else 0)

def run_route(m,b,route_goals,label):
    from collections import deque
    g=story.links()
    pos=(31,18)
    flags={11}
    n=0
    for goal in route_goals:
        options=[(r,x) for r,x,req,gain,_,_ in story.events if gain==goal and flags.issuperset(req)]
        q=deque([pos]); seen={pos:[]}
        while q:
            u=q.popleft()
            if u in options:break
            for key,v in g[u].items():
                if v in seen or not story.gate_open((*u,key),flags.__contains__):continue
                seen[v]=seen[u]+[key]; q.append(v)
        else:raise ValueError((goal,pos,options,len(seen)))
        for key in seen[u]:
            m.set('immune',255)
            # Compute expected destination cell for this step.
            dst=g[(m.val('street'),m.val('column'))][key]
            for _ in range(36):
                m.step(key|32)
                st_now,col_now=m.val('street'),m.val('column')
                hy=int.from_bytes(m.m[sym['heroY']:sym['heroY']+2],'little',signed=True)
                if (st_now,col_now)==dst and hy==0 and m.val('direction')<4:
                    # Wait until near tile center for horizontal steps before potentially turning vertically.
                    if key in (1,2):
                        hx_frac=m.m[sym['heroX']]
                        if (key==1 and hx_frac>=116) or (key==2 and hx_frac<=140):
                            break
                    else:
                        break
            assert m.val('mode')==1 and (m.val('street'),m.val('column'))==dst,(goal,key,(m.val('street'),m.val('column')),dst,m.val('mode'))
            n+=1
            b.measure(m.render(),f'{label} {n}')
        assert (m.val('street'),m.val('column'))==u,(goal,(m.val('street'),m.val('column')),u)
        m.step(0)
        m.step(16)
        assert m.m[sym['flags']+goal]==1,(goal,u,m.val('mode'))
        if goal==18:assert m.val('coins')==3 and m.m[sym['flags']+46]==1
        if goal==23:assert m.val('coins')==2
        if goal==37:assert m.val('coins')==1
        if goal==12:assert m.val('coins')==0 and m.m[sym['flags']+46]==0
        if goal==55:assert m.val('track')==9
        if goal!=60:
            assert m.val('mode')==2
            p=0
            while m.val('mode')==2:
                b.measure(m.render(),f'{label} reward {goal} p{p}')
                m.step(0)
                m.step(16)
                p+=1
                assert p<=20,(goal,p)
            m.step(0)
        pos=u
        flags.add(goal)
        if goal==18:flags.add(46)
    return n

def walkthrough(m,b):
    b.measure(m.frame(),'title')
    b.measure(m.frame(128),'intro')
    assert m.val('mode')==2
    pages=0
    while m.val('mode')==2:
        m.frame()
        if m.val('introOption')==1:
            b.measure(m.frame(4),'intro choice')
            m.frame()
        b.measure(m.frame(16),f'intro p{pages}')
        pages+=1
        assert pages<=20
    assert pages==7 and m.val('mode')==1
    m.frame()
    m.frame(64)
    assert m.val('mode')==3
    b.measure(m.frame(1),'bag')
    m.frame(64)
    assert m.val('mode')==1
    m.frame()
    n=run_route(m,b,story.route,'route')
    assert m.val('mode')==4 and m.val('track')==6
    p=0
    while m.val('mode')==4:
        b.measure(m.render(),f'win p{p}')
        m.step(0)
        m.step(16)
        p+=1
        assert p<=20
    # Victory transitions to festive New Year celebration (mode 6) before returning to title.
    assert m.val('mode')==6 and m.m[sym['actors']+2]==0
    b.measure(m.render(),'newyear')
    m.step(0)
    m.step(16)
    assert m.val('mode')==0
    print('Route complete:',len(story.route),'events,',n,'steps',flush=True)
    # Full 40-event playthrough including candy (7), pit (47), cheburek (30), and Super Buratino skin (59).
    m.call('newGame')
    m.set('mode',1)
    m.set('held',0)
    full_route=list(story.route)
    full_route.insert(full_route.index(5)+1,7)
    full_route.insert(full_route.index(7)+1,47)
    full_route.insert(full_route.index(60),30)
    full_route.insert(full_route.index(60),59)
    n2=run_route(m,b,full_route,'full')
    assert m.m[sym['flags']+59]==1 and m.val('mode')==4 and m.val('track')==6
    while m.val('mode')==4:
        m.step(0); m.step(16)
    assert m.val('mode')==6
    b.measure(m.render(),'win super newyear')
    print('Optional+SuperSkin route complete:',len(full_route),'events,',n2,'steps',flush=True)

def gates_test(m):
    """Quest gates on the real checkGate (carry = the way is open): the two STOP
    barriers on street 7 stay shut until flag 52 (Pierrot's disk), the ladder on
    street 16, column 52, is walled up by flag 54."""
    def way(street,col,direction,flag,value):
        m.call('newGame')
        m.m[sym['flags']+flag]=value
        m.set('street',street); m.set('column',col); m.set('direction',direction)
        m.call('checkGate')
        return m.cpu.f & 1
    for col,d in ((17,1),(19,2),(23,1),(25,2)):
        assert (way(7,col,d,52,0),way(7,col,d,52,1))==(0,1),(col,d)
    assert (way(16,52,8,54,0),way(16,52,8,54,1))==(1,0)
    assert way(7,20,4,52,0)==1          # the ladder down between the signs is free
    assert (way(0,52,4,42,0),way(0,52,4,42,1))==(0,1)   # an older gate still works
    print('Quest gates: STOP on street 7 until flag 52, ladder on street 16 shut by flag 54',flush=True)

def hazards_test(m,b):
    def hit(street,col,actor_kind,set_flags=()):
        m.call('newGame')
        m.set('mode',1)
        for f in set_flags:m.m[sym['flags']+f]=1
        m.set('street',street)
        m.set('column',col)
        m.call('enterRow')
        m.set('immune',0)
        m.set('held',0)
        px=col*64+32
        m.m[sym['actors']:sym['actors']+8]=bytes([px&255,px>>8,actor_kind,1,px&255,px>>8,10,0])
        m.m[sym['actors']+10]=0
        m.call('patrol')
        return m.val('mode'),m.val('street'),m.val('column'),int.from_bytes(m.m[sym['message']:sym['message']+2],'little')
    assert hit(1,14,14,(26,))==(2,13,52,sym['textCourt'])
    assert hit(31,16,14,(17,))==(2,1,37,sym['textBan'])
    assert hit(31,16,14,(28,))==(4,31,16,sym['textClosing'])
    assert hit(16,40,12,(18,))==(4,16,40,sym['textLoss'])
    assert hit(16,40,12,(18,15))==(4,16,40,sym['textLossCash'])
    assert hit(28,15,9)==(2,29,25,sym['textAliceNo'])
    assert hit(28,15,9,(15,))==(2,28,15,sym['textRescue'])
    assert m.m[sym['flags']+54]==1
    assert hit(18,26,29)==(2,18,26,sym['textSpirit'])
    assert hit(5,20,22)==(2,4,24,sym['textAxe'])
    # Verify 2nd Duremar hit triggers textAxe2 (148 153) and 3rd skull hit triggers textDeath2 (146 151).
    m.set('street',5); m.set('column',20); m.call('enterRow'); m.set('mode',1); m.set('immune',0); m.set('held',0)
    px=20*64+32; m.m[sym['actors']:sym['actors']+8]=bytes([px&255,px>>8,22,1,px&255,px>>8,10,0]); m.m[sym['actors']+10]=0
    m.call('patrol')
    assert int.from_bytes(m.m[sym['message']:sym['message']+2],'little')==sym['textAxe2']
    m.set('street',25); m.set('column',20); m.call('enterRow'); m.set('mode',1); m.set('immune',0); m.set('held',0)
    # Ghost at phase 16 has sin64(16)=+64 -> actorY = 0 (at Buratino head level!), cos64(16)=sin64(32)=0 -> x = origX.
    m.m[sym['actors']:sym['actors']+8]=bytes([px&255,px>>8,18,16,px&255,px>>8,8,0]); m.m[sym['actors']+10]=0
    m.set('tick',1)
    m.call('patrol')
    assert int.from_bytes(m.m[sym['message']:sym['message']+2],'little')==sym['textDeath2']
    # Verify Ghost/Spider/Skeleton collision at ground level (phase 16 for ghost/spider, 0 for skel).
    m.call('newGame'); m.set('mode',1); m.set('street',25); m.set('column',20); m.call('enterRow'); m.set('immune',0); m.set('tick',1)
    m.m[sym['actors']:sym['actors']+8]=bytes([px&255,px>>8,18,16,px&255,px>>8,8,0]); m.m[sym['actors']+10]=0
    m.call('patrol')
    assert (m.val('mode'),m.val('street'),m.val('column'),int.from_bytes(m.m[sym['message']:sym['message']+2],'little'))==(2,8,21,sym['textDeath'])
    m.call('newGame'); m.set('mode',1); m.set('street',25); m.set('column',28); m.call('enterRow'); m.set('immune',0); m.set('tick',0)
    px28=28*64+32
    m.m[sym['actors']:sym['actors']+8]=bytes([px28&255,px28>>8,21,16,px28&255,px28>>8,6,0]); m.m[sym['actors']+10]=0
    m.call('patrol')
    assert (m.val('mode'),m.val('street'),m.val('column'),int.from_bytes(m.m[sym['message']:sym['message']+2],'little'))==(2,18,25,sym['textSpider'])
    m.call('newGame'); m.set('mode',1); m.set('street',27); m.set('column',22); m.call('enterRow'); m.set('immune',0); m.set('tick',0)
    px22=22*64+32
    m.m[sym['actors']:sym['actors']+8]=bytes([px22&255,px22>>8,27,0,px22&255,px22>>8,6,0]); m.m[sym['actors']+10]=0
    m.call('patrol')
    assert (m.val('mode'),m.val('street'),m.val('column'),int.from_bytes(m.m[sym['message']:sym['message']+2],'little'))==(2,8,21,sym['textSkel'])
    # Verify real 6-actor enterRow loads ALL spawns on streets 24, 25 (incl. Spider 21), and 27 (incl. Skeleton 27).
    def loaded_kinds(st):
        m.set('street',st); m.call('enterRow')
        kinds=[]
        for i in range(6):
            k=m.m[sym['actors']+i*8+2]
            if not k:break
            kinds.append(k)
        return kinds
    assert len(loaded_kinds(24))==4
    assert 21 in loaded_kinds(25) and len(loaded_kinds(25))==5
    assert 27 in loaded_kinds(27) and len(loaded_kinds(27))==5
    # Verify active selected-item interactions (62, 107, 80, 104, 105, 83, 78, 82).
    for it,st,col,fl,lbl in [
        (11,13,52,(26,17),'itemSpotMsg0'),
        (11,2,12,(),'itemSpotMsg1'),
        (20,0,52,(),'itemSpotMsg2'),
        (29,18,54,(),'itemSpotMsg3'),
        (23,23,55,(),'itemSpotMsg4'),
        (11,1,57,(),'itemTileMsg0'),
        (12,1,57,(),'itemTileMsg2'),
        (20,1,57,(),'itemTileMsg4'),
    ]:
        m.call('newGame'); m.set('mode',1)
        for f in fl:m.m[sym['flags']+f]=1
        m.set('item',it); m.set('street',st); m.set('column',col); m.call('enterRow')
        m.set('held',0); m.step(16)
        assert m.val('mode')==2 and int.from_bytes(m.m[sym['message']:sym['message']+2],'little')==sym[lbl],(lbl,it,st,col)
    # A one-poll tap moves on the same refresh together with its HUD arrow,
    # then fades through the ZX colours without a second movement.
    m.call('newGame'); m.set('mode',1)
    m.step(2)
    assert m.m[sym['controlState']+3]==25 and m.val('direction')==2
    b.measure(m.render(),'HUD left')
    for level in reversed(range(25)):
        m.step(0)
        assert m.m[sym['controlState']+3]==level and m.val('direction')==0
    assert m.m[sym['controlState']+3]==0
    # Title -> About (track 8, 2-page Copper Feet credits) -> Title, and prologue skip via Esc/I.
    m.call('gameInit')
    m.step(0)
    m.step(64)
    assert m.val('mode')==5 and m.val('track')==8
    b.measure(m.render(),'about p0')
    m.step(0)
    m.step(16)
    assert m.val('mode')==5
    b.measure(m.render(),'about p1')
    m.step(0)
    m.step(16)
    assert m.val('mode')==0
    m.step(0)
    m.step(16)
    assert m.val('mode')==2
    m.step(0)
    m.step(64)
    assert m.val('mode')==1
    # Tile-based inspect: Papa Carlo's nailed log (plays barrel organ track 8), fly agaric, purple mushroom.
    for st,col,lbl,exp_tr in [(1,0,'tileMsg28',8),(6,49,'tileMsg212',None),(26,5,'tileMsg251',None)]:
        m.set('street',st); m.set('column',col); m.call('enterRow')
        m.set('mode',1); m.set('held',0); m.step(16)
        assert m.val('mode')==2 and int.from_bytes(m.m[sym['message']:sym['message']+2],'little')==sym[lbl]
        if exp_tr is not None:assert m.val('track')==exp_tr
    # Dark zone 3 dims tiles until night-vision glasses (flag 22) are obtained; test super skin + HUD coins.
    m.set('street',27); m.set('column',30); m.call('enterRow'); m.set('mode',1)
    m.m[sym['flags']+22]=0
    dl_dark=m.render()
    b.measure(dl_dark,'dungeon dark')
    assert (0x2a000600).to_bytes(4,'little') in dl_dark
    m.m[sym['flags']+22]=1
    m.m[sym['flags']+59]=1
    m.set('coins',3)
    m.set('facing',2)
    m.call('setIdle')
    assert m.val('pose')==1
    dl_lit=m.render()
    b.measure(dl_lit,'dungeon lit+super+hud')
    assert (0x2a000600).to_bytes(4,'little') not in dl_lit
    # Verify Quick Save (S), Quick Load (L) from gameplay, bad ending, and title screen.
    m.set('hasSave',0)
    m.call('newGame'); m.set('mode',1); m.set('held',0)
    m.set('extraPressed',2); m.call('update'); m.set('extraPressed',0)
    assert m.val('mode')==2 and int.from_bytes(m.m[sym['message']:sym['message']+2],'little')==sym['msgNoSave']
    m.set('mode',1); m.set('street',8); m.set('column',21); m.call('enterRow')
    m.m[sym['flags']+22]=1; m.set('coins',2)
    m.set('extraPressed',1); m.call('update'); m.set('extraPressed',0)
    assert m.val('hasSave')==2 and m.val('mode')==2 and int.from_bytes(m.m[sym['message']:sym['message']+2],'little')==sym['msgSaved']
    # Trigger Karabas bad ending and recover via L!
    assert hit(16,40,12,(18,))==(4,16,40,sym['textLoss'])
    m.set('extraPressed',2); m.call('update'); m.set('extraPressed',0)
    assert m.val('mode')==2 and m.val('street')==8 and m.val('column')==21 and m.m[sym['flags']+22]==1 and m.val('coins')==2
    # Title screen with hasSave==1 renders TitleSave hint and L loads directly.
    m.call('gameInit')
    b.measure(m.render(),'title with save')
    m.set('extraPressed',2); m.call('update'); m.set('extraPressed',0)
    assert m.val('mode')==2 and m.val('street')==8 and m.val('column')==21
    # Verify PAGE3 dialog reads never corrupt 6-channel TurboSound (2xAY) delta-mask playback.
    m.call('newGame')
    m.set('lastTrack',255)
    m.ay.clear(); m.ay1.clear()
    for _ in range(40):
        b.measure(m.frame(),'music+dialog')
    ptr=int.from_bytes(m.m[sym['musicPtr']:sym['musicPtr']+2],'little')-0xc000
    assert ptr>=16 and m.val('musicPage')==sym["MusicBase"]+2*m.val('track'),(ptr,hex(m.val('musicPage')),m.val('track'))
    assert any(r in m.ay and m.ay[r]>0 for r in (8,9,10)),m.ay
    assert 7 in m.ay1 and any(r in m.ay1 for r in (0,2,8,9)),m.ay1
    print('Hazards, save/load, features, and TurboSound 2xAY/dialog bank switching OK',flush=True)

def sweep(m,b):
    m.call('newGame')
    m.set('mode',1)
    for r in range(32):
        m.set('street',r)
        m.call('enterRow')
        for x in range(64):
            m.set('column',x)
            m.set('tick',16*(x%2))
            m.call('atCell')
            b.measure(m.render(),f'street {r}, column {x}')
    # Stack all six CPU actors on-screen while displaying every page of every text.
    m.set('street',1)
    m.set('column',11)
    m.call('enterRow')
    m.m[sym['actors']:sym['actors']+48]=bytes([192,2,14,1,192,2,10,0])*6
    for name,value in sym.items():
        if name.startswith(('msg','good','need','text','tileMsg','itemSpotMsg','itemTileMsg')):
            m.m[sym['message']:sym['message']+2]=value.to_bytes(2,'little')
            m.set('mode',2)
            p=0
            while m.val('mode')==2:
                b.measure(m.render(),f'{name} p{p}')
                m.set('held',0)
                m.step(4 if m.val('introOption')==1 else 16)
                p+=1
                assert p<=20,(name,p)
    m.set('mode',3)
    for k in story.items:
        m.set('item',k)
        b.measure(m.render(),'item '+str(k))
    m.set('mode',1)
    m.m[sym['flags']+22]=1
    m.set('coins',3)
    b.measure(m.render(),'max actors and action')
if __name__=='__main__':
    m=Machine()
    input_test(m)
    gates_test(Machine())       # its own machine: walkthrough starts from the title
    b=Budget()
    walkthrough(m,b)
    hazards_test(m,b)
    sweep(m,b)
    from check import localized_scenes
    en=Machine()
    for name,data in localized_scenes(en):b.measure(data,name)
    assert en.val('language')==1
    sweep(en,b)
    b.report(m)
