"""Package the TS-Conf image. Runtime page constants and the loader use one layout."""
from pathlib import Path
import subprocess as sp
import os
import re
import struct
import zlib

VIDEO, MUSIC, DIALOG, FM = 0x10, 0x50, 0x64, 0x80
BANK = 16384
FM_TRACKS = 8
# Страницы #F4..#FF занимает загрузчик SPG у Wild Commander (RUNNERS.ASM):
# #F4 — его код и таблица блоков (DBPG), #F5 и #F6 — временные места для
# страниц 5 и 2 (D5PG, D2PG), #F8..#FF — движок FAT. Блок SPG в этих
# страницах затёр бы загрузчик или уже загруженную игру.
LOADER_PAGES = range(0xF4, 0x100)
CMD_INFLATE = 0xFFFFFF22


def inc_value(name, path):
    m = re.search(rf'^{name} equ (\d+)', Path(path).read_text(encoding='utf8'), re.M)
    return int(m[1])


def inflate_commands():
    """Картинки финала (Build/finale.bin: область F, потом блок R) —
    готовые команды сопроцессора FT812: CMD_INFLATE, адрес в RAM_G, поток
    zlib, нули до кратного 4. Z80 только дописывает их в кольцо RAM_CMD."""
    data = Path('Build/finale.bin').read_bytes()
    f_len = inc_value('FinFLen', 'Build/finale.inc')
    r_len = inc_value('FinRLen', 'Build/finale.inc')
    assert len(data) == f_len + r_len
    f_base = inc_value('FinFBase', 'Build/finale.inc')
    out = bytearray()
    for dst, part in ((f_base, data[:f_len]),
                      (inc_value('SkinBase', 'Build/video.inc'), data[f_len:])):
        assert dst % 4 == 0
        z = zlib.compress(part, 9)
        assert zlib.decompress(z) == part
        out += struct.pack('<II', CMD_INFLATE, dst) + z + bytes(-len(z) % 4)
    # Длина — кратная 256: тогда Z80 сдвигает REG_CMD_WRITE порциями по 256
    # байт и меняет только старший байт указателя. Регистр пишется побайтно, и
    # работающий сопроцессор может прочитать его недописанным: при смене обоих
    # байт (#0FC -> #100) он увидел бы указатель позади себя и стал бы читать
    # старые байты кольца. Добивка — ещё одна CMD_INFLATE: несжатый поток zlib
    # (блок stored) с первыми байтами области F на их же место.
    pad = -len(out) % 256
    if pad:
        if pad < 20:
            pad += 256
        n = pad - 19                        # 8 + 2 + 5 + n + 4 = pad
        z = (b'\x78\x01\x01' + struct.pack('<HH', n, n ^ 0xFFFF) + data[:n]
             + struct.pack('>I', zlib.adler32(data[:n])))
        assert zlib.decompress(z) == data[:n] and 8 + len(z) == pad
        out += struct.pack('<II', CMD_INFLATE, f_base) + z
    assert len(out) % 256 == 0
    Path('Build/finz.bin').write_bytes(out)
    return len(out)

def pages(name):
    return (Path('Build',name).stat().st_size+BANK-1)//BANK

