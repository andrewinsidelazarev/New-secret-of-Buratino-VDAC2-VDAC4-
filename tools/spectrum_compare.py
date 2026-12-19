"""Compare the spectrum of a rendered arrangement with the original recording,
frame by frame. Run it before anyone has to listen.

    python tools/spectrum_compare.py <original.wav> <render.wav> [more renders...]

Both are cut into 1/59 s frames (85 ms window) and folded into bands a third
of a semitone wide from 55 Hz to 9 kHz. The render is levelled to the original
once for the whole track. Per frame:

shape    cosine between the two band spectra, 1 = the same picture
level    render minus original, dB
flutter  how much a band's level jumps from frame to frame, dB (mean absolute
         change over the bands that sound); the render's against the original's

Printed: the averages, the share of frames with a poor shape, the long-term
level by octave, and the worst seconds of the track, where to look first.
"""
import sys
import wave
import numpy as np

FPS = 59.08
BPS = 3
LO, HI = 33, 122            # MIDI: 55 Hz .. 9 kHz


def load(path):
    with wave.open(str(path)) as w:
        r = w.getframerate(); c = w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, c).mean(1) / 32768.0
    return x, r


def bands(x, rate, nframes):
    """(nframes, bands) magnitude; band k is centred on MIDI note LO + k / BPS."""
    n = int(round(0.0853 * rate)) // 2 * 2
    win = np.hanning(n); f = np.fft.rfftfreq(2 * n, 1 / rate)
    edges = 440.0 * 2 ** ((LO + (np.arange((HI - LO) * BPS + 1) - 0.5) / BPS - 69) / 12.0)
    idx = np.searchsorted(f, edges)
    pad = np.pad(x, (n, n)); out = np.zeros((nframes, len(edges) - 1))
    for s in range(0, nframes, 256):
        c = n + np.round((np.arange(s, min(s + 256, nframes)) + 0.5) * rate / FPS).astype(int)
        c = np.minimum(c, len(pad) - n // 2 - 1)
        seg = pad[c[:, None] + np.arange(-n // 2, n // 2)]
        P = np.abs(np.fft.rfft((seg - seg.mean(1, keepdims=True)) * win, 2 * n)) ** 2 / (n * n / 4)
        C = np.concatenate((np.zeros((len(c), 1)), np.cumsum(P, axis=1)), axis=1)
        out[s:s + len(c)] = np.sqrt(np.maximum(C[:, idx[1:]] - C[:, idx[:-1]], 0))
    return out


def compare(orig, render, seconds=None):
    xo, ro = load(orig) if isinstance(orig, (str, bytes)) or hasattr(orig, 'name') else orig
    xr, rr = load(render) if isinstance(render, (str, bytes)) or hasattr(render, 'name') else render
    nf = int(min(len(xo) / ro, len(xr) / rr, seconds or 1e9) * FPS) - 1
    A = bands(xo, ro, nf); B = bands(xr, rr, nf)
    ea = np.sqrt((A * A).sum(1)); eb = np.sqrt((B * B).sum(1))
    live = ea > 10 ** (-30 / 20) * np.percentile(ea, 95)
    g = np.sqrt((A[live] ** 2).sum() / max((B[live] ** 2).sum(), 1e-20)); B = B * g; eb = eb * g
    cos = (A * B).sum(1) / (ea * eb + 1e-12)
    lev = 20 * np.log10((eb + 1e-9) / (ea + 1e-9))
    def flutter(X):
        L = 20 * np.log10(X + 1e-6); on = (X[1:] > 0.1 * X.max(1, keepdims=True)[1:]) & (X[:-1] > 0.1 * X.max(1, keepdims=True)[:-1])
        d = np.abs(np.diff(L, axis=0))
        return np.array([d[t][on[t]].mean() if on[t].any() else 0.0 for t in range(len(d))])
    fa, fb = flutter(A), flutter(B)
    octave = []
    for k in range(0, A.shape[1], 12 * BPS):
        a = np.sqrt((A[live][:, k:k + 12 * BPS] ** 2).mean()); b = np.sqrt((B[live][:, k:k + 12 * BPS] ** 2).mean())
        octave.append(round(float(20 * np.log10((b + 1e-9) / (a + 1e-9))), 1))
    sec = int(FPS); worst = []
    for s in range(0, nf - sec, sec):
        m = live[s:s + sec]
        if m.sum() > sec // 2:
            worst.append((float(cos[s:s + sec][m].mean()), s / FPS))
    worst.sort()
    return dict(gain_db=round(float(20 * np.log10(g)), 1), shape=round(float(cos[live].mean()), 3),
                poor=round(float((cos[live] < 0.7).mean()), 3), level_std=round(float(lev[live].std()), 2),
                flutter=(round(float(fa[live[1:]].mean()), 2), round(float(fb[live[1:]].mean()), 2)),
                octaves=octave, worst=[(round(c, 2), round(t)) for c, t in worst[:8]], cos=cos, live=live)


if __name__ == '__main__':
    for r in sys.argv[2:]:
        d = compare(sys.argv[1], r)
        print(r)
        print('  shape %.3f (frames under 0.7: %.1f %%)  level jitter %.2f dB  flutter original %.2f / render %.2f dB  render levelled by %+.1f dB'
              % (d['shape'], 100 * d['poor'], d['level_std'], d['flutter'][0], d['flutter'][1], d['gain_db']))
        print('  level by octave from 55 Hz, dB:', d['octaves'])
        print('  worst seconds (shape, at s):', d['worst'])
