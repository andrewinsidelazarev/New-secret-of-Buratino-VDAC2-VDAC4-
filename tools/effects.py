"""The game's WAV effects twice: as amplitude, pitch and noise of AY1 channel C,
and as 8-bit samples for General Sound (played when a ZX-MultiSound is found)."""
from pathlib import Path
import wave
import numpy as np
from music import FPS, period_from_hz

# label, WAV, the volume of its loudest ticks on the AY channel. One AY channel
# at volume 15 is all an effect can have, and it is still 2-5 dB under the
# music (measured in Unreal-NG; the samples in General Sound are level with
# it), so every effect takes the whole of it.
EFFECTS = [('Pickup','Collect_Point_01',15),('Tick','Menu_Navigate_00',15),
           ('Locked','Menu_Navigate_03',15), ('Hurt','Hero_Death_00',15),
           ('Win','Jingle_Win_01',15),('Explosion','Explosion_00',15),
           ('Achieve','Jingle_Achievement_00',15),('Achieve2','Jingle_Achievement_01',15),
           ('Cursor','Menu_Navigate_01',15)]

def extract(name,peak):
    with wave.open(str(Path('assets/audio/effects')/(name+'.wav'))) as f:
        rate=f.getframerate()
        sig=np.frombuffer(f.readframes(f.getnframes()),'<i2').reshape(-1,f.getnchannels()).mean(axis=1)
    ticks=round(len(sig)*FPS/rate)
    # Centre each time window on its video tick. Periods 1..31 encode
    # a noise burst, so pitched content stays below 3.4 kHz.
    pad=np.pad(sig,(1024,1024))
    win=np.hanning(2048)
    freq=np.fft.rfftfreq(8192,1./rate)
    band=(freq>=72)&(freq<=3300)
    frames=[]
    for i in range(ticks):
        start=round((i+.5)*rate/FPS)
        x=pad[start:start+2048]
        y=(x-x.mean())*win
        spec=np.abs(np.fft.rfft(y,8192))
        rms=np.sqrt(np.mean(y*y))
        j=np.where(band)[0][np.argmax(spec[band])]
        strength=spec[max(0,j-7):j+8].sum()/max(spec.sum(),1)
        if strength<.085:
            centroid=np.average(freq,weights=spec+1e-10)
            period=int(np.clip(round(39000/max(centroid,1)),2,31))
        else:
            period=period_from_hz(freq[j])
        frames.append((rms,period))
    ref=np.percentile([a for a,_ in frames],90)
    result=[]
    for rms,period in frames:
        v=int(np.clip(round(peak+20*np.log10(max(rms/ref,1e-6))/3),0,peak))
        result.append((v<<12)|period)
    while result and result[-1]<4096:
        result.pop()
    while result and result[0]<4096:
        result.pop(0)
    assert result and all(result)
    return result

# General Sound plays a sample at the rate its note sets. Note 53 is 11025 Hz
# (found on the hardware for Zuma), an octave up is 22050 Hz. The win jingle
# has 17 % of its energy above 5.5 kHz, so every effect is kept at 22050 Hz.
GS_RATE = 22050
GS_NOTE = 53 + 12
GS_BLOCK = 256               # the loader sends whole blocks

def gs_sample(name, gain):
    with wave.open(str(Path('assets/audio/effects')/(name+'.wav'))) as f:
        rate=f.getframerate()
        sig=np.frombuffer(f.readframes(f.getnframes()),'<i2').reshape(-1,f.getnchannels()).mean(axis=1)
    assert rate==2*GS_RATE
    # Half-band low-pass (windowed sinc, 127 taps), then every second sample.
    t=np.arange(-63,64)
    fir=np.sinc(t*.46)*.46*np.blackman(127)
    half=np.convolve(sig,fir/fir.sum(),mode='same')[::2]*gain
    # Triangular dither: the tail of an 8-bit sample fades instead of buzzing.
    rng=np.random.default_rng(len(half))
    half=half+rng.random(len(half))-rng.random(len(half))
    pcm=np.clip(np.round(half+128),0,255).astype(np.uint8).tobytes()
    # General Sound rounds the length of a sample up and plays what lies
    # after it. Unsigned silence up to the next 512 bytes covers that (Zuma).
    size=(len(pcm)+64+511)//512*512
    return pcm+bytes([128])*(size-len(pcm))

def gs_samples():
    peak=0
    for _,name,_ in EFFECTS:
        with wave.open(str(Path('assets/audio/effects')/(name+'.wav'))) as f:
            peak=max(peak,np.abs(np.frombuffer(f.readframes(f.getnframes()),'<i2').reshape(-1,f.getnchannels()).mean(axis=1)).max())
    # One gain for all: the effects keep their loudness relative to each other.
    return [gs_sample(name,118/peak) for _,name,_ in EFFECTS]

def gs_build():
    samples=gs_samples()
    Path('Build/gsfx.bin').write_bytes(b''.join(samples))
    with Path('Build/gsfx.inc').open('w') as f:
        print(f'GsFxCount equ {len(samples)}',file=f)
        print('; per effect: length in 256-byte blocks, General Sound note',file=f)
        print('gsFxTable:',file=f)
        for (label,_,_),pcm in zip(EFFECTS,samples):
            assert len(pcm)%GS_BLOCK==0
            print(f'    dw {len(pcm)//GS_BLOCK} : db {GS_NOTE}    ; {label}',file=f)
            print('GS',label,len(pcm),'bytes')

def build():
    gs_build()
    with Path('Build/effects.inc').open('w') as f:
        for label,name,peak in EFFECTS:
            words=extract(name,peak)
            print('sfx'+label+':',file=f)
            for i in range(0,len(words),12):
                print('    dw '+','.join(f'#{v:04x}' for v in words[i:i+12]),file=f)
            print('    dw 0',file=f)
            print(label,len(words),'frames')

if __name__=='__main__':
    build()
