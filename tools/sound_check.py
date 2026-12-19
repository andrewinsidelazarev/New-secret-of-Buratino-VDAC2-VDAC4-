"""Check every Z80 music tick against the independent stream decoders, including wraps,
on the kinds of machine the game tells apart:
  YM2203 and General Sound (a ZX-MultiSound)   FM streams, General Sound effects
  General Sound, AY on the sound ports         AY streams, General Sound effects
  YM2203, no General Sound (a TurboSound FM)   FM streams, effects on the SSG part
  neither (TurboSound, two AY)                 AY streams, AY effects
  one AY, no TurboSound                        three-voice AY streams, effects on its channel C"""
import hashlib
import json
from pathlib import Path
import wave
import numpy as np
from check import Machine, GeneralSound, sym
from music import FPS, AY_CLOCK
from effects import EFFECTS,extract,gs_samples,GS_NOTE
import fm_music


def decode(data):
    voices=[(0,0)]*5
    i=0
    while True:
        h=data[i]
        i+=1
        if h==255:
            assert i==len(data)
            break
        if h&128:
            assert 0<h&127<127
            for _ in range(h&127):
                yield tuple(voices),0
            continue
        for c in range(5):
            if h&(1<<c):
                v=data[i]
                i+=1
                p=voices[c][0]
                if v>=16:
                    p=(v&15)*256+data[i]
                    v>>=4
                    i+=1
                assert not v or p
                voices[c]=(p,v)
        yield tuple(voices),h>>5


def preview(samples,file):
    # Approximation for listening without an emulator. Integrate square
    # waves at 4x, centre the bass and pan the two lead/harmony pairs.
    rate=44100
    rng=np.random.default_rng(550)
    phase=np.zeros(6)
    signal=[]
    for i,(voices,noise,drum) in enumerate(samples):
        n=(round((i+1)*rate/FPS)-round(i*rate/FPS))*4
        mix=np.zeros((n,2))
        for c,(period,vol) in enumerate(voices+((noise,drum),)):
            if not vol:continue
            amp=10**((vol-13)*3/20)
            step=AY_CLOCK/(16*max(period,1)*rate*4)
            t=phase[c]+np.arange(n)*step
            if c==5:
                wavelet=rng.choice([-1.,1.],size=int(t[-1])+1)[t.astype(int)]
            else:
                wavelet=1.-2.*((t%1)>=.5)
            phase[c]=(phase[c]+n*step)%1
            pan=(.65,.35,.5,.3,.7,.5)[c]
            mix+=wavelet[:,None]*amp*np.array([pan,1.-pan])
        signal.append(mix.reshape(-1,4,2).mean(axis=1))
    with wave.open(str(file),'wb') as f:
        f.setparams((2,2,rate,0,'NONE','NONE'))
        f.writeframes(np.clip(np.vstack(signal)*9000,-32767,32767).astype('<i2').tobytes())


