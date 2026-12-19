"""Run the actual SPG with the Z80 emulator. Model TS memory paging, SPI and input ports."""
from pathlib import Path
import struct
import z80
import story

sym={k:int(v,16) for k,v in (s.split(': EQU ') for s in Path('Build/game.sym').read_text().splitlines() if ': EQU ' in s)}
def blocks():
    data=Path('Build/Buratino_VDAC2_4.spg').read_bytes()
    assert data[32:44]==b'SpectrumProg'
    banks={}
    pos=1024
    for i in range(data[58]):
        a,n,p=data[256+i*3:259+i*3]
        assert n<32
        assert p not in banks, f"SPG duplicate page {p:02X}"
        bank=banks.setdefault(p,bytearray(16384))
        addr=(a&31)*512
        size=(n+1)*512
        assert addr+size<=16384 and pos+size<=len(data)
        bank[addr:addr+size]=data[pos:pos+size]
        pos+=size
    assert pos==len(data) and a&128
    return banks

class GeneralSound:
    """The part of the General Sound protocol the game uses. The card takes
    every command and data byte at once, so the status is always ready."""
    def __init__(self):
        self.reset()
        self.resets=0
    def reset(self):
        self.samples=[]         # dict(note, volume, priority, pcm) by handle-1
        self.played=[]          # (channel, handle, note, volume)
        self.volume=None
        self.last=0
        self.out=255
        self.current=None
        self.stream=None
        self.play=None
    def command(self,value):
        fx=lambda:self.samples[self.current-1]
        assert self.stream is None or value==0xd2,hex(value)
        assert self.play is None,hex(value)
        if value==0xf3:
            self.reset()
            self.resets+=1
        elif value==0x2b:self.volume=self.last
        elif value==0x38:
            self.samples.append(dict(pcm=bytearray()))
            self.out=len(self.samples)
        elif value==0x2e:self.current=self.last
        elif value==0x40:fx()['note']=self.last
        elif value==0x41:fx()['volume']=self.last
        elif value==0x45:fx()['priority']=self.last
        elif value in (0x46,0x47):fx()[value]=self.last
        elif value==0xd1:self.stream=fx()['pcm']
        elif value==0xd2:self.stream=None
        elif 0x98<=value<=0x9b:
            assert 1<=self.last<=len(self.samples)
            self.play=[value-0x98,self.last]
        else:raise ValueError(f'General Sound command {value:#x}')
    def data(self,value):
        if self.stream is not None:self.stream.append(value)
        elif self.play is not None:
            self.play.append(value)
            if len(self.play)==4:
                self.played.append(tuple(self.play))
                self.play=None
        else:self.last=value

