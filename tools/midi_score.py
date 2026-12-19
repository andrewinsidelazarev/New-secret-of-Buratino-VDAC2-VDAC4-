"""A score for a track from its MIDI transcription and its recording.

The MIDI knows which note belongs to which voice (melody, second voice,
arpeggio, pad, bass) and which hit is which drum, but its timing floats against
the recording by up to a second. The recording knows the exact time and the
loudness of every note. So:

1. MIDI time is warped onto the recording by dynamic time warping of the MIDI
   piano roll against the note levels of the analysis (nes_music.analyse, the
   bass from ay_fft_fit.bass_track).
2. Each note starts where the level of its pitch rises in the recording, and
   sounds while the recording has that pitch: through its decay, not past the
   next note of its voice. A note the recording does not have is dropped.
3. The level of the note in every frame is taken from the recording.
4. The MIDI is not complete (a chord held under a run may be missing): notes
   the analysis hears in the recording and the MIDI lacks are added as pad or
   bass notes.

score(wav, mid) -> dict with nframes, notes and drums; frames are 1/59.08 s.
"""
import struct
import numpy as np
from music import FPS
import ay_fft_fit as fit
import nes_music as nes

LO, HI = 28, 109            # MIDI notes of the rolls
BASS, LEAD, SECOND, ARP, PAD = range(5)


def read_midi(path):
    """-> tracks: dict(name, program, channel, notes=[(start s, end s, pitch)])."""
    d = open(path, 'rb').read()
    assert d[:4] == b'MThd'
    ntr, div = struct.unpack('>HH', d[10:14])
    i = 14; raw = []; tempos = []
    def varlen(p):
        v = 0
        while True:
            b = d[p]; p += 1; v = v << 7 | b & 127
            if b < 128:
                return v, p
    for _ in range(ntr):
        assert d[i:i + 4] == b'MTrk'
        p = i + 8; end = p + struct.unpack('>I', d[i + 4:i + 8])[0]; i = end
        t = 0; run = 0; name = ''; prog = None; ev = []
        while p < end:
            dt, p = varlen(p); t += dt
            b = d[p]
            if b == 0xFF:
                typ = d[p + 1]; n, p = varlen(p + 2); data = d[p:p + n]; p += n
                if typ == 3: name = data.decode('cp1251', 'replace')
                elif typ == 0x51: tempos.append((t, int.from_bytes(data, 'big')))
            elif b in (0xF0, 0xF7):
                n, p = varlen(p + 1); p += n
            else:
                if b & 0x80:
                    run = b; p += 1
                st = run & 0xF0
                if st in (0x80, 0x90, 0xA0, 0xB0, 0xE0):
                    ev.append((t, st == 0x90 and d[p + 1] > 0, d[p], run & 15) if st in (0x80, 0x90) else None); p += 2
                elif st == 0xC0:
                    prog = d[p]; p += 1
                else:
                    p += 1
        raw.append((name, prog, [e for e in ev if e]))
    # several tempo events on one tick: the last one in the file holds; 120 BPM
    # is only the default for a file that sets no tempo at its start
    tempos = sorted(dict(sorted(tempos, key=lambda e: e[0])).items())
    if not tempos or tempos[0][0] > 0:
        tempos.insert(0, (0, 500000))
    def secs(tick):
        s = 0.0; last = 0; us = 500000
        for tt, u in tempos:
            if tt >= tick:
                break
            s += (tt - last) * us / 1e6 / div; last = tt; us = u
        return s + (tick - last) * us / 1e6 / div
    tracks = []
    for name, prog, ev in raw:
        held = {}; notes = []; chan = None
        for t, on, pitch, ch in ev:
            chan = ch
            if on:
                held.setdefault(pitch, []).append(t)
            elif held.get(pitch):
                notes.append((secs(held[pitch].pop(0)), secs(t), pitch))
        if notes:
            tracks.append(dict(name=name, program=prog, channel=chan, notes=sorted(notes)))
    return tracks


