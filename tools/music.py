"""The AY version of the soundtrack: 5 voices + percussion on TurboSound (two AY).

    python tools/music.py                 the build step: pack the AY arrangements
    python tools/music.py arrange [--ay] [--ay1] [keys]
                                          arrange anew from the recordings (slow);
                                          --ay TurboSound only, --ay1 one AY only

The arrangements are kept in assets/audio/music/ay as VGM files for two
AY-3-8910 at 1.75 MHz, one tick per display refresh: what the game's player
writes to the chips, frame by frame, drums included, so any VGM player plays
them. assets/audio/music/ay1 holds the versions for a machine with one AY
(no TurboSound): the eight xDeviruchi tracks were composed by Codex from the
MIDI transcriptions (melody, bass, accompaniment, and the drums of the MIDI on
channel C), the barrel organ and the tape sound are the three voices of the
first chip (three_of_five). This tool does not remake the Codex versions.
The build reads them back and packs them into the game's streams,
Build/musicN.bin and Build/oneN.bin;
sound_check.py compares the player with the stream tick by tick. `arrange`
makes the TurboSound versions from the recordings in
assets/audio/music/original: the xDeviruchi tracks by ay_fft_fit.py (about
three minutes each), the barrel organ and the tape sound by reduce_track
below; for one AY it makes only those two. Keys are the track numbers of
the xDeviruchi files (01, 07 ...) or the start of a file name; none = all.

Stream format (one tick per display refresh, up to two 16 KB banks per track):
  Header byte:
    0xFF        : End of track -> loop seamlessly back to track start.
    0x80..0xFE  : Hold current voices unchanged for (hdr & 0x7F) additional ticks.
    0x00..0x7F  : Delta frame:
      bits 0..4 : Channel changed mask (0..2 = AY0 A/B/C, 3..4 = AY1 A/B).
                  0..15 = volume only, otherwise big-endian (volume << 12) | period.
      bit 5     : Crisp hi-hat percussion trigger on AY1 C (noise period 4).
      bit 6     : Snare/kick percussion trigger on AY1 C (noise period 14).
"""
from pathlib import Path
import struct
import sys
import wave
import numpy as np

AY_CLOCK = 1750000.0
FPS = 64e6 / 1344 / 806
MAX_BYTES = 32766            # Fits inside 2 x 16 KB TS-Conf RAM banks (+ 1B 0xFF terminator)
ORIGINAL = Path('assets/audio/music/original')
AY_DIR = Path('assets/audio/music/ay')
AY1_DIR = Path('assets/audio/music/ay1')
# The game's track numbers 0..9: the start of the recording's file name, the
# arranger's options (drums allowed, tape sound) for the two tracks reduce_track makes.
TRACKS = [('xDeviruchi-01_', True, False), ('xDeviruchi-07_', True, False), ('xDeviruchi-05_', True, False),
          ('xDeviruchi-08_', True, False), ('xDeviruchi-03_', True, False), ('xDeviruchi-06_', True, False),
          ('xDeviruchi-10_', True, False), ('xDeviruchi-02_', True, False),
          ('PapaKarloSharmanka1993', False, False), ('ZX_Spectrum-Load_Screen_BlackRavenFun', False, True)]
# The player's percussion on AY1 C: snare (stream bit 6) and hi-hat (bit 5):
# noise period and starting volume, then 3 volume steps less every tick.
SNARE, HAT = (14, 10), (4, 7)
MIX0, MIX1_DRUM, MIX1 = 0xF8, 0xDC, 0xFC     # mixer registers: AY0 three tones; AY1 two tones, noise C or not

# Exact YM2149 / AY-3-8910 logarithmic volume scale (~3 dB/step).
AY_VOL_DB_STEP = 3.0


def period_from_hz(freq_hz):
    if freq_hz <= 0:
        return 0
    return int(np.clip(round(AY_CLOCK / (16.0 * freq_hz)), 1, 4095))


