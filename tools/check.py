"""Run the actual SPG with the Z80 emulator. Model TS memory paging, SPI and input ports."""
from pathlib import Path
import struct
import functools
import zlib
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
        self.dls=0
        self.dmaregs={}
        self.dmaT=0
        self.tsfm=tsfm
        self.one_ay=one_ay
        self.ym=[]
        self.fm=False
        # Занятость YM2203 (такт 3,5 МГц — 4 такта Z80 на 14 МГц): после
        # значения FM-регистра #21..#9E чип занят 83 своих такта, #A0..#B6 —
        # 47, и всё это время статус (#FFFD при выборе #F8/#F9) даёт бит 7;
        # номер регистра FM чип принимает 17 тактов. Запись в занятый чип
        # на настоящем YM2203 пропадает: такие записи (и значение раньше
        # 17 тактов после номера) копятся в ymErr, until их не пропускает.
        self.clock=0                    # такты Z80 с начала работы
        self.ymBusy=[0,0]               # до какого такта занят чип 0 и 1
        self.ymAddr=[-10**9]*2          # когда записан номер регистра
        self.ymErr=[]
        self.cpu=c=z80.Z80Machine()
        self.m=c.memory
        self.banks=blocks()
        for addr,page in [(0,0),(0x4000,5),(0x8000,6)]:
            c.set_memory_block(addr,self.banks[page])
        c.set_input_callback(self.read)
        c.set_output_callback(self.write)
        self.ram=bytearray(0x309000)     # RAM_G, RAM_DL, регистры, RAM_CMD (#308000)
        self.ram[0x302000]=124
        self.spi=None
        self.rdn=0                      # чтений SPI с начала обмена
        self.cq=bytearray()             # сопроцессор: принятые из кольца байты
        self.cz=None                    # идёт CMD_INFLATE: [распаковщик, адрес]
        self.cskip=0                    # нули после потока zlib до кратного 4
        self.joy=0
        self.ps=[]
        # Часы Gluk (input.asm clockYear): ячейки 8 — месяц, 9 — год, 11 —
        # регистр B (бит 2 = 0 — BCD). 20.12.2026: поздравление с 2027.
        self.cell=0xf0
        self.rtc={8:0x12,9:0x26,11:0x02}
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
        if port==0x27af:return 0        # DMASTATUS: DMA здесь мгновенный, всегда готов
        if port&255==0x57 and self.spi is not None and len(self.spi)>=3:
            # FT.Read8/16/32: первое чтение после адреса — пустое, дальше
            # байты по порядку.
            k=max(0,self.rdn-1)
            self.rdn+=1
            return self.ram[(int.from_bytes(self.spi[:3],'big')&0x3fffff)+k]
        if port&255==0x1f:return self.joy
        if port==0xbff7:
            if self.cell==0xf0:return self.ps.pop(0) if self.ps else 0
            return self.rtc.get(self.cell,0)
        if self.gs and port==0xbb:return 0x7e
        if self.gs and port==0xb3:return self.gs.out
        if port==0xfffd:
            # A YM2203 selected for FM returns its status (bit 7: busy), an
            # AY the selected register.
            if self.fm:return 0x80 if self.now()<self.ymBusy[self.chip] else 0
            return (self.ay if self.chip==0 else self.ay1).get(self.reg,255)
        return self.keys.get(port,255)
    def dma(self):
        # DMA TS-Conf в режиме RAM -> SPI (main.asm dlSend): (DMANUM + 1)
        # пакетов по (DMALEN + 1) слов с адреса страница:смещение — в поток
        # SPI, как будто их выдал OUT. Время — 17 тактов 28 МГц на байт
        # (8,5 такта Z80), оно добавляется к elapsed.
        n=(self.dmaregs.get(0x26,0)+1)*2*(self.dmaregs.get(0x28,0)+1)
        a=self.dmaregs.get(0x1c,0)*16384+(self.dmaregs.get(0x1b,0)&0x3f)*256+self.dmaregs.get(0x1a,0)
        out=bytearray()
        for i in range(n):
            page,off=divmod(a+i,16384)
            if page==5:out.append(self.m[0x4000+off])
            elif page==getattr(self,'page3',None):out.append(self.m[0xc000+off])
            elif page==getattr(self,'page2',6):out.append(self.m[0x8000+off])
            elif page==0:out.append(self.m[off])
            else:out.append(self.banks[page][off])
        a+=n
        self.dmaregs[0x1c],r=divmod(a,16384)
        self.dmaregs[0x1b],self.dmaregs[0x1a]=divmod(r,256)
        assert self.spi is not None
        self.spi+=out
        self.dmaT+=n*17//2
    def write(self,port,value):
        if port&255==0xaf and (port>>8) in (0x1a,0x1b,0x1c,0x26,0x28):self.dmaregs[port>>8]=value
        elif port==0x27af:
            assert value==0x82,('DMA mode',hex(value))
            self.dma()
        elif port==0xdff7:self.cell=value
        elif port==0x12af:
            # Окно #8000 (finale.asm treeTab включает в него таблицы ёлки).
            cur=getattr(self,'page2',6)
            self.banks[cur][:]=bytes(self.m[0x8000:0xc000])
            self.page2=value
            self.cpu.set_memory_block(0x8000,self.banks[value])
        elif port==0x13af:
            # The window #C000 is RAM: what the program wrote there stays in
            # its page (the skin page keeps its variables).
            cur=getattr(self,'page3',None)
            if cur is not None:self.banks[cur][:]=bytes(self.m[0xc000:0x10000])
            self.page3=value
            self.cpu.set_memory_block(0xc000,self.banks[value])
        elif port==0xfffd:
            if value in (0xff,0xfe) and self.one_ay:self.chip=0;self.fm=False;self.reg=None
            elif value==0xff:self.chip=0;self.fm=False
            elif value==0xfe:self.chip=1;self.fm=False
            elif value in (0xf8,0xf9) and self.tsfm:self.chip=value&1;self.fm=True
            elif value>=0xc0:self.reg=None     # no such register: an AY ignores it
            else:
                self.reg=value
                if self.tsfm:
                    t=self.now()
                    if t<self.ymBusy[self.chip]:self.ymErr.append(('номер в занятый чип',self.chip,value,self.ymBusy[self.chip]-t))
                    self.ymAddr[self.chip]=t
        elif port==0xbffd:
            if self.tsfm and self.reg is not None:
                t=self.now()
                if t<self.ymBusy[self.chip]:self.ymErr.append(('значение в занятый чип',self.chip,self.reg,self.ymBusy[self.chip]-t))
                if self.reg>=0x20:
                    if t-self.ymAddr[self.chip]<17*4:self.ymErr.append(('значение сразу за номером',self.chip,self.reg,t-self.ymAddr[self.chip]))
                    self.ymBusy[self.chip]=t+(83 if self.reg<0xa0 else 47)*4
            if self.fm:self.ym.append((self.chip,self.reg,value))
            elif self.reg is not None:(self.ay if self.chip==0 else self.ay1)[self.reg]=value
        elif self.gs and port==0xbb:self.gs.command(value)
        elif self.gs and port==0xb3:self.gs.data(value)
        elif port&255==0x77:
            if value==7:self.spi=bytearray();self.rdn=0
            else:
                if self.spi and self.spi[0]&128:
                    a=int.from_bytes(self.spi[:3],'big')&0x3fffff
                    assert a+len(self.spi)-3<=len(self.ram),hex(a)
                    self.ram[a:a+len(self.spi)-3]=self.spi[3:]
                    if a==0x302054:self.ram[a]=0
                    if a<=0x3020fc<a+len(self.spi)-3:self.copro()
                    if a==0x300000:
                        self.lastdl=bytes(self.spi[3:])
                        self.dls+=1     # кадров за проход: пустые кадры заливки (upload.asm) — тоже
                self.spi=None
        elif port&255==0x57 and self.spi is not None:self.spi.append(value)
    def copro(self):
        # Сопроцессор FT812: забрать из кольца RAM_CMD байты от REG_CMD_READ
        # до REG_CMD_WRITE и выполнить. Игра шлёт только CMD_INFLATE
        # (upload.asm finStep); распаковка здесь мгновенная.
        rd=struct.unpack_from('<I',self.ram,0x3020f8)[0]&0xfff
        wr=struct.unpack_from('<I',self.ram,0x3020fc)[0]&0xfff
        while rd!=wr:
            self.cq.append(self.ram[0x308000+rd])
            rd=(rd+1)&0xfff
        struct.pack_into('<I',self.ram,0x3020f8,rd)
        q=self.cq
        while q:
            if self.cskip:
                n=min(self.cskip,len(q))
                assert not any(q[:n])
                del q[:n]
                self.cskip-=n
            elif self.cz is None:
                if len(q)<8:return
                cmd,dst=struct.unpack_from('<II',q)
                assert cmd==0xffffff22,('команда сопроцессора',hex(cmd))
                del q[:8]
                self.cz=[zlib.decompressobj(),dst,0]
            else:
                d=self.cz[0]
                out=d.decompress(bytes(q))
                dst=self.cz[1]
                self.ram[dst:dst+len(out)]=out
                self.cz[1]+=len(out)
                used=len(q)-len(d.unused_data)
                self.cz[2]+=used
                del q[:used]
                if not d.eof:return
                self.cskip=-self.cz[2]%4
                self.cz=None
    def now(self):
        # Такт Z80 сейчас (внутри run: из оставшихся до остановки тактов).
        return self.clock+4_000_000-(self.cpu.ticks_to_stop&0xffffff)
    def until(self,addr):
        c=self.cpu
        c.set_breakpoint(addr)
        self.elapsed=0
        self.dls=0
        self.dmaT=0
        # Между вызовами проверка не крутит процессор, а в игре между ними
        # проходят кадры: YM2203 к началу вызова свободны.
        self.ymBusy=[0,0]
        self.ymAddr=[-10**9]*2
        # One run() ends after about 100 000 ticks whatever ticks_to_stop asks.
        # Startup with the General Sound upload takes 60 million.
        for i in range(2000):
            # The packaged z80 Python wrapper repeats byte 2 for byte 3 on read.
            # Use only its reliable low 24 bits.
            c.ticks_to_stop=4_000_000
            c.run()
            used=4_000_000-(c.ticks_to_stop&0xffffff)
            self.elapsed+=used
            self.clock+=used
            if c.pc==addr:break
            if c.halted:c.on_handle_active_int()
        else:raise RuntimeError(('Z80 timeout',hex(c.pc),hex(addr)))
        c.clear_breakpoint(addr)
        self.elapsed+=self.dmaT     # время передач DMA (dma)
        assert not self.ymErr,('запись в YM2203 пропала бы',len(self.ymErr),self.ymErr[:4])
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
        self.call('skinUpdate')     # как главный цикл: зима и Новый год (upload.asm)
        self.call('snowUpdate')     # и снегопад (snow.asm)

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
    # Заставка как после запуска: без «L-LOAD». Сцены перед этой успевают
    # автосохраниться (endChain), а hasSave живёт и после newGame;
    # unreal_ng_test сравнивает эти кадры с только что запущенной игрой.
    m.set('hasSave',0)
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
    # Fire with nothing to do: the bag (menu 50), "None" first; the key is
    # wrong here: "?" until the next fire.
    yield 'select_en',m.frame(16)
    assert m.val('mode')==3 and m.val('item')==0
    m.frame()
    yield 'inventory_en',m.frame(1)
    assert m.val('mode')==3 and m.val('item')==11
    m.frame()
    yield 'refused_en',m.frame(16)
    assert m.val('mode')==3 and m.val('bagRefused')==1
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
    # Окна Unity (window.asm): со значком поверх мира (124, рамка пурпурная —
    # кириллическая «С» в таблице цветов) и на всё поле с длинным текстом (59).
    for n in (124,59):
        m.m[sym['message']:sym['message']+2]=sym[f'msgU{n}'].to_bytes(2,'little')
        m.set('mode',2)
        yield f'window{n}_en',m.render()