def check_multisound():
    """-> report. The FM streams tick by tick, the AY tracks on the same chips
    and the effects as General Sound samples."""
    gs=GeneralSound()
    m=Machine(gs,tsfm=True)
    assert m.val('gsOn')==1 and m.val('fmCard')==1 and gs.resets==1 and gs.volume==0x40
    assert bytes(m.m[sym['hudSound']:sym['hudSound']+4])==b'FMGS'
    samples=gs_samples()
    assert Path('Build/gsfx.bin').read_bytes()==b''.join(samples)
    assert len(gs.samples)==len(samples)==len(EFFECTS)
    for fx,pcm in zip(gs.samples,samples):
        # The card reads these through its DAC when the effect starts: only
        # #80 is silent. The play command carries the note and the volume.
        assert bytes(fx['pcm'])==pcm and fx['note']==fx['volume']==fx['priority']==fx[0x46]==fx[0x47]==0x80
    # every track start keys the FM channels off and mutes the SSG part
    quiet=[(c,r,v) for c in (0,1) for r,v in
           [(0x2d,0),(0x27,0),(0x28,0),(0x28,1),(0x28,2),(8,0),(9,0),(10,0),(7,0x3f)]]
    report=[]
    for n,key in enumerate(fm_music.TRACKS):
        stream,ticks=fm_music.track(key)
        assert Path(f'Build/fm{n}.bin').read_bytes()==stream
        m.set('track',n)
        peak=0
        pages=set()
        for i,tick in enumerate(ticks+ticks[:8]):      # past the end: the track starts again
            m.ym.clear()
            m.call('sound')
            pages.add(m.val('musicPage'))
            expect=(quiet if i==0 else [])+tick
            assert m.ym==expect,(n,i,m.ym[:6],expect[:6])
            peak=max(peak,m.elapsed)
        assert m.val('fmOn')==1 and not gs.played
        assert sorted(pages)==list(range(sym[f'FmPage{n}'],sym[f'FmPage{n}']+(len(stream)+16383)//16384))
        item=dict(track=n,vgm=fm_music.source(key).name,bytes=len(stream),ticks=len(ticks),
                  writes=sum(map(len,ticks)),max_writes=max(map(len,ticks)),pages=sorted(pages),peak_tstates=peak)
        print(item,flush=True)
        report.append(item)
    # The barrel organ has no FM arrangement: an AY stream on the same chips.
    m.set('track',8)
    m.ym.clear()
    for i,(voices,hit) in enumerate(decode(Path('Build/music8.bin').read_bytes())):
        m.call('sound')
        for c,(period,vol) in enumerate(voices):
            ay=m.ay if c<3 else m.ay1
            assert ay[8+c%3]==vol and (not vol or ay[c%3*2]+256*ay[c%3*2+1]==period),(i,c,voices,ay)
        if i==400:break
    assert m.ym==quiet and m.val('fmOn')==0
    # An effect is a request; the next tick plays it in a left and a right channel.
    for i in range(len(EFFECTS)):
        gs.played.clear()
        m.cpu.a=i+1
        m.call('playSfx')
        assert not gs.played and m.val('gsRequest')==i+1
        m.call('sound')
        ch=m.val('gsChannel')
        assert gs.played==[(ch,i+1,GS_NOTE,0x40),(ch+2,i+1,GS_NOTE,0x40)],(i,gs.played)
        assert ch==1-i%2 and not m.val('gsRequest') and not m.val('gsLost')
        m.call('sound')
        assert len(gs.played)==2 and m.m[sym['sfxPtr']:sym['sfxPtr']+2]==b'\0\0'
    assert m.ym==quiet
    # Key M: the music stops at once, the effects go on, and switched back
    # on the track starts from its beginning.
    ticks=fm_music.track(fm_music.TRACKS[0])[1]
    m.set('track',0)
    for _ in range(3):m.call('sound')
    def key_m():
        m.set('extraPressed',8)
        m.ym.clear()
        m.call('sound')
        m.set('extraPressed',0)
    key_m()
    assert m.val('musicOff')==1 and m.ym==quiet
    m.ym.clear()
    gs.played.clear()
    m.cpu.a=1
    m.call('playSfx')
    for _ in range(5):m.call('sound')
    assert not m.ym and len(gs.played)==2
    key_m()
    assert m.val('musicOff')==0 and m.ym==quiet+quiet+ticks[0]
    return report

def check_gs_only():
    """General Sound but AY on the sound ports: the music stays on AY, the
    effects are General Sound samples."""
    gs=GeneralSound()
    m=Machine(gs)
    assert m.val('gsOn')==1 and m.val('fmCard')==0 and len(gs.samples)==len(EFFECTS)
    assert bytes(m.m[sym['hudSound']:sym['hudSound']+4])==b'AYGS'
    def voices_are(voices,where):
        for c,(period,vol) in enumerate(voices):
            ay=m.ay if c<3 else m.ay1
            assert ay[8+c%3]==vol and (not vol or ay[c%3*2]+256*ay[c%3*2+1]==period),(where,c,voices,ay)
    m.set('track',0)
    ticks=decode(Path('Build/music0.bin').read_bytes())
    for i in range(900):
        voices,hit=next(ticks)
        m.call('sound')
        voices_are(voices,i)
        if i in (200,500):
            # an effect goes to General Sound; AY channel C keeps the music's percussion
            gs.played.clear()
            m.cpu.a=1+i%5
            m.call('playSfx')
            assert m.val('gsRequest')==1+i%5 and m.m[sym['sfxPtr']:sym['sfxPtr']+2]==b'\0\0'
        if i in (201,501):
            assert len(gs.played)==2 and gs.played[0][1]==1+(i-1)%5
    assert not m.ym and m.val('fmOn')==0
    # Key M: the AY music stops, an effect still plays in General Sound.
    m.set('extraPressed',8)
    m.call('sound')
    m.set('extraPressed',0)
    assert m.val('musicOff')==1 and not any(ay[r] for ay in (m.ay,m.ay1) for r in (8,9,10))
    gs.played.clear()
    m.cpu.a=3
    m.call('playSfx')
    for _ in range(4):m.call('sound')
    assert len(gs.played)==2 and not any(ay[r] for ay in (m.ay,m.ay1) for r in (8,9,10))
    m.set('extraPressed',8)
    m.call('sound')
    m.set('extraPressed',0)
    voices_are(next(decode(Path('Build/music0.bin').read_bytes()))[0],'again')

def check_fm_only():
    """YM2203 without General Sound: FM music; the effects play on SSG channel
    C of the first chip, selected with its FM part left on."""
    m=Machine(tsfm=True)
    assert m.val('gsOn')==0 and m.val('fmCard')==1
    assert bytes(m.m[sym['hudSound']:sym['hudSound']+4])==b'FMAY'
    quiet=[(c,r,v) for c in (0,1) for r,v in
           [(0x2d,0),(0x27,0),(0x28,0),(0x28,1),(0x28,2),(8,0),(9,0),(10,0),(7,0x3f)]]
    rest=[(0,7,0xfc),(0,10,0)]              # no effect: channel C off
    def effect_writes(word):
        period,vol=word&4095,word>>12
        if period<=31:return [(0,6,period),(0,7,0xdc),(0,10,vol)]
        return [(0,7,0xf8),(0,4,period&255),(0,5,period>>8),(0,10,vol)]
    ticks=fm_music.track(fm_music.TRACKS[0])[1]
    m.set('track',0)
    playing=[]
    for i,tick in enumerate(ticks+ticks[:8]):
        if i in (300,2000,5000):
            n=i%len(EFFECTS)
            playing=extract(EFFECTS[n][1],EFFECTS[n][2])+[0]
            m.cpu.a=n+1
            m.call('playSfx')
            assert m.val('gsRequest')==0
        m.ym.clear()
        m.call('sound')
        word=playing.pop(0) if playing else None
        expect=(quiet if i==0 else [])+tick+(rest if not word else effect_writes(word))
        assert m.ym==expect,(i,m.ym[-6:],expect[-6:])
    assert m.val('fmOn')==1
    # The barrel organ: an AY stream; an effect then plays as on AY.
    m.set('track',8)
    voices=decode(Path('Build/music8.bin').read_bytes())
    frames=extract(EFFECTS[0][1],EFFECTS[0][2])
    for i in range(200):
        if i==100:
            m.cpu.a=1
            m.call('playSfx')
        m.ym.clear()
        m.call('sound')
        assert m.ym==(quiet if i==0 else []) and m.val('fmOn')==0
        if 100<=i<100+len(frames):assert m.ay1[10]==frames[i-100]>>12
    # Key M: silence, then an effect alone, on the chip's SSG part.
    m.set('track',0)
    m.call('sound')
    m.set('extraPressed',8)
    m.ym.clear()
    m.call('sound')
    m.set('extraPressed',0)
    assert m.val('musicOff')==1 and m.ym==quiet
    m.cpu.a=2
    m.call('playSfx')
    m.ym.clear()
    m.call('sound')
    assert not m.ym and m.ay1[10]==extract(EFFECTS[1][1],EFFECTS[1][2])[0]>>12

def check_one_ay():
    """One AY, no TurboSound, no General Sound: the three-voice streams
    (Build/oneN.bin) on A, B and C; a drum on C while the stream keeps C's
    voice silent; an effect borrows C and gives it back; key M."""
    m=Machine(one_ay=True)
    assert m.val('ayOne')==1 and m.val('fmCard')==0 and m.val('gsOn')==0
    assert bytes(m.m[sym['hudSound']:sym['hudSound']+4])==b'A1A1'
    peak=0
    for n in range(10):
        data=Path(f'Build/one{n}.bin').read_bytes()
        ticks=list(decode(data))
        assert len(ticks)==len(list(decode(Path(f'Build/music{n}.bin').read_bytes()))),n
        assert data[0]&7==7 and not data[0]&0x18,n
        m.set('track',n)
        drum=0;noise=None
        for i,(voices,hit) in enumerate(ticks+ticks[:4]):
            m.call('sound')
            peak=max(peak,m.elapsed)
            assert not any(v for _,v in voices[3:]),(n,i)
            for c,(period,vol) in enumerate(voices[:2]):
                assert m.ay[8+c]==vol and (not vol or m.ay[2*c]+256*m.ay[2*c+1]==period),(n,i,c)
            if hit:noise,drum=(14,10) if hit&2 else (4,7)
            period,vol=voices[2]
            if drum:
                assert vol==0 and m.ay[7]==0xdc and m.ay[10]==drum and m.ay[6]==noise,(n,i,drum,voices[2],m.ay)
            else:
                assert m.ay[7]==0xf8 and m.ay[10]==vol and (not vol or m.ay[4]+256*m.ay[5]==period),(n,i,voices[2],m.ay)
            drum=max(0,drum-3)
        assert not m.ay1,'nothing may reach a second chip'
    # An effect borrows channel C; when it ends, C plays the music's voice again.
    m.set('track',0)
    for _ in range(30):m.call('sound')
    frames=extract(EFFECTS[3][1],EFFECTS[3][2])
    m.cpu.a=4
    m.call('playSfx')
    for step in frames:
        m.call('sound')
        assert m.ay[10]==step>>12,(step,m.ay)
    m.call('sound')
    # whatever tick the track is at, C is the music's: mixer F8 and C's
    # registers as the player last wrote them for the stream
    shadow=list(m.m[sym['voiceC']:sym['voiceC']+3])
    assert m.ay[7]==0xf8 and [m.ay[4],m.ay[5],m.ay[10]]==shadow,(m.ay,shadow)
    # Key M: silence, and an effect still plays on C.
    key=lambda:(m.set('extraPressed',8),m.call('sound'),m.set('extraPressed',0))
    key()
    assert m.val('musicOff')==1
    for _ in range(20):
        m.call('sound')
        assert not any(m.ay[r] for r in (8,9,10))
    key()
    assert m.val('musicOff')==0
    print('one AY: A1A1, ten three-voice streams tick for tick, drums and an effect on C give it back, key M; peak',peak,'T',flush=True)

def check():
    fm_report=check_multisound()
    check_gs_only()
    check_fm_only()
    check_one_ay()
    m=Machine()
    assert m.val('gsOn')==0 and m.val('fmCard')==0 and m.val('ayOne')==0 and bytes(m.m[sym['hudSound']:sym['hudSound']+4])==b'AYAY'
    report=[]
    for n,key in enumerate(['01','07','05','08','03','06','10','02','Papa','ZX']):
        path=next(Path('assets/audio/music/original').glob(('xDeviruchi-' if key.isdigit() else '')+key+'*.wav'))
        with wave.open(str(path)) as f:
            duration=f.getnframes()/f.getframerate()
        data=Path(f'Build/music{n}.bin').read_bytes()
        ticks=list(decode(data))
        assert len(ticks)==round(FPS*duration),(n,len(ticks),duration)
        assert data[0]&31==31
        m.set('track',n)
        capture=[]
        peak=0
        drum=0
        crossings=set()
        for i,(voices,hit) in enumerate(ticks+ticks[:4]):
            m.call('sound')
            crossings.add(m.val('musicPage'))
            peak=max(m.elapsed,peak)
            for c,(period,vol) in enumerate(voices):
                ay=m.ay if c<3 else m.ay1
                r=c%3
                assert ay[8+r]==vol,(n,i,c,vol,ay)
                if vol: assert ay[r*2]+256*ay[r*2+1]==period,(n,i,c,period,ay)
            if hit:drum=10 if hit==2 else 7
            assert m.ay1[10]==drum and m.ay1[7]==(0xdc if drum else 0xfc)
            assert m.ay[7]==0xf8
            drum=max(0,drum-3)
            if n in (0,7) and i<round(15*FPS):
                capture.append((voices,m.ay1.get(6,0),m.ay1[10]))
        assert len(crossings)==(len(data)+16383)//16384
        if capture:
            preview(capture,Path(f'Build/frames/ay_{n}.wav'))
        item=dict(track=n,wav=path.name,bytes=len(data),ticks=len(ticks),
                  duration_s=round(duration,6),delta_ms=round((len(ticks)/FPS-duration)*1000,3),
                  percussion=sum(bool(h) for _,h in ticks),pages=sorted(crossings),peak_tstates=peak)
        print(item,flush=True)
        report.append(item)
    effects={}
    for i,(name,source,peak) in enumerate(EFFECTS):
        frames=extract(source,peak)
        m.cpu.a=i+1
        m.call('playSfx')
        for step in frames:
            m.call('sound')
            period=step&4095
            assert m.ay1[10]==step>>12
            if period<256:
                # The high byte of a short period may be zero. Only
                # 1..31 are noise ordinals.
                if period<=31:
                    assert m.ay1[7]==0xdc and m.ay1[6]==period
                    continue
            assert m.ay1[7]==0xf8 and m.ay1[4]+256*m.ay1[5]==period
        m.call('sound')
        assert not m.ay1[10]
        effects[name]=len(frames)
    # Key M on AY: every voice falls silent, an effect still plays on
    # channel C of the second chip, and the track starts again afterwards.
    first=next(decode(Path('Build/music0.bin').read_bytes()))[0]
    quiet=lambda:not any(ay[r] for ay in (m.ay,m.ay1) for r in (8,9,10))
    m.set('track',0)
    for _ in range(40):m.call('sound')
    assert not quiet()
    def key_m():
        m.set('extraPressed',8)
        m.call('sound')
        m.set('extraPressed',0)
    key_m()
    assert m.val('musicOff')==1 and quiet()
    for _ in range(40):
        m.call('sound')
        assert quiet()
    frames=extract(EFFECTS[0][1],EFFECTS[0][2])
    m.cpu.a=1
    m.call('playSfx')
    for step in frames[:8]:
        m.call('sound')
        assert m.ay1[10]==step>>12 and not any(m.ay[r] for r in (8,9,10)) and not m.ay1[8] and not m.ay1[9]
    key_m()
    assert m.val('musicOff')==0
    for c,(period,vol) in enumerate(first):
        ay=m.ay if c<3 else m.ay1
        assert ay[8+c%3]==vol and (not vol or ay[c%3*2]+256*ay[c%3*2+1]==period),(c,first,ay)
    # The key itself, through the keyboard scan: M of the ZX matrix, then M of the PS/2 keyboard.
    m.keys[0x7ffe]=0xfb
    m.frame()
    assert m.val('musicOff')==1
    del m.keys[0x7ffe]
    m.frame()
    m.ps=[0x3a]
    m.frame()
    assert m.val('musicOff')==0
    m.ps=[0xf0,0x3a]
    m.frame()
    assert m.val('musicOff')==0
    Path('Build/frames/sound.json').write_text(json.dumps(dict(
        spg_sha256=hashlib.sha256(Path('Build/Buratino_VDAC2_4.spg').read_bytes()).hexdigest(),
        ticks_hz=FPS,tracks=report,effect_frames=effects,multisound_fm_tracks=fm_report),indent=2)+'\n')

if __name__=='__main__':
    check()
