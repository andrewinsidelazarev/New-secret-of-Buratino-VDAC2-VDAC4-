"""Search with real Z80 update() transitions, then replay from the title with only Kempston input."""
from collections import deque
from heapq import heappush,heappop
from pathlib import Path
from itertools import groupby
import json
from check import Machine,sym
import story

def position(m):
    return m.val('street'),m.val('column')

def search(m,goals):
    # Snapshot game variables only. Code and the world tables are read-only.
    state=slice(sym['held'] if sym['held']<sym['tick'] else sym['tick'],sym['rowBuf']+256)
    def save():return bytes(m.m[state])
    def restore(data):m.m[state]=data
    def step(key):m.step(key)
    def segment(key):
        start=position(m)
        out=[]
        for _ in range(34):
            step(key|32)
            out.append(key|32)
            if m.val('mode')!=1:
                if m.val('mode')==4 and m.m[sym['flags']+60]:
                    return out
                if m.val('mode')!=2:return []
                step(0); step(64)
                out.extend([0,64])
                if m.val('mode')==1 and position(m)==start and m.val('immune'):
                    # The ghost speaks without teleporting the player. Complete
                    # the interrupted step using the game's own grace period.
                    continue
                return out if m.val('mode')==1 else []
            if position(m)!=start:
                if key>=4:
                    if m.val('direction')<4:return out
                elif (key==1 and m.val('heroX')>=116) or (key==2 and m.val('heroX')<=140):
                    return out
            if m.val('direction')==0:return []
        return []

    def cross_to_stairs():
        # Wait at the western door until both guards leave a gap at the ladder.
        origin=save()
        for wait in range(240):
            restore(origin)
            path=[]
            for _ in range(3):
                part=segment(1)
                if not part:break
                path+=part
            if position(m)==(31,15):
                part=segment(8)
                if position(m)==(30,15) and part:
                    return bytes(wait)+bytes(path+part)
            restore(origin)
            step(0)
            origin=save()
        raise RuntimeError('No gap between the theatre guards')

    keys=bytes([0,16,0,64])
    for key in keys:step(key)
    assert m.val('mode')==1
    graph=story.links()
    for goal in goals:
        if m.m[sym['flags']+goal]:continue
        targets={(r,x) for r,x,req,gain,_,_ in story.events if gain==goal and all(m.m[sym['flags']+f] for f in req)}
        start=position(m)
        dist={target:0 for target in targets}
        pending=deque(targets)
        while pending:
            p=pending.popleft()
            for dest in graph.get(p,{}).values():
                if dest not in dist:
                    dist[dest]=dist[p]+1
                    pending.append(dest)
        queue=[(0,start,b'',save())]
        seen=set()
        while queue:
            _,pos,path,data=heappop(queue)
            restore(data)
            if goal in (40,41) and pos==(31,12):
                path+=cross_to_stairs()
                pos=position(m)
                data=save()
            if pos in targets:
                step(0);step(16)
                if m.m[sym['flags']+goal]:
                    path+=bytes([0,16])
                    if m.val('mode')==2:
                        step(0);step(64)
                        path+=bytes([0,64])
                    break
                restore(data)
            for k,dst in graph.get(pos,{}).items():
                if dst in seen:continue
                if not story.gate_open((*pos,k),lambda f:m.m[sym['flags']+f]):continue
                restore(data)
                seq=segment(k)
                if not seq:
                    restore(data)
                    continue
                target=position(m)
                if m.m[sym['flags']+goal]:
                    queue.clear()
                    path+=bytes(seq)
                    break
                if target in seen:continue
                seen.add(target)
                heappush(queue,(len(path)+len(seq)+dist.get(target,9999)*12,target,path+bytes(seq),save()))
            if m.m[sym['flags']+goal]:
                break
        else:
            raise RuntimeError((goal,start,targets,len(seen),sorted(seen,key=lambda z:dist.get(z,10000))[:8]))
        keys+=path
        print('goal',goal,position(m),'frames',len(keys),'visited',len(seen),flush=True)
    return keys

def replay(keys):
    m=Machine()
    awarded=set()
    for i,k in enumerate(keys):
        m.step(k)
        if k in (64,16) or m.val('mode')==4:
            awarded.update(j for j in story.route if m.m[sym['flags']+j])
    assert m.val('mode')==4 and m.m[sym['flags']+60] and awarded.issuperset(story.route),(position(m),awarded)
    print('Kempston replay OK',len(keys),'updates',len(awarded),'milestones')
    Path('Build/route.bin').write_bytes(keys)
    path=[(key,len(list(g))) for key,g in groupby(keys)]
    Path('Build/route.json').write_text(json.dumps(path))

if __name__=='__main__':
    replay(search(Machine(),story.route))

