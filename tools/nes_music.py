"""Harmonic-template analysis of the R8 soundtrack (xDeviruchi, NES-style
chiptune: pulses of 12.5, 25 and 50 % duty, triangle, noise).

A non-negative factorisation of a 1/3-semitone spectrogram over templates of
these timbres gives, per 1/59 s frame, the level of every note with its
overtones explained by the template, so an overtone is not taken for a note.
What the templates leave unexplained in the upper band marks the noise
percussion. tools/ay_fft_fit.py arranges the notes for the two AY chips.
"""
import wave
import numpy as np
from music import FPS

BPS = 3
LO_MIDI, HI_MIDI = 28, 114
NOTES = np.arange(36, 97)
NHARM = 12
TRI_TOP = 60           # triangle only below C4
LOCAL_S = 4.0          # loudness window for the note threshold, seconds


def load_mono(path):
    with wave.open(str(path), 'rb') as w:
        assert w.getsampwidth() == 2
        rate = w.getframerate()
        nch = w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, nch).mean(axis=1) / 32768.0
    return x, rate


def log_spectrogram(sig, hz, nframes):
    nfft = 4096
    freqs = np.fft.rfftfreq(nfft, 1.0 / hz)
    nb = (HI_MIDI - LO_MIDI) * BPS + 1
    centre = 440.0 * 2 ** ((LO_MIDI + np.arange(nb) / BPS - 69) / 12.0)
    first = np.searchsorted(freqs, centre * 2 ** (-0.5 / 12 / BPS))
    last = np.searchsorted(freqs, centre * 2 ** (0.5 / 12 / BPS))
    pad = np.pad(sig, (2048, 2048))
    centres = 2048 + np.round(np.arange(nframes) * hz / FPS).astype(int)
    out = np.zeros((nb, nframes), np.float32)
    w_lo, w_hi = np.hanning(2048), np.hanning(1024)
    for s in range(0, nframes, 512):
        cc = centres[s:s + 512]
        seg_lo = pad[cc[:, None] + np.arange(-1024, 1024)]
        seg_hi = pad[cc[:, None] + np.arange(-512, 512)]
        s_lo = np.abs(np.fft.rfft((seg_lo - seg_lo.mean(1, keepdims=True)) * w_lo, nfft)) / 1024.0
        s_hi = np.abs(np.fft.rfft((seg_hi - seg_hi.mean(1, keepdims=True)) * w_hi, nfft)) / 512.0
        spec = np.where(freqs[None] < 300.0, s_lo, s_hi)
        for b in range(nb):
            i0, i1 = int(first[b]), int(last[b])
            if i1 > i0:
                out[b, s:s + 512] = spec[:, i0:i1].max(1)
            else:
                j = min(max(i0, 1), len(freqs) - 1)
                f = (centre[b] - freqs[j - 1]) / (freqs[j] - freqs[j - 1])
                out[b, s:s + 512] = spec[:, j - 1] * (1 - f) + spec[:, j] * f
    return out


def nes_templates(nb):
    k = np.arange(1, NHARM + 1)
    timbres = [np.abs(np.sin(np.pi * k * d)) / k for d in (0.125, 0.25, 0.5)]
    timbres.append(np.where(k % 2 == 1, 1.0 / k ** 2, 0.0))
    bins = np.arange(nb)
    W = np.zeros((nb, len(timbres), len(NOTES)), np.float32)
    for j, m in enumerate(NOTES):
        for h in k:
            pos = (m - LO_MIDI) * BPS + 12 * BPS * np.log2(h)
            if pos > nb - 2:
                break
            bump = np.exp(-0.5 * ((bins - pos) / 0.75) ** 2)
            for t, amp in enumerate(timbres):
                W[:, t, j] += (amp[h - 1] + 1e-3) * bump
    W = W.reshape(nb, -1)
    return W / W.sum(0, keepdims=True), len(timbres)


def analyse(path, seconds=None):
    """Returns per-timbre note activations (timbre, note, tick) and the residual."""
    x, rate = load_mono(path)
    if seconds:
        x = x[:int(seconds * rate)]
    sig = x[:len(x) // 4 * 4].reshape(-1, 4).mean(axis=1)
    hz = rate / 4.0
    nframes = round(len(sig) * FPS / hz)
    V = log_spectrogram(sig, hz, nframes)
    W, nt = nes_templates(V.shape[0])
    H = np.full((W.shape[1], nframes), float(V.mean()) + 1e-6, np.float32)
    # On the NES the triangle is the bass channel: above B3 a note is a pulse.
    # Zero stays zero under multiplicative updates.
    H.reshape(nt, len(NOTES), nframes)[3, NOTES >= TRI_TOP] = 0
    norm = W.sum(0)[:, None] + 1e-9
    for _ in range(120):
        H *= (W.T @ (V / (W @ H + 1e-9))) / norm
    return H.reshape(nt, len(NOTES), nframes), V, W @ H


def drums_from_residual(V, model):
    res = np.maximum(V - model, 0)
    midi = LO_MIDI + np.arange(V.shape[0]) / BPS
    hi = res[midi >= 98].mean(0)
    mid = res[(midi >= 79) & (midi < 98)].mean(0)
    flux_hi = np.maximum(0, np.diff(hi, prepend=hi[0]))
    flux_mid = np.maximum(0, np.diff(mid, prepend=mid[0]))
    thr_hi, thr_mid = np.percentile(flux_hi, 93), np.percentile(flux_mid, 94)
    floor = np.percentile(hi, 60)
    drums = np.zeros(V.shape[1], np.int32)
    last = -10
    for fi in range(V.shape[1]):
        if fi - last < 5 or hi[fi] < floor:
            continue
        if flux_mid[fi] > thr_mid and flux_mid[fi] > flux_hi[fi] * 0.9:
            drums[fi] = 2
            last = fi
        elif flux_hi[fi] > thr_hi:
            drums[fi] = 1
            last = fi
    return drums