def encode_stream(ch_periods, ch_vols, drums, voices=5):
    """Delta-mask + RLE encode (N, 5) periods/vols and (N,) drum flags (0=none, 1=hat, 2=snare).
    voices=3: a stream for one AY, which never names voices 3 and 4."""
    nframes = len(ch_periods)
    prev_p = [-1] * 5
    prev_v = [-1] * 5
    out = bytearray()
    wait = 0

    def flush_wait():
        nonlocal wait
        while wait > 0:
            chunk = min(wait, 126)
            out.append(0x80 | chunk)
            wait -= chunk

    for fi in range(nframes):
        mask = 0
        payload = bytearray()
        for c in range(voices):
            v = int(ch_vols[fi, c])
            p = int(ch_periods[fi, c]) if v > 0 else 0
            # Treat vol==0 as silent regardless of period so we don't waste bytes on muted pitches.
            if v == 0 and prev_v[c] == 0:
                continue
            if p != prev_p[c] or v != prev_v[c]:
                mask |= (1 << c)
                if v == 0 or p == prev_p[c]:
                    payload.append(v)
                else:
                    assert 0 < p <= 4095 and 0 < v <= 15
                    payload.extend(((v << 12) | p).to_bytes(2, 'big'))
                    prev_p[c] = p
                prev_v[c] = v
        d = int(drums[fi])
        if d == 1:
            mask |= 0x20
        elif d == 2:
            mask |= 0x40
        if mask == 0:
            wait += 1
        else:
            flush_wait()
            out.append(mask)
            out.extend(payload)
    flush_wait()
    if len(out) > MAX_BYTES:
        raise ValueError(f'Track needs {len(out)} bytes, refusing to truncate the loop')
    out.append(0xFF)
    return bytes(out)


def decode(data):
    """The player's view of a stream: per tick ((period, volume) of the five
    voices, percussion: 0 none, 1 hi-hat, 2 snare; 3 = both bits, the snare wins)."""
    voices = [(0, 0)] * 5
    i = 0
    while True:
        h = data[i]
        i += 1
        if h == 255:
            assert i == len(data)
            break
        if h & 128:
            assert 0 < h & 127 < 127
            for _ in range(h & 127):
                yield tuple(voices), 0
            continue
        for c in range(5):
            if h & (1 << c):
                v = data[i]
                i += 1
                p = voices[c][0]
                if v >= 16:
                    p = (v & 15) * 256 + data[i]
                    v >>= 4
                    i += 1
                assert not v or p
                voices[c] = (p, v)
        yield tuple(voices), h >> 5


def stream_regs(data, one=False):
    """Per tick the registers of both AY as the game's player leaves them:
    ([AY0 r0..r10], [AY1 r0..r10]). A muted voice keeps its last period.
    one=True: a stream for one AY, ([AY r0..r10],): a drum takes channel C,
    which the stream keeps silent while it sounds."""
    regs = [[0] * 11, [0] * 11]
    regs[0][7] = MIX0; regs[1][7] = MIX1
    drum = 0; noise = 6
    out = []
    for voices, hit in decode(data):
        for c, (p, v) in enumerate(voices):
            if one and c >= 3:
                assert v == 0
                continue
            chip, ch = divmod(c, 3)
            regs[chip][2 * ch] = p & 255; regs[chip][2 * ch + 1] = p >> 8; regs[chip][8 + ch] = v
        if hit:
            noise, drum = SNARE if hit & 2 else HAT
        if one:
            regs[0][6] = noise
            if drum:
                assert voices[2][1] == 0, 'channel C sounds a note under a drum'
                regs[0][7] = MIX1_DRUM; regs[0][10] = drum
            else:
                regs[0][7] = MIX0
            out.append((list(regs[0]),))
        else:
            regs[1][6] = noise
            regs[1][7] = MIX1_DRUM if drum else MIX1
            regs[1][10] = drum
            out.append((list(regs[0]), list(regs[1])))
        drum = max(0, drum - 3)
    return out


