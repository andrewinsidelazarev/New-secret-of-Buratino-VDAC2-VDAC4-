"""BU2 uses two layers of 16 circular streets, 64 columns, four tiles high."""
from pathlib import Path
from collections import deque
maps=b''.join(Path(f'assets/maps/BU2_L{i}.bin').read_bytes() for i in range(2))
assert len(maps)==8192
H,U,D,P=1,2,4,8
flags=bytearray(256)
for bits,tiles in (
 (H,[9,30,36,40,73,74,86,137,158,168,201,224,236,239,240,252]),
 (H|D,[10,41,138,169,225,237,241]),(H|U,[11,19,42,84,85,139,147,164,170,226,238,242]),
 (H|U|D,[111,127,255]),(H|U|D|P,[110]),(U|D,[123]),(U|D|P,[27,155,163,211])):
    for t in tiles:flags[t]=bits

def tile(row,x,y=3):return maps[row*256+64*y+x]
def moves(row,x):
    foot=tile(row,x)
    mid=tile(row,x,2)
    result=flags[foot] & H
    if foot in [76,45,89,99,227,250,44,28,87,43,48] or (row,x)==(27,30):result|=H
    if not result:return 0
    if (row,x)==(10,22):return result|D|P
    if flags[foot]&P:return result|D|P
    if flags[mid]&P:return result|U|P
    if (row,x)==(23,42):return result|U|P
    if (row,x)==(7,42):return result|D|P
    if (row,x)==(12,20):return result|U
    if flags[foot]&D and foot!=255:result|=D
    if flags[foot]&U and (flags[mid]&U or mid in (122,114,18,63,207,39,194)) and foot!=255:result|=U
    return result

def destinations(r,x):
    f=moves(r,x)
    for dx in [-1,1]:
        k=(x+dx)%64
        if moves(r,k)&H:yield r,k
    for bit,dy in [(U,-1),(D,1)]:
        if f&bit:
            target=r^16 if f&P else (r&16)|((r+dy)%16)
            if moves(target,x)&H:yield target,x

def paths(start):
    seen={start:[]}
    q=deque([start])
    while q:
        node=q.popleft()
        for nex in destinations(*node):
            if nex not in seen:
                seen[nex]=seen[node]+[nex]
                q.append(nex)
    return seen

if __name__=='__main__':
    seen=paths((31,18))
    for r in range(32):
        print(f'{r:02}', ''.join('X' if (r,x) not in seen and moves(r,x)&H else '#' if not moves(r,x)&H else 'P' if moves(r,x)&P else '^' if moves(r,x)&U else 'v' if moves(r,x)&D else '.' for x in range(64)))
    print(len(seen))
    for r in range(32):
        print(r,[(x,tile(r,x,2),tile(r,x)) for x in range(64) if moves(r,x)&(U|D) and not moves(r,x)&P and (not (moves((r&16)|((r+(-1 if moves(r,x)&U else 1))%16),x)&H))])
