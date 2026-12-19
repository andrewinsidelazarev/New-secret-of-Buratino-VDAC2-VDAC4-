"""Arrange a WAV for the two AY chips: which notes sound comes from the
harmonic-template analysis (nes_music.analyse), the timbre from a frame-by-frame
FFT comparison with the original, as the Zuma AY sound effects were tuned.

Notes. The analysis gives the level of every semitone per 1/59 s frame with
overtones already explained by the templates. A note turns on above a high
threshold and stays on down to a low one, so its decay is kept and the phrase
stays legato; up to five notes sound at once (the recordings hold four-note
chords under the melody). The AY volume of a note follows its level.

Bass. The bass voice is found apart, with a long window, as the loudest low
spectral peak. In the original it is a triangle, almost a pure tone; a square
that loud buzzes, so a triangle bass plays three volume steps quieter.

Timbre. A square wave has no even harmonics, the narrow pulses of the
original do. For every frame the FFT of the original is compared with the
spectrum of the AY mix at the harmonics of the sounding notes (an octave, an
octave and a fifth, two octaves up). The two are levelled by the fundamentals
of the notes; where the original has more than the mix, a free channel plays
that harmonic at the missing level, always quieter than its note. A harmonic
the original does not have is never added: partners colour existing notes,
they are not new notes and do not make up for loudness.

Channel C of the second AY stays for noise percussion and sound effects.
"""
import wave
import numpy as np
from music import FPS, AY_CLOCK, encode_stream, period_from_hz

LEVELS = 10 ** ((np.arange(16) - 15) * 3 / 20.0); LEVELS[0] = 0
NOTES = np.arange(28, 109)
N = 4096; NFFT = 8192
LO, HI = 40.0, 5000.0
VOICES = 5


def load(path):
    with wave.open(str(path)) as w:
        r = w.getframerate(); c = w.getnchannels(); n = w.getnframes()
        x = np.frombuffer(w.readframes(n), '<i2').reshape(-1, c).mean(1) / 32768.0
    return x, r