def ay_vgm(data, title='', one=False):
    """A stream as a VGM file: two AY-3-8910 (one=True: one), one tick per
    display refresh, looping over the whole track."""
    body = bytearray(); last = [[None] * 11, [None] * 11]; total = 0; acc = 0.0
    for state in stream_regs(data, one):
        for chip in range(len(state)):
            for r in range(11):
                if state[chip][r] != last[chip][r]:
                    body += bytes((0xA0, r | (0x80 if chip else 0), state[chip][r])); last[chip][r] = state[chip][r]
        acc += 44100 / FPS; n = int(round(acc)) - total; total += n
        body += b'\x61' + struct.pack('<H', n)
    body.append(0x66)
    author = 'xDeviruchi' if title.startswith('xDeviruchi') else ''
    fields = [title, '', '', '', 'AY-3-8910' if one else 'TurboSound (2x AY-3-8910)', '', author, '', '2026', 'tools/music.py',
              ('The one-AY version' if one else 'The AY version') + ' of Buratino: New Secret for TS-Conf; one tick per display refresh']
    gd3 = b''.join(s.encode('utf-16le') + b'\0\0' for s in fields)
    gd3 = b'Gd3 ' + struct.pack('<II', 0x100, len(gd3)) + gd3
    h = bytearray(0x100)
    h[0:4] = b'Vgm '
    struct.pack_into('<I', h, 0x04, 0x100 + len(body) + len(gd3) - 4)
    struct.pack_into('<I', h, 0x08, 0x171)
    struct.pack_into('<I', h, 0x14, 0x100 + len(body) - 0x14)
    struct.pack_into('<I', h, 0x18, total)
    struct.pack_into('<I', h, 0x1C, 0x100 - 0x1C)      # loop: the whole track
    struct.pack_into('<I', h, 0x20, total)
    struct.pack_into('<I', h, 0x34, 0x100 - 0x34)
    struct.pack_into('<I', h, 0x74, int(AY_CLOCK) | (0 if one else 0x40000000))    # bit 30: two chips
    h[0x78] = 0x00                                      # AY8910
    h[0x79] = 0x01                                      # legacy output
    return bytes(h) + bytes(body) + gd3


def read_ay_vgm(vgm):
    """A VGM of ay_vgm back to the stream: the voices from the tone
    registers, a percussion hit where the drum volume rises over its decay or
    its noise period changes. -> periods, volumes, drums, voices (5, or 3 for
    a VGM of one AY, where channel C is a voice under MIX0 and a drum under
    MIX1_DRUM)."""
    one = not struct.unpack_from('<I', vgm, 0x74)[0] & 0x40000000
    off = 0x34 + struct.unpack_from('<I', vgm, 0x34)[0]
    regs = [[0] * 16, [0] * 16]; ticks = []; i = off
    while True:
        c = vgm[i]
        if c == 0xA0:
            regs[vgm[i + 1] >> 7][vgm[i + 1] & 15] = vgm[i + 2]; i += 3
        elif c == 0x61:
            ticks.append((list(regs[0]), list(regs[1]))); i += 3
        elif c == 0x66:
            break
        else:
            raise ValueError(f'unexpected VGM command {c:#x} at {i:#x}')
    n = len(ticks)
    periods = np.zeros((n, 5), int); vols = np.zeros((n, 5), int); drums = np.zeros(n, int)
    before = (0, 6)
    for t, (a, b) in enumerate(ticks):
        b = a if one else b
        for c in range(5):
            r = a if c < 3 else b; ch = c % 3
            periods[t, c] = r[2 * ch] | r[2 * ch + 1] << 8; vols[t, c] = r[8 + ch]
        drum, noise = b[10], b[6]
        if one:
            drum, noise = (a[10] if a[7] == MIX1_DRUM else 0), a[6]
            periods[t, 3:] = 0; vols[t, 3:] = 0
            if drum:
                vols[t, 2] = 0
        if drum and (drum > max(0, before[0] - 3) or noise != before[1]):
            drums[t] = 2 if (noise, drum) == SNARE else 1
            assert (noise, drum) in (SNARE, HAT), (t, noise, drum)
        before = (drum, noise)
    return periods, vols, drums, 3 if one else 5


