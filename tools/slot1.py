"""Replay display lists made by the SPG on the Tang Slot1 Verilator test bench."""
from pathlib import Path
import subprocess,struct,os,sys
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
import numpy as np
from check import Machine, sym, moving_scenes, localized_scenes, finish_intro
from slot_reference import raster
bench=Path(os.environ.get('VSYS',r'E:\zx\Tang Nano 20k VDAC\fpga\vdac2\sim\vsys\c145\vsys.exe'))
base=Path('Build/slot1').resolve()
base.mkdir(parents=True,exist_ok=True)
ram=base/'ramg.bin'
m=Machine()
ram.write_bytes(m.ram[:2*1024*1024])
frames={'title':m.frame(),'intro':m.frame(16)}
frames['theatre']=finish_intro(m)
m.frame()
frames['inventory']=m.frame(64)
m.frame()
m.frame(64)
m.set('street',27)
m.set('column',30)
m.call('enterRow')
m.m[sym['flags']+22]=0
frames['dungeon_dark']=m.render()
m.m[sym['flags']+22]=1
m.m[sym['flags']+59]=1
m.set('coins',3)
frames['dungeon_nv']=m.render()
frames.update(moving_scenes(m))
frames.update(localized_scenes(m))

def run(key):
    folder=base/key
    folder.mkdir(exist_ok=True)
    data=frames[key]
    trace=b'VTR1'+struct.pack('<I',2)
    for i in [0,1]:trace+=struct.pack('<5I',i,0,1400,0,len(data)//4)+data
    (folder/'trace.bin').write_bytes(trace)
    with (folder/'sim.log').open('wb') as log:
        subprocess.run([bench,'--trace','trace.bin','--ramg',ram,'--no-skip','--loop','--seconds','0.08','--dump','frame.hex'],cwd=folder,stdout=log,stderr=subprocess.STDOUT,check=True)
    out=bytearray()
    for word in (folder/'frame.hex').read_text().split():
        w=int(word,16)
        for p in (w,w>>16):
            r,g,b=p>>11&31,p>>5&63,p&31
            out.extend((r*255//31,g*255//63,b*255//31))
    result=Image.frombytes('RGB',(1024,768),bytes(out))
    result.save(folder/'output.png')
    # Match the Slot1 4x4 Bayer matrix and channel truncation, not an RGB tolerance.
    # 565 and 4444 pixels can overlap. Cross-check the independent renderer
    # against bt8xxemu before changing only the 4-bit alpha expansion.
    emu=np.asarray(Image.open('Build/'+key+'.png').convert('RGB'))
    assert np.array_equal(emu,raster(data,m.ram,slot=False)),key
    a=raster(data,m.ram,slot=True)
    mat=np.tile(np.array([[0,8,2,10],[12,4,14,6],[3,11,1,9],[15,7,13,5]]),(192,256))[...,None]
    t=np.minimum(a+(mat>>[1,2,1]),255)>>[3,2,3]
    expected=t*255//[31,63,31]
    wrong=int(np.count_nonzero(np.any(np.asarray(result)!=expected,axis=2)))
    print(key,'RGB565 pixel mismatches',wrong,flush=True)
    assert wrong==0,(key,wrong)
    assert 'late_fresh_frames=0 state_overrun=0' in (folder/'sim.log').read_text(encoding='utf-8',errors='replace')
with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(run,sys.argv[1:] or frames))