def skin_scenes(m):
    """Зима с Новым годом и снегопад (upload.asm, skin.asm, snow.asm): улица
    5 у центра эмиттера снега, без актёров. После этого блок R RAM_G занят
    нарядами — сцену снимают последней."""
    m.call('gameInit')
    m.frame()
    m.call('newGame')
    m.set('street',5)
    m.set('column',40)
    m.call('enterRow')
    m.m[sym['actors']:sym['actors']+120]=bytes(120)
    m.set('mode',1)                 # newGame начинает со вступления: сразу в игру
    m.m[sym['flags']+15]=1
    m.m[sym['flags']+28]=1
    for _ in range(48):m.frame()
    assert m.val('mode')==1 and m.val('street')==5
    assert m.val('winterOn') and m.val('nyOn') and m.val('visN')
    yield 'winter_snow',m.frame()

def skin_entry(m,pic):
    """Наряды посреди игры (upload.asm): монету 1000 дали в реплике 69 у
    колодца. Окно видно с первого кадра, наряды заливаются в фоне (сначала
    подземелье — на место школы), ни один проход не выходит за бюджет, RAM_G
    после заливки — как образ, а улица 27 (слой 1, без зимы) выглядит так же,
    как до нарядов. pic(dl) — картинка кадра."""
    budget=14_000_000*1344*806//64_000_000
    m.m[sym['flags']+15]=m.m[sym['flags']+28]=0
    m.frame()
    assert m.val('skinMode')==0 and m.val('slotHolds')==0
    m.set('street',27)
    m.set('column',30)
    m.call('enterRow')
    m.m[sym['actors']:sym['actors']+120]=bytes(120)
    m.set('mode',1)
    for _ in range(3):m.frame()
    summer=pic(m.render())
    msg=sym['msgU69'].to_bytes(2,'little')
    m.m[sym['message']:sym['message']+2]=msg
    m.m[sym['msgStart']:sym['msgStart']+2]=msg
    m.set('mode',2)
    m.m[sym['flags']+15]=1
    m.frame()
    assert m.val('skinMode')==2 and m.elapsed<=budget,(m.val('skinMode'),m.elapsed)
    m.set('mode',1)
    shown=pic(m.render())
    m.set('mode',2)
    for n in range(200):
        if m.val('skinMode')==1:break
        m.frame()
        assert m.elapsed<=budget,(n,m.elapsed)
    assert m.val('skinMode')==1 and m.val('slotHolds')==1,n
    video=Path('Build/video.bin').read_bytes()
    skins=Path('Build/skins.bin').read_bytes()
    a,b,s,d=sym['SkinBase'],sym['SkinBytes'],sym['SchoolBase'],sym['DungSize']
    assert m.ram[a:a+b]==skins[:b],'наряды в блоке R'
    assert m.ram[s:s+d]==video[a:a+d],'подземелье на месте школы'
    m.set('mode',1)
    after=pic(m.render())
    import numpy as np
    assert np.array_equal(summer,shown) and np.array_equal(summer,after),'улица 27 изменилась'
    # Облик меняется, как в Unity, в конце действия: ордер 28 дали в
    # реплике — Новый год виден, только когда реплику закрыли.
    m.set('mode',2)
    m.m[sym['flags']+28]=1
    m.frame()
    assert m.val('skinMode')==1 and not m.val('nyOn')
    m.set('mode',1)
    m.frame()
    assert m.val('nyOn') and not m.val('winterOn')
    # Реплику закрыли раньше, чем наряды залиты: остаток — сразу.
    m.m[sym['flags']+15]=m.m[sym['flags']+28]=0
    m.set('mode',0)
    m.frame()
    assert m.val('skinMode')==0 and m.val('slotHolds')==0
    m.set('street',5)
    m.call('enterRow')
    m.m[sym['actors']:sym['actors']+120]=bytes(120)
    m.set('mode',1)
    for _ in range(2):m.frame()
    m.set('mode',2)
    m.m[sym['flags']+15]=1
    for _ in range(10):
        m.frame()
        assert m.val('skinMode')==2 and not m.val('winterOn')
    m.set('mode',1)
    m.frame()
    assert m.val('skinMode')==1 and m.val('winterOn') and not m.val('nyOn')
    assert m.ram[a:a+b]==skins[:b],'наряды в блоке R после дозаливки'
    print('skin entry: background',n+1,'frames, window shown at once',flush=True)

