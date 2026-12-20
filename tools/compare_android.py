"""Compare Android R8 opening screens and three timestamped gameplay clips against the SPG."""
import csv, json, hashlib
from pathlib import Path
from PIL import Image
import numpy as np
from ft812_offscreen import FT812Offscreen
from check import Machine, sym
from verify import Budget
from frames import CLOCKS
from scroll import measure_walk

REFERENCE=Path('assets/reference/android_R8')
OUTPUT=Path('Build/frames/android_R8')
PERIOD_US=16926   # 1344 * 806 at 64 MHz

def read_csv(path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f))

def compare(lang):
    folder=REFERENCE/lang/'11_walk'
    out=OUTPUT/lang
    out.mkdir(parents=True,exist_ok=True)
    m=Machine()
    ft=FT812Offscreen()
    b=Budget()
    try:
        ft.write(0x302040,(806).to_bytes(2,'little'))
        ft.write(0,m.ram[:sym['VideoPages']*16384])
        letter_errors={}
        def measure(data,ref,snapshot=None,walking=False):
            want=np.asarray(Image.open(ref).convert('RGB'))
            if want.shape!=(768,1024,3):
                raise ValueError(ref)
            actual=ft.render(data).convert('RGB')
            if snapshot:
                actual.save(out/(snapshot+'.png'),compress_level=2)
            if snapshot in ('intro','intro_2','intro_3','intro_4','intro_5'):
                # One centre sample per 4x4 source pixel. Compare the black ink
                # only inside the cyan field, separately from the full RGB test.
                def ink(a):
                    return a[34:480:4,34:992:4,1] < 128
                letter_errors[snapshot]=int(np.count_nonzero(ink(want)!=ink(np.asarray(actual))))
            diff=np.abs(want.astype(np.int16)-np.asarray(actual))
            metrics=(int(np.count_nonzero(diff.any(axis=2))),int(diff.max()),round(float(diff.mean()),5))
            if walking:
                # The cyan shoe silhouettes are visible below the black
                # theatre floor line even while the scenery moves.
                def shoes(a):
                    r,g,b=a[415:454,448:576].transpose(2,0,1)
                    return (r<80)&(g>120)&(b>120)
                missed=int(np.count_nonzero(shoes(want)!=shoes(np.asarray(actual))))
                metrics+=(missed,round(float(diff[512:].mean()),5))
            return metrics
        title=measure(m.frame(),folder.parent/'08_title/00300.png','title')
        if lang=='en':
            m.frame(1)
            m.frame()
        intro=measure(m.frame(16),folder.parent/'09_intro'/('00025.png' if lang=='ru' else '00026.png'),'intro')
        opening=[('title','08_title',300,*title),('intro_1','09_intro',25 if lang=='ru' else 26,*intro)]
        for page,number in enumerate([50,123,181,250,300],start=2):
            m.frame()
            key=f'intro_{page}' if page<=5 else 'intro_menu'
            result=measure(m.frame(16),folder.parent/'09_intro'/f'{number:05}.png',key)
            opening.append((key,'09_intro',number,*result))
        assert m.val('introOption')==1
        for k in (0,4,0,16):
            data=m.frame(k)
        assert m.val('mode')==2 and m.val('introOption')==0
        opening.append(('music','10_entry',100,*measure(data,folder.parent/'10_entry/00100.png','music')))
        m.frame()
        m.frame(16)
        with (out/'opening.csv').open('w',newline='') as f:
            log=csv.writer(f)
            log.writerow(['spg_screen','android_clip','android_frame','different_pixels','max_abs_channel','mean_abs_channel'])
            log.writerows(opening)
        # Camera anchor is the idle theatre after mobile Fire has faded.
        for _ in range(30):
            data=m.frame()
        assert m.val('language')==int(lang=='en') and m.val('mode')==1 and m.val('street')==31
        def sequence(machine,data,clip,label):
            m=machine
            folder=REFERENCE/lang/clip
            frames=read_csv(folder/'frames.csv')
            events=read_csv(folder/'events.csv')
            assert all(int(r['seq_gap'])==0 for r in frames)
            n=pos=mask=peak=0
            differences=[]
            (out/label).mkdir(exist_ok=True)
            with (out/(label+'.csv')).open('w',newline='') as f:
                log=csv.writer(f)
                columns=['android_png','android_us','spg_frame','spg_us','mask','mode','street','column','hero_x_256','camera_px',
                         'different_pixels','max_abs_channel','mean_abs_channel']
                if label=='walk':columns+=['shoe_mask_different','hud_mean_abs_channel']
                log.writerow(columns)
                for i,r in enumerate(frames):
                    t=int(r['time_us'])
                    # Advance to the latest *presented* refresh, without sampling future input.
                    while (n+1)*PERIOD_US<=t:
                        n+=1
                        while pos<len(events) and int(events[pos]['time_us'])<=n*PERIOD_US:
                            mask=int(events[pos]['mask'])
                            pos+=1
                        data=m.frame(mask)
                        peak=max(peak,m.elapsed)
                        assert m.elapsed<=CLOCKS
                        b.measure(data,f'{lang} {n}')
                    diff=measure(data,folder/r['png'],f'{label}/{i:05}',label=='walk')
                    if i%60==0:
                        (out/f'{label}_{i:05}.png').write_bytes((out/label/f'{i:05}.png').read_bytes())
                    differences.append(diff)
                    x=int.from_bytes(m.m[sym['heroX']:sym['heroX']+2],'little')
                    camera=2*int.from_bytes(m.m[sym['pixel']:sym['pixel']+2],'little')+(m.val('oddPixel')>>1)
                    log.writerow([r['png'],t,n,n*PERIOD_US,mask,m.val('mode'),m.val('street'),m.val('column'),x,camera,*diff])
            assert pos==len(events)
            metrics=dict(android_frames=len(frames),spg_intervals=n,peak_tstates=peak,
                        exact_frames=sum(d[0]==0 for d in differences),
                        first_different=next((i for i,d in enumerate(differences) if d[0]),None),
                        initial_different_pixels=differences[0][0],initial_mean_abs_channel=differences[0][2],
                        mean_abs_channel=round(sum(d[2] for d in differences)/len(differences),5))
            if label=='walk':
                metrics['shoe_mask_mean_different']=round(float(np.mean([d[3] for d in differences])),3)
                metrics['hud_mean_abs_channel']=round(float(np.mean([d[4] for d in differences])),5)
            return metrics
        walk=sequence(m,data,'11_walk','walk')
        measure_walk(folder,out)

        def start_scene(buttons):
            # All three recordings have independent starting points. Recreate
            # each one by actual controller input from a fresh SPG.
            game=Machine()
            for k in [int(lang=='en'),16,0,64,0]+buttons+[0]*35:
                dl=game.frame(k)
            return game,dl

        game,data=start_scene([1,2])
        assert game.val('street')==31 and game.val('facing')==2
        bag=sequence(game,data,'12_crossing','inventory')
        assert game.val('mode')==3 and game.val('item')==0   # меню №50, курсор на «Ничего»
        game,data=start_scene([1]*7+[0,8])
        assert game.val('street')==30 and game.val('direction')==0
        stairs=sequence(game,data,'13_stairs','stairs')
        assert game.val('street')==31 and game.val('direction')==0
        parts=[walk,bag,stairs]
        result=dict(language=lang,spg_sha256=hashlib.sha256(Path('Build/Buratino_VDAC2_4.spg').read_bytes()).hexdigest(),
                    android_frames=sum(p['android_frames'] for p in parts),spg_period_us=PERIOD_US,
                    prologue_ink_mismatches=letter_errors,pixel_count=1024*768,
                    exact_frames=sum(p['exact_frames'] for p in parts),
                    title_different_pixels=title[0],prologue_different_pixels=intro[0],
                    walk=walk,inventory=bag,stairs=stairs,worst_line=b.worst)
        print(result,flush=True)
        (out/'comparison.json').write_text(json.dumps(result,indent=2)+'\n')
    finally:
        ft.close()

if __name__=='__main__':
    for lang in ['ru','en']:
        compare(lang)
    from compare_view import build
    build()

