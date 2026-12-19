"""Arrange a track for TurboSound FM (two YM2203, 3.5 MHz) from its MIDI
transcription and its recording, as a VGM file.

    python tools/midi_to_vgm.py <recording.wav> <transcription.mid> <out.vgm>

The recordings are in assets/audio/music/original, the transcriptions in
assets/audio/music/midi, the arrangements the game plays in
assets/audio/music/tsfm (the build packs them with fm_music.py).

The score comes from midi_score.py: notes and their voices from the MIDI, time
and loudness from the recording. The voices go to the chips like this:

FM 1          the bass, a triangle, released a frame before its next note.
              Where the score says the written octave sounds under the note
              (midi_score.octave_above), the triangle carries that octave too
FM 2..6       melody, second voice, arpeggio, pads: all tonal voices. Each
              MIDI track gets the FM timbre whose harmonics, as the emulator
              renders them, are nearest to the harmonics of its notes in the
              recording
SSG A of the second chip
              bass drum: a square falling in pitch
SSG B of the second chip
              the body of the snare: a short square under its noise
SSG C of the second chip
              noise, as loud in every frame as the noise of the recording
              (noise_floor); a drum of the MIDI only chooses its colour

The loudness of a note follows the recording frame by frame (operator level
or SSG volume, moved by small steps). The melody takes the vibrato measured
in the recording: the pitch of the note's fundamental per frame. A pitch is
played by one voice at a time, so that no two channels beat against each other.
SSG channel C of the first chip is left alone: without a General Sound the
game plays its effects there.

The FM timbres, the bass drum and the loudness constants (FM operator level
and SSG volume against the amplitude in the recording) were calibrated by
Antigravity in ZXTune r5112 (its tools/wav_to_vgm_tsfm.py, now in
.to-delete/tools). One frame is
1/59.08 s, the game's music tick.
"""
import json
import struct
import sys
from pathlib import Path
import numpy as np
from music import FPS
import midi_score as ms
import ay_fft_fit as fit
import nes_music as nes

CLOCK = 3_500_000
FM_VGM_SCALE = 1.806
SSG_H1_AT_V15 = 0.0776
OP_OFF = (0x00, 0x08, 0x04, 0x0C)
# operators: (DT, MUL, TL, KS, AR, D1R, D2R, D1L, RR); carriers: (operator, TL offset)
SHAPES = {
    'TRI': dict(alg=4, fb=0, h1=0.1160 * FM_VGM_SCALE, carriers=((1, 0), (3, 0)), ops=(
        (0, 2, 52, 0, 31, 0, 0, 0, 14), (0, 1, 10, 0, 31, 0, 0, 0, 13),
        (0, 2, 52, 0, 31, 0, 0, 0, 14), (0, 1, 10, 0, 31, 0, 0, 0, 13))),
    # the triangle with its lower octave under it, 10 dB quieter (the fourth
    # operator at half the frequency): the bass of The Icy Cave from 32 s on
    'TRISUB': dict(alg=4, fb=0, h1=0.1160 * FM_VGM_SCALE / 2, carriers=((1, 0), (3, 13)), ops=(
        (0, 2, 52, 0, 31, 0, 0, 0, 14), (0, 1, 10, 0, 31, 0, 0, 0, 13),
        (0, 1, 52, 0, 31, 0, 0, 0, 14), (0, 0, 10, 0, 31, 0, 0, 0, 13))),
    'SQ50': dict(alg=4, fb=7, h1=0.0714 * FM_VGM_SCALE, carriers=((1, 0), (3, 12)), ops=(
        (0, 2, 31, 0, 31, 0, 0, 0, 14), (0, 1, 10, 0, 31, 0, 0, 0, 13),
        (0, 4, 30, 0, 31, 0, 0, 0, 14), (0, 3, 22, 0, 31, 0, 0, 0, 13))),
    'P25': dict(alg=4, fb=6, h1=0.0586 * FM_VGM_SCALE, carriers=((1, 0), (3, 3)), ops=(
        (0, 2, 32, 0, 31, 0, 0, 0, 14), (0, 1, 10, 0, 31, 0, 0, 0, 13),
        (0, 4, 32, 0, 31, 0, 0, 0, 14), (0, 2, 13, 0, 31, 0, 0, 0, 13))),
    'P12': dict(alg=5, fb=7, h1=0.0456 * FM_VGM_SCALE, carriers=((1, 0), (2, 1), (3, 5)), ops=(
        (0, 1, 27, 0, 31, 0, 0, 0, 14), (0, 1, 10, 0, 31, 0, 0, 0, 13),
        (0, 2, 11, 0, 31, 0, 0, 0, 13), (0, 3, 15, 0, 31, 0, 0, 0, 13))),
    'KICK': dict(alg=4, fb=0, h1=1.0, carriers=((1, 0), (3, 0)), ops=(
        (0, 2, 26, 0, 31, 20, 0, 15, 13), (0, 1, 0, 0, 31, 12, 0, 15, 11),
        (0, 1, 12, 0, 31, 24, 0, 15, 13), (0, 1, 0, 0, 31, 14, 0, 15, 12))),
}
# Variants of the shapes with other carrier levels, each rendered through the
# emulator: fm_shapes.json holds their carriers, the amplitude of the
# fundamental at carrier level 10 and harmonics 2..8 in dB against the first.
VARIANTS = json.loads(Path(__file__).with_name('fm_shapes.json').read_text())
for _name, _v in VARIANTS.items():
    _ops = list(SHAPES[_v['base']]['ops']); _ops[0] = _ops[0][:2] + (_v['mod'],) + _ops[0][3:]     # modulator level
    SHAPES[_name] = dict(SHAPES[_v['base']], ops=tuple(_ops), fb=_v['fb'], carriers=tuple(map(tuple, _v['carriers'])), h1=_v['h1_at_tl10'])
