"""Compile sounds/*.wav into the firmware (src/generated/clips.cpp).

Runs automatically before every build (extra_scripts in platformio.ini), and
only rewrites the output when a WAV has changed. Also runs on its own:

    python3 tools/embed_sounds.py

Each file becomes a sound named after it: sounds/rain.wav -> `set sound rain`.
Names are lowercase letters, digits, '_' and '-'. The WAV can be any sample
rate, channel count and PCM bit depth (8/16/24/32-bit integer or 32-bit
float). Each one is:

  - mixed down to mono
  - resampled to the firmware's 16 kHz (windowed-sinc, so high-rate files don't
    alias -- but anything above 8 kHz is lost, so very bright sounds dull a bit)
  - looped with a short crossfade, so the loop point doesn't click
  - normalized so its peak is full scale; `volume` then sets the level

Flash cost is 32 KB per second of audio. Pure standard library.
"""

import hashlib
import math
import os
import re
import struct
import sys

SAMPLE_RATE = 16000      # must match AUDIO_SAMPLE_RATE in config.h
LOOP_CROSSFADE_S = 0.02
RESERVED_NAMES = {"sine", "square"}
NAME_RE = re.compile(r"^[a-z0-9_-]{1,31}$")


# WAV reading ##################################################################

def read_wav(path):
    """Return (sample_rate, [mono samples as floats in -1..1])."""
    with open(path, "rb") as f:
        data = f.read()
    if data[0:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("not a WAV file")

    fmt = None
    pcm = None
    pos = 12
    while pos + 8 <= len(data):
        cid, size = struct.unpack_from("<4sI", data, pos)
        body = data[pos + 8:pos + 8 + size]
        if cid == b"fmt ":
            fmt = struct.unpack_from("<HHIIHH", body, 0)
            if fmt[0] == 0xFFFE and len(body) >= 26:  # WAVE_FORMAT_EXTENSIBLE
                fmt = (struct.unpack_from("<H", body, 24)[0],) + fmt[1:]
        elif cid == b"data":
            pcm = body
        pos += 8 + size + (size & 1)
    if fmt is None or pcm is None:
        raise ValueError("missing fmt or data chunk")

    tag, channels, rate, _, block, bits = fmt
    width = bits // 8
    if tag == 1 and bits in (8, 16, 24, 32):
        if bits == 8:
            vals = [(b - 128) / 128.0 for b in pcm]
        elif bits == 16:
            n = len(pcm) // 2
            vals = [v / 32768.0 for v in struct.unpack("<%dh" % n, pcm[:n * 2])]
        elif bits == 24:
            vals = [int.from_bytes(pcm[i:i + 3], "little", signed=True) / 8388608.0
                    for i in range(0, len(pcm) - 2, 3)]
        else:
            n = len(pcm) // 4
            vals = [v / 2147483648.0 for v in struct.unpack("<%di" % n, pcm[:n * 4])]
    elif tag == 3 and bits == 32:
        n = len(pcm) // 4
        vals = list(struct.unpack("<%df" % n, pcm[:n * 4]))
    else:
        raise ValueError(f"unsupported format (tag {tag}, {bits}-bit); use PCM or float")

    if block != channels * width:
        raise ValueError("odd block alignment")
    frames = len(vals) // channels
    if channels > 1:
        vals = [sum(vals[i * channels:(i + 1) * channels]) / channels for i in range(frames)]
    return rate, vals


# Processing ###################################################################

def resample(x, src, dst):
    """Windowed-sinc resampling (Blackman window, 16 zero crossings). The
    cutoff sits just below the lower of the two Nyquist frequencies."""
    if src == dst:
        return x
    ratio = src / dst                 # input samples per output sample
    fc = min(1.0, dst / src) * 0.94   # cutoff, as a fraction of input Nyquist
    zeros = 16
    half = zeros / fc                 # kernel half-width, input samples

    # Kernel table, 256 points per input sample, linearly interpolated
    res = 256
    size = int(half * res) + 2
    table = []
    for i in range(size):
        t = i / res
        if t >= half:
            table.append(0.0)
            continue
        s = fc if t == 0 else math.sin(math.pi * fc * t) / (math.pi * t)
        w = 0.42 + 0.5 * math.cos(math.pi * t / half) + 0.08 * math.cos(2 * math.pi * t / half)
        table.append(s * w)

    n_in = len(x)
    n_out = int(n_in / ratio)
    out = [0.0] * n_out
    reach = int(half) + 1
    for n in range(n_out):
        t = n * ratio
        c = int(t)
        acc = 0.0
        for k in range(c - reach, c + reach + 1):
            d = abs(t - k) * res
            i = int(d)
            if i + 1 >= size:
                continue
            h = table[i] + (table[i + 1] - table[i]) * (d - i)
            acc += x[k % n_in] * h    # wrap: the clip loops
        out[n] = acc
    return out


def loop_crossfade(x, n):
    """Blend the last n samples into the first n and drop them, so the end runs
    straight into the start. Equal-power, which suits uncorrelated material
    (noise, ambience)."""
    if len(x) < 4 * n:
        return x
    y = x[:len(x) - n]
    tail = x[len(x) - n:]
    for i in range(n):
        u = (i + 0.5) / n
        y[i] = x[i] * math.sin(0.5 * math.pi * u) + tail[i] * math.cos(0.5 * math.pi * u)
    return y


def to_int16(x):
    peak = max((abs(v) for v in x), default=0.0)
    g = 32767.0 / peak if peak > 0 else 0.0
    return [max(-32767, min(32767, int(round(v * g)))) for v in x]


# Output #######################################################################

HEADER = """\
// Generated by tools/embed_sounds.py from sounds/*.wav -- do not edit.
// Rebuilt automatically when a WAV changes.
// inputs: {digest}

#include "../Sounds.h"

"""


def generate(project_dir):
    sound_dir = os.path.join(project_dir, "sounds")
    out_path = os.path.join(project_dir, "src", "generated", "clips.cpp")

    files = sorted(f for f in os.listdir(sound_dir) if f.lower().endswith(".wav")) \
        if os.path.isdir(sound_dir) else []

    digest = hashlib.sha256()
    digest.update(f"v1 {SAMPLE_RATE} {LOOP_CROSSFADE_S}".encode())
    for f in files:
        digest.update(f.encode())
        with open(os.path.join(sound_dir, f), "rb") as fh:
            digest.update(fh.read())
    digest = digest.hexdigest()[:16]

    if os.path.exists(out_path):
        with open(out_path) as fh:
            if f"// inputs: {digest}" in fh.read(400):
                return

    clips = []
    for f in files:
        name = os.path.splitext(f)[0].lower()
        if not NAME_RE.match(name) or name in RESERVED_NAMES:
            raise SystemExit(f"embed_sounds: bad sound name '{name}' ({f}). Use a-z, 0-9, "
                             f"'_' or '-', and not sine/square.")
        try:
            rate, x = read_wav(os.path.join(sound_dir, f))
        except ValueError as e:
            raise SystemExit(f"embed_sounds: {f}: {e}")
        x = resample(x, rate, SAMPLE_RATE)
        x = loop_crossfade(x, int(LOOP_CROSSFADE_S * SAMPLE_RATE))
        if not x:
            raise SystemExit(f"embed_sounds: {f} is empty")
        clips.append((name, to_int16(x)))
        print(f"embed_sounds: {name}: {len(x) / SAMPLE_RATE:.1f} s, {len(x) * 2 // 1024} KB")

    parts = [HEADER.format(digest=digest), "namespace {\n\n"]
    for i, (name, pcm) in enumerate(clips):
        parts.append(f"// {name}\nconst int16_t CLIP_{i}[] = {{\n")
        for j in range(0, len(pcm), 16):
            parts.append(",".join(str(v) for v in pcm[j:j + 16]) + ",\n")
        parts.append("};\n\n")
    parts.append("}  // namespace\n\n")
    parts.append("const Sounds::Clip Sounds::CLIPS[] = {\n")
    for i, (name, pcm) in enumerate(clips):
        parts.append(f'  {{"{name}", CLIP_{i}, {len(pcm)}}},\n')
    if not clips:
        parts.append('  {"", nullptr, 0},\n')
    parts.append("};\n")
    parts.append(f"const size_t Sounds::NUM_CLIPS = {len(clips)};\n")

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as fh:
        fh.write("".join(parts))


try:
    Import("env")  # noqa: F821 -- defined when run by PlatformIO
    generate(env.subst("$PROJECT_DIR"))  # noqa: F821
except NameError:
    if __name__ == "__main__":
        generate(os.path.dirname(os.path.dirname(os.path.abspath(sys.argv[0]))))
