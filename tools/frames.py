"""Frame checks for the actual SPG. Optional external reference is kept separate."""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
from PIL import Image
from check import Machine, sym
from verify import Budget

CLOCKS=14_000_000*1344*806//64_000_000
OUT=Path('Build/frames')

def compare(path):
    """The input CSV has one lossless 4:3 reference PNG and one key mask per frame."""
    from ft812_offscreen import FT812Offscreen
    m=Machine()
    ft=FT812Offscreen()
    OUT.mkdir(exist_ok=True)
    total=bad=0
    first=None
    try:
        ft.write(0x302040,(806).to_bytes(2,'little'))
        ft.write(0,m.ram[:sym['VideoPages']*16384])
        with path.open(encoding='utf-8-sig',newline='') as f, (OUT/'diff.csv').open('w',newline='') as log:
            table=csv.writer(log)
            table.writerow(['frame','reference','mask','different_pixels','max_error','z80_tstates'])
            for row in csv.DictReader(f):
                keys=int(row['mask'],0)
                assert 0<=keys<=255
                expected=Image.open(path.parent/row['png']).convert('RGB')
                if expected.size==(512,384):
                    expected=expected.resize((1024,768),Image.Resampling.NEAREST)
                if expected.size!=(1024,768):raise ValueError((row['png'],expected.size))
                actual=ft.render(m.frame(keys)).convert('RGB')
                diff=np.abs(np.asarray(expected,dtype=np.int16)-np.asarray(actual,dtype=np.int16))
                n=int(np.count_nonzero(diff.any(axis=2)))
                table.writerow([total,row['png'],keys,n,diff.max(),m.elapsed])
                if n:
                    bad+=1
                    if first is None:
                        first=total
                        actual.save(OUT/f'port_{total:06}.png')
                        Image.fromarray(diff.astype(np.uint8)).save(OUT/f'error_{total:06}.png')
                total+=1
    finally:
        ft.close()
    if not total:raise ValueError('No frames in CSV')
    print('Compared',total,'frames, different:',bad,'first:',first)
    if bad:raise SystemExit(1)


def check_motion(m,b):
    # Independent reference for positions and body selection based on
    # HeroModule.UpdateHeroes, HeroUnit.UpdateUnit and UpdateVisualization.
    # This is NOT a capture of the Unity framebuffer.
    def word(s):
        return int.from_bytes(m.m[sym[s]:sym[s]+2],'little')
    def sprite(data,y):
        offset=data.index(bytes(m.m[sym['HudDL']:sym['HudDL']+sym['HudDLLen']]))
        v=int.from_bytes(data[offset-4:offset],'little')
        assert v>>30==1 and (v>>15)&32767==432
        assert (v&32767)==y,(y,v&32767)
        return data[offset-20:offset-4]
    def descriptor(n):
        pos=sym['HeroDL']+16*n
        return bytes(m.m[pos:pos+16])
    stats=[]
    def frame(keys,label):
        data=m.frame(keys)
        stats.append((m.elapsed,label))
        b.measure(data,label)
        assert 0<m.elapsed<=CLOCKS,(label,m.elapsed,CLOCKS)
        return data

    for key in (1,2,33,34):
        m.call('gameInit')
        for k in (0,16,0,64,0):frame(k,'start')
        assert m.val('mode')==1 and m.val('street')==31
        assert not any(m.m[sym['actors']+i*12+2] for i in range(10))
        sign=1 if key&1 else -1
        start=18.0
        fast=bool(key&32)
        moving=False
        for n in range(1,37):
            prev=word('heroX')/256
            data=frame(key,'walk '+str(key)+' '+str(n))
            # Both speeds move on every refresh from the first input frame.
            x=start+sign*n*(8 if fast else 4)*1344*806/64_000_000
            assert word('heroX')==round(x*256),(n,key,x,word('heroX'))
            physical=word('pixel')*2+(m.val('oddPixel')>>1)
            assert physical==int(x*128+.5),(n,key,physical,x)
            if prev!=word('heroX')/256:
                body_index=(2 if sign>0 else 5)+int(prev*1.7769999504089355%3)
                moving=True
            if not moving:
                assert sprite(data,304)==descriptor(0)
                continue
            # The bur_right body has three zero-slope keys at 0,2,4.
            phase=(sign*word('heroX')/256+1/30)%4
            t=min(phase,4-phase)/2
            lift=0.05*t*t*(3-2*t)
            body=sprite(data,round((192-64*lift)*2)-80)
            assert body==descriptor(body_index)
        # Walking back restores the position exactly at both speeds.
        for _ in range(4):frame(0,'first stop')
        for _ in range(36):frame((3-(key&3))|(key&32),'reverse')
        for _ in range(4):frame(0,'second stop')
        assert word('heroX')==18*256 and m.val('oddPixel')==0,(key,word('heroX'))
    for fast in (0,32):
        m.call('newGame')
        frame(0,'start climb')
        frame(64,'skip')
        frame(0,'ready')
        for _ in range(4):frame(8,'up beside the door')
        assert m.val('direction')==0 and word('heroY')==0
        for _ in range(7):frame(1,'approach door')
        for _ in range(4):frame(0,'stop in door')
        for k,row in ((8,30),(4,31)):
            frames=0
            while True:
                data=frame(k|fast,'climb '+str(k|fast))
                frames+=1
                y=int.from_bytes(m.m[sym['heroY']:sym['heroY']+2],'little',signed=True)
                sprite(data,round(384-y/2)-80)
                if m.val('direction')==0 and m.val('street')==row:break
                assert frames<38
            assert m.val('street')==row and y==0
            for _ in range(4):frame(0,'landing')
    # Four independent original tile periods, including intervals under 1/5 s.
    m.call('animInit')
    for tick in range(4096):
        for tile,ms,alt in [(4,250,1),(132,270,2),(34,200,0),(213,125,20)]:
            phase=(tick*8463//(500*ms))%2
            assert m.m[sym['curAnimTile']+tile]==(alt if phase else 255),(tile,tick)
        m.call('animStep')
    return dict(motion_frames=len(stats),animation_ticks=4096,
                max_tstates=max(stats)[0],peak_at=max(stats)[1],budget=CLOCKS)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--reference',type=Path,help='CSV columns png,mask. One row per frame, starting at title.')
    args=ap.parse_args()
    if args.reference:
        compare(args.reference.resolve())
    else:
        b=Budget()
        stats=check_motion(Machine(),b)
        stats['max_line']=b.worst
        stats['reference']='R8 motion equations and animation keys, no Android framebuffer'
        OUT.mkdir(exist_ok=True)
        (OUT/'motion.json').write_text(json.dumps(stats,indent=2))
        print(stats)