# harmonics 2..8 of an ideal pulse, dB against the first; missing ones as FLOOR
FLOOR = -24.0
DUTY = {'SQ50': (FLOOR, -9.5, FLOOR, -14.0, FLOOR, -16.9, FLOOR), 'P25': (-3.0, -9.5, FLOOR, -14.0, -12.5, -16.9, FLOOR),
        'P12': (-0.7, -1.9, -3.7, -6.4, -10.2, -17.6, FLOOR)}
WEIGHT = np.array((1.0, 1.0, 0.8, 0.6, 0.5, 0.4, 0.4))
TRIANGLE = (FLOOR, -19.1, FLOOR, FLOOR, FLOOR, FLOOR, FLOOR)       # harmonics 2..8 of a triangle
KICK_HZ = (175.0, 115.0, 74.0, 50.0)       # per frame, then key off: the bass drum on an FM channel
KICK_TL = 6
# The bass drum and the body of the snare as SSG squares: pitch and volume per
# frame, measured in The Icy Cave (what the hits add to the recording under
# 440 Hz, the median over the hits).
KICK_SSG_HZ = (220.0, 118.0, 100.0, 92.0, 84.0, 68.0)
KICK_SSG = (15, 15, 15, 14, 14, 13)
SNARE_HZ = (178.0, 176.0, 172.0, 168.0, 164.0, 160.0)
SNARE_SSG = (15, 15, 14, 13, 12, 10)
FM_GAIN, BASS_GAIN, SSG_GAIN = 1.00, 0.86, 0.95    # against the amplitude in the recording; peaks stay under full scale
# Noise. Its volume follows the recording frame by frame (noise_floor); a drum
# of the MIDI only chooses the colour: MIDI drum note -> SSG noise period.
# NOISE_FLOOR: what noise_floor reads for the SSG noise of that period at
# volume 15, rendered through the emulator; three decibels a volume step.
NOISE = {42: 4, 44: 4, 46: 4, 49: 6, 51: 6, 52: 6, 55: 6, 57: 6, 38: 10, 39: 10, 40: 10}
NOISE_FLOOR = {4: 0.00284, 6: 0.00302, 10: 0.00210}
NOISE_GAIN = 0.75        # the notes come out some 2.5 dB under the recording; the noise keeps their balance
NOISE_ON, NOISE_OFF = 9, 5       # the noise starts at this volume and rings down to that one
NOISE_ALONE = 12                 # the volume it needs to start more than 2.5 s after a drum of the MIDI
NOISE_NEAR = (-30, 150)          # frames around a drum of the MIDI where NOISE_ON is enough
# Volume steps, 3 dB each, taken off every drum (noise, bass drum, snare body)
# after all of the above. Measured against the recording the drums are level
# with it at 0; the author, by ear, asked for 3 dB less.
DRUM_CUT = 1
# Melodic FM channels and SSG tone channels. No SSG tones: an SSG period is
# whole, so its note is some cents off the FM one, and voices an octave apart
# on the two kinds of channel do not blend.
NFM, NSSG = 5, 0
SMOOTH = 7                                   # frames over which a note's level is averaged
VIBRATO = False                              # the melody's measured vibrato; off: it beats against the second voice