def fin_poke(m,name,data):
    """Переменная страницы финала (она в окне #C000 или в своём банке)."""
    fin=sym['FinCodePage'];a=sym[name]
    if getattr(m,'page3',None)==fin:m.m[a:a+len(data)]=data
    else:m.banks[fin][a-0xc000:a-0xc000+len(data)]=data

def ramdl(m):
    """Образ RAM_DL (8 КБ): список последнего кадра с адреса 0 и хвосты финала
    (upload.asm dlTail) — звёзды и тайлы, куда список уходит командой CALL."""
    return bytes(m.ram[0x300000:0x302000])

def frame_ramdl(m):
    """Образ RAM_DL для списка, который только что собрал render() без главного
    цикла: ramdl и то, что dlTail (upload.asm) допишет за ним, — кусок зума
    (finZLen) с его подменами и очередь подмен ячеек (finSubQ..finSubP)."""
    image=bytearray(ramdl(m))
    w=lambda name:int.from_bytes(m.m[sym[name]:sym[name]+2],'little')
    n=w('finZLen')
    if n:
        bank=m.banks[m.m[sym['finZPage']]]
        a=w('finZAddr')-0xc000;o=sym['FinZTOfs']
        image[o:o+n]=bank[a:a+n]
        a+=n
        while bank[a+1]!=0xff:      # подмены за куском: смещение, группа
            image[bank[a]|bank[a+1]<<8]=m.m[sym['finZCell']+bank[a+2]];a+=3
    for i in range(sym['finSubQ'],w('finSubP'),3):
        image[int.from_bytes(m.m[i:i+2],'little')]=m.m[i+2]
    return bytes(image)

