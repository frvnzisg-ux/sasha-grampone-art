#!/usr/bin/env python3
"""Audio for the Stone Match reels.

    python3 make_audio.py            # (re)generate assets/audio/bed.wav

The music bed and every sound effect are synthesised here from scratch
(sine tones and filtered noise), so there is no third-party recording and
nothing to license. `mix()` is called by render.py: it loads whatever file
the episode's "music" points at, sets it to about -18 LUFS, lays the sound
effects on the timeline and writes a 48 kHz stereo WAV.
"""
import os, re, subprocess, sys
import numpy as np
from scipy.signal import butter, sosfilt, sosfiltfilt

SR = 48000
ROOT = os.path.dirname(os.path.abspath(__file__))


def band(x, lo, hi, order=2):
    if lo and hi:
        sos = butter(order, [lo, hi], "bandpass", fs=SR, output="sos")
    elif hi:
        sos = butter(order, hi, "lowpass", fs=SR, output="sos")
    else:
        sos = butter(order, lo, "highpass", fs=SR, output="sos")
    return sosfilt(sos, x)


def note(freq, dur, vel=1.0):
    """Soft electric-piano style note."""
    t = np.arange(int(dur * SR)) / SR
    env = np.minimum(t / 0.012, 1) * np.exp(-t / 1.7)
    tine = 0.35 * np.exp(-t / 0.09) * np.sin(2 * np.pi * freq * 4 * t)
    y = np.sin(2 * np.pi * freq * t + tine) + 0.30 * np.sin(2 * np.pi * 2 * freq * t) * np.exp(-t / 0.8)
    return y * env * vel


def hz(n):  # MIDI note number -> Hz
    return 440.0 * 2 ** ((n - 69) / 12)


def make_bed(path, dur=11.5):
    rng = np.random.default_rng(11)
    n = int(dur * SR)
    L, R = np.zeros(n + SR * 4), np.zeros(n + SR * 4)
    # Fmaj9 - Em7 - Dm9 - Cmaj7, one chord per quarter of the clip
    chords = [(41, [57, 60, 64, 67]), (40, [55, 59, 62, 66]), (38, [53, 57, 60, 64]), (36, [52, 55, 59, 62])]
    step = dur / len(chords)
    for i, (root, tones) in enumerate(chords):
        t0 = i * step
        for j, m in enumerate(tones):                      # gently rolled chord
            y = note(hz(m), 3.4, 0.20)
            s = int((t0 + 0.035 * j) * SR)
            pan = 0.35 + 0.1 * j
            L[s:s + len(y)] += y * (1 - pan)
            R[s:s + len(y)] += y * pan
        for k, m in enumerate([tones[1] + 12, tones[3], tones[2] + 12]):   # sparse answering notes
            y = note(hz(m), 2.2, 0.085)
            s = int((t0 + step * (0.42 + 0.19 * k) + rng.uniform(-0.012, 0.012)) * SR)
            pan = [0.3, 0.7, 0.5][k]
            L[s:s + len(y)] += y * (1 - pan)
            R[s:s + len(y)] += y * pan
        tt = np.arange(int((step + 0.6) * SR)) / SR             # bass + pad
        e = np.minimum(tt / 0.5, 1) * np.minimum((tt[-1] - tt) / 0.6, 1)
        bass = 0.16 * np.sin(2 * np.pi * hz(root) * tt) * e
        s = int(t0 * SR)
        L[s:s + len(tt)] += bass
        R[s:s + len(tt)] += bass
        for m in tones[:3]:
            L[s:s + len(tt)] += 0.022 * np.sin(2 * np.pi * hz(m) * 0.997 * tt) * e
            R[s:s + len(tt)] += 0.022 * np.sin(2 * np.pi * hz(m) * 1.003 * tt) * e
    x = np.stack([L[:n], R[:n]], 1)
    x = np.stack([band(x[:, 0], 0, 3800), band(x[:, 1], 0, 3800)], 1)   # warm, lo-fi top end
    hiss = band(rng.normal(0, 1, n), 800, 6000) * 0.0025                # a breath of tape hiss
    x += hiss[:, None]
    x /= np.abs(x).max() * 1.6
    write_wav(path, x)