def assemble():
    sdk=Path(os.environ.get("ZXTOOLS",r"E:\zx\z80\tsconf_project\exe"))
    ts=Path(os.environ.get("TSLIB",r"E:\zx\R-Type VDAC2\Docs\TSLib\Include"))
    gfx=Path('Build/video.bin').read_bytes()
    assert 0<len(gfx)<=64*BANK and len(gfx)%BANK==0
    # The FM streams, then the General Sound samples: one after another from FM.
    fm=[FM]
    for i in range(FM_TRACKS):
        fm.append(fm[-1]+pages(f'fm{i}.bin'))
    gs=fm.pop()
    # Then the three-voice AY streams for one AY: two pages a track, like the five-voice ones.
    one=gs+pages('gsfx.bin')
    # Then the winter/New Year sprites for the swap block R (Build/skins.bin)
    # and the page with their code and tables (Build/skin.bin).
    skin=one+20
    skin_code=skin+pages('skins.bin')
    snow=skin_code+1        # page with the snowfall code, pool and noise (Build/snow.bin)
    # The New Year finale: its code page (Build/fincode.bin), then the atlases
    # it uploads into RAM_G regions F and R (Build/finale.bin, tools/finale.py).
    fin_code=snow+1
    fin_data=fin_code+1
    fin_z=inflate_commands()            # Build/finz.bin — сжатый финал
    assert fin_data+pages('finz.bin')<=LOADER_PAGES[0]
    # The finale effects page (Build/fx.bin): one of the free low pages.
    fx=8
    # The finale's RAM_DL tile tails (Build/fintail.bin): another free low page.
    fin_tail=7
    # The finale tree part tables (Build/fintree.bin, three pages): free low pages too.
    fin_tree=9
    # The finale zoom tile chunks (Build/finzoom_ru.bin, finzoom_en.bin, three pages each).
    zoom_ru,zoom_en=1,12
    spgini=['Desc = Buratino - New Secret','Start = 0x5000','Stack = 0x4EFF','Resident = 0x4F00','Page3 = 0','Clock = 2','INT = 0','Pager = 0x0','Compression = 0']
    # Сначала план: какой файл на какой странице (block), потом — после
    # сборки кода — строки spg.ini (place).
    occupied={}
    plan=[]
    def block(page, filename, address=0):
        assert page not in LOADER_PAGES, (f'страница #{page:02X} занята загрузчиком WC', filename)
        if page in occupied:
            raise ValueError(f'Page {page:02x} overlap: {occupied[page]}, {filename}')
        occupied[page]=filename
        plan.append((page, filename, address))
    def place(page, filename, address=0):
        size=Path('Build',filename).stat().st_size
        assert 0<size<=BANK-(address%BANK), (filename,size)
        spgini.append(f'Block = #{address:04X}, #{page:02X}, Build/{filename}')
    block(5,'core.bin',0x5000)
    block(6,'data.bin')
    block(0,'world.bin',0x800)
    for i in range(len(gfx)//BANK):
        file=f'ft{i:02}.bin'
        Path('Build',file).write_bytes(gfx[i*BANK:(i+1)*BANK])
        block(VIDEO+i,file)
    for name,base in (('music',MUSIC),('one',one)):
        for i in range(10):
            data=Path(f'Build/{name}{i}.bin').read_bytes()
            assert 0<len(data)<=2*BANK,(name,i,len(data))
            for j in range((len(data)+BANK-1)//BANK):
                file=f'{name}{i}_{j}.bin'
                Path('Build',file).write_bytes(data[j*BANK:(j+1)*BANK])
                block(base+2*i+j,file)
    def spread(first,name):
        data=Path('Build',name).read_bytes()
        for j in range(pages(name)):
            file=f'{Path(name).stem}_{j}.bin'
            Path('Build',file).write_bytes(data[j*BANK:(j+1)*BANK])
            block(first+j,file)
    for i,p in enumerate(fm):
        spread(p,f'fm{i}.bin')
    spread(gs,'gsfx.bin')
    spread(skin,'skins.bin')
    block(skin_code,'skin.bin')
    block(snow,'snow.bin')
    block(fin_code,'fincode.bin')
    block(fx,'fx.bin')
    block(fin_tail,'fintail.bin')
    spread(fin_tree,'fintree.bin')
    spread(zoom_ru,'finzoom_ru.bin')
    spread(zoom_en,'finzoom_en.bin')
    spread(fin_data,'finz.bin')
    block(DIALOG,'dialog_ru0.bin')
    block(DIALOG+25,'dialog_en0.bin')
    block(DIALOG+26,'dialog_ru1.bin')
    block(DIALOG+27,'dialog_en1.bin')
    block(DIALOG+1,'sky.bin')
    block(DIALOG+2,'body.bin')
    motion=Path('Build/motion.bin').read_bytes()
    assert len(motion)==22*BANK
    for i in range(22):
        name=f'motion{i:02}.bin'
        Path('Build',name).write_bytes(motion[i*BANK:(i+1)*BANK])
        block(DIALOG+3+i,name)
    # Запись снегопада (Build/snowrec.bin, tools/story.py snow_tables) — по
    # свободным страницам ниже #E0, сверху вниз, потом 15..1, потом #E0..#F3
    # (страницы с #E0 не пропускают некоторые загрузчики SPG).
    snow_rec=pages('snowrec.bin')
    order=list(range(0xDF,15,-1))+list(range(15,0,-1))+list(range(LOADER_PAGES[0]-1,0xDF,-1))
    free=[q for q in order if q not in occupied]
    assert len(free)>=snow_rec, (snow_rec, free)
    rec_pages=free[:snow_rec]
    layout=(f'VideoBase equ {VIDEO}\nMusicBase equ {MUSIC}\nDialogPage equ {DIALOG}\nDialogMorePage equ {DIALOG+25}\nSkyPage equ {DIALOG+1}\nBodyPage equ {DIALOG+2}\nMotionBase equ {DIALOG+3}\n'
        +''.join(f'FmPage{i} equ {p}\n' for i,p in enumerate(fm))+f'GsBase equ {gs}\nMusicOneBase equ {one}\nSkinPage equ {skin}\nSkinCodePage equ {skin_code}\nSnowPage equ {snow}\n'
        +f'FinCodePage equ {fin_code}\nFinDataPage equ {fin_data}\nFinZLen equ {fin_z}\nFxPage equ {fx}\nFinTailPage equ {fin_tail}\nFinTreePage equ {fin_tree}\nFinZoomPageRu equ {zoom_ru}\nFinZoomPageEn equ {zoom_en}\n')
    layout+=''.join(f'SnowRec{k} equ #{q:02X}\n' for k,q in enumerate(rec_pages))
    Path('Build/layout.inc').write_text(layout)
    sp.run([sdk/"sjasmplus/sjasmplus.exe","--nologo","--syntax=ab",f"--inc={ts}","--sym=Build/game.sym","--lst=Build/game.lst","src/main.asm"],check=True)
    data=Path('Build/snowrec.bin').read_bytes()
    for k,q in enumerate(rec_pages):
        file=f'snowrec_{k}.bin'
        Path('Build',file).write_bytes(data[k*BANK:(k+1)*BANK])
        block(q,file)
    for page,filename,address in plan:
        place(page,filename,address)
    Path("Build/spg.ini").write_text('\n'.join(spgini)+'\n')
    sp.run([sdk/"spgbld/spgbld.exe","-b","Build/spg.ini","Build/Buratino_VDAC2_4.spg"],check=True)
    # The keys and the joystick, to go with the image (UTF-8, CRLF).
    Path('Build/readme.txt').write_bytes(Path('docs/readme.txt').read_bytes())
if __name__=="__main__":assemble()