@functools.lru_cache(maxsize=1)
def star_ramdl():
    """Образ RAM_DL, в котором есть только хвосты финала (Build/finale_model.json):
    звёзды и тайлы обоих языков с первыми кадрами анимаций — для списков,
    собранных без главного цикла."""
    import json
    p=json.loads(Path('Build/finale_model.json').read_text(encoding='utf8'))['port']
    image=bytearray(8192)
    def put(ofs,words):
        image[ofs:ofs+4*len(words)]=struct.pack('<%dI'%len(words),*words)
    put(p['star_ofs'],p['star_tail'])
    for segs in p['ttail'].values():
        for s in segs:put(4*s['idx'],s['words'])
    return bytes(image)

def finale_scenes(m):
    """Финал (HudEndBu2Tilemap): поздравление №154 поверх театра, потом
    мини-игра с подарками; I/Esc — назад на заставку. Генератор подарков
    задан (fRng), чтобы кадры не зависели от того, что шло до финала.
    Кадры — образы RAM_DL (ramdl): список зовёт хвост со звёздами."""
    m.set('language',0)
    m.m[sym['flags']+28]=2
    m.m[sym['flags']+60]=0
    m.set('mode',1)
    m.frame()
    assert m.val('mode')==4 and m.val('finMode')==2
    fin_poke(m,'fRng',(0x1234).to_bytes(2,'little'))
    yield 'finale_154',ramdl(m)
    for _ in range(60):m.frame()
    m.frame(16)
    assert m.val('mode')==6
    for _ in range(150):m.frame()
    yield 'finale_play',ramdl(m)
    m.frame(64)
    m.frame(0)
    assert m.val('mode')==0 and m.val('finMode')==0
    # Эффекты (finale_fx.asm): Супер Буратино и счёт 130 000 — фейерверк,
    # оба снегопада и блёстки. Счёт ставится перед каждым кадром (пропущенный
    # подарок его обнуляет); берётся кадр с самым длинным списком.
    m.m[sym['flags']+30]=2
    m.m[sym['flags']+28]=2
    m.m[sym['flags']+60]=0
    m.set('mode',1)
    m.frame()
    assert m.val('mode')==4
    fin_poke(m,'fRng',(0xbeef).to_bytes(2,'little'))
    for _ in range(60):m.frame()
    m.frame(16)
    best,image=b'',b''
    for _ in range(400):
        v=130000
        fin_poke(m,'fScore',bytes.fromhex('%08d'%v)[::-1])
        fin_poke(m,'fR1',(v%4000).to_bytes(2,'little'))
        fin_poke(m,'fQ1',bytes([v//4000]))
        fin_poke(m,'fR2',((v+2000)%4000).to_bytes(2,'little'))
        fin_poke(m,'fQ2',bytes([(v+2000)//4000]))
        dl=m.frame()
        if len(dl)>len(best):best,image=dl,ramdl(m)
    yield 'finale_fx',image
    m.frame(64)
    m.frame(0)
    assert m.val('mode')==0 and m.val('finMode')==0
    m.m[sym['flags']+30]=0

def screenshots(m):
    from ft812_offscreen import FT812Offscreen
    ft=FT812Offscreen()
    try:
        ft.write(0x302040,(806).to_bytes(2,'little'))
        ft.write(0,m.ram[:sym['VideoPages']*16384])
        # Список «чужой программы»: ничего не рисует, только оставляет в
        # указателе картинки старшие биты: BITMAP_LAYOUT_H = 4 (строка длиннее
        # на 1024 байта) и BITMAP_SIZE_H = 5 (размер больше на 512x512). FT812
        # хранит их дальше. Все снимки ниже рисуются после этого списка: если
        # игра снова забудет задать эти биты сама, заставка сожмётся в полоску
        # и не совпадёт с эталоном (save('title') сверяет её поточечно).
        ft.render(struct.pack('<3I',0x28000004,0x29000005,0))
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
        m.call('refresh')
        save('dungeon_dark',m.render())
        m.m[sym['flags']+22]=2
        m.m[sym['flags']+30]=2
        m.call('refresh')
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
        m.m[sym['actors']:sym['actors']+120]=bytes(120)
        for name,dl in localized_scenes(m):save(name,dl)
        for name,dl in skin_scenes(m):
            ft.write(0,m.ram[:sym['VideoPages']*16384])
            save(name,dl)
        def pic(dl):
            import numpy as np
            ft.write(0,m.ram[:sym['VideoPages']*16384])
            return np.asarray(ft.render(dl).convert('RGB'))
        skin_entry(m,pic)
        for name,dl in finale_scenes(m):
            ft.write(0,m.ram[:sym['VideoPages']*16384])
            save(name,dl)
    finally:ft.close()
if __name__=='__main__':screenshots(Machine())