class Machine:
    def __init__(self,gs=None,tsfm=False,one_ay=False):
        # gs = a GeneralSound card. tsfm: the AY ports hold two YM2203 (a
        # TurboSound FM, or with gs a ZX-MultiSound); self.ym logs what is
        # written to them with an FM select. one_ay: one AY, no TurboSound:
        # the chip selects #FF and #FE only deselect it until the next
        # register number, and everything lands in self.ay.
        self.gs=gs
        self.tsfm=tsfm
        self.one_ay=one_ay
        self.ym=[]
        self.fm=False
        self.cpu=c=z80.Z80Machine()
        self.m=c.memory
        self.banks=blocks()
        for addr,page in [(0,0),(0x4000,5),(0x8000,6)]:
            c.set_memory_block(addr,self.banks[page])
        c.set_input_callback(self.read)
        c.set_output_callback(self.write)
        self.ram=bytearray(0x303000)
        self.ram[0x302000]=124
        self.spi=None
        self.joy=0
        self.ps=[]
        self.keys={}
        self.ay={}
        self.ay1={}
        self.chip=0
        self.reg=0
        self.cpu.pc=0x5000
        self.cpu.sp=0x4eff
        self.until(sym['loop'])
        assert self.ram[:sym['VideoPages']*16384]==Path('Build/video.bin').read_bytes()
        for reg,expect in [(0x2c,1344),(0x40,806),(0x34,1024),(0x48,768)]:
            assert struct.unpack_from('<H',self.ram,0x302000+reg)[0]==expect
        print('SPG startup, RAM_G and 1024x768 timing OK',flush=True)
    def read(self,port):
        if port&255==0x57 and self.spi is not None and len(self.spi)>=3:
            return self.ram[int.from_bytes(self.spi[:3],'big')&0x3fffff]
        if port&255==0x1f:return self.joy
        if port==0xbff7:return self.ps.pop(0) if self.ps else 0
        if self.gs and port==0xbb:return 0x7e
        if self.gs and port==0xb3:return self.gs.out
        if port==0xfffd:
            # A YM2203 selected for FM returns its status (not busy), an AY
            # the selected register.
            if self.fm:return 0
            return (self.ay if self.chip==0 else self.ay1).get(self.reg,255)
        return self.keys.get(port,255)
    def write(self,port,value):
        if port==0x13af:self.cpu.set_memory_block(0xc000,self.banks[value])
        elif port==0xfffd:
            if value in (0xff,0xfe) and self.one_ay:self.chip=0;self.fm=False;self.reg=None
            elif value==0xff:self.chip=0;self.fm=False
            elif value==0xfe:self.chip=1;self.fm=False
            elif value in (0xf8,0xf9) and self.tsfm:self.chip=value&1;self.fm=True
            elif value>=0xc0:self.reg=None     # no such register: an AY ignores it
            else:self.reg=value
        elif port==0xbffd:
            if self.fm:self.ym.append((self.chip,self.reg,value))
            elif self.reg is not None:(self.ay if self.chip==0 else self.ay1)[self.reg]=value
        elif self.gs and port==0xbb:self.gs.command(value)
        elif self.gs and port==0xb3:self.gs.data(value)
        elif port&255==0x77:
            if value==7:self.spi=bytearray()
            else:
                if self.spi and self.spi[0]&128:
                    a=int.from_bytes(self.spi[:3],'big')&0x3fffff
                    self.ram[a:a+len(self.spi)-3]=self.spi[3:]
                    if a==0x302054:self.ram[a]=0
                    if a==0x300000:self.lastdl=bytes(self.spi[3:])
                self.spi=None
        elif port&255==0x57 and self.spi is not None:self.spi.append(value)
    def until(self,addr):
        c=self.cpu
        c.set_breakpoint(addr)
        self.elapsed=0
        # One run() ends after about 100 000 ticks whatever ticks_to_stop asks.
        # Startup with the General Sound upload takes 60 million.
        for i in range(2000):
            # The packaged z80 Python wrapper repeats byte 2 for byte 3 on read.
            # Use only its reliable low 24 bits.
            c.ticks_to_stop=4_000_000
            c.run()
            self.elapsed+=4_000_000-(c.ticks_to_stop&0xffffff)
            if c.pc==addr:break
            if c.halted:c.on_handle_active_int()
        else:raise RuntimeError(('Z80 timeout',hex(c.pc),hex(addr)))
        c.clear_breakpoint(addr)
    def val(self,name):return self.m[sym[name]]
    def set(self,name,value):self.m[sym[name]]=value
    def call(self,name):
        c=self.cpu
        c.pc=sym[name]
        c.sp=0x4ffd
        self.m[c.sp:c.sp+2]=b'\x00\x40'
        self.until(0x4000)
    def frame(self,keys=0):
        self.joy=keys
        self.cpu.pc=sym['loop']
        self.until(sym['loop'])
        return self.lastdl
    def render(self):
        self.call('render')
        assert sym['dl']<self.cpu.de<0x4e00
        return bytes(self.m[sym['dl']:self.cpu.de])
    def step(self,keys):
        self.set('pressed',keys&~self.val('held'))
        self.set('held',keys)
        self.call('update')

def moving_scenes(m):
    """Same input stream and frame indices for both hardware renderers."""
    m.call('gameInit')
    for k in (0,16,0,64):
        m.frame(k)
    for i in range(85):
        data=m.frame(34)
        if i==12:yield 'run_left',data
    for i in range(16):
        data=m.frame(36)
        if i==5:yield 'stairs',data
    assert m.val('street')==16
    for i in range(19):
        data=m.frame(33)
    yield 'run_right',data
    m.set('street',1)
    m.set('column',50)
    m.call('enterRow')
    yield 'lumberjack',m.frame(2)
    m.call('gameInit')
    # Two refreshes of walking left put the world on an odd physical pixel.
    for k in (0,16,0,64,0,2):
        m.frame(k)
    yield 'walk_odd',m.frame(2)
    assert m.val('oddPixel') and m.val('direction')==2
    for _ in range(10):m.frame(2)
    for _ in range(6):m.frame(1)
    yield 'walk_reverse',m.frame(1)
    assert m.val('direction')==1

def finish_intro(m):
    # Five original introduction pages, then the Introduction / Game selector.
    for _ in range(5):
        m.frame()
        m.frame(16)
    assert m.val('introOption')==1
    for k in (0,4,0,16):
        m.frame(k)
    assert m.val('introOption')==0 and m.val('mode')==2
    m.frame()
    data=m.frame(16)
    assert m.val('mode')==1
    return data