def spectra(x, rate, nframes):
    win = np.hanning(N)
    f = np.fft.rfftfreq(NFFT, 1 / rate); band = (f >= LO) & (f <= HI)
    xp = np.pad(x, (N, N))
    out = np.zeros((nframes, band.sum()))
    for i in range(nframes):
        c = int(round((i + 0.5) * rate / FPS)) + N
        seg = xp[c - N // 2:c + N // 2]
        out[i] = np.abs(np.fft.rfft((seg - seg.mean()) * win, NFFT))[band]
    return out, band


def templates(rate, band):
    """Power spectra of unit square waves at the AY period of each note."""
    win = np.hanning(N); t = np.arange(N)
    P = []
    for m in NOTES:
        p = period_from_hz(440.0 * 2 ** ((m - 69) / 12.0))
        fr = AY_CLOCK / (16.0 * p)
        sq = np.where((t * fr / rate) % 1 < 0.5, 1.0, -1.0)
        P.append(np.abs(np.fft.rfft((sq - sq.mean()) * win, NFFT))[band] ** 2)
    return np.array(P)


PARTNERS = (12, 19, 24)     # 2nd, 3rd and 4th harmonic of a sounding note


BASS = np.arange(28, 60)    # E1..B3: where the bass voice is looked for
_cal = None


def pulse_level(duty):
    """Level the analysis gives, at each of its notes, a pulse wave of this duty
    cycle whose fundamental has amplitude 1."""
    import nes_music as nes
    hz = 12000.0
    t = np.arange(int(hz * 0.6)) / hz
    nb = (nes.HI_MIDI - nes.LO_MIDI) * nes.BPS + 1
    W, nt = nes.nes_templates(nb)
    norm = W.sum(0)[:, None] + 1e-9
    out = []
    for j, m in enumerate(nes.NOTES):
        f = 440.0 * 2 ** ((m - 69) / 12.0)
        x = sum(abs(np.sin(np.pi * k * duty)) / k / np.sin(np.pi * duty) * np.sin(2 * np.pi * k * f * t)
                for k in range(1, 400) if k * f < hz / 2)
        V = nes.log_spectrogram(x, hz, int(0.6 * FPS))[:, 15:16]
        H = np.full((W.shape[1], 1), V.mean() + 1e-6, np.float32)
        for _ in range(120):
            H *= (W.T @ (V / (W @ H + 1e-9))) / norm
        out.append(float(H.reshape(nt, len(nes.NOTES))[:, j].sum()))
    return np.array(out)


def calibration():
    """Level the analysis gives a square wave of amplitude 1 at each of its
    notes. It falls with pitch (a partial covers fewer log-frequency bins), so
    levels are divided by it: equal notes then read equal at any pitch, in
    units of the amplitude of a square wave."""
    global _cal
    if _cal is None:
        import nes_music as nes
        hz = 12000.0
        t = np.arange(int(hz * 0.6)) / hz
        nb = (nes.HI_MIDI - nes.LO_MIDI) * nes.BPS + 1
        W, nt = nes.nes_templates(nb)
        norm = W.sum(0)[:, None] + 1e-9
        cal = []
        for j, m in enumerate(nes.NOTES):
            f = 440.0 * 2 ** ((m - 69) / 12.0)
            sq = sum(4 / np.pi / k * np.sin(2 * np.pi * k * f * t) for k in range(1, 400, 2) if k * f < hz / 2)
            V = nes.log_spectrogram(sq, hz, int(0.6 * FPS))[:, 15:16]
            H = np.full((W.shape[1], 1), V.mean() + 1e-6, np.float32)
            for _ in range(120):
                H *= (W.T @ (V / (W @ H + 1e-9))) / norm
            cal.append(float(H.reshape(nt, len(nes.NOTES))[:, j].sum()))
        _cal = np.array(cal)
    return _cal


def bass_spectrum(x, rate, nframes):
    """Per semitone of BASS and frame, from a long window: the amplitude of a
    partial at that pitch (A1) and its weakest odd harmonic 3, 5, 7 scaled so
    that a pulse gives the same value and a triangle a much smaller one (R)."""
    q = max(1, int(rate // 12000))
    sig = x[:len(x) // q * q].reshape(-1, q).mean(1); hz = rate / q
    n, nfft = 2048, 16384
    win = np.hanning(n)
    f = np.fft.rfftfreq(nfft, 1 / hz)
    f0 = 440.0 * 2 ** ((BASS - 69) / 12.0)
    def band(k):
        lo = np.searchsorted(f, k * f0 * 2 ** (-0.3 / 12))
        return lo, np.maximum(np.searchsorted(f, k * f0 * 2 ** (0.3 / 12)), lo + 1)
    l1, h1 = band(1)
    odd = [(k,) + band(k) for k in (3, 5, 7)]
    pad = np.pad(sig, (n, n))
    nb = len(BASS)
    A1 = np.zeros((nb, nframes)); R = np.zeros((nb, nframes))
    for s in range(0, nframes, 256):
        c = n + np.round((np.arange(s, min(s + 256, nframes)) + 0.5) * hz / FPS).astype(int)
        c = np.minimum(c, len(pad) - n // 2)
        seg = pad[c[:, None] + np.arange(-n // 2, n // 2)]
        S = np.abs(np.fft.rfft((seg - seg.mean(1, keepdims=True)) * win, nfft)) * 2 / win.sum()
        for j in range(nb):
            A1[j, s:s + len(c)] = S[:, l1[j]:h1[j]].max(1)
            R[j, s:s + len(c)] = np.min([k * S[:, lo[j]:hi[j]].max(1) for k, lo, hi in odd], axis=0)
    return A1, R


def bass_track(x, rate, nframes, on=0.25, off=0.1, run=5, stay=1.25):
    """The bass voice, found apart from the analysis with a long window: per
    frame its MIDI note (-1 for none), the amplitude of its fundamental and
    whether it is soft, a triangle. Harmonics 3, 5 and 7 of a triangle are
    1/9, 1/25 and 1/49 of the fundamental, those of any pulse at least 1/3,
    1/5 and 1/7. A chord note may sit on one of them, so the weakest of the
    three decides.

    Among the semitones E1..B3 the bass is the loudest spectral peak; from C3
    up it must be soft, as a pulse there is a chord note. It holds until it
    fades to `off` of the track's bass level or another is `stay` times louder."""
    A1, R = bass_spectrum(x, rate, nframes)
    nb = len(BASS)
    top = A1.max(0)
    ref = float(np.percentile(top, 95)) + 1e-12
    padA = np.pad(A1, ((1, 1), (0, 0)))
    peak = (A1 >= padA[:-2]) & (A1 >= padA[2:])
    soft = R < 0.5 * A1
    start = peak & (A1 >= on * ref) & (soft | (BASS < 48)[:, None])
    note = -np.ones(nframes, int)
    cur = -1
    for t in range(nframes):
        if cur >= 0 and (A1[cur, t] < off * ref or A1[cur, t] < 0.9 * max(padA[cur, t], padA[cur + 2, t])):
            cur = -1
        js = np.flatnonzero(start[:, t])
        if len(js):
            best = int(js[A1[js, t].argmax()])
            if cur < 0 or (best != cur and A1[best, t] > stay * A1[cur, t]):
                cur = best
        note[t] = cur
    amp = np.zeros(nframes); mild = np.zeros(nframes, bool)
    t = 0
    while t < nframes:
        u = t
        while u < nframes and note[u] == note[t]: u += 1
        j = note[t]
        if j >= 0 and u - t < run:
            note[t:u] = -1
        elif j >= 0:
            amp[t:u] = A1[j, t:u]
            mild[t:u] = np.median(R[j, t:u] / (A1[j, t:u] + 1e-12)) < 0.5
        t = u
    return np.where(note >= 0, BASS[np.maximum(note, 0)], -1), amp, mild


def nes_notes(Ht, nframes, bass, on_rel=0.25, on_abs=0.2, off_rel=0.12, off_abs=0.08, near=1.0,
              min_run=3, gap=2, db_step=3.0, min_vol=3, bass_drop=3):
    """Sounding notes per frame: [(note index, AY volume)], and the note index
    of the bass in each frame (-1 for none). Notes from C3 up come from the
    analysis Ht, the bass from bass_track.

    The bass of the original is a triangle: almost a pure tone, and the loudest
    voice. A square wave that loud buzzes, its harmonics covering the chords.
    So a soft bass plays `bass_drop` volume steps quieter, and the bass takes
    no harmonic partners."""
    import nes_music as nes
    A = Ht.sum(0) / calibration()[:, None]
    Am = np.median(np.stack([np.roll(A, 1, 1), A, np.roll(A, -1, 1)]), axis=0)
    nn, nf = Am.shape
    bmidi, bamp, bsoft = (np.pad(b, (0, max(0, nf - len(b))), constant_values=c)[:nf] for b, c in zip(bass, (-1, 0, False)))
    ref = float(np.percentile(Am[Am > 0], 99.5))
    loud = Am.max(0)
    win = int(FPS * nes.LOCAL_S)
    local = np.array([np.percentile(loud[max(0, t - win):t + win + 1], 90) for t in range(0, nf, 30)])
    base = np.minimum(ref, np.repeat(local, 30)[:nf])
    on = np.maximum(loud * on_rel, base * on_abs)
    off = np.maximum(loud * off_rel, base * off_abs)
    pad = np.pad(Am, ((1, 1), (0, 0)))
    # Below C3 only the bass plays; the outermost templates collect whatever
    # lies beyond the range.
    inside = ((nes.NOTES >= 48) & (np.arange(nn) < nn - 2))[:, None]
    # The bass itself and the semitones next to it are not notes of the analysis.
    inside = inside & ((bmidi[None] < 0) | (np.abs(nes.NOTES[:, None] - bmidi[None]) > 1))
    # The analysis leaks a little into the semitone next to a note. Of adjacent
    # semitones only the loudest sounds: a quiet neighbour is a false note.
    peak = (Am >= near * pad[:-2]) & (Am >= near * pad[2:])
    start = (Am >= on) & peak & inside & (Am > 0)
    keep = (Am >= off) & peak & inside & (Am > 0)
    active = np.zeros((nn, nf), bool)
    for j in np.flatnonzero(start.any(1)):
        state = False
        for t in range(nf):
            state = bool(start[j, t] or (state and keep[j, t]))
            active[j, t] = state
    level = np.where(active, Am, 0.0)
    aref = np.percentile(level[level > 0], 95) if level.any() else 1.0
    vol = np.zeros((nn, nf), int)
    m = level > 0
    vol[m] = np.clip(np.round(15 + 20 * np.log10(level[m] / aref) / db_step), 0, 15)
    vol[vol < min_vol] = 0
    # A square of amplitude S has the fundamental 4/pi S.
    bvol = np.zeros(nf, int)
    m = bmidi >= 0
    bvol[m] = np.clip(np.round(15 + 20 * np.log10(np.pi / 4 * bamp[m] / aref + 1e-12) / db_step), 0, 15) - np.where(bsoft[m], bass_drop, 0)
    bvol[bvol < min_vol] = 0
    shift = int(nes.NOTES[0] - NOTES[0])
    frames = []
    prev = set()
    for t in range(nframes):
        if t >= nf:
            frames.append([]); continue
        fr = [(int(bmidi[t] - NOTES[0]), int(bvol[t]))] if bvol[t] else []
        js = np.flatnonzero(vol[:, t])
        # a sounding note is not displaced by a new one of the same loudness
        js = sorted(js, key=lambda j: -(vol[j, t] + (1.5 if j in prev else 0)))[:VOICES - len(fr)]
        prev = set(js)
        frames.append(fr + [(int(j) + shift, int(vol[j, t])) for j in js])
    bidx = np.where(bvol > 0, bmidi - NOTES[0], -1)
    return clean(frames, min_run, gap), np.pad(bidx, (0, max(0, nframes - nf)), constant_values=-1)[:nframes]


def fill_frame(T, P, fixed, prev, bass, bins, unit, min_vol=6, depth=5):
    """Partners for the free channels: [(note, volume)], loudest first.
    bins[j]: the spectrum bins of note j; unit[j]: the magnitude there of a
    full-volume square. A harmonic more than `depth` volume steps under its
    note does not shape the timbre and is left out. A partner that sounded in
    the previous frame may be one step quieter than a new one. The bass note
    takes none."""
    free = VOICES - len(fixed)
    roots = [(j, v) for j, v in fixed if j != bass]
    if free <= 0 or not roots:
        return []
    S = np.sqrt(sum(LEVELS[v] ** 2 * P[j] for j, v in fixed))
    def at(X, j):
        return float(X[bins[j][0]:bins[j][1]].max())
    mix = sum(at(S, j) for j, _ in roots)
    orig = sum(at(T, j) for j, _ in roots)
    if mix <= 0 or orig <= 0:
        return []
    g = orig / mix
    have = {j for j, _ in fixed}
    cand = {}
    for j, v in roots:
        for d in PARTNERS:
            q = j + d
            if q >= len(P) or q in have:
                continue
            lack = at(T, q) / g - at(S, q)
            if lack <= 0:
                continue
            vol = min(int(np.floor(15.5 + 20 * np.log10(lack / unit[q]) / 3)), v - 1)
            if vol >= max(min_vol, v - depth) - (1 if q in prev else 0):
                cand[q] = max(cand.get(q, 0), vol)
    return sorted(cand.items(), key=lambda x: -x[1])[:free]


def fill_chunk(args):
    Tc, P, fixed, bass, bins, unit = args
    prev = set(); out = []
    for T, fx, b in zip(Tc, fixed, bass):
        part = fill_frame(T, P, fx, prev, b, bins, unit)
        prev = {j for j, _ in part}
        out.append(part)
    return out


def clean(frames, min_run=3, gap=2):
    """Per note: bridge dropouts of up to `gap` frames, drop notes shorter than min_run."""
    nf = len(frames)
    M = np.zeros((len(NOTES), nf), int)
    for t, fr in enumerate(frames):
        for j, v in fr:
            M[j, t] = v
    for j in np.flatnonzero(M.any(1)):
        m = M[j]
        t = 0
        while t < nf:
            u = t
            while u < nf and (m[u] > 0) == (m[t] > 0): u += 1
            if m[t] == 0 and 0 < t and u < nf and u - t <= gap:
                m[t:u] = min(m[t - 1], m[u])
            t = u
        t = 0
        while t < nf:
            u = t
            while u < nf and (m[u] > 0) == (m[t] > 0): u += 1
            if m[t] > 0 and u - t < min_run:
                m[t:u] = 0
            t = u
    out = []
    for t in range(nf):
        js = np.flatnonzero(M[:, t])
        js = sorted(js, key=lambda j: -M[j, t])[:VOICES]
        out.append([(int(j), int(M[j, t])) for j in js])
    return out


def assign(frames):
    """Voices to channels: a note that continues keeps its channel."""
    nf = len(frames)
    per = np.zeros((nf, 5), int); vol = np.zeros((nf, 5), int)
    chan = [-1] * VOICES
    for t, fr in enumerate(frames):
        notes = dict(fr)
        new = [-1] * VOICES
        for c in range(VOICES):
            if chan[c] in notes:
                new[c] = chan[c]
        rest = [j for j in sorted(notes, key=lambda j: -notes[j]) if j not in new]
        for j in rest:
            c = new.index(-1); new[c] = j
        chan = new
        for c, j in enumerate(chan):
            if j >= 0:
                m = NOTES[j]
                per[t, c] = period_from_hz(440.0 * 2 ** ((m - 69) / 12.0)); vol[t, c] = notes[j]
    return per, vol


def add_partners(x, rate, nframes, notes, bass, workers=None, chunk=300):
    """notes: per frame [(note index, volume)]; bass: the bass note index per
    frame or -1. Returns the frames with harmonic partners on the free channels."""
    from multiprocessing import Pool
    T, band = spectra(x, rate, nframes)
    P = templates(rate, band)
    f = np.fft.rfftfreq(NFFT, 1 / rate)[band]
    f0 = 440.0 * 2 ** ((NOTES - 69) / 12.0)
    lo = np.searchsorted(f, f0 * 2 ** (-0.35 / 12)); hi = np.maximum(np.searchsorted(f, f0 * 2 ** (0.35 / 12)), lo + 1)
    bins = list(zip(lo.tolist(), np.minimum(hi, len(f)).tolist()))
    unit = [float(np.sqrt(P[j][a:b].max())) if a < len(f) else 1.0 for j, (a, b) in enumerate(bins)]
    jobs = [(T[i:i + chunk], P, notes[i:i + chunk], bass[i:i + chunk], bins, unit) for i in range(0, nframes, chunk)]
    with Pool(workers or None) as pool:
        part = [fr for c in pool.map(fill_chunk, jobs) for fr in c]
    part = clean(part)
    frames = []
    for fx, pt, b in zip(notes, part, bass):
        have = dict(fx)
        # a partner outlived by its note goes with it
        pt = [(j, min(v, max(have.get(j - d, 0) if j - d != b else 0 for d in PARTNERS) - 1)) for j, v in pt if j not in have]
        frames.append(fx + [(j, v) for j, v in pt if v > 0][:VOICES - len(fx)])
    return frames


def transcribe(path, Ht, seconds=None, drums=None, workers=None, chunk=300, partners=True, **kw):
    """Ht: activations from nes_music.analyse(path)."""
    x, rate = load(path)
    nframes = round(FPS * len(x) / rate)
    if seconds: nframes = min(nframes, int(seconds * FPS))
    notes, bass = nes_notes(Ht, nframes, bass_track(x, rate, nframes), **kw)
    frames = add_partners(x, rate, nframes, notes, bass, workers, chunk) if partners else notes
    per, vol = assign(frames)
    d = drums[:nframes] if drums is not None else np.zeros(nframes, int)
    return encode_stream(per, vol, d), frames


def reduce_track(path):
    import nes_music
    Ht, V, model = nes_music.analyse(path)
    drums = nes_music.drums_from_residual(V, model)
    x, rate = load(path)
    nframes = round(FPS * len(x) / rate)
    drums = np.pad(drums, (0, max(0, nframes - len(drums))))[:nframes]
    return transcribe(path, Ht, drums=drums)[0]
