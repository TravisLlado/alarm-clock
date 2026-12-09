#!/usr/bin/env python3
"""Synthesize the built-in nature sounds.

    python3 tools/make_sounds.py

Only sounds/forest.wav is compiled into the firmware. The standalone brook
and birds clips go in sounds/extra/, which embed_sounds.py doesn't read; move
one up into sounds/ to build it in too.

Every sound here is generated from scratch (no samples), so there's nothing to
license. Each clip is built to loop seamlessly: noise is filtered circularly,
slow swells complete a whole number of cycles per clip, and bird songs never
straddle the loop point.

Output is 16 kHz mono 16-bit, the format the firmware plays. The results are
deterministic (fixed seeds), so re-running reproduces the same files. Change a
SEED to get a different take.

Pure standard library -- no numpy needed. Takes a few seconds.
"""

import array
import math
import os
import random
import wave

SR = 16000
TWO_PI = 2.0 * math.pi
OUT_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sounds"))
EXTRA_DIR = os.path.join(OUT_DIR, "extra")  # kept, but not built in

# Level of the birds against the water in the forest mix
FOREST_WATER = 0.45
FOREST_BIRDS = 0.4

# Keep bird songs this far from the end of a clip, so the firmware's loop
# crossfade (see embed_sounds.py) only ever blends background
LOOP_MARGIN_S = 0.05


# Filters ######################################################################
#
# All filters run over the buffer twice, keeping their state, and keep the
# second pass. The second pass starts with the state the end of the clip left
# behind, so the output is (to within rounding) a circular filtering of the
# input and loops without a seam.

def biquad(x, b0, b1, b2, a1, a2):
    y = [0.0] * len(x)
    x1 = x2 = y1 = y2 = 0.0
    for _ in range(2):
        for i, v in enumerate(x):
            o = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            x2, x1, y2, y1 = x1, v, y1, o
            y[i] = o
    return y


def bandpass(x, freq, q):
    w = TWO_PI * freq / SR
    alpha = math.sin(w) / (2.0 * q)
    a0 = 1.0 + alpha
    return biquad(x, alpha / a0, 0.0, -alpha / a0, -2.0 * math.cos(w) / a0, (1.0 - alpha) / a0)


def lowpass(x, freq, q=0.707):
    w = TWO_PI * freq / SR
    alpha = math.sin(w) / (2.0 * q)
    c = math.cos(w)
    a0 = 1.0 + alpha
    return biquad(x, (1 - c) / 2 / a0, (1 - c) / a0, (1 - c) / 2 / a0, -2.0 * c / a0, (1.0 - alpha) / a0)


def highpass(x, freq, q=0.707):
    w = TWO_PI * freq / SR
    alpha = math.sin(w) / (2.0 * q)
    c = math.cos(w)
    a0 = 1.0 + alpha
    return biquad(x, (1 + c) / 2 / a0, -(1 + c) / a0, (1 + c) / 2 / a0, -2.0 * c / a0, (1.0 - alpha) / a0)


def reverb(x, wet):
    """Small Schroeder reverb (damped combs into an allpass), circular."""
    n = len(x)
    combs = [0.0] * n
    for delay_ms, g in ((29.7, 0.78), (37.1, 0.75), (41.1, 0.72), (43.7, 0.70)):
        d = int(delay_ms * SR / 1000)
        y = [0.0] * n
        lp = 0.0
        for _ in range(2):
            for i in range(n):
                lp = 0.6 * y[i - d] + 0.4 * lp  # i - d < 0 wraps to the end
                y[i] = x[i] + g * lp
        for i in range(n):
            combs[i] += y[i]
    d = int(5.0 * SR / 1000)
    g = 0.7
    y = [0.0] * n
    for _ in range(2):
        for i in range(n):
            y[i] = -g * combs[i] + combs[i - d] + g * y[i - d]
    return [a + wet * 0.25 * b for a, b in zip(x, y)]


# Helpers ######################################################################

def noise(n, rng):
    return [rng.gauss(0.0, 1.0) for _ in range(n)]


def swell(n, rng, depths):
    """Slow loudness changes. Each component completes a whole number of
    cycles over the clip, so the envelope loops."""
    parts = [(cycles, depth, rng.uniform(0, TWO_PI)) for cycles, depth in depths]
    return [1.0 + sum(d * math.sin(TWO_PI * c * i / n + p) for c, d, p in parts)
            for i in range(n)]