def transcribe_tape(mono, rate):
    """Monophonic frequency tracker for ZX Spectrum cassette loading sound (track 9)."""
    sig = mono[:len(mono) // 4 * 4].reshape(-1, 4).mean(axis=1)
    hz = rate / 4.0
    nframes = round(len(sig) * FPS / hz)
    nfft = 2048
    win = np.hanning(512)
    freqs = np.fft.rfftfreq(nfft, 1.0 / hz)
    band = (freqs >= 300.0) & (freqs <= 3200.0)
    band_freqs = freqs[band]
    sig_pad = np.pad(sig, (256, 512))

    ch_p = np.zeros((nframes, 5), dtype=np.int32)
    ch_v = np.zeros((nframes, 5), dtype=np.int32)
    drums = np.zeros(nframes, dtype=np.int32)

    rms_all = []
    specs = []
    for fi in range(nframes):
        c = 256 + int(round(fi * hz / FPS))
        seg = sig_pad[c - 256:c + 256]
        seg = seg - seg.mean()
        rms = float(np.sqrt(np.mean(seg * seg)))
        rms_all.append(rms)
        specs.append(np.abs(np.fft.rfft(seg * win, nfft))[band])
    ref = max(float(np.percentile(rms_all, 95)), 1e-4)
    for fi in range(nframes):
        if rms_all[fi] < ref * 0.08:
            continue
        f_dom = float(band_freqs[int(np.argmax(specs[fi]))])
        db = 20.0 * np.log10(max(rms_all[fi] / ref, 1e-4))
        vol = int(np.clip(round(12.0 + db / AY_VOL_DB_STEP), 0, 12))
        ch_p[fi, 0] = period_from_hz(f_dom)
        ch_v[fi, 0] = vol
    return encode_stream(ch_p, ch_v, drums)


def reduce_track(path, allow_drums=True, is_tape=False):
    with wave.open(str(path), 'rb') as wav:
        assert wav.getsampwidth() == 2
        rate = wav.getframerate()
        nch = wav.getnchannels()
        mono = np.frombuffer(wav.readframes(wav.getnframes()), '<i2').reshape(-1, nch).mean(axis=1) / 32768.0
    if is_tape:
        return transcribe_tape(mono, rate)

    # Decimate 4x (48 kHz -> 12 kHz, 44.1 kHz -> 11.025 kHz).
    sig = mono[:len(mono) // 4 * 4].reshape(-1, 4).mean(axis=1)
    del mono
    hz = rate / 4.0
    nframes = round(len(sig) * FPS / hz)
    assert nframes > 0

    nfft = 4096
    df = hz / nfft
    freqs = np.fft.rfftfreq(nfft, 1.0 / hz)
    win_hi = np.hanning(1024)
    win_lo = np.hanning(2048)
    sig_pad = np.pad(sig, (1024, 2048))

    # Candidate pitches: MIDI 36 (C2 = 65.4 Hz) .. 93 (A6 = 1760 Hz).
    midis = np.arange(36, 94)
    f0s = 440.0 * 2.0 ** ((midis - 69) / 12.0)
    n_midi = len(midis)
    harm_bins = []
    for f0 in f0s:
        bs = []
        for k in range(1, 10):
            fk = f0 * k
            if fk >= hz * 0.47:
                break
            bs.append((k, int(round(fk / df))))
        harm_bins.append(bs)

    # Harmonic weights & adaptive subtraction caps relative to fundamental h1.
    h_w = {1: 1.0, 2: 0.45, 3: 0.55, 4: 0.22, 5: 0.30, 6: 0.15, 7: 0.18, 8: 0.10, 9: 0.10}
    h_cap = {1: 1.1, 2: 1.15, 3: 1.0, 4: 0.70, 5: 0.65, 6: 0.45, 7: 0.45, 8: 0.35, 9: 0.35}
    lo_cut = int(round(280.0 / df))
    min_bin = int(round(55.0 / df))
    hi_band = (freqs >= 2400.0) & (freqs <= hz * 0.46)
    mid_band = (freqs >= 800.0) & (freqs < 2400.0)

    act = np.zeros((nframes, n_midi), dtype=np.float32)
    res_hi = np.zeros(nframes, dtype=np.float32)
    res_mid = np.zeros(nframes, dtype=np.float32)
    res_flat = np.zeros(nframes, dtype=np.float32)
    # Compare every note against the same residual. Precompute harmonic
    # neighbourhoods and use a slight preference for sustained notes.
    bins = np.zeros((n_midi, 9), dtype=int)
    for i, series in enumerate(harm_bins):
        for k, bk in series:
            bins[i, k-1] = bk
    caps = np.array(list(h_cap.values()))
    weights = np.array(list(h_w.values()))
    weights[1:] *= 0.78
    centres = bins[:,0]

    for fi in range(nframes):
        c = 1024 + int(round(fi * hz / FPS))
        seg_lo = sig_pad[c - 1024:c + 1024]
        seg_lo = (seg_lo - seg_lo.mean()) * win_lo
        seg_hi = sig_pad[c - 512:c + 512]
        seg_hi = (seg_hi - seg_hi.mean()) * win_hi
        s_lo = np.abs(np.fft.rfft(seg_lo, nfft)) / 1024.0
        s_hi = np.abs(np.fft.rfft(seg_hi, nfft)) / 512.0
        spec = s_hi.copy()
        spec[:lo_cut] = s_lo[:lo_cut]
        res = spec.copy()
        peak_all = float(spec[min_bin:].max())
        if peak_all < 0.004:
            continue

        frame_first = 0.0
        for v in range(5):
            peaks = np.maximum(np.maximum(res[bins-1],res[bins]),res[bins+1])
            peaks[bins == 0] = 0
            fundamental = peaks[:,0]
            floor = np.where(f0s<110, max(.009,peak_all*.24), max(.0035,peak_all*.12))
            nb = np.maximum(res[centres-2],res[centres+2])
            valid = (fundamental>=floor) & (fundamental>=nb*.88) & (act[fi]==0)
            scores = (np.minimum(peaks, fundamental[:,None]*caps)*weights).sum(axis=1)
            scores[~valid] = 0
            continuity = 1+.115*(act[fi-1]>0)
            best_m = int(np.argmax(scores*continuity))
            best_h1 = fundamental[best_m]
            best_score = scores[best_m]
            if best_score == 0:
                break
            if v == 0:
                frame_first = best_score
            elif best_score < frame_first * 0.25:
                break
            act[fi, best_m] = best_score
            # Erase fundamental and harmonics from residual spectrum.
            for k, bk in harm_bins[best_m]:
                rad = 3 if bk < 400 else 4
                lo = max(0, bk - rad)
                hi = min(len(res), bk + rad + 1)
                sub = min(float(res[lo:hi].max()), h_cap[k] * best_h1 * 1.15)
                if sub > 0:
                    xs = np.arange(lo, hi) - bk
                    res[lo:hi] = np.maximum(res[lo:hi] - sub * np.exp(-0.5 * (xs / 1.35) ** 2), 0.0)

        # Residual broadband noise (ONLY true percussion left after subtracting all 5 tonal voices).
        hb = res[hi_band]
        if hb.size:
            mh = float(hb.mean())
            res_hi[fi] = mh
            res_mid[fi] = float(res[mid_band].mean())
            gm = float(np.exp(np.mean(np.log(hb + 1e-8))))
            res_flat[fi] = gm / (mh + 1e-8)

    # Temporal stability filter: remove 1-frame weak pitch blips & stray 1-frame bass transients.
    nz_vals = act[act > 0]
    p75 = float(np.percentile(nz_vals, 75)) if nz_vals.size else 0.0
    low_cut_mi = int(np.searchsorted(midis, 48))  # Below C3 (130.8 Hz)
    for fi in range(1, nframes - 1):
        for mi in range(n_midi):
            a = act[fi, mi]
            if a > 0 and act[fi - 1, mi] == 0 and act[fi + 1, mi] == 0:
                if mi < low_cut_mi or a < p75:
                    act[fi, mi] = 0.0
    if nframes > 1:
        act[0, :low_cut_mi] *= (act[1, :low_cut_mi] > 0)

    # Bridge a missed tick on a sustained pitch, suppress isolated false attacks.
    mid = act[1:-1]
    bridged = np.minimum(act[:-2],act[2:])
    gaps = (mid==0) & (bridged>0)
    mid[gaps] = bridged[gaps]
    mid[(act[:-2]==0)&(act[2:]==0)] = 0
    # Smooth sustained amplitudes slightly to avoid jitter while preserving sharp attacks.
    act_sm = act.copy()
    for fi in range(1, nframes - 1):
        both = (act[fi] > 0) & (act[fi - 1] > 0) & (act[fi + 1] > 0)
        act_sm[fi, both] = 0.2 * act[fi - 1, both] + 0.6 * act[fi, both] + 0.2 * act[fi + 1, both]
    act = act_sm

    # Reference level for exact YM2149 logarithmic 3 dB/step volume mapping (cap at 13 so SFX at 13-14 cut through).
    ref_amp = float(np.percentile(act[act > 0], 96)) if (act > 0).any() else 1.0
    ref_amp = max(ref_amp, 1e-4)

    # Stable 5-channel voice allocation:
    #   ch 0 (AY0 A) : Lead / upper melody
    #   ch 1 (AY0 B) : Counter-melody / mid
    #   ch 2 (AY0 C) : Bass / lowest note
    #   ch 3 (AY1 A) : Harmony 1
    #   ch 4 (AY1 B) : Harmony 2
    ch_periods = np.zeros((nframes, 5), dtype=np.int32)
    ch_vols = np.zeros((nframes, 5), dtype=np.int32)
    cur_midi = [-1] * 5  # MIDI currently held on each channel

    for fi in range(nframes):
        nz = np.where(act[fi] > 0)[0]
        # Keep top 5 notes by strength
        if len(nz) > 5:
            nz = nz[np.argsort(act[fi, nz])[-5:]]
        active = {int(midis[i]): float(act[fi, i]) for i in nz}

        new_midi = [-1] * 5
        assigned = set()
        # 1) Preserve continuity: any note already playing stays on its exact AY channel!
        for c in range(5):
            if cur_midi[c] in active:
                new_midi[c] = cur_midi[c]
                assigned.add(cur_midi[c])

        # 2) Assign new notes to free channels by register (lowest -> ch 2 bass, highest -> ch 0 lead).
        remaining = sorted([m for m in active if m not in assigned])
        free_chs = [c for c in range(5) if new_midi[c] == -1]
        if remaining and free_chs:
            # Lowest bass note prefers ch 2
            if 2 in free_chs and remaining[0] < 55:
                m = remaining.pop(0)
                new_midi[2] = m
                free_chs.remove(2)
            # Highest melody note prefers ch 0
            if remaining and 0 in free_chs:
                m = remaining.pop(-1)
                new_midi[0] = m
                free_chs.remove(0)
            # Fill remaining channels by strength
            remaining.sort(key=lambda m: active[m], reverse=True)
            for m, c in zip(remaining, free_chs):
                new_midi[c] = m

        cur_midi = new_midi
        for c in range(5):
            m = cur_midi[c]
            if m < 0:
                continue
            a = active[m]
            db = 20.0 * np.log10(max(a / ref_amp, 1e-4))
            # Slightly attenuate inner harmony channels on AY1 so melody & bass stay crystal clear.
            top_v = 13 if c in (0, 2) else (12 if c == 1 else 11)
            level = min(top_v,top_v + db / AY_VOL_DB_STEP)
            vol = max(0,round(level))
            if fi and ch_periods[fi-1,c] == period_from_hz(f0s[m-36]) and abs(level-ch_vols[fi-1,c]) < .85:
                vol = int(ch_vols[fi-1,c])
            if vol < 5:
                vol = 0
            if vol > 0:
                ch_periods[fi, c] = period_from_hz(440.0 * 2.0 ** ((m - 69) / 12.0))
                ch_vols[fi, c] = vol

    # Clean broadband percussion detection from post-subtraction residual only.
    drums = np.zeros(nframes, dtype=np.int32)
    if allow_drums and nframes > 4:
        flux_hi = np.maximum(0.0, np.diff(res_hi, prepend=res_hi[0]))
        flux_mid = np.maximum(0.0, np.diff(res_mid, prepend=res_mid[0]))
        thr_hi = float(np.percentile(flux_hi, 93)) if flux_hi.any() else 1e9
        thr_mid = float(np.percentile(flux_mid, 94)) if flux_mid.any() else 1e9
        floor_hi = max(float(np.percentile(res_hi, 70)), 0.00055)
        last_d = -10
        for fi in range(nframes):
            if fi - last_d < 5 or res_flat[fi] < 0.45 or res_hi[fi] < floor_hi:
                continue
            if flux_mid[fi] > thr_mid and flux_mid[fi] > flux_hi[fi] * 0.9:
                drums[fi] = 2  # Snare
                last_d = fi
            elif flux_hi[fi] > thr_hi:
                drums[fi] = 1  # Crisp hi-hat
                last_d = fi

    return encode_stream(ch_periods, ch_vols, drums)


def source(prefix, folder=ORIGINAL, suffix='.wav'):
    found = sorted(folder.glob(prefix + '*' + suffix))
    assert len(found) == 1, (prefix, folder, found)
    return found[0]


def arrange(keys=(), kinds=('ay', 'ay1')):
    """Arrange the tracks anew from their recordings: for TurboSound into
    assets/audio/music/ay; for one AY into assets/audio/music/ay1 only the
    barrel organ and the tape sound (the xDeviruchi tracks there are Codex's)."""
    import ay_fft_fit    # imports this module
    for prefix, allow_drums, is_tape in TRACKS:
        if keys and not any(prefix.startswith(k) or prefix.startswith('xDeviruchi-' + k) for k in keys):
            continue
        wav = source(prefix)
        made = {}
        if prefix.startswith('xDeviruchi'):
            if 'ay' in kinds:
                made['ay'] = ay_fft_fit.reduce_track(wav)
        else:
            five = reduce_track(wav, allow_drums=allow_drums, is_tape=is_tape)
            made = {'ay': five, 'ay1': three_of_five(five)}
        for kind in kinds:
            if kind not in made:
                continue
            folder = AY_DIR if kind == 'ay' else AY1_DIR
            folder.mkdir(parents=True, exist_ok=True)
            vgm = ay_vgm(made[kind], wav.stem, kind == 'ay1')
            (folder / (wav.stem + '.vgm')).write_bytes(vgm)
            print(f'{folder / (wav.stem + ".vgm")} {len(vgm)} B, stream {len(made[kind])} B <- {wav.name}', flush=True)


def three_of_five(data):
    """The one-AY stream of a track reduce_track arranged (the barrel organ,
    the tape sound): its channels 0..2 are lead, counter-melody and bass; the
    two harmony voices are left out."""
    ticks = list(decode(data))
    p = np.array([[pv[0] for pv in v] for v, _ in ticks]); v = np.array([[pv[1] for pv in v] for v, _ in ticks])
    return encode_stream(p, v, np.array([min(h, 2) for _, h in ticks]), 3)


def build():
    """Pack the arrangements into the game's streams: assets/audio/music/ay
    into Build/music0..9.bin, assets/audio/music/ay1 into Build/one0..9.bin."""
    out = Path('Build')
    out.mkdir(exist_ok=True)
    for n, (prefix, _, _) in enumerate(TRACKS):
        for folder, name, one in ((AY_DIR, f'music{n}.bin', False), (AY1_DIR, f'one{n}.bin', True)):
            path = source(prefix, folder, '.vgm')
            vgm = path.read_bytes()
            p, v, d, voices = read_ay_vgm(vgm)
            assert (voices == 3) == one, f'{path}: a VGM of {"one" if voices == 3 else "two"} AY'
            data = encode_stream(p, v, d, voices)
            assert ay_vgm(data, path.stem, one) == vgm, f'{path}: the VGM is not one this tool writes'
            target = out / name
            if not target.exists() or target.read_bytes() != data:
                target.write_bytes(data)
            print(f'{target} {len(data):5d} B ({(len(data)+16383)//16384} bank(s)) <- {path.parent.name}/{path.name}', flush=True)


if __name__ == '__main__':
    if sys.argv[1:2] == ['arrange']:
        args = sys.argv[2:]
        kinds = tuple(k for k in ('ay', 'ay1') if '--' + k in args) or ('ay', 'ay1')
        arrange([a for a in args if not a.startswith('--')], kinds)
    else:
        build()
