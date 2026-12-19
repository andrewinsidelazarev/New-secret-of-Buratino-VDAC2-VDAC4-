"""Replay a recorded Kempston pad sequence on the actual SPG from cold start:
in Russian and in English on a machine without a sound card, then on a machine
with a ZX-MultiSound, where the music is FM and the effects go to General Sound."""
from pathlib import Path
import json
import csv
from hashlib import sha256
from check import Machine, GeneralSound, sym
from frames import CLOCKS
from verify import Budget
import story

def run(english=False,cards=False):
    keys=Path('Build/route.bin').read_bytes()
    suffix='_en' if english else '_fm' if cards else ''
    if english:
        # Change language via a real Kempston right press on the first frame.
        assert keys[:2]==bytes((0,16))
        keys=bytes([1])+keys[1:]
        Path('Build/route_en.bin').write_bytes(keys)
    gs=GeneralSound() if cards else None
    m=Machine(gs,tsfm=cards)
    assert m.val('fmCard')==m.val('gsOn')==int(cards)
    b=Budget()
    peak=(0,0)
    record={}
    for i,k in enumerate(keys):
        data=m.frame(k)
        peak=max(peak,(m.elapsed,i))
        b.measure(data,f'input frame {i}')
        for flag in story.route:
            if flag not in record and m.m[sym['flags']+flag]:
                record[flag]=i
        if not i%2000:
            print('input',i,'street',m.val('street'),'column',m.val('column'),'milestones',len(record),flush=True)
    assert m.val('mode')==4 and set(record)==set(story.route) and m.m[sym['flags']+60]
    for k in (0,64):
        b.measure(m.frame(k),'finale')
    assert m.val('mode')==6
    assert m.val('language')==int(english)
    report=dict(language='en' if english else 'ru',spg_sha256=sha256(Path('Build/Buratino_VDAC2_4.spg').read_bytes()).hexdigest(),
                input_sha256=sha256(keys).hexdigest(),frames=len(keys),rewards=record,mode=m.val('mode'),
                peak_tstates=peak[0],peak_frame=peak[1],tstates_budget=CLOCKS,
                max_line=b.worst,line_budget=1344,max_dl=b.maxdl,
                sound='FM + General Sound' if cards else 'AY')
    if cards:
        # Every effect went to General Sound, in a left and a right channel.
        assert gs.played and not m.val('gsLost') and m.val('fmOn')
        report['general_sound_effects']=len(gs.played)//2
    Path(f'Build/frames/replay{suffix}.json').write_text(json.dumps(report,indent=2))
    if not cards:
        with Path(f'Build/frames/input{suffix}.csv').open('w',newline='') as f:
            rows=csv.writer(f)
            rows.writerow(('png','mask'))
            for i,k in enumerate(keys):
                rows.writerow((f'{i:05}.png',k))
    print(report)
    assert peak[0]<=CLOCKS

    return record

if __name__=='__main__':
    ru=run()
    en=run(True)
    assert ru==en, 'Language must not alter the route'
    assert run(cards=True)==ru, 'The sound card must not alter the route'