def rms(x):
    return math.sqrt(sum(v * v for v in x) / len(x))


def peak_normalize(x, level=0.95):
    p = max(abs(v) for v in x)
    return [v * level / p for v in x]


def loud_normalize(x, target_rms):
    """Bring a dense sound up to target_rms, rounding off the peaks with a soft
    clipper instead of letting them set the level."""
    g = target_rms / rms(x)
    return peak_normalize([math.tanh(v * g) for v in x])


def write_wav(name, x, out_dir=OUT_DIR):
    path = os.path.join(out_dir, name + ".wav")
    pcm = array.array("h", (max(-32767, min(32767, int(round(v * 32767)))) for v in x))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(f"  {path}  {len(x) / SR:.1f} s")


# Babbling brook ###############################################################
#
# Running water is a broadband rush plus a dense scatter of tiny bubbles. Each
# bubble rings as a decaying sine whose pitch rises as it nears the surface
# (van den Doel's bubble model): smaller bubbles are higher, quicker and
# quieter. Bubble density follows the swell, so the babble comes in bursts.

def brook(dur, seed):
    rng = random.Random(seed)
    n = int(dur * SR)

    env = swell(n, rng, ((1, 0.18), (3, 0.12), (7, 0.08)))
    rush = bandpass(noise(n, rng), 1100, 0.6)
    hiss = highpass(noise(n, rng), 3500)
    rumble = lowpass(noise(n, rng), 220)
    out = [e * (0.30 * r + 0.04 * h) + 0.12 * u
           for e, r, h, u in zip(env, rush, hiss, rumble)]

    bubbles = int(dur * 260)
    placed = 0
    while placed < bubbles:
        start = rng.randrange(n)
        # Thin out bubbles where the swell is low
        if rng.random() > (env[start] - 0.6) / 0.8:
            continue
        placed += 1
        f0 = math.exp(rng.uniform(math.log(300), math.log(3000)))
        decay = 0.043 * f0 + 0.0014 * f0 ** 1.5        # 1/s
        rise = 0.1 * decay                               # pitch rise rate
        amp = 0.18 * (f0 / 1000.0) ** -0.6 * rng.lognormvariate(0.0, 0.6)
        length = int(min(5.0 / decay, 0.12) * SR)
        phase = 0.0
        for j in range(length):
            t = j / SR
            phase += TWO_PI * f0 * (1.0 + rise * t) / SR
            out[(start + j) % n] += amp * math.exp(-decay * t) * math.sin(phase)

    return loud_normalize(out, 0.30)


# Birds ########################################################################
#
# A few birds, each with its own song, singing at different distances. All the
# songs are made up from simple pieces: frequency sweeps (chirps), fast pulse
# trains (trills) and steady whistled notes.

def syllable(dur, f_from, f_to, curve=1.0, attack=0.6):
    """One sweep from f_from to f_to (exponential in pitch). `curve` > 1
    lingers near f_from; `attack` < 1 puts the loudest part early."""
    m = max(2, int(dur * SR))
    f, a = [], []
    for i in range(m):
        u = i / (m - 1)
        f.append(f_from * (f_to / f_from) ** (u ** curve))
        a.append(math.sin(math.pi * u ** attack) ** 2)
    return f, a


def note(dur, freq, glide=0.98, vibrato=0.012, rate=7.0):
    """A steady whistled note with a slight glide and vibrato."""
    m = int(dur * SR)
    edge = int(0.02 * SR)
    f, a = [], []
    for i in range(m):
        u = i / (m - 1)
        f.append(freq * glide ** u * (1.0 + vibrato * math.sin(TWO_PI * rate * i / SR)))
        e = min(1.0, i / edge, (m - 1 - i) / edge)
        a.append(math.sin(0.5 * math.pi * e) ** 2)
    return f, a


def song_chirps(rng):
    """3-6 quick falling chirps"""
    hi = rng.uniform(5000, 6300)
    lo = hi * rng.uniform(0.45, 0.6)
    dur = rng.uniform(0.035, 0.06)
    gap = rng.uniform(0.07, 0.12)
    out, t = [], 0.0
    for k in range(rng.randint(3, 6)):
        d = dur * rng.uniform(0.9, 1.1)
        out.append((t, *syllable(d, hi * (1 - 0.03 * k), lo, 0.7), 1.0 - 0.08 * k))
        t += d + gap
    return out


