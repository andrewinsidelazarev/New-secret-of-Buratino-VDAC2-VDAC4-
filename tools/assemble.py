"""Package the TS-Conf image. Runtime page constants and the loader use one layout."""
from pathlib import Path
import subprocess as sp
import os

VIDEO, MUSIC, DIALOG, FM = 0x10, 0x50, 0x64, 0x80
BANK = 16384
FM_TRACKS = 8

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
    assert one+20<=256
    Path('Build/layout.inc').write_text(f'VideoBase equ {VIDEO}\nMusicBase equ {MUSIC}\nDialogPage equ {DIALOG}\nDialogMorePage equ {DIALOG+25}\nSkyPage equ {DIALOG+1}\nBodyPage equ {DIALOG+2}\nMotionBase equ {DIALOG+3}\n'
        +''.join(f'FmPage{i} equ {p}\n' for i,p in enumerate(fm))+f'GsBase equ {gs}\nMusicOneBase equ {one}\n')
    sp.run([sdk/"sjasmplus/sjasmplus.exe","--nologo","--syntax=ab",f"--inc={ts}","--sym=Build/game.sym","--lst=Build/game.lst","src/main.asm"],check=True)
    blocks=['Desc = Buratino - New Secret','Start = 0x5000','Stack = 0x4EFF','Resident = 0x4F00','Page3 = 0','Clock = 2','INT = 0','Pager = 0x0','Compression = 0']
    occupied={}
    def block(page, filename, address=0):
        size=Path('Build',filename).stat().st_size
        assert 0<size<=BANK-(address%BANK), (filename,size)
        if page in occupied:
            raise ValueError(f'Page {page:02x} overlap: {occupied[page]}, {filename}')
        occupied[page]=filename
        blocks.append(f'Block = #{address:04X}, #{page:02X}, Build/{filename}')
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
    Path("Build/spg.ini").write_text('\n'.join(blocks)+'\n')
    sp.run([sdk/"spgbld/spgbld.exe","-b","Build/spg.ini","Build/Buratino_VDAC2_4.spg"],check=True)
    # The keys and the joystick, to go with the image (UTF-8, CRLF).
    Path('Build/readme.txt').write_bytes(Path('docs/readme.txt').read_bytes())
if __name__=="__main__":assemble()