def roles(tracks):
    """Role per track index; None for the drum track (MIDI channel 10)."""
    out = {}; lead_seen = False
    for i, tr in enumerate(tracks):
        pitch = np.median([n[2] for n in tr['notes']])
        length = np.median([n[1] - n[0] for n in tr['notes']])
        prog = tr['program'] if tr['program'] is not None else -1
        if tr['channel'] == 9:
            out[i] = None
        elif pitch < 52:
            out[i] = BASS
        elif length >= 1.0:
            out[i] = PAD
        elif 72 <= prog <= 87:           # pipes and synth leads
            out[i] = LEAD if (not lead_seen or prog >= 80) else SECOND
            lead_seen = True
        else:
            out[i] = ARP
    return out


def midi_roll(tracks, role, nframes):
    R = np.zeros((HI - LO, nframes))
    for i, tr in enumerate(tracks):
        if role[i] is None:
            continue
        for a, b, p in tr['notes']:
            if LO <= p < HI:
                R[p - LO, int(a * FPS):max(int(b * FPS), int(a * FPS) + 1)] = 1
    return R


def audio_roll(Ht, bass, nframes):
    """Level of every MIDI note per frame, as the amplitude of a square wave
    (see ay_fft_fit.calibration); below C3 only the tracked bass."""
    A = Ht.sum(0) / fit.calibration()[:, None]
    P = np.zeros((HI - LO, nframes)); n = min(nframes, A.shape[1])
    P[nes.NOTES[0] - LO:nes.NOTES[0] - LO + A.shape[0], :n] = A[:, :n]
    P[:48 - LO] = 0
    bm, ba, _ = bass
    for t in np.flatnonzero(bm[:nframes] >= 0):
        P[bm[t] - LO, t] = max(P[bm[t] - LO, t], np.pi / 4 * ba[t])
    return P


def onsets(X, weight):
    """A roll with its note starts appended: sounding notes say which chord it
    is, the starts say exactly when."""
    rise = np.maximum(np.diff(X, axis=1, prepend=X[:, :1]), 0)
    rise = np.maximum(rise, np.roll(rise, 1, axis=1))            # two frames wide
    return np.vstack((X, weight * rise * (np.abs(X).max() / (rise.max() + 1e-12))))


def warp(R, P, band=110, skip=0.15, onset=1.5):
    """For every MIDI frame the frame of the recording it falls on. The path may
    leave the diagonal by `band` frames; a step off the diagonal costs `skip`.
    Both tracks begin together."""
    R = onsets(R, onset); P = onsets(np.sqrt(P), onset)
    Rn = R / (np.linalg.norm(R, axis=0) + 1e-9); Pn = P / (np.linalg.norm(P, axis=0) + 1e-9)
    ni, nj = R.shape[1], P.shape[1]; W = 2 * band + 1
    D = np.full((ni, W), 1e18); B = np.zeros((ni, W), np.int8)
    off = np.arange(-band, band + 1)
    def cost(i):
        js = i + off; ok = (js >= 0) & (js < nj)
        c = np.full(W, 2.0)
        c[ok] = 0.3 if not R[:, i].any() else 1 - Rn[:, i] @ Pn[:, js[ok]]
        return c
    D[0] = cost(0) + 0.05 * np.abs(off)
    for i in range(1, ni):
        c = cost(i); prev = D[i - 1]
        stay = np.concatenate((prev[1:], [1e18])) + skip      # the recording frame repeats
        row = np.minimum(prev, stay) + c; B[i] = stay < prev
        for k in range(1, W):                                   # the recording runs ahead
            v = row[k - 1] + c[k] + skip
            if v < row[k]:
                row[k] = v; B[i, k] = 2
        D[i] = row
    k = int(D[-1].argmin()); path = np.zeros(ni, int)
    for i in range(ni - 1, -1, -1):
        while B[i, k] == 2:
            k -= 1
        path[i] = i + k - band
        if B[i, k] == 1:
            k += 1
    return np.maximum.accumulate(np.clip(path, 0, nj - 1))