def song_trill(rng):
    """A fast run of short pulses, swelling then fading, drifting down"""
    dur = rng.uniform(0.7, 1.3)
    rate = rng.uniform(16, 24)
    fc = rng.uniform(3600, 4800)
    count = int(dur * rate)
    out = []
    for k in range(count):
        u = k / (count - 1)
        f0 = fc * (1.0 - 0.1 * u)
        level = 0.35 + 0.65 * math.sin(math.pi * u) ** 0.5
        out.append((k / rate, *syllable(0.7 / rate, f0 * 1.08, f0 * 0.92, 1.0, 0.8), level))
    return out


def song_whistle(rng):
    """Two or three clear, falling notes"""
    freq = rng.uniform(2700, 3400)
    out, t = [], 0.0
    for _ in range(rng.choice((2, 2, 3))):
        d = rng.uniform(0.18, 0.32)
        out.append((t, *note(d, freq), 0.8))
        t += d + rng.uniform(0.05, 0.1)
        freq *= rng.uniform(0.78, 0.88)
    return out


def song_warble(rng):
    """A rambling string of short syllables wandering in pitch"""
    base = rng.uniform(2400, 3600)
    out, t = [], 0.0
    for _ in range(rng.randint(7, 12)):
        fa = min(6000, max(1800, base * math.exp(rng.gauss(0, 0.2))))
        fb = min(6000, max(1800, fa * math.exp(rng.gauss(0, 0.25))))
        d = rng.uniform(0.05, 0.12)
        out.append((t, *syllable(d, fa, fb, rng.uniform(0.6, 1.6), rng.uniform(0.4, 1.0)),
                    rng.uniform(0.6, 1.0)))
        t += d + rng.uniform(0.01, 0.04)
    return out


def render_song(song, gain):
    """Song (list of (start s, freqs, amps, level)) to samples. Adds a little
    second harmonic below Nyquist, so it isn't a pure sine."""
    length = max(int(t * SR) + len(f) for t, f, _, _ in song)
    out = [0.0] * length
    for t, f, a, level in song:
        start = int(t * SR)
        phase = 0.0
        for i, (fi, ai) in enumerate(zip(f, a)):
            phase += TWO_PI * fi / SR
            v = math.sin(phase)
            if fi < 3700:
                v += 0.15 * math.sin(2.0 * phase)
            out[start + i] += gain * level * ai * v
    return out


def birds(dur, seed):
    rng = random.Random(seed)
    n = int(dur * SR)
    out = [0.0] * n

    # Each bird has one song of its own (with two takes, so repeats aren't
    # identical) and a distance (gain)
    kinds = [song_chirps, song_trill, song_whistle, song_warble]
    rng.shuffle(kinds)
    flock = []
    for kind, gain in zip(kinds, (1.0, 0.7, 0.5, 0.35)):
        seed_ = rng.randrange(1 << 30)
        takes = [render_song(kind(random.Random(seed_ + k)), gain) for k in range(2)]
        flock.append(takes)

    margin = int(LOOP_MARGIN_S * SR)
    t = int(rng.uniform(0.2, 0.5) * SR)
    last = None
    while True:
        bird = rng.choice([b for b in range(len(flock)) if b != last])
        clip = rng.choice(flock[bird])
        if t + len(clip) > n - margin:
            break
        for i, v in enumerate(clip):
            out[t + i] += v
        last = bird
        # Next song: sometimes overlapping this one (a different bird), often
        # after a pause
        t += int(len(clip) * rng.uniform(0.3, 1.0) + rng.uniform(0.25, 1.4) * SR)

    # A faint breeze, so the gaps aren't dead silent
    breeze = lowpass(noise(n, rng), 600)
    env = swell(n, rng, ((1, 0.4), (2, 0.25)))
    out = [v + 0.004 * e * b for v, e, b in zip(out, env, breeze)]
    return peak_normalize(reverb(out, 0.35))


# Main #########################################################################

def main():
    os.makedirs(EXTRA_DIR, exist_ok=True)
    print("Writing:")
    write_wav("brook", brook(8.0, seed=1), EXTRA_DIR)
    write_wav("birds", birds(12.0, seed=7), EXTRA_DIR)
    water = brook(12.0, seed=2)
    song = birds(12.0, seed=11)
    write_wav("forest", peak_normalize([FOREST_WATER * w + FOREST_BIRDS * s
                                        for w, s in zip(water, song)]))


if __name__ == "__main__":
    main()