def write_wav(path, x):
    import wave
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def read_audio(path, dur):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True)
    if p.returncode:
        sys.exit(f"could not read music file {path}: {p.stderr.decode()[:200]}")
    x = np.frombuffer(p.stdout, "<f4").reshape(-1, 2).astype(np.float64)
    n = int(dur * SR)
    if len(x) < n:
        x = np.tile(x, (n // max(1, len(x)) + 1, 1))
    return x[:n].copy()


def lufs(path):
    p = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", p.stderr)
    return float(m[-1]) if m else None


def place(mix, y, t, gain=1.0, pan=0.5):
    s = int(t * SR)
    if s >= len(mix) or s < 0:
        return
    y = y[:len(mix) - s] * gain
    mix[s:s + len(y), 0] += y * (1 - pan) * 2 ** 0.5
    mix[s:s + len(y), 1] += y * pan * 2 ** 0.5


def sfx_tape(rng):
    n = int(0.16 * SR)
    t = np.arange(n) / SR
    rip = band(rng.normal(0, 1, n), 1400, 5200) * np.exp(-t / 0.022)
    thump = np.sin(2 * np.pi * 95 * t) * np.exp(-t / 0.045)
    y = 0.6 * rip + 0.9 * thump
    return y / np.abs(y).max()


def sfx_scratch(rng, env):
    """Pencil on paper: band-limited noise shaped by a stroke envelope (per-sample)."""
    n = len(env)
    t = np.arange(n) / SR
    strokes = 0.55 + 0.45 * np.abs(np.sin(2 * np.pi * 3.7 * t + 1.5 * np.sin(2 * np.pi * 0.9 * t)))
    y = band(rng.normal(0, 1, n), 1900, 6800) * env * strokes
    return y / (np.abs(y).max() + 1e-9)


def sfx_whoosh(rng, dur=0.7):
    n = int(dur * SR)
    t = np.arange(n) / SR
    env = np.sin(np.pi * t / dur) ** 2
    lo = band(rng.normal(0, 1, n), 350, 1400)
    hi = band(rng.normal(0, 1, n), 1400, 4200)
    k = t / dur
    y = (lo * (1 - k) + hi * k) * env
    return y / np.abs(y).max()


def sfx_chime(dur=1.6):
    t = np.arange(int(dur * SR)) / SR
    y = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t / d)
            for f, a, d in [(1046.5, 1.0, 0.55), (1568.0, 0.5, 0.42), (2093.0, 0.28, 0.3), (3136.0, 0.1, 0.18)])
    y *= np.minimum(t / 0.004, 1)
    return y / np.abs(y).max()


def sfx_ting(dur=0.35):
    t = np.arange(int(dur * SR)) / SR
    y = (np.sin(2 * np.pi * 2637 * t) + 0.5 * np.sin(2 * np.pi * 3951 * t)) * np.exp(-t / 0.07)
    return y / np.abs(y).max()


def db(x):
    return 10 ** (x / 20)


def mix(music_path, out_wav, dur, ev):
    rng = np.random.default_rng(3)
    n = int(dur * SR)
    if not os.path.exists(music_path):
        make_bed(music_path, dur)
    bed = read_audio(music_path, dur)
    tmp = out_wav + ".bed.wav"
    write_wav(tmp, bed / max(1e-9, np.abs(bed).max()) * 0.5)
    cur = lufs(tmp)
    os.remove(tmp)
    bed = bed / max(1e-9, np.abs(bed).max()) * 0.5
    if cur is not None:
        bed *= db(-18.0 - cur)

    out = bed.copy()
    for t in ev.get("tape", []):
        place(out, sfx_tape(rng), t, db(-17))
    # pencil while the sketch draws, following how much is being drawn
    act = np.asarray(ev["activity"], float)
    env = np.interp(np.arange(n) / SR, np.arange(len(act)) / ev["fps"], act)
    sos = butter(2, 12, "lowpass", fs=SR, output="sos")
    env = np.clip(sosfiltfilt(sos, np.sqrt(env)), 0, None)
    out += (sfx_scratch(rng, env) * db(-25))[:, None]
    # softer scratch under the handwriting
    for (a, b) in ev.get("writing", []):
        e = np.zeros(n)
        s, f = int(a * SR), int(min(b, dur) * SR)
        e[s:f] = np.sin(np.pi * np.linspace(0, 1, f - s)) ** 0.5
        out += (sfx_scratch(rng, e) * db(-31))[:, None]
    for i, t in enumerate(ev.get("fills", [])):
        place(out, sfx_whoosh(rng, 0.75), t, db(-25), pan=[0.5, 0.4, 0.6][i % 3])
    if "hardware" in ev:
        place(out, sfx_ting(), ev["hardware"], db(-30), pan=0.6)
    if "settle" in ev:
        place(out, sfx_whoosh(rng, 0.5), ev["settle"], db(-29))
    if "chime" in ev:
        place(out, sfx_chime(), ev["chime"], db(-19))

    t = np.arange(n) / SR
    fade = np.minimum(t / 0.3, 1) * np.minimum((dur - t) / 0.5, 1)
    out *= np.clip(fade, 0, 1)[:, None]
    peak = np.abs(out).max()
    if peak > db(-1.0):
        out *= db(-1.0) / peak
    write_wav(out_wav, out)
    return cur


if __name__ == "__main__":
    p = os.path.join(ROOT, "assets/audio/bed.wav")
    make_bed(p)
    print("wrote", p, "loudness", lufs(p), "LUFS")
