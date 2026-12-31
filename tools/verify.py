"""Regression test of Z80 code, input sources, scenario and FT812 scanline cost."""
from check import Machine, sym, star_ramdl, frame_ramdl
from slot_reference import flatten
import story
import logic
import route
from pathlib import Path
import os, struct
import json
import copy
import itertools

class Budget:
    def __init__(self):
        self.worst=0
        self.maxdl=0
        self.frames=0
        self.highest=[0]*768
    def measure(self,data,source,ramdl=None):
        """ramdl — образ RAM_DL (8 КБ): по нему идут CALL и JUMP списка
        (хвост со звёздами финала, finale.star_plan). Без него — хвост,
        собранный tools/finale.py (список собран без главного цикла)."""
        assert len(data)%4==0 and 0<len(data)<=3072
        words=struct.unpack('<'+'I'*(len(data)//4),data)
        assert words[-1]==0 and 0 not in words[:-1],(source,words.index(0),len(words))
        if any(w>>24 in (0x1d,0x1e) for w in words):
            words=flatten(words,struct.unpack('<2048I',ramdl or star_ramdl()))
        saved=[]                        # SAVE_CONTEXT
        # All geometry uses one bitmap handle. Charge four palette taps
        # per filtered pixel, including the first/last rows of the HUD.
        # Full width is charged even when the sprite crosses a viewport edge.
        delta=[0]*769
        parts=[]
        def add(y,h,w,filtered=False):
            start=max(0,y)
            stop=min(768,y+h)
            if stop>start:
                clocks=(w+1)//2 if filtered else (w+7)//8
                delta[start]+=clocks
                delta[stop]-=clocks
                parts.append((start,stop,clocks,addr))
        cell=bx=dy=tx=ty=0
        # Параметры картинки (BITMAP_SOURCE, _LAYOUT, _LAYOUT_H, _SIZE,
        # _SIZE_H) FT812 хранит между списками, новый список их не
        # сбрасывает: каждый обязан задать их сам до первой картинки. None —
        # «ещё не задано»: с ним расчёт ниже упадёт, а не примет молча 0,
        # как раньше. Из-за такого молчаливого нуля проверка и не замечала,
        # что игра не задаёт BITMAP_LAYOUT_H (src/render.asm, «Что FT812
        # помнит между списками»).
        wh=hh=addr=layout_h=None
        sx=sy=256                       # BITMAP_TRANSFORM_A, _E после сброса
        trx=try_=0                     # VERTEX_TRANSLATE_X/Y, 1/16 точки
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
            elif op==0x28:layout_h=word&15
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
            elif op==0x2b:trx=((word&0x1ffff)^65536)-65536
            elif op==0x2c:try_=((word&0x1ffff)^65536)-65536
            elif op==0x22:saved.append((sx,sy,bx,dy,tx,ty,cell,trx,try_))
            elif op==0x23:sx,sy,bx,dy,tx,ty,cell,trx,try_=saved.pop()
            elif op in (0x1d,0x1e,0x24):pass   # CALL, JUMP, RETURN: flatten
            elif word>>30 in (1,2):
                state_cell=cell
                if word>>30==1:
                    y=word&32767
                    if y>=16384:y-=32768
                else:
                    # VERTEX2II: буквы текста (lines), ручка 0, своя ячейка
                    # (состояние CELL она не меняет).
                    assert (word>>7)&31==0
                    y=(word>>12)&511
                    cell=word&127
                assert trx%16==0 and try_%16==0
                assert layout_h==0,'BITMAP_LAYOUT_H не задан в списке'
                y+=try_//16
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
                    # Масштабированная картинка рисуется целиком или своей
                    # частью от угла (полосы шашечек рамки окна).
                    assert 0<w*sx<=stride*256 and 0<h*sy<=rows*256,(stride,w,sx,rows,h,sy,source)
                add(y,h,w,filtered)
                cell=state_cell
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
        if self.worst>1344 and os.environ.get('BUDGET_DEBUG'):
            y=self.example[1]
            for start,stop,clocks,a in parts:
                if start<=y<stop:
                    print('  part',hex(a),clocks,start,stop)
            from collections import Counter
            print('  ops',sorted(Counter(w>>24 if w>>30==0 else 0x40 for w in words).items()))
            Path('E:/zx/cache/tmp/buratino/winshot/over.dl').write_bytes(data)
        assert self.worst<=1344,(self.example,self.worst)
    def report(self,m):
        # Bound every reachable scene independently of the sweep: every visible
        # star and every actor that can be on screen at any hero column (render
        # culls actors outside -72..583 of the screen), for every item state.
        star_cost={}
        for name,vertices,*_ in story.star_data():
            ys=[((word&32767)^16384)-16384 for word in vertices]
            peak=max(sum(y-31<=top<=y for top in ys) for y in range(768))
            star_cost[name]=(len(ys)+9,peak*4)
        worst_bound=0
        visible=max_visible()
        for row in range(32):
            for col in range(64):
                kinds=[28 if k in (9,12,22,29) else 20 for k in visible[row,col]]
                assert len(kinds)<=ACTOR_SLOTS
                zone=story.zone(row,col)
                sky={0:'Common',1:'Common',4:'Club',5:'Theater'}.get(zone)
                sky_dl,sky_pixels=star_cost.get(sky,(0,0))
                bg=zone not in (4,5) or (zone==5 and row<18)
                # Header + tint, background, tiles, NPCs, white, hero and DISPLAY.
                # Longest panel = font + colour + 4*30 glyphs + colour + 6 glyphs.
                panel=5+1+2*120+1+2*6
                # Hero between actor layers: base palette and white.
                base=6+sky_dl+16*bg+3+36*5+11*len(kinds)+4+32+1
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

ACTOR_SLOTS=10
ACTOR_SIZE=12
TRAP_POOLS={21:3,27:3,20:4}
DUREMAR_ITEMS=(28,43,44,10,9,23)

def cond_ok(test,state,street):
    # Mirror of testCond (actors.asm): bit 0 of an item = in the bag (I),
    # bit 1 = used (U); test 7 is the Duremar chain.
    if test==7:
        f=lambda n:state.get(n,0)!=0
        if f(28):return False
        if f(43):return True
        if f(44):return street&1==1
        if f(10):return street&1==0
        if street==9:return True
        if f(9):return street&3==2
        if f(23):return street&3==0
        return False
    return {0:True,1:state!=0,2:state&1!=0,3:state&2!=0,4:state==0,5:state&1==0,6:state&2==0}[test]

def street_actors(street,state):
    # Records enterRow loads for this item state (Python model of the scan).
    out=[]
    for r in story.spawn_records():
        if r[0]!=street:continue
        ok=all(cond_ok(t,state.get(i,0) if t!=7 else state,street) for i,t in ((r[11],r[12]),(r[13],r[14])))
        if ok and len(out)<ACTOR_SLOTS:out.append(r)
    return out

def x_range(r):
    # Where the actor of a spawn record can be, in logical points (None: anywhere).
    x=r[2]|r[3]<<8; lo=r[7]|r[8]<<8; hi=r[9]|r[10]<<8
    if x&(story.REL_X|story.CLOCK_X):return None
    if r[1]==18:return lo-128,lo+128          # skull: circle of 2 tiles
    if lo==story.NO_AREA:return None
    return lo-8,hi+8

def seen_from(col,a,b):
    # Can a point in [a,b] be drawn while the hero is in column col? The
    # render draws X - camera in -72..583, camera = hero pixel - 256.
    lo=a-(col*64+63)+328; hi=b-col*64+328
    return any(lo<=base+655 and base<=hi for base in range(-8192,8193,4096))

def max_visible():
    # Worst case per (street, hero column) over every state of the items the
    # spawn conditions read, plus traps on screen (tiles within 6 columns of
    # the hero, limited by the Unity pools), up to 10 slots.
    maps=[Path(f'assets/maps/BU2_L{j}.bin').read_bytes() for j in (0,1)]
    out={}
    for street in range(32):
        recs=[r for r in story.spawn_records() if r[0]==street]
        items=sorted({i for r in recs for i,t in ((r[11],r[12]),(r[13],r[14])) if t and t!=7}
                     |({*DUREMAR_ITEMS} if any(7 in (r[12],r[14]) for r in recs) else set()))
        lists={tuple(map(tuple,street_actors(street,dict(zip(items,combo)))))
               for combo in itertools.product((0,1,2),repeat=len(items))}
        tiles=maps[street>>4][(street&15)*256:(street&15)*256+256]
        for col in range(64):
            best=[]
            for lst in lists:
                got=[r[1] for r in lst if (lambda rg:rg is None or seen_from(col,*rg))(x_range(r))]
                if len(got)>len(best):best=got
            traps=[]
            for kind,tile in ((21,243),(27,244),(20,239)):
                n=sum(tiles[y*64+(col+d)%64]==tile and seen_from(col,((col+d)%64)*64+32,((col+d)%64)*64+32)
                      for d in range(-6,7) for y in range(4))
                traps+=[kind]*min(n,TRAP_POOLS[kind])
            out[street,col]=(best+traps)[:ACTOR_SLOTS]
    return out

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

def hits(m,on):
    # Test switch for enemy contact: RET at the start of react, in the
    # emulator's memory only (the route test walks through patrols).
    if not hasattr(m,'react0'):m.react0=m.m[sym['react']]
    m.m[sym['react']]=m.react0 if on else 0xC9

def word(m,name):return int.from_bytes(m.m[sym[name]:sym[name]+2],'little')
def msg_label(n):return {142:'textRescue'}.get(n,f'msgU{n}')
def cell(m):return m.val('street'),m.val('column')
def hero_y(m):return int.from_bytes(m.m[sym['heroY']:sym['heroY']+2],'little',signed=True)
def fire(m):
    m.step(0)
    m.step(16)

def load_state(m,st):
    # Put a model state (logic.State) into the game's variables.
    m.m[sym['flags']:sym['flags']+64]=bytes(st.item)
    m.set('coins',st.coins)
    bits=bytearray(32)
    for t in st.intro:bits[t>>3]|=1<<(t&7)
    m.m[sym['introduced']:sym['introduced']+32]=bits

def same_state(m,st,where):
    got=list(m.m[sym['flags']:sym['flags']+45])
    assert got==st.item[:45],(where,[(n,got[n],st.item[n]) for n in range(45) if got[n]!=st.item[n]])
    assert m.val('coins')==st.coins,(where,m.val('coins'),st.coins)
    intro={t for t in range(256) if m.m[sym['introduced']+(t>>3)]>>(t&7)&1}
    assert intro==st.intro,(where,intro^st.intro)

def chain_bytes(ct,steps):
    out=[]
    for t,item,msg,sfx in steps:
        a=sym[f'msgU{msg}'] if msg else 0
        out+=[t,item,a&255,a>>8,sfx]
    return out

def messages(m,log,b,label):
    # Replies and bag choices of one chain, in the order the model gave them.
    for ev in log:
        if ev[0]=='msg':
            if ev[1]==154 and m.val('mode')==1:m.step(0)   # OnGameFinished, next frame
            lbl=msg_label(ev[1])
            assert m.val('mode') in (2,4) and word(m,'msgStart')==sym[lbl],(label,ev,m.val('mode'),hex(word(m,'msgStart')),hex(sym[lbl]))
            m.step(0)                   # the music follows the reply next frame
            if ev[1]==101:assert m.val('track')==5                # Minigame music
            if ev[1]==154:assert m.val('mode')==4 and m.val('track')==7
            start,p=word(m,'msgStart'),0
            while m.val('mode') in (2,4) and word(m,'msgStart')==start:
                b.measure(m.render(),f'{label} msg {ev[1]} p{p}',star_ramdl())
                fire(m)
                p+=1
                assert p<=20,(label,ev)
        elif ev[0]=='bag':
            assert m.val('mode')==3,(label,ev,m.val('mode'))
            bag=list(m.m[sym['bagList']:sym['bagList']+m.val('bagCount')])
            assert bag==ev[1] and m.val('bagIndex')==0 and m.val('item')==0,(label,bag,ev)
            b.measure(m.render(),f'{label} bag')
            while m.val('item')!=ev[2]:
                m.step(0)
                m.step(1)
            b.measure(m.render(),f'{label} bag {ev[2]}')
            fire(m)
        else:
            assert m.val('mode')==2 and word(m,'msgStart')==sym['msgNoItems'],(label,ev)
            fire(m)

def walk(m,b,steps,label):
    for key,dst in steps:
        if key==0:
            # The plan lets the theatre guard catch the hero: the police take
            # him away (139 to 1/37, or 140 to 14/50 with the summons).
            meet(m,b,14,label)
            while m.val('mode')==2:
                m.step(0); m.step(16)
            assert m.val('mode')==1 and cell(m)==dst,(label,cell(m),dst)
            b.measure(m.render(),f'{label} caught {dst}')
            continue
        if key in (4,8):
            lo=m.val('heroX')
            if lo<39:                        # ReadyForVerticalMove: not on the edge
                for _ in range(20):
                    m.step(1)
                    if m.val('heroX')>=39:break
                m.step(0)
            for _ in range(90):
                m.step(key|32)
                if cell(m)==dst and hero_y(m)==0 and m.val('direction')<4:break
        else:
            for _ in range(60):
                m.step(key|32)
                if cell(m)==dst:
                    lo=m.val('heroX')
                    if key==1 and lo>=116 or key==2 and lo<=140:break
        assert m.val('mode')==1 and cell(m)==dst,(label,key,cell(m),dst,m.val('mode'))
        b.measure(m.render(),f'{label} {dst}')
    m.step(0)

def meet(m,b,kind,label):
    # Walk into the actor of this kind (only it may touch the hero).
    A=sym['actors']
    hits(m,True)
    for _ in range(900):
        xs=[]
        for i in range(ACTOR_SLOTS):
            k=m.m[A+i*12+2]
            if k and k!=kind:m.m[A+i*12+2]=0
            elif k:xs.append(int.from_bytes(m.m[A+i*12:A+i*12+2],'little'))
        m.set('trapPending',0)
        if m.val('mode')!=1:break
        assert xs,(label,kind)
        px=word(m,'pixel')
        d=min(((x-px)%4096 for x in xs),key=lambda d:min(d,4096-d))
        m.step(1 if d<2048 else 2)
    hits(m,False)
    assert m.val('mode')==2,(label,m.val('mode'))

def run_plan(m,b,label):
    hits(m,False)
    n=0
    for action in route.plan():
        if action[0]=='walk':
            walk(m,b,action[1],f'{label} {n}')
            n+=len(action[1])
        elif action[0]=='fire':
            _,ct,steps,log,st=action
            assert m.val('mode')==1
            fire(m)
            assert m.val('chainTile')==ct,(label,ct,m.val('chainTile'))
            assert list(m.m[sym['chain']:sym['chain']+5*len(steps)])==chain_bytes(ct,steps),(label,ct,steps)
            messages(m,log,b,f'{label} tile {ct}')
            assert m.val('mode')==1 and m.val('chainLen')==0,(label,ct,m.val('mode'))
            same_state(m,st,(label,ct))
        else:
            _,name,street,x,log,st=action
            meet(m,b,9 if name=='fox' else 14,f'{label} {name}')
            messages(m,log,b,f'{label} {name}')
            same_state(m,st,(label,name))
            if name=='cop':break
            assert m.val('mode')==1
    hits(m,True)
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
    assert m.val('track')==2        # '05' at the theatre (46 kept Minigame on)
    m.frame(64)
    assert m.val('mode')==3 and m.val('chainTile')==255 and m.val('item')==0
    b.measure(m.frame(1),'bag')
    assert m.val('item')==11
    m.frame()
    m.frame(64)
    assert m.val('mode')==1
    m.frame()
    n=run_plan(m,b,'route')
    # Ordered by the police, sealed: 143, congratulations 154, then the
    # gift-catching finale (phase B, mode 6; finale_check.py checks it frame
    # by frame). I/Esc returns to the title with RAM_G as at start-up.
    assert m.val('mode')==6 and m.m[sym['flags']+60]==1 and m.val('finMode')==2
    assert not any(m.m[sym['actors']+i*ACTOR_SIZE+2] for i in range(ACTOR_SLOTS))
    b.measure(m.render(),'finale',frame_ramdl(m))
    m.frame(64)
    m.frame(0)
    assert m.val('mode')==0 and m.val('finMode')==0
    assert m.ram[:sym['VideoPages']*16384]==Path('Build/video.bin').read_bytes(),'RAM_G after the finale'
    print('Unity route complete:',n,'steps, model and Z80 agree after every action',flush=True)

def logic_test(m):
    """The Z80 engine against the model: tiles of every street after
    replacements, winter and darkness, and the chain fire builds in every
    column, for the states the route passes through."""
    states=[route.logic.State()]+[a[4] for a in route.plan() if a[0]=='fire'][::4]
    checked=chains=0
    for st in states:
        for street in range(32):
            for col in (10,45):
                m.call('newGame'); m.set('mode',1); load_state(m,st)
                m.set('street',street); m.set('column',col); m.call('refresh')
                want=st.row(route.MAPS,street,col)
                got=list(m.m[sym['rowBuf']:sym['rowBuf']+256])
                assert got==want,(street,col,[(i,got[i],want[i]) for i in range(256) if got[i]!=want[i]][:6])
                dark=logic.zone(street,col)==3 and not st.U(22)
                assert m.val('darkRow')==dark
                checked+=1
                for c in range(64):
                    ct,steps=route.fire(st,want,street,c)
                    if ct==255:continue
                    load_state(m,st); m.set('column',c); m.set('mode',1)
                    m.call('fire')
                    assert m.val('chainTile')==ct and list(m.m[sym['chain']:sym['chain']+5*len(steps)])==chain_bytes(ct,steps),(street,c,ct,steps)
                    chains+=1
    # Bag: NONE cancels, a wrong item gives "?" or its own reply, an empty
    # bag says 49. Tile 167 (Bazilio) asks for a coin.
    def at(street,col,st):
        m.call('newGame'); m.set('mode',1); load_state(m,st)
        m.set('street',street); m.set('column',col); m.call('enterRow')
        m.set('held',0); fire(m)
    st=logic.State(); st.intro={167}; st.item[5]=1; st.item[17]=1
    at(2,12,st)
    assert m.val('mode')==3 and list(m.m[sym['bagList']:sym['bagList']+m.val('bagCount')])==[0,5,11,17]
    fire(m); assert m.val('mode')==1; same_state(m,st,'none')
    at(2,12,st); m.step(0); m.step(1); assert m.val('item')==5
    fire(m); assert m.val('mode')==3 and m.val('bagRefused')==1
    m.step(0); m.step(1); assert m.val('item')==5      # only fire after "?"
    fire(m); assert m.val('mode')==1 and m.val('bagRefused')==0; same_state(m,st,'refused')
    at(2,12,st); m.step(0); m.step(2); assert m.val('item')==17     # wraps to the end
    fire(m); assert m.val('mode')==2 and word(m,'msgStart')==sym['msgU59']
    for _ in range(9):
        if m.val('mode')==1:break
        fire(m)
    assert m.val('mode')==1 and m.val('chainLen')==0; same_state(m,st,'wrong 17')
    at(2,12,st); m.step(0); m.step(1); m.step(0); m.step(1); assert m.val('item')==11
    fire(m); assert word(m,'msgStart')==sym['msgU107']
    st=logic.State(); st.item[11]=2; st.intro={167}
    at(2,12,st); assert m.val('mode')==2 and word(m,'msgStart')==sym['msgNoItems']
    fire(m); assert m.val('mode')==1 and m.val('chainLen')==0
    # Music by place and reply (RestoreBackgroundMusic).
    for street,col,flags,track in ((31,18,{},2),(18,55,{},1),(16,40,{},3),(16,40,{24:2},5),
                                   (16,40,{24:2,15:1},3),(19,10,{},4),(5,10,{},2),(21,10,{},4),
                                   (5,10,{60:1},7)):
        m.call('newGame'); m.set('mode',1)
        for f,v in flags.items():m.m[sym['flags']+f]=v
        m.set('street',street); m.set('column',col); m.call('enterRow')
        m.step(0)
        assert m.val('track')==track,(street,col,flags,m.val('track'),track)
    print(f'Unity engine: {checked} streets of tiles and {chains} fire chains match the model, bag and music OK',flush=True)

def hazards_test(m,b):
    A=sym['actors']
    def msg():return int.from_bytes(m.m[sym['message']:sym['message']+2],'little')
    def state():return m.val('mode'),m.val('street'),m.val('column'),msg()
    def put(i,x,kind,left=False,yoff=0,speed=0,lo=0xFFFF,hi=0xFFFF,layer=1,frac=0):
        m.m[A+i*12:A+i*12+12]=bytes([x&255,x>>8,kind,(128 if left else 0)|layer,frac,speed&255,speed>>8,yoff&255,lo&255,lo>>8,hi&255,hi>>8])
    def kinds():return [m.m[A+i*12+2] for i in range(ACTOR_SLOTS) if m.m[A+i*12+2]]
    def enter(street,col,flags={},intro=()):
        m.call('newGame'); m.set('mode',1); m.set('held',0)
        for f,v in flags.items():m.m[sym['flags']+f]=v
        for t in intro:m.m[sym['introduced']+(t>>3)]|=1<<(t&7)
        m.set('street',street); m.set('column',col); m.call('enterRow')
    def hit(street,col,kind,flags={},intro=()):
        enter(street,col,flags,intro)
        m.m[A:A+ACTOR_SLOTS*ACTOR_SIZE]=bytes(ACTOR_SLOTS*ACTOR_SIZE)
        px=col*64+32
        if kind==18:      # skull at the top of its circle: height 0, X = centre
            m.m[A:A+12]=bytes([px&255,px>>8,18,5,0,0,16,0,px&255,px>>8,64,0])
        elif kind in (20,21,27):    # trap whose next height is 0
            m.m[0x3f00:0x3f02]=bytes(2)
            put(0,px,kind,yoff=0,lo=0x3f00,layer=3)
            m.m[A+5]=0
        else:put(0,px,kind)
        m.call('patrol')
        return state()
    # Police (34833): Summons -> court 14/50, Warrant -> 1/37 (both land on
    # the left edge of the column), sealed Warrant -> used, 143; the next
    # frame OnGameFinished shows 154 and the game is over.
    assert hit(1,14,14,{26:1})==(2,14,50,sym['textCourt']) and m.val('heroX')==0
    assert hit(31,16,14,{17:1})==(2,1,37,sym['textBan']) and m.val('heroX')==0
    assert hit(31,16,14,{28:1})==(2,31,16,sym['msgU143']) and m.m[sym['flags']+28]==2 and m.m[sym['flags']+60]==0
    while m.val('mode')==2:
        m.step(0); m.step(16)
    m.step(0)
    assert (m.val('mode'),msg())==(4,sym['msgU154']) and m.m[sym['flags']+60]==1
    m.step(0)
    assert m.val('track')==7
    assert hit(31,16,14,{})[:3]==(1,31,16) and kinds()==[]
    assert hit(31,16,14,{26:2,17:2})[:3]==(1,31,16)      # used papers do nothing
    # Karabas always ends the game; with the thousand soldi in the bag -> 137+138.
    assert hit(16,40,12,{18:1})==(4,16,40,sym['textLoss'])
    assert hit(16,40,12,{})==(4,16,40,sym['textLoss'])
    assert hit(16,40,12,{18:1,15:1})==(4,16,40,sym['textLossCash'])
    # The Fox: ransom only with the money in the bag and the cage inspected.
    assert hit(28,15,9)==(2,29,25,sym['textAliceNo'])
    assert hit(28,15,9,{15:1})==(2,29,25,sym['textAliceNo'])
    assert hit(28,15,9,{15:1},intro=(191,))==(2,28,15,sym['textRescue'])
    assert m.m[sym['flags']+15]==2 and kinds()==[]
    # The spirit gives 43 once, then is silent.
    assert hit(18,26,29)==(2,18,26,sym['textSpirit']) and m.m[sym['flags']+43]==2
    m.set('mode',1); put(0,26*64+32,29); m.call('patrol')
    assert m.val('mode')==1
    # Duremar: 4/24, second line 153 then 152, the counter lives across games.
    first=sym['textAxe0'] if m.val('axeCycle')==0 else sym['textAxe1']
    second=sym['textAxe1'] if first==sym['textAxe0'] else sym['textAxe0']
    xs=set()
    for i in range(13):
        mode,street,col,text=hit(5,20,22)
        assert (mode,street,text)==(2,4,(first,second)[i%2]) and col in (23,24,25),(i,col)
        x=int.from_bytes(m.m[sym['heroX']:sym['heroX']+2],'little')
        assert m.val('column')==x>>8
        xs.add(x)
    # X = 24 + Random(-0.1, 1.1) tiles: the hero lands anywhere in 23.9..25.1.
    assert min(xs)>=24*256-26 and max(xs)<=25*256+26 and len(xs)>4,sorted(xs)
    # Duremar touches only within 0.55 tile (35 points), others within a tile.
    enter(5,20); m.m[A:A+120]=bytes(120); put(0,20*64+32+36,22); m.call('patrol'); assert m.val('mode')==1
    enter(5,20); m.m[A:A+120]=bytes(120); put(0,20*64+32+35,22); m.call('patrol'); assert m.val('mode')==2
    # Threats: zone 3 -> 18/25 with 149, 150, 151 in turn; elsewhere 8/21 + 149.
    texts=[[sym[f'textHit{t}_{s}'] for s in (149,150,151)] for t in (146,147,144,145)]
    for n,kind in enumerate((18,20,21,27)):
        c=m.val('threatCycle')
        assert hit(25,20,kind)==(2,18,25,texts[n][c]),(kind,c)
        assert m.val('threatCycle')==(c+1)%3
        assert hit(5,20,kind)==(2,8,21,texts[n][0]),kind
        assert m.val('threatCycle')==(c+1)%3
    # Regression (STORY_AUDIT 1): a dungeon hit never drops into the 8/21 pocket.
    assert hit(27,22,27)[1:3]==(18,25)
    # No contact on a ladder, none from a free unit 0.75 tile above.
    enter(25,20); m.m[A:A+120]=bytes(120); put(0,20*64+32,12); m.set('direction',8); m.call('patrol'); assert m.val('mode')==1
    enter(25,20); m.m[A:A+120]=bytes(120); m.m[0x3f00:0x3f02]=bytes([0,232]); put(0,20*64+32,21,lo=0x3f00); m.call('patrol'); assert m.val('mode')==1
    # Spawns (34681/34831): skulls only with 15, Duremar chain by street,
    # police chase with the Summons, theatre guards by papers.
    enter(25,20); assert 18 not in kinds()
    enter(25,20,{15:1}); assert kinds().count(18)==4
    enter(25,20,{15:2}); assert kinds().count(18)==4
    enter(9,20); assert kinds()==[22]
    enter(5,20); assert kinds()==[]
    enter(5,20,{43:2}); assert kinds()==[22]
    enter(5,20,{44:1}); assert kinds()==[22]
    enter(6,20,{44:1}); assert kinds()==[]
    enter(6,20,{9:2}); assert kinds()==[22]
    enter(9,20,{28:1}); assert kinds()==[]
    enter(8,20,{26:1}); assert kinds()==[14,14],kinds()
    xs=sorted(int.from_bytes(m.m[A+i*12:A+i*12+2],'little') for i in range(3) if m.m[A+i*12+2]==14)
    assert xs==[15*64,26*64],xs
    enter(8,20,{26:2}); assert 14 not in kinds()
    enter(31,16,{17:1,15:2}); assert kinds().count(14)==2
    enter(31,16,{17:1,15:1}); assert kinds().count(14)==2
    enter(31,16,{28:1}); assert kinds().count(14)==2
    enter(31,16,{}); assert kinds()==[]
    enter(28,15); assert kinds().count(9)==1
    enter(28,15,{15:2}); assert 9 not in kinds()
    enter(0,40,{18:1}); assert kinds().count(12)==1
    enter(0,40,{18:1,15:1}); assert kinds().count(12)==1
    # Karabas on street 12 runs on his clock, never right on the hero.
    for clock in (0,10*64,18*64,19*64+10,21*64):
        enter(12,20,{18:1})
        m.m[sym['karabasClock']+1:sym['karabasClock']+3]=clock.to_bytes(2,'little'); m.call('enterRow')
        x=int.from_bytes(m.m[A:A+2],'little')
        assert x==(21*64 if 17*64<clock<21*64 else clock),(clock,x)
    # Traps leave their tiles when the tile animation returns to frame 0
    # (with the glasses: in the dark the trap tiles are walls, 35129).
    enter(25,18,{22:2}); m.m[A:A+120]=bytes(120)
    m.set('trapPending',1); m.call('spawnTraps')
    spiders=[int.from_bytes(m.m[A+i*12:A+i*12+2],'little') for i in range(ACTOR_SLOTS) if m.m[A+i*12+2]==21]
    assert sorted(spiders)==[16*64+32,18*64+32,20*64+32],spiders
    enter(25,18,{22:2}); m.m[A:A+120]=bytes(120); m.set('trapPending',2); m.call('spawnTraps')
    assert kinds()==[27] and m.m[A+3]&7==0
    enter(25,18); m.m[A:A+120]=bytes(120); m.set('trapPending',7); m.call('spawnTraps')
    assert kinds()==[]
    print('Enemies as in Unity: spawns, traps, contact and reactions OK',flush=True)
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
    # Unity lights an icon only while logicMode is GAME: the fire that turns a
    # text page stays dark, and so it does after the game resumes until it
    # is released (R8: closing a message lights no icon).
    m.call('newGame')
    m.step(16)
    assert m.val('mode')==2 and m.m[sym['controlState']]==0
    m.set('mode',1)
    m.step(16)
    assert m.m[sym['controlState']]==0
    m.step(0)
    m.step(16)
    assert m.m[sym['controlState']]==25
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
    # Dungeon without the glasses (zone 3, !U22): every tile but 81, 162, 211
    # is a wall, row 3 columns 36..58 grass, and they are drawn black (127).
    m.set('street',27); m.set('column',30); m.call('enterRow'); m.set('mode',1)
    m.m[sym['flags']+22]=0; m.call('refresh')
    row=list(m.m[sym['rowBuf']:sym['rowBuf']+256])
    assert m.val('darkRow')==1 and set(row)<={0,226,81,162,211,255,77},set(row)
    b.measure(m.render(),'dungeon dark')
    m.m[sym['flags']+22]=2; m.call('refresh')
    assert m.val('darkRow')==0
    m.m[sym['flags']+30]=2          # Souvenir used: the new look (156)
    m.set('coins',3)
    m.set('facing',2)
    m.call('setIdle')
    assert m.val('pose')==1
    b.measure(m.render(),'dungeon lit+super+hud')
    # Winter (layer 0 after the thousand soldi): the fountains freeze.
    m.set('street',5); m.set('column',54); m.call('enterRow')
    assert m.m[sym['rowBuf']+54]==67
    m.m[sym['flags']+15]=1; m.call('refresh')
    assert m.m[sym['rowBuf']+54]==255 and m.m[sym['rowBuf']+64+54]==255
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
    assert hit(16,40,12,{18:1})==(4,16,40,sym['textLoss'])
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
    # Stack all ten actors on-screen while displaying every page of every text.
    m.set('street',1)
    m.set('column',11)
    m.call('enterRow')
    m.m[sym['actors']:sym['actors']+ACTOR_SLOTS*ACTOR_SIZE]=bytes([192,2,14,2,0,0,0,0,255,255,255,255])*ACTOR_SLOTS
    # Сообщения режимов 2 и 4 — окна Unity, страницы вступления и шкатулка;
    # «Об игре» (mode 5) — старым форматом в своём режиме; подсказки заставки
    # и меню рисуются своими панелями (их меряет walkthrough).
    own_mode={'textAbout':5}
    panels={'msgSelectItem','msgIntroChoice','msgPlayChoice','msgLanguage',
            'msgMore','msgNext','msgTitleHint','msgTitleSave'}
    for name,value in sym.items():
        # Texts live at virtual addresses #8000..#FFFF (msgStart is a variable).
        if name.startswith(('msg','text')) and value>=0x8000 and name not in panels:
            m.m[sym['message']:sym['message']+2]=value.to_bytes(2,'little')
            mode=own_mode.get(name,2)
            m.set('mode',mode)
            p=0
            while m.val('mode')==mode:
                b.measure(m.render(),f'{name} p{p}')
                m.set('held',0)
                m.step(4 if m.val('introOption')==1 else 16)
                p+=1
                assert p<=20,(name,p)
    m.set('mode',3)
    for k in range(45):
        m.set('item',k)
        b.measure(m.render(),'item '+str(k))
    m.set('bagRefused',1)
    b.measure(m.render(),'item ?')
    m.set('bagRefused',0)
    m.set('mode',1)
    m.m[sym['flags']+22]=1
    m.set('coins',3)
    b.measure(m.render(),'max actors and action')
if __name__=='__main__':
    m=Machine()
    input_test(m)
    logic_test(Machine())       # its own machine: walkthrough starts from the title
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