def opn(hz, block=None):
    """(block, F-Number) for a frequency; within a note the block stays."""
    for b in range(8) if block is None else (block,):
        fn = int(round(hz * (1 << 20) * 72.0 / (CLOCK * (0.5 if b == 0 else 1 << (b - 1)))))
        if fn < 2048 or block is not None:
            return b, min(max(fn, 1), 2047)
    return 7, 2047


def fm_tl(shape, h1, gain):
    return int(np.clip(round(10 - 20 / 0.75 * np.log10(max(h1 * gain, 1e-6) / SHAPES[shape]['h1'])), 0, 127))


def ssg_vol(h1):
    return int(np.clip(round(15 + 20 * np.log10(max(h1, 1e-6) / SSG_H1_AT_V15) / 3.01), 0, 15))


def steps(target, slack, stride):
    """Follow `target` in small moves: a change under `slack` is ignored, a move is at most `stride`."""
    out = [int(target[0])]
    for v in target[1:]:
        d = int(v) - out[-1]
        out.append(out[-1] + (0 if abs(d) < slack else int(np.clip(d, -stride, stride))))
    return out


def vibrato(x, rate, pitch, start, n, swing=12.0, limit=35.0):
    """Cents off the tempered pitch for each of n frames from `start`; zeros if
    the note stands still (the spread of its pitch is under `swing` cents).
    The curve is smoothed over five frames and kept within `limit`: where
    another voice's overtone sits on the note the measured pitch jumps."""
    f0 = 440.0 * 2 ** ((pitch - 69) / 12.0); N, NF = 2048, 16384
    f = np.fft.rfftfreq(NF, 1 / rate)
    k = np.flatnonzero((f > f0 * 2 ** (-0.7 / 12)) & (f < f0 * 2 ** (0.7 / 12)))
    cents = np.zeros(n); mag = np.zeros(n)
    for i in range(n):
        c = int((start + i + 0.5) / FPS * rate)
        if c - N // 2 < 0 or c + N // 2 > len(x):
            continue
        S = np.abs(np.fft.rfft(x[c - N // 2:c + N // 2] * np.hanning(N), NF))
        j = k[S[k].argmax()]
        a, b, d = np.log(S[j - 1:j + 2] + 1e-12)
        p = float(np.clip(0.5 * (a - d) / (a - 2 * b + d), -0.5, 0.5)) if a - 2 * b + d < 0 else 0.0
        cents[i] = 1200 * np.log2((f[j] + p * (f[1] - f[0])) / f0); mag[i] = S[j]
    ok = mag >= 0.25 * np.median(mag)
    if ok.sum() < 8 or np.percentile(cents[ok], 95) - np.percentile(cents[ok], 5) < swing:
        return np.zeros(n)
    cents = np.where(ok, cents, 0.0)
    cents = np.median(np.stack([np.roll(cents, 1), cents, np.roll(cents, -1)]), axis=0)
    cents = np.convolve(np.pad(np.clip(cents, -limit, limit), 2, mode='edge'), np.ones(5) / 5, mode='valid')
    return cents - np.median(cents)


def noise_floor(x, rate, nframes, lo=4000.0, hi=9000.0):
    """Level of the noise in the recording per frame: the lower quartile of the
    spectrum between 4 and 9 kHz. Tones are peaks there, noise is the floor
    between them, so a hi-hat reads the same with or without a melody over it.
    The Icy Cave: -50 dB at a hat, -70 between the hits, a cymbal swelling for
    a second and ringing for two."""
    n = 1024 if rate > 30000 else 512
    f = np.fft.rfftfreq(n, 1 / rate); band = (f >= lo) & (f < hi); win = np.hanning(n)
    pad = np.pad(x, (n, n)); out = np.zeros(nframes)
    for s in range(0, nframes, 512):
        c = n + np.round((np.arange(s, min(s + 512, nframes)) + 0.5) * rate / FPS).astype(int)
        c = np.minimum(c, len(pad) - n // 2 - 1)
        S = np.abs(np.fft.rfft(pad[c[:, None] + np.arange(-n // 2, n // 2)] * win, n)) / (n / 4)
        out[s:s + len(c)] = np.percentile(S[:, band], 25, axis=1)
    return out * np.sqrt(n / 1024 * 44100 / rate)       # the same reading at any sample rate


def percussion(floor, seconds=3.0, low=10):
    """The part of noise_floor that the drums make, and the bed under it.
    The floor has a steady bed that is no drum: the tones fill the band
    between their harmonics (-79 dB in The Final of The Fantasy, which has no
    drums at all, -70 in the tracks with drums). The bed is the `low`
    percentile of the floor within `seconds` either side; what rises over it
    is the drums, taken as power: the floor squared less the bed squared.
    -> (drums, bed) per frame."""
    win = int(seconds * FPS); n = len(floor); step = 15
    at = np.arange(0, n, step)
    bed = np.array([np.percentile(floor[max(0, t - win):t + win + 1], low) for t in at])
    bed = np.interp(np.arange(n), at, bed)
    return np.sqrt(np.maximum(floor ** 2 - bed ** 2, 0.0)), bed


def harmonics(x, rate, pitch, t0, t1, count=8):
    """Harmonics 2..count of a note in dB against its first, over [t0, t1) seconds."""
    f0 = 440.0 * 2 ** ((pitch - 69) / 12.0); seg = x[int(t0 * rate):int(t1 * rate)]
    if len(seg) < 1024:
        return None
    S = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), 1 << 17)); f = np.fft.rfftfreq(1 << 17, 1 / rate)
    h = np.array([S[(f > k * f0 * 2 ** (-0.4 / 12)) & (f < k * f0 * 2 ** (0.4 / 12))].max() for k in range(1, count + 1)])
    return 20 * np.log10((h[1:] + 1e-9) / (h[0] + 1e-9))


def shapes_by_track(score):
    """The timbre of each MIDI track, read from the recording: the harmonics of
    its notes (median over the notes) against the FM shapes as the emulator
    renders them. -> {track: (FM shape, nearest ideal pulse)}; the pulse says
    how the level of the analysis turns into the amplitude of the fundamental.
    The analysis' own split between its pulse templates is not used: it took
    a 12.5 % solo for a square."""
    x, rate = score['wav']; seen = {}
    for n in score['notes']:
        if len(n['level']) >= 8:
            h = harmonics(x, rate, n['pitch'], (n['start'] + 3) / FPS, (n['start'] + len(n['level']) - 1) / FPS)
            if h is not None:
                seen.setdefault(n['track'], []).append(h)
    def nearest(target, table):
        d = {k: float((WEIGHT * np.abs(np.maximum(np.asarray(v[:7], float), FLOOR) - target)).sum()) for k, v in table.items()}
        return min(d, key=d.get)
    out = {}; table = {k: v['harmonics'] for k, v in VARIANTS.items()}
    table['TRI'] = TRIANGLE
    for track, hs in seen.items():
        target = np.maximum(np.median(hs, axis=0), FLOOR)
        out[track] = (nearest(target, table), nearest(target, DUTY))
    return out


def unison(notes, shortest=3):
    """One pitch is played by one voice at a time, the most important one; it
    takes the louder of the two levels, the other voice is silent while they
    overlap. Two channels on one pitch are never quite in tune (an FM F-Number
    against an SSG period, a note with vibrato against a steady one) and beat
    like a flanger."""
    h1 = lambda n: 1.0 if n['role'] == ms.BASS else 4 / np.pi      # level -> fundamental
    kept = {}; out = []
    for n in sorted(notes, key=lambda n: (n['role'], n['start'])):
        t0 = n['start']; lv = np.array(n['level'], float); free = np.ones(len(lv), bool)
        for m in kept.get(n['pitch'], ()):
            a = max(t0, m['start']); b = min(t0 + len(lv), m['start'] + len(m['level']))
            if a < b:
                free[a - t0:b - t0] = False
                part = m['level'][a - m['start']:b - m['start']]
                np.maximum(part, lv[a - t0:b - t0] * h1(n) / h1(m), out=part)
        i = 0
        while i < len(lv):
            j = i
            while j < len(lv) and free[j] == free[i]:
                j += 1
            if free[i] and j - i >= shortest:
                piece = dict(n, start=t0 + i, level=lv[i:j].copy())
                kept.setdefault(n['pitch'], []).append(piece); out.append(piece)
            i = j
    return sorted(out, key=lambda n: n['start'])


def allocate(notes, shape={}):
    """Give every note a channel: ('fm', 0) for the bass, ('fm', 1..4), ('ssg', 0..4).
    A narrow pulse (12.5 or 25 %) has strong even harmonics: it needs an FM
    timbre, an SSG square would be dull. A 50 % pulse is the SSG square itself;
    only the melody prefers FM, for its finer pitch. With no channel of the
    preferred kind free the other kind is taken; with none free a more
    important voice cuts a less important one short, else the note is dropped."""
    notes = unison(notes)
    fm = [('fm', c) for c in range(1, 1 + NFM)]; ssg = [('ssg', c) for c in range(NSSG)]
    busy = {}; last = {}; out = []; dropped = 0
    for n in notes:
        t0 = n['start']
        narrow = shape.get(n['track'], ('', 'SQ50'))[1] != 'SQ50'
        pool = [('fm', 0)] if n['role'] == ms.BASS else fm + ssg if narrow or n['role'] == ms.LEAD else ssg + fm
        free = [c for c in pool if c not in busy or busy[c]['start'] + len(busy[c]['level']) <= t0]
        if free:
            ch = next((c for c in free if last.get(c) == n['track']), free[0])
        else:
            worse = [c for c in pool if busy[c]['role'] > n['role']]
            if not worse:
                dropped += 1
                continue
            ch = max(worse, key=lambda c: busy[c]['role'])
            busy[ch]['level'] = busy[ch]['level'][:t0 - busy[ch]['start']]
        n['chan'] = ch; busy[ch] = n; last[ch] = n['track']; out.append(n)
    return [n for n in out if len(n['level'])], dropped


def build(score):
    """-> per frame the list of (chip, register, value)."""
    nf = score['nframes']; x, rate = score['wav']
    shape = shapes_by_track(score)
    notes, dropped = allocate(score['notes'], shape)
    # The bass is played note by note: it is released one frame before its next
    # note, as in the recordings (The Icy Cave: a 10-frame note holds its level
    # for 9 frames and is gone by the next one). Without the gap two notes of
    # one pitch run into one long note.
    before = None
    for n in notes:
        if n['role'] == ms.BASS:
            if before is not None and before['start'] + len(before['level']) >= n['start'] and n['start'] - before['start'] >= 5:
                before['level'] = before['level'][:n['start'] - before['start'] - 1]
            before = n
    # the score's level is the amplitude of a square wave; the fundamental of a
    # narrower pulse of the same level in the analysis is weaker
    sq = fit.pulse_level(0.5)
    h1_of = {'SQ50': np.full(len(sq), 4 / np.pi), 'P25': 4 / np.pi * sq / fit.pulse_level(0.25), 'P12': 4 / np.pi * sq / fit.pulse_level(0.125)}
    first = int(nes.NOTES[0])
    frames = [[] for _ in range(nf + 2)]
    w = lambda t, chip, reg, val: frames[t].append((chip, reg, int(val) & 255)) if 0 <= t < len(frames) else None
    loaded = {}
    for t0 in (0,):
        for chip in (0, 1):
            w(0, chip, 0x27, 0)
            for ch in range(3):
                w(0, chip, 0x28, ch)
            for r in (8, 9, 10):
                w(0, chip, r, 0)
        w(0, 0, 7, 0x38)             # first chip: three tones, no noise
        w(0, 1, 7, 0x1C)             # second chip: tones A and B, noise on C
    def load(t, c, name, tl):
        chip, ch = divmod(c, 3); sh = SHAPES[name]; car = dict(sh['carriers'])
        if loaded.get(c) != name:
            w(t, chip, 0xB0 + ch, sh['fb'] << 3 | sh['alg'])
            for i, (dt, mul, optl, ks, ar, d1r, d2r, d1l, rr) in enumerate(sh['ops']):
                o = OP_OFF[i] + ch
                w(t, chip, 0x30 + o, dt << 4 | mul)
                if i not in car:
                    w(t, chip, 0x40 + o, optl)
                w(t, chip, 0x50 + o, ks << 6 | ar); w(t, chip, 0x60 + o, d1r)
                w(t, chip, 0x70 + o, d2r); w(t, chip, 0x80 + o, d1l << 4 | rr); w(t, chip, 0x90 + o, 0)
            loaded[c] = name
        level(t, c, name, tl)
    def level(t, c, name, tl):
        chip, ch = divmod(c, 3)
        for i, off in SHAPES[name]['carriers']:
            w(t, chip, 0x40 + OP_OFF[i] + ch, min(127, tl + off))
    def pitch(t, c, block, fn):
        chip, ch = divmod(c, 3)
        w(t, chip, 0xA4 + ch, block << 3 | fn >> 8); w(t, chip, 0xA0 + ch, fn & 255)
    ends = {}
    for n in notes:
        kind, c = n['chan']; t0 = n['start']; lv = np.asarray(n['level']); hz = 440.0 * 2 ** ((n['pitch'] - 69) / 12.0)
        name, duty = shape.get(n['track'], ('TRI', 'SQ50') if n['role'] == ms.BASS else ('SQ50/12', 'SQ50'))
        if n.get('sub') and name == 'TRI':
            name = 'TRISUB'              # the written octave sounds under the note
        j = min(max(n['pitch'] - first, 0), len(sq) - 1)
        h1 = lv if n['role'] == ms.BASS else (h1_of[duty][j] if kind == 'fm' else 4 / np.pi) * lv
        # the level measured per frame trembles with every other voice that
        # crosses the note's harmonics; the note itself does not: smooth it
        if len(h1) > SMOOTH:
            h1 = np.convolve(np.pad(h1, SMOOTH // 2, mode='edge'), np.ones(SMOOTH) / SMOOTH, mode='valid')
        # a note starts at the level it reaches, not at the first frame of its attack
        h1 = np.maximum(h1, np.minimum(h1[:3].max(), h1.max()) * (np.arange(len(h1)) < 2))
        if kind == 'fm':
            tl = steps([fm_tl(name, a, BASS_GAIN if n['role'] == ms.BASS else FM_GAIN) for a in h1], 2, 3)
            cents = vibrato(x, rate, n['pitch'], t0, len(lv)) if VIBRATO and n['role'] == ms.LEAD and len(lv) >= 24 else np.zeros(len(lv))
            chip, ch = divmod(c, 3); block, fn = opn(hz * 2 ** (cents[0] / 1200))
            w(t0, chip, 0x28, ch)
            load(t0, c, name, tl[0]); pitch(t0, c, block, fn)
            w(t0, chip, 0x28, 0xF0 | ch)
            for i in range(1, len(lv)):
                if tl[i] != tl[i - 1]:
                    level(t0 + i, c, name, tl[i])
                f2 = opn(hz * 2 ** (cents[i] / 1200), block)[1]
                if f2 != fn:
                    fn = f2; pitch(t0 + i, c, block, fn)
            ends[('fm', c)] = max(ends.get(('fm', c), 0), t0 + len(lv))
            frames[min(t0 + len(lv), nf + 1)].append(('off', c, t0 + len(lv)))
        else:
            chip, ch = divmod(c, 3); tp = int(np.clip(round(CLOCK / 32.0 / hz), 1, 4095))
            vol = steps([ssg_vol(a * SSG_GAIN) for a in h1], 1, 2)
            w(t0, chip, ch * 2, tp & 255); w(t0, chip, ch * 2 + 1, tp >> 8)
            for i, v in enumerate(vol):
                if i == 0 or v != vol[i - 1]:
                    w(t0 + i, chip, 8 + ch, v)
            frames[min(t0 + len(lv), nf + 1)].append(('mute', c, t0 + len(lv)))
    # drums
    colour = {}; kick = {}; snare = {}
    for t, p in score['drums']:
        if p in (35, 36):
            kick[t] = True
        elif p in NOISE:
            colour[t] = max(colour.get(t, 0), NOISE[p])      # two at once: the darker noise
            if NOISE[p] == 10:
                snare[t] = True
    # The noise: as loud as the drums of the recording, frame by frame. It
    # sounds while the floor stands 3 dB over its bed, so it stops between the
    # hats. It starts at NOISE_ON near a drum of the MIDI; elsewhere only a
    # loud burst starts it (drums the MIDI left out, as at the end of
    # Exploring The Unknown), so that the attack of a note, which lifts the
    # floor too, does not hiss. A MIDI with no drums at all gets no noise.
    floor = noise_floor(x, rate, nf)
    drums, bed = percussion(floor)
    near = np.zeros(nf, bool)
    for t, p in score['drums']:
        near[max(0, t + NOISE_NEAR[0]):max(0, t + NOISE_NEAR[1])] = True
    if not score['drums']:
        drums = np.zeros(nf)
    period = NOISE[42]; vol = 0; sent = (None, 0)
    for t in range(nf):
        period = colour.get(t, period)
        v = int(np.clip(round(15 + 20 * np.log10(max(drums[t], 1e-9) * NOISE_GAIN / NOISE_FLOOR[period]) / 3.01), 0, 15))
        alive = v >= NOISE_OFF and floor[t] >= 1.41 * bed[t]
        vol = v if alive and (vol or v >= (NOISE_ON if near[t] else NOISE_ALONE)) else 0
        if vol and period != sent[0]:
            w(t, 1, 6, period)
        if vol != sent[1]:
            w(t, 1, 10, max(vol - DRUM_CUT, 0))
        sent = (period if vol else sent[0], vol)
    if sent[1]:
        w(nf, 1, 10, 0)
    sounds = {0: np.zeros(nf + 16, bool), 1: np.zeros(nf + 16, bool)}
    def square(t, ch, hzs, vols):
        """A drum as a falling square on an SSG channel of the second chip; a
        hit that comes before the last one has ended takes the channel over."""
        for i, (hz, v) in enumerate(zip(hzs, vols)):
            tp = int(round(CLOCK / 32.0 / hz))
            w(t + i, 1, 2 * ch, tp & 255); w(t + i, 1, 2 * ch + 1, tp >> 8); w(t + i, 1, 8 + ch, max(v - DRUM_CUT, 0))
        sounds[ch][t:t + len(hzs)] = True
    for t in sorted(snare):
        square(t, 1, SNARE_HZ, SNARE_SSG)           # the body of the snare under its noise
    for t in sorted(kick):
        if NFM >= 5:
            # all six FM channels sing: the bass drum is a falling square on SSG A of the second chip
            square(t, 0, KICK_SSG_HZ, KICK_SSG)
        else:
            w(t, 1, 0x28, 2); load(t, 5, 'KICK', KICK_TL)
            for i, hz in enumerate(KICK_HZ):
                pitch(t + i, 5, *opn(hz))
                if i == 0:
                    w(t, 1, 0x28, 0xF2)
            w(t + len(KICK_HZ) + 2, 1, 0x28, 2)
    for ch, on in sounds.items():
        for t in np.flatnonzero(on[:-1] & ~on[1:]):
            w(t + 1, 1, 8 + ch, 0)
    # note ends: key off or mute unless a new note already took the channel in that frame
    out = []
    started = {}
    for n in notes:
        started.setdefault(n['chan'], set()).add(n['start'])
    for t, fr in enumerate(frames):
        cur = []
        for e in fr:
            if e[0] == 'off':
                if e[2] not in started.get(('fm', e[1]), ()):
                    cur.insert(0, (e[1] // 3, 0x28, e[1] % 3))
            elif e[0] == 'mute':
                if e[2] not in started.get(('ssg', e[1]), ()):
                    cur.insert(0, (e[1] // 3, 8 + e[1] % 3, 0))
            else:
                cur.append(e)
        out.append(cur)
    return out, dict(shapes=shape, notes=len(notes), dropped=dropped,
                     by_chan={k: sum(1 for n in notes if n['chan'] == k) for k in sorted({n['chan'] for n in notes})})


def vgm(frames, title='', author='xDeviruchi'):
    data = bytearray(); total = 0; acc = 0.0
    for fr in frames:
        for chip, reg, val in fr:
            data += bytes((0xA5 if chip else 0x55, reg, val))
        acc += 44100 / FPS; n = int(round(acc)) - total; total += n
        data += b'\x61' + struct.pack('<H', n)
    data.append(0x66)
    fields = [title, '', '', '', 'TurboSound FM (2x YM2203)', '', author, '', '2026', 'tools/midi_to_vgm.py',
              'From the MIDI transcription and the recording; FM timbres calibrated by Antigravity']
    gd3 = b''.join(s.encode('utf-16le') + b'\0\0' for s in fields)
    gd3 = b'Gd3 ' + struct.pack('<II', 0x100, len(gd3)) + gd3
    h = bytearray(0x100)
    h[0:4] = b'Vgm '
    struct.pack_into('<I', h, 0x04, 0x100 + len(data) + len(gd3) - 4)
    struct.pack_into('<I', h, 0x08, 0x170)
    struct.pack_into('<I', h, 0x14, 0x100 + len(data) - 0x14)
    struct.pack_into('<I', h, 0x18, total)
    struct.pack_into('<I', h, 0x1C, 0x100 - 0x1C)      # loop: the whole track
    struct.pack_into('<I', h, 0x20, total)
    struct.pack_into('<I', h, 0x34, 0x100 - 0x34)
    struct.pack_into('<I', h, 0x44, CLOCK | 0x40000000)   # two chips
    return bytes(h) + bytes(data) + gd3


if __name__ == '__main__':
    wav, mid, dst = sys.argv[1:4]
    sc = ms.score(wav, mid)
    frames, info = build(sc)
    Path(dst).write_bytes(vgm(frames, Path(mid).stem.split('_', 1)[-1].replace('_', ' ')))
    print(dst, 'frames', len(frames), 'MIDI notes dropped as absent in the recording', sc['dropped'], info)