def repeat_tail(tracks, P, nf, least=4.0, alike=0.72, switch=8.0, smooth=31):
    """A MIDI may stop long before the recording does (The Icy Cave: 105 s of
    126). Where the recording past the end of the MIDI repeats earlier
    stretches of itself, the MIDI notes of those stretches are appended.

    Every frame of the tail is compared with every earlier frame (the cosine
    of the note levels, averaged over `smooth` frames along the time). The
    tail is then cut into pieces, each following one earlier stretch: the cut
    with the highest sum of cosines, where a change of stretch costs `switch`
    and a frame that follows nothing counts as `alike` (an ending that repeats
    nothing gets no notes; the notes heard in the recording are added later).
    -> [(from s, to s, lag s)] of the pieces filled."""
    end = max(n[1] for tr in tracks for n in tr['notes'])
    t0 = int(end * FPS); n = nf - t0
    if n < least * FPS:
        return []
    X = np.sqrt(P); X = (X / (np.linalg.norm(X, axis=0) + 1e-9)).astype(np.float32)
    G = X[:, t0:nf].T @ X[:, :t0]                       # (tail frame, earlier frame)
    # M[k, d]: tail frame k against the frame k + d; a stretch is one d
    src = np.arange(n)[:, None] + np.arange(t0)[None, :]
    M = np.where(src < t0, np.take_along_axis(G, np.minimum(src, t0 - 1), axis=1), -1.0).astype(np.float32)
    C = np.cumsum(np.vstack((np.zeros((1, t0), np.float32), M)), axis=0)
    lo = np.maximum(np.arange(n) - smooth // 2, 0); hi = np.minimum(np.arange(n) + smooth // 2 + 1, n)
    M = (C[hi] - C[lo]) / (hi - lo)[:, None]
    M[src >= t0] = -1.0
    M = np.hstack((M, np.full((n, 1), alike, np.float32)))       # the last column: follows nothing
    best = M[0].copy(); back = np.zeros((n, t0 + 1), np.int32); same = np.arange(t0 + 1)
    for k in range(1, n):
        top = int(best.argmax()); jump = best[top] - switch
        back[k] = np.where(jump > best, top, same)
        best = M[k] + np.maximum(best, jump)
    d = np.zeros(n, int); d[-1] = int(best.argmax())
    for k in range(n - 1, 0, -1):
        d[k - 1] = back[k, d[k]]
    pieces = []; k = 0
    while k < n:
        j = k
        while j < n and d[j] == d[k]:
            j += 1
        if d[k] < t0:
            pieces.append(((t0 + k) / FPS, (t0 + j) / FPS, (t0 - d[k]) / FPS))
        k = j
    for tr in tracks:
        tr['notes'] = sorted(tr['notes'] + [(a + lag, b + lag, p) for s0, s1, lag in pieces
                                            for a, b, p in tr['notes'] if s0 - lag <= a < s1 - lag and a < end])
    return pieces


def partials(x, rate, pitch, t0, t1, count=2):
    """Amplitudes of the first `count` harmonics of a pitch over frames
    [t0, t1): a least-squares fit of sines of the known frequencies, which
    tells 49 Hz from 98 Hz inside a note seven frames long."""
    f0 = 440.0 * 2 ** ((pitch - 69) / 12.0)
    seg = x[int(t0 / FPS * rate):int(t1 / FPS * rate)]
    if len(seg) < 3 * rate / f0:
        return np.zeros(count)
    t = np.arange(len(seg)) / rate; w = np.hanning(len(seg))
    M = np.column_stack([np.ones(len(t))] + [f(2 * np.pi * k * f0 * t) for k in range(1, count + 1) for f in (np.cos, np.sin)])
    c = np.linalg.lstsq(M * w[:, None], seg * w, rcond=None)[0]
    return np.hypot(c[1::2], c[2::2])


def octave_above(notes, x, rate, louder=2.0, span=4, least=3):
    """Which notes of a bass track sound an octave above their written pitch.
    A transcription takes a bass with a quiet lower octave under it for the
    lower octave alone (The Icy Cave from 32 s: the written pitch is 10 dB
    under the octave above it; no single wave has its second harmonic that
    far over the first). notes: (first frame, last frame, pitch) in the
    recording. The octave above must be `louder` times the written pitch by
    the median over the note and the `span` notes before it, or the `span`
    after it, with at least `least` of them measured: one note does not
    change the octave of a line, and a line changes its octave between two
    notes. The note itself must not say the opposite. Only notes written
    under C3: higher up the octave above belongs to other voices."""
    r = np.zeros(len(notes))
    for k, (t0, t1, p) in enumerate(notes):
        if p < 48 and t1 - t0 >= 5:
            own, up = partials(x, rate, p, t0 + 2, t1 - 1)
            r[k] = up / (own + 1e-9)
    known = np.array([t1 - t0 >= 5 and p < 48 for t0, t1, p in notes])
    out = np.zeros(len(notes), bool)
    for k in range(len(notes)):
        if notes[k][2] < 48:
            sides = [r[a:b][known[a:b]] for a, b in ((max(0, k - span), k + 1), (k, k + span + 1))]
            line = max((float(np.median(s)) for s in sides if len(s) >= least), default=0.0)
            out[k] = line >= louder and (r[k] >= 0.5 or not known[k])
    return out


def score(wav, mid, analysis=None, on=0.10, off=0.05, extend=24):
    """analysis: (Ht, V, model) of nes_music.analyse(wav), computed if not given.
    notes: dict(role, track, pitch, start, level) with level an array of the
    note's amplitude per frame from `start` (a square wave's amplitude; for the
    bass the amplitude of its fundamental), cut where the note ends. A bass
    note moved an octave up from its written pitch has sub=True: the written
    octave sounds under it, quieter.
    drums: (frame, MIDI drum note) sorted by frame."""
    tracks = read_midi(mid)
    role = roles(tracks)
    x, rate = fit.load(wav)
    nf = round(FPS * len(x) / rate)
    Ht, V, model = analysis or nes.analyse(wav)
    bass = fit.bass_track(x, rate, nf)
    P = audio_roll(Ht, bass, nf)
    Pm = np.median(np.stack([np.roll(P, 1, 1), P, np.roll(P, -1, 1)]), axis=0)
    # Below C3 the analysis has no levels of its own, and the bass tracker may
    # take the octave above when the second harmonic is the louder one. A note
    # from the MIDI knows its pitch: its level is read from the long-window
    # spectrum at that pitch (the amplitude of the fundamental).
    low, _ = fit.bass_spectrum(x, rate, nf)
    first_low = int(fit.BASS[0])
    # The tempo of a MIDI may be a few per cent off. If most of its note starts
    # miss their pitch in the recording as it stands, it is stretched as a
    # whole by the scale and shift under which most of them find it. (Its
    # length says nothing: a MIDI may simply stop before the recording does.)
    heard = P > 0.1 * np.percentile(P.max(0), 90)
    starts = [(a, p - LO) for i, tr in enumerate(tracks) if role[i] not in (None, BASS) for a, b, p in tr['notes'] if 48 <= p < HI]
    def found(scale, shift):
        v = [heard[j, t:t + 4].any() for t, j in ((int((a * scale + shift) * FPS) + 2, j) for a, j in starts) if 0 <= t < nf - 4]
        return float(np.mean(v)) if v else 0.0
    asis = found(1.0, 0.0)
    if asis < 0.8:
        best = max(((sc, sh) for sc in np.arange(0.85, 1.2501, 0.005) for sh in np.arange(-1.0, 1.01, 0.1)), key=lambda q: found(*q))
        if found(*best) - asis >= 0.2:
            scale, shift = best
            for tr in tracks:
                tr['notes'] = [(max(a * scale + shift, 0.0), max(b * scale + shift, 0.0), p) for a, b, p in tr['notes']]
    tail = repeat_tail(tracks, P, nf)
    ni = int((max(n[1] for tr in tracks for n in tr['notes']) + 0.5) * FPS)
    path = warp(midi_roll(tracks, role, ni), P)
    at = lambda s: int(path[min(int(s * FPS), ni - 1)])
    sub = set()
    for i, tr in enumerate(tracks):
        if role[i] == BASS:
            up = octave_above([(at(a), at(b), p) for a, b, p in tr['notes']], x, rate)
            tr['notes'] = [(a, b, p + 12 * int(u)) for (a, b, p), u in zip(tr['notes'], up)]
            sub.update((i, a, p) for (a, b, p), u in zip(tr['notes'], up) if u)      # the moved notes, by their new pitch
    loud = Pm[48 - LO:].max(0)
    win = int(FPS * nes.LOCAL_S)
    local = np.array([np.percentile(loud[max(0, t - win):t + win + 1], 90) for t in range(0, nf, 30)])
    local = np.repeat(local, 30)[:nf] + 1e-12
    def level_row(p, r):
        """Level of pitch p per frame as the amplitude of a square wave."""
        j = p - first_low
        if 0 <= j < len(low) and (r == BASS or p < 48):
            return np.maximum(Pm[p - LO], np.pi / 4 * low[j]) if p >= 48 else np.pi / 4 * low[j]
        return Pm[p - LO]
    notes = []; dropped = 0
    for i, tr in enumerate(tracks):
        if role[i] is None:
            continue
        seq = []
        for a, b, p in tr['notes']:
            if not LO <= p < HI:
                continue
            t0 = at(a); row = level_row(p, role[i])
            rise = [(row[s:s + 3].mean() - row[s - 3:s].mean(), s) for s in range(max(3, t0 - 5), min(nf - 4, t0 + 6))]
            best = max(rise, default=(0, t0))
            seq.append((best[1] if best[0] > 0 else t0, at(b), p, (i, a, p) in sub))
        seq.sort()
        for k, (t0, t1, p, under) in enumerate(seq):
            row = level_row(p, role[i])
            # a note ends at the next note of its track that starts after its own
            # end (notes that overlap in the MIDI are a chord), or at its own repeat
            nxt = min([q[0] for q in seq[k + 1:k + 12] if q[0] > t0 + 1 and (q[0] >= t1 - 1 or q[2] == p)], default=nf)
            end = min(max(t1, t0 + 2), nxt, nf)
            if end <= t0 or row[t0:end].max() < on * local[min(t0, nf - 1)]:
                dropped += 1
                continue
            while end < min(nxt, nf, t1 + extend) and row[end] >= off * local[end]:
                end += 1
            level = row[t0:end].copy()
            if role[i] == BASS:
                level *= 4 / np.pi           # the bass carries the amplitude of its fundamental
            notes.append(dict(role=role[i], track=i, pitch=p, start=t0, level=level, sub=under))
    # The MIDI is not complete: what the analysis hears and the MIDI lacks
    # (a chord held under a run, a bass note) is added as a pad or bass note.
    heard, _ = fit.nes_notes(Ht, nf, bass)
    have = np.zeros((HI - LO, nf), bool)
    for n in notes:
        have[n['pitch'] - LO, max(0, n['start'] - 2):n['start'] + len(n['level']) + 2] = True
    more = np.zeros((HI - LO, nf), bool)
    for t, fr in enumerate(heard):
        for j, v in fr:
            more[j, t] = not have[j, t]
    added = 0
    for j in np.flatnonzero(more.any(1)):
        t = 0
        while t < nf:
            u = t
            while u < nf and more[j, u] == more[j, t]:
                u += 1
            if more[j, t] and u - t >= 6:
                isbass = np.mean(bass[0][t:u] == j + LO) > 0.5
                level = bass[1][t:u].copy() if isbass else Pm[j, t:u].copy()
                notes.append(dict(role=BASS if isbass else PAD, track=-1, pitch=j + LO, start=t, level=level))
                added += 1
            t = u
    drums = sorted((at(a), p) for i, tr in enumerate(tracks) if role[i] is None for a, b, p in tr['notes'])
    # a drum hit sits on the nearest noise burst of the recording
    hits = np.flatnonzero(nes.drums_from_residual(V, model)[:nf])
    if len(hits):
        drums = sorted((int(h) if abs(h - t) <= 4 else t, p) for t, p in drums for h in [hits[np.abs(hits - t).argmin()]])
    return dict(nframes=nf, notes=sorted(notes, key=lambda n: n['start']), drums=drums, dropped=dropped, added=added,
                tracks=[(tr['name'], role[i]) for i, tr in enumerate(tracks)], Ht=Ht, wav=(x, rate),
                tail=tail, octave=sum(1 for n in notes if n.get('sub')))
