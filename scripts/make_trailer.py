"""cuts notes/trailer (from record_trailer.py) into the finished trailer: notes/trailer/forgeai_trailer.mp4.

what happens here, all from the recorded events, nothing hand-placed:
- the browser floats as a rounded window over a dark backdrop, and a virtual camera eases in on whatever the event
  log says is happening (an element's box, a full-bleed title card, or back out to the whole window)
- speed ramps: typing, the unattended build and the agent's thinking time are sped up, everything else is real time
- 60 fps render, so camera moves stay smooth even where the page itself updates slower
- sound is synthesised in numpy (no samples, no licences): whooshes sized to each camera move, key ticks while
  typing, clicks, a pop when an answer lands, a chime when the build finishes, risers and impacts on title cards,
  and a quiet pulse underneath. pass --music track.mp3 to use your own bed instead (it is ducked and faded), or
  --no-bed for effects only.

    python scripts/make_trailer.py [--music track.mp3 | --no-bed] [--fps 60]
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import random
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
T = ROOT / "notes" / "trailer"
FF = imageio_ffmpeg.get_ffmpeg_exe()
OW, OH = 1920, 1080
WIN = 0.84                    # window width as a share of the frame when the camera is pulled back
RADIUS = 18
SR = 48000
BG = (13, 13, 12)


# ---------------------------------------------------------------- easing

def bezier(x1, y1, x2, y2):
    def f(t):
        if t <= 0:
            return 0.0
        if t >= 1:
            return 1.0
        u = t
        for _ in range(8):                          # newton on x(u) = t
            x = 3 * (1 - u) ** 2 * u * x1 + 3 * (1 - u) * u ** 2 * x2 + u ** 3 - t
            dx = 3 * (1 - u) ** 2 * x1 + 6 * (1 - u) * u * (x2 - x1) + 3 * u ** 2 * (1 - x2)
            if abs(dx) < 1e-6:
                break
            u = min(1.0, max(0.0, u - x / dx))
        return 3 * (1 - u) ** 2 * u * y1 + 3 * (1 - u) * u ** 2 * y2 + u ** 3
    return f


EASE = bezier(0.45, 0.0, 0.12, 1.0)             # quick departure, long soft landing


# ---------------------------------------------------------------- time

class Clock:
    """piecewise speed ramps: maps raw (recording) time to output time and back."""

    def __init__(self, start: float, end: float, speeds: list[tuple[float, float]]):
        pts = [(start, 1.0)] + [(t, v) for t, v in speeds if start < t < end]
        self.raw, self.out, self.v = [], [], []
        o = 0.0
        for i, (t, v) in enumerate(pts):
            self.raw.append(t)
            self.out.append(o)
            self.v.append(v)
            nxt = pts[i + 1][0] if i + 1 < len(pts) else end
            o += (nxt - t) / v
        self.duration = o

    def to_out(self, r: float) -> float:
        i = max(0, bisect.bisect_right(self.raw, r) - 1)
        return self.out[i] + (r - self.raw[i]) / self.v[i]

    def to_raw(self, o: float) -> float:
        i = max(0, bisect.bisect_right(self.out, o) - 1)
        return self.raw[i] + (o - self.out[i]) * self.v[i]


# ---------------------------------------------------------------- camera

class Camera:
    def __init__(self, vw: int, vh: int, keys: list[tuple[float, float, float, object]]):
        self.ww = OW * WIN
        self.wh = self.ww * vh / vw
        self.x0, self.y0 = (OW - self.ww) / 2, (OH - self.wh) / 2
        self.s0 = self.ww / vw
        self.full = (1 / WIN) * 1.012
        self.moves: list[tuple[float, float, tuple, tuple]] = []     # (start, duration, from, to)
        state = (OW / 2, OH / 2, 1.0)
        for t, x, y, z in keys:
            target = self.target(x, y, z)
            frm = self.at(t) if self.moves else state
            dur = 0.7 if z == "full" else 0.95
            self.moves.append((t, dur, frm, target))

    def target(self, x, y, z):
        if z == "full":
            return (OW / 2, OH / 2, self.full)
        if z <= 1.0:
            return (OW / 2, OH / 2, 1.0)
        Z = z / WIN
        cx, cy = self.x0 + x * self.s0, self.y0 + y * self.s0
        # keep the window covering the frame once it is big enough to (no backdrop peeking in at the edges)
        hx, hy = OW / (2 * Z), OH / (2 * Z)
        cx = min(max(cx, self.x0 + hx), self.x0 + self.ww - hx)
        cy = min(max(cy, self.y0 + hy), self.y0 + self.wh - hy)
        return (cx, cy, Z)

    def at(self, t: float):
        if not self.moves or t < self.moves[0][0]:
            return (OW / 2, OH / 2, 1.0)
        i = bisect.bisect_right([m[0] for m in self.moves], t) - 1
        s, d, a, b = self.moves[i]
        p = EASE(min(1.0, (t - s) / d))
        z = math.exp(math.log(a[2]) + (math.log(b[2]) - math.log(a[2])) * p)
        return (a[0] + (b[0] - a[0]) * p, a[1] + (b[1] - a[1]) * p, z)

    def rect(self, t: float):
        cx, cy, Z = self.at(t)
        x0 = (self.x0 - cx) * Z + OW / 2
        y0 = (self.y0 - cy) * Z + OH / 2
        return x0, y0, self.ww * Z, self.wh * Z, Z


# ---------------------------------------------------------------- picture

def backdrop() -> Image.Image:
    y, x = np.mgrid[0:OH, 0:OW].astype(np.float32)
    img = np.zeros((OH, OW, 3), np.float32) + np.array(BG, np.float32)
    def glow(cx, cy, r, col, a):
        d = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / r
        w = np.exp(-d * d) * a
        return w[..., None] * (np.array(col, np.float32) - img)
    img += glow(OW * 0.18, OH * 1.05, OW * 0.55, (255, 106, 43), 0.16)
    img += glow(OW * 0.92, OH * -0.1, OW * 0.5, (120, 130, 150), 0.08)
    img += (noise(OH * OW).reshape(OH, OW) * 3.8)[..., None]     # grain, kills banding
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


@lru_cache(maxsize=1)
def shadow_unit():
    w, h, pad = 480, int(480 * 9 / 16), 120
    im = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
    ImageDraw.Draw(im).rounded_rectangle((pad, pad + 16, pad + w, pad + h + 16), radius=14, fill=150)
    return im.filter(ImageFilter.GaussianBlur(38)), w, pad


class Frames:
    def __init__(self):
        idx = json.loads((T / "frames.json").read_text(encoding="utf-8"))
        self.ts = [a for a, _ in idx]
        self.ns = [b for _, b in idx]
        self._n, self._img = None, None

    def at(self, t: float) -> Image.Image:
        i = max(0, bisect.bisect_right(self.ts, t) - 1)
        n = self.ns[i]
        if n != self._n:
            self._n, self._img = n, Image.open(T / "frames" / f"{n:05d}.jpg").convert("RGB")
        return self._img


def compose(bg: Image.Image, src: Image.Image, r) -> Image.Image:
    x0, y0, w, h, Z = r
    out = bg.copy()
    covers = x0 <= -2 and y0 <= -2 and x0 + w >= OW + 2 and y0 + h >= OH + 2
    if not covers:                                       # soft shadow under the floating window
        sh, uw, pad = shadow_unit()
        k = w / uw
        if k < 3.2:
            big = sh.resize((max(1, int(sh.width * k)), max(1, int(sh.height * k))), Image.BILINEAR)
            out.paste((0, 0, 0), (int(x0 - pad * k), int(y0 - pad * k)), big)
    vx0, vy0 = max(0, x0), max(0, y0)
    vx1, vy1 = min(OW, x0 + w), min(OH, y0 + h)
    if vx1 - vx0 < 2 or vy1 - vy0 < 2:
        return out
    sw, shh = src.size
    box = ((vx0 - x0) / w * sw, (vy0 - y0) / h * shh, (vx1 - x0) / w * sw, (vy1 - y0) / h * shh)
    size = (int(round(vx1)) - int(round(vx0)), int(round(vy1)) - int(round(vy0)))
    tile = src.resize(size, Image.BICUBIC, box=box, reducing_gap=2.0)
    if covers:
        out.paste(tile, (int(round(vx0)), int(round(vy0))))
        return out
    m = Image.new("L", size, 0)
    rad = RADIUS * Z
    ImageDraw.Draw(m).rounded_rectangle((x0 - int(round(vx0)), y0 - int(round(vy0)),
                                         x0 + w - int(round(vx0)) - 1, y0 + h - int(round(vy0)) - 1), radius=rad, fill=255)
    out.paste(tile, (int(round(vx0)), int(round(vy0))), m)
    return out


# ---------------------------------------------------------------- sound

PR = random.Random(11)        # scalar jitter
_SEED = [0]


def noise(n: int) -> np.ndarray:
    """white noise in [-1, 1] from a pcg-style integer hash (numpy.random's dlls are blocked on some windows
    machines by smart app control, and a fixed hash keeps every render identical anyway)."""
    _SEED[0] += 1
    with np.errstate(over="ignore"):
        s = np.arange(n, dtype=np.uint32) * np.uint32(747796405) + np.uint32((2891336453 + _SEED[0] * 1013904223) & 0xFFFFFFFF)
        w = ((s >> ((s >> np.uint32(28)) + np.uint32(4))) ^ s) * np.uint32(277803737)
        w = (w >> np.uint32(22)) ^ w
    return (w.astype(np.float64) / 2147483647.5 - 1.0).astype(np.float32)


def env(n, a, r, curve=3.0):
    t = np.arange(n) / SR
    e = np.minimum(1.0, t / max(a, 1e-4)) * np.exp(-np.maximum(0, t - a) * curve / max(r, 1e-4))
    return e.astype(np.float32)


def band(x, lo, hi):
    """zero-phase band-pass by fft mask (soft edges). fine for short one-shots and the bed."""
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    m = 1 / (1 + (lo / np.maximum(f, 1)) ** 4) if lo else 1.0
    m = m * (1 / (1 + (f / hi) ** 4) if hi else 1.0)
    return np.fft.irfft(X * m, len(x)).astype(np.float32)


def sweep_noise(dur, f0, f1, q=1.6):
    """noise through a band-pass whose centre glides f0 -> f1 (short overlapping fft blocks)."""
    n = int(dur * SR)
    x = noise(n + 2048)
    out = np.zeros_like(x)
    blk, hop = 2048, 512
    win = np.hanning(blk).astype(np.float32)
    f = np.fft.rfftfreq(blk, 1 / SR)
    lf = np.log(np.maximum(f, 1))
    for s in range(0, n, hop):
        p = min(1.0, s / max(n, 1))
        fc = math.exp(math.log(f0) + (math.log(f1) - math.log(f0)) * p)
        m = np.exp(-((lf - math.log(fc)) ** 2) * q)
        seg = np.fft.irfft(np.fft.rfft(x[s:s + blk] * win) * m, blk)
        out[s:s + blk] += seg.astype(np.float32)
    return out[:n] / (np.abs(out[:n]).max() + 1e-9)


def whoosh(dur, rising=True, size=1.0):
    n = int(dur * SR)
    lo, hi = (220, 2600) if rising else (2600, 220)
    x = sweep_noise(dur, lo, hi)
    t = np.linspace(0, 1, n, dtype=np.float32)
    peak = 0.62 if rising else 0.4                    # swell, then fall away (zoom-outs peak earlier)
    shape = np.where(t < peak, (t / peak) ** 2, np.exp(-(t - peak) * 7))
    return x * shape * 0.5 * size


def click(level=0.55):
    n = int(0.05 * SR)
    a = band(noise(n), 1800, 9000) * env(n, 0.0005, 0.012, 4)
    b = np.sin(2 * np.pi * 2300 * np.arange(n) / SR).astype(np.float32) * env(n, 0.0003, 0.006, 4) * 0.4
    return (a / (np.abs(a).max() + 1e-9) + b) * level


def key_tick(level=0.16):
    n = int(0.03 * SR)
    lo = PR.uniform(1400, 2600)
    x = band(noise(n), lo, lo * 3.5) * env(n, 0.0004, 0.008, 5)
    return x / (np.abs(x).max() + 1e-9) * level * PR.uniform(0.6, 1.0)


def tone(f, dur, level, a=0.004, r=0.25, glide=1.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    fr = f * (glide ** (t / dur))
    ph = 2 * np.pi * np.cumsum(fr) / SR
    return (np.sin(ph) * env(n, a, r)).astype(np.float32) * level


def mixdown(*clips):
    out = np.zeros(max(len(c) for c in clips), np.float32)
    for c in clips:
        out[:len(c)] += c
    return out


def pop():
    return mixdown(tone(880, 0.18, 0.22, r=0.06, glide=1.35), tone(1320, 0.12, 0.08, r=0.04))


def chime():
    return mixdown(tone(1046.5, 1.2, 0.18, r=0.5), np.pad(tone(1568, 1.0, 0.14, r=0.45), (int(0.09 * SR), 0)))


def impact(level=0.9, tail=0.9):
    n = int(tail * SR)
    t = np.arange(n) / SR
    f = 38 + 90 * np.exp(-t * 18)                          # pitch-dropping sub thump
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR).astype(np.float32) * env(n, 0.002, tail * 0.6, 4)
    hit = band(noise(n), 120, 4000) * env(n, 0.001, 0.12, 5)
    hit /= np.abs(hit).max() + 1e-9
    return (sub * 0.9 + hit * 0.25) * level


def riser(dur=0.55):
    x = sweep_noise(dur, 400, 6000, q=1.2)
    t = np.linspace(0, 1, len(x), dtype=np.float32)
    return x * t ** 2.4 * 0.32


def bed(total: float, beat_from: float, beat_to: float, bpm=112):
    n = int(total * SR)
    t = np.arange(n) / SR
    pad = np.zeros(n, np.float32)
    for f, a in [(55.0, 0.5), (110.0, 0.25), (164.8, 0.18), (196.0, 0.14), (246.9, 0.1), (329.6, 0.06)]:
        pad += (np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 1.003 * t + 1.0)).astype(np.float32) * a
    pad *= (0.75 + 0.25 * np.sin(2 * np.pi * t / 7.0)).astype(np.float32)
    pad = band(pad, 40, 900) * 0.16
    beat = 60 / bpm
    kick = impact(0.55, 0.32)
    hat = band(noise(int(0.03 * SR)), 7000, None)
    hat = hat / (np.abs(hat).max() + 1e-9) * env(len(hat), 0.0005, 0.012, 5) * 0.06
    drums = np.zeros(n, np.float32)
    duck = np.ones(n, np.float32)
    k = beat_from
    while k < beat_to:
        i = int(k * SR)
        seg = kick[: max(0, min(len(kick), n - i))]
        drums[i:i + len(seg)] += seg
        dk = 1 - 0.55 * np.exp(-np.arange(int(beat * SR)) / SR * 9)
        duck[i:i + len(dk)] = dk[: max(0, min(len(dk), n - i))]
        j = int((k + beat / 2) * SR)
        if j + len(hat) < n:
            drums[j:j + len(hat)] += hat
        k += beat
    fade = np.clip(t / 1.5, 0, 1) * np.clip((total - t) / 1.2, 0, 1)
    return ((pad * duck + drums) * fade).astype(np.float32)


def place(buf, clip, at):
    i = int(at * SR)
    if i >= len(buf) or len(clip) == 0:
        return
    if i < 0:
        clip, i = clip[-i:], 0
    j = min(len(buf), i + len(clip))
    buf[i:j] += clip[: j - i]


def soundtrack(clock: Clock, events: list[dict], cam_moves, total: float, music: Path | None, use_bed: bool) -> np.ndarray:
    fx = np.zeros(int((total + 1.5) * SR), np.float32)
    cards = [clock.to_out(e["t"]) for e in events if e["kind"] == "card"]
    for s, d, a, b in cam_moves:                      # whoosh per camera move, sized by how far it travels
        dz = abs(math.log(b[2]) - math.log(a[2]))
        dp = math.hypot(b[0] - a[0], b[1] - a[1]) / OW
        size = min(1.0, dz * 1.4 + dp * 1.2)
        if size < 0.12 or any(abs(s - c) < 0.25 for c in cards):
            continue
        place(fx, whoosh(d * 0.95, rising=b[2] >= a[2], size=0.35 + 0.65 * size), s - 0.06)
    for e in events:
        o = clock.to_out(e["t"])
        k = e["kind"]
        if k == "click":
            place(fx, click(), o)
        elif k == "pop":
            place(fx, pop(), o)
        elif k == "done":
            place(fx, chime(), o)
        elif k == "card":
            place(fx, riser(), o - 0.5)
            place(fx, impact(0.85 if e is not events[-1] else 1.0), o)
        elif k == "end":
            place(fx, impact(1.0, 1.6), o - 3.0)
    starts = [e for e in events if e["kind"] == "type_start"]
    ends = [e for e in events if e["kind"] == "type_end"]
    for s, e in zip(starts, ends):
        a, b = clock.to_out(s["t"]), clock.to_out(e["t"])
        t = a
        while t < b:
            place(fx, key_tick(), t)
            t += PR.uniform(0.045, 0.085)
    if music:
        raw = subprocess.run([FF, "-i", str(music), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                             capture_output=True).stdout
        m = np.frombuffer(raw, np.float32)[: len(fx)]
        m = np.pad(m, (0, len(fx) - len(m)))
        tt = np.arange(len(fx)) / SR
        m = m / (np.abs(m).max() + 1e-9) * 0.45 * np.clip(tt / 1.0, 0, 1) * np.clip((total - tt) / 2.0, 0, 1)
        under = m
    elif use_bed:                                     # pulse runs from the first card to the sign-off
        under = bed(total, cards[0] + 0.5 if cards else 0.5, cards[-1] - 0.2 if cards else total)
        under = np.pad(under, (0, len(fx) - len(under)))
    else:
        under = np.zeros_like(fx)
    mix = fx + under
    mix = np.tanh(mix * 1.1) / np.tanh(1.1)
    mix = mix / (np.abs(mix).max() + 1e-9) * 0.89
    return mix[: int(total * SR)]


def write_wav(path: Path, mono: np.ndarray):
    st = np.repeat((np.clip(mono, -1, 1) * 32767).astype(np.int16)[:, None], 2, axis=1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(st.tobytes())


# ---------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--music", type=Path)
    ap.add_argument("--no-bed", action="store_true")
    ap.add_argument("--preview", type=float, default=0, help="render only the first n seconds")
    a = ap.parse_args()

    meta = json.loads((T / "events.json").read_text(encoding="utf-8"))
    vw, vh = meta["viewport"]
    events = meta["events"]
    start = next(e["t"] for e in events if e["kind"] == "start")
    end = next(e["t"] for e in events if e["kind"] == "end")
    clock = Clock(start, end, [(e["t"], e["v"]) for e in events if e["kind"] == "speed"])
    keys = [(clock.to_out(e["t"]), e["x"], e["y"], e["z"]) for e in events if e["kind"] == "cam"]
    cam = Camera(vw, vh, keys)
    total = clock.duration if not a.preview else min(a.preview, clock.duration)

    frames = Frames()
    bg = backdrop()
    silent = T / "_video.mp4"
    n = int(total * a.fps)
    w = imageio_ffmpeg.write_frames(str(silent), (OW, OH), fps=a.fps, codec="libx264", macro_block_size=8,
                                    output_params=["-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p"])
    w.send(None)
    for i in range(n):
        o = i / a.fps
        img = compose(bg, frames.at(clock.to_raw(o)), cam.rect(o))
        w.send(img.tobytes())
        if i % (a.fps * 5) == 0:
            print(f"  {o:5.1f}s / {total:.1f}s", flush=True)
    w.close()

    wav = T / "_audio.wav"
    write_wav(wav, soundtrack(clock, events, cam.moves, total, a.music, not a.no_bed))
    out = T / "forgeai_trailer.mp4"
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", str(silent), "-i", str(wav), "-c:v", "copy",
                    "-af", "loudnorm=I=-15:TP=-1.5:LRA=11,alimiter=limit=0.84:level=false", "-ar", str(SR),
                    "-c:a", "aac", "-b:a", "192k",
                    "-shortest", "-movflags", "+faststart", str(out)], check=True)
    print(f"wrote {out} ({out.stat().st_size // 1024} kb, {total:.1f}s, {len(keys)} camera moves)")


if __name__ == "__main__":
    main()