def localized_scenes(m):
    m.call('gameInit')
    m.frame()
    yield 'choose_en',m.frame(1)
    assert m.val('language')==1
    m.frame()
    yield 'choose_ru',m.frame(2)
    assert m.val('language')==0
    m.frame()
    m.frame(1)
    m.frame()
    yield 'intro_en',m.frame(16)
    m.frame()
    m.frame(64)
    for _ in range(26):
        data=m.frame()
    assert m.val('language')==1 and m.val('mode')==1
    yield 'theatre_en',data
    yield 'select_en',m.frame(16)
    assert m.val('mode')==3 and m.val('usePrompt')==1
    m.frame()
    yield 'inventory_en',m.frame(1)
    assert m.val('mode')==3 and m.val('usePrompt')==0
    m.frame()
    m.frame(16)
    assert m.val('mode')==1
    m.call('gameInit')
    m.frame()
    for _ in range(5):
        m.frame(16)
        m.frame()
    yield 'intro_menu_en',m.frame(16)
    m.frame()
    m.frame(4)
    m.frame()
    yield 'music_en',m.frame(16)

def screenshots(m):
    from ft812_offscreen import FT812Offscreen
    ft=FT812Offscreen()
    try:
        ft.write(0x302040,(806).to_bytes(2,'little'))
        ft.write(0,m.ram[:sym['VideoPages']*16384])
        def save(name,data):
            print(name,len(data),flush=True)
            pic=ft.render(data)
            assert pic.size==(1024,768)
            if name=='title':
                import numpy as np
                from PIL import Image
                from video import title_art
                art=np.pad(title_art().astype(np.int16),((2,2),(2,2),(0,0)))
                def sample(n):
                    return np.floor(((np.arange(n)+.5-n/2)/.9952+n/2)/4).astype(int)+2
                expected=art[sample(768)[:,None],sample(1024)]
                got=np.asarray(pic.convert('RGB')).astype(np.int16)
                # The label of the sound scheme in the top right corner (hud.asm
                # schemeDraw): white letters of the ZX ROM font on black paper.
                sx=2*(m.m[sym['schemeX']]|m.m[sym['schemeX']+1]<<8); sy=sym['SchemeY']; sr=sym['SchemeRight']
                rom=np.asarray(Image.open('assets/fonts/zx48_rom_font.png'))[:,:,3]>0
                a=m.m[sym['schemeName']]|m.m[sym['schemeName']+1]<<8
                text=bytes(m.m[a:a+8]).split(b'\0')[0]+(b'+GS' if m.val('gsOn') else b'')
                assert sx+32*len(text)==sr
                box=(slice(sy,sy+32),slice(sx,sr))
                label=np.zeros((32,sr-sx,3),np.int16)
                for i,c in enumerate(text):
                    glyph=rom[(c-32)*8:(c-32)*8+8].repeat(4,0).repeat(4,1)
                    label[:,32*i:32*i+32][glyph]=255
                assert np.abs(got[box]-label).max()<=5,'Sound scheme label mismatch'
                expected[box]=label
                assert np.abs(expected-got).max()<=5, 'Title texture or palette mismatch'
            pic.save('Build/'+name+'.png')
        save('title',m.frame())
        save('intro',m.frame(16))
        dl=finish_intro(m)
        save('theatre',dl)
        m.frame()
        save('inventory',m.frame(64))
        m.frame()
        m.frame(64)
        for r,x,k in [(12,19,'forest'),(1,11,'letter'),(27,30,'well'),(31,16,'police')]:
            m.set('street',r)
            m.set('column',x)
            m.call('enterRow')
            save(k,m.render())
        m.set('street',27)
        m.set('column',30)
        m.call('enterRow')
        m.m[sym['flags']+22]=0
        save('dungeon_dark',m.render())
        m.m[sym['flags']+22]=1
        m.m[sym['flags']+59]=1
        m.set('coins',3)
        save('dungeon_nv',m.render())
        for name,dl in moving_scenes(m):
            save(name,dl)
        m.call('gameInit')
        m.frame()
        save('about',m.frame(64))
        m.call('newGame')
        m.set('street',31)
        m.set('column',18)
        m.call('enterRow')
        m.m[sym['actors']+2]=0
        m.m[sym['message']:sym['message']+2]=sym['msgNewYear'].to_bytes(2,'little')
        m.set('mode',6)
        m.set('tick',16)
        save('newyear',m.render())
        for name,dl in localized_scenes(m):save(name,dl)
    finally:ft.close()
if __name__=='__main__':screenshots(Machine())
