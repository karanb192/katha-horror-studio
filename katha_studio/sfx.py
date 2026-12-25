"""Procedural horror sound design in pure numpy/scipy. No samples, no downloads.

Every generator returns mono float32 at `SR`, peak-normalised to about 0.9, and
is deterministic for a given seed so renders are reproducible.
"""

from __future__ import annotations

import numpy as np
from scipy import signal

SR = 44100

BEDS = ("drone", "heartbeat", "wind", "radio_static")
ONE_SHOTS = ("creak", "breath_fog", "heavy_hit", "knock")
SFX_NAMES = BEDS + ONE_SHOTS

DESCRIPTIONS = {
    "drone": "dark sub drone bed under the whole scene",
    "heartbeat": "slow tension heartbeat that speeds up across its span",
    "wind": "low night wind bed for exteriors",
    "radio_static": "thin radio hiss and crackle bed",
    "creak": "wooden door or frame creak",
    "breath_fog": "breath on glass, a soft airy hiss",
    "heavy_hit": "cinematic twist stinger: sub drop plus impact",
    "knock": "knuckles on wood from behind the glass",
}


def _rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def _norm(x: np.ndarray, peak: float = 0.9) -> np.ndarray:
    m = float(np.max(np.abs(x))) if x.size else 0.0
    return (x * (peak / m)).astype(np.float32) if m > 1e-9 else x.astype(np.float32)


def _fade(x: np.ndarray, fade_in: float, fade_out: float) -> np.ndarray:
    n = len(x)
    a = min(n // 2, int(fade_in * SR))
    b = min(n // 2, int(fade_out * SR))
    env = np.ones(n, np.float32)
    if a > 0:
        env[:a] = np.sin(np.linspace(0, np.pi / 2, a)) ** 2
    if b > 0:
        env[n - b:] = np.cos(np.linspace(0, np.pi / 2, b)) ** 2
    return x * env


def _lowpass(x: np.ndarray, hz: float, order: int = 2) -> np.ndarray:
    sos = signal.butter(order, min(hz, SR * 0.45), "lowpass", fs=SR, output="sos")
    return signal.sosfilt(sos, x)


def _highpass(x: np.ndarray, hz: float, order: int = 2) -> np.ndarray:
    sos = signal.butter(order, hz, "highpass", fs=SR, output="sos")
    return signal.sosfilt(sos, x)


def _bandpass(x: np.ndarray, lo: float, hi: float, order: int = 2) -> np.ndarray:
    sos = signal.butter(order, [lo, min(hi, SR * 0.45)], "bandpass", fs=SR, output="sos")
    return signal.sosfilt(sos, x)


def _slow_noise(n: int, rate_hz: float, rs: np.random.Generator) -> np.ndarray:
    """Smooth random control signal in roughly -1..1."""
    points = max(4, int(n / SR * rate_hz) + 4)
    knots = rs.standard_normal(points)
    return np.interp(np.linspace(0, points - 1, n), np.arange(points), knots).astype(np.float32)


def drone(duration: float, seed: int = 1) -> np.ndarray:
    """Dark atmospheric sub drone: detuned low partials, slow beating, dusty air."""
    rs = _rng(seed)
    n = max(1, int(duration * SR))
    t = np.arange(n, dtype=np.float32) / SR
    out = np.zeros(n, np.float32)
    for freq, gain in ((41.2, 1.0), (41.9, 0.8), (61.7, 0.55), (82.9, 0.4), (123.1, 0.16),
                       (55.4, 0.5)):
        wobble = 1.0 + 0.004 * _slow_noise(n, 0.3, rs)
        phase = 2 * np.pi * np.cumsum(freq * wobble) / SR + rs.uniform(0, 2 * np.pi)
        swell = 0.75 + 0.25 * np.sin(2 * np.pi * rs.uniform(0.04, 0.11) * t
                                     + rs.uniform(0, 6.28))
        out += gain * swell * np.sin(phase)
    air = _bandpass(rs.standard_normal(n).astype(np.float32), 180, 900)
    out += 0.05 * air * (0.6 + 0.4 * _slow_noise(n, 0.4, rs))
    out = np.tanh(out * 0.55)
    return _norm(_fade(out, min(1.5, duration / 4), min(2.0, duration / 4)))


def _thump(freq: float, length: float, drop: float = 0.5) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n, dtype=np.float32) / SR
    f = freq * (drop + (1 - drop) * np.exp(-t / (length * 0.25)))
    phase = 2 * np.pi * np.cumsum(f) / SR
    return (np.sin(phase) * np.exp(-t / (length * 0.3))).astype(np.float32)


def heartbeat(duration: float, bpm_start: float = 58.0, bpm_end: float = 96.0,
              seed: int = 2) -> np.ndarray:
    """Slow lub-dub that accelerates across its span to build tension."""
    n = max(1, int(duration * SR))
    out = np.zeros(n + SR, np.float32)
    lub, dub = _thump(62, 0.22), _thump(74, 0.17) * 0.7
    t = 0.15
    while t < duration:
        bpm = bpm_start + (bpm_end - bpm_start) * (t / max(duration, 1e-6))
        for offset, hit in ((0.0, lub), (0.26 * 60.0 / bpm + 0.05, dub)):
            i = int((t + offset) * SR)
            if i < n:
                out[i:i + len(hit)] += hit[:max(0, len(out) - i)]
        t += 60.0 / bpm
    out = _lowpass(out[:n], 180)
    return _norm(_fade(out, 0.3, 0.6))


def wind(duration: float, seed: int = 3) -> np.ndarray:
    rs = _rng(seed)
    n = max(1, int(duration * SR))
    noise = rs.standard_normal(n).astype(np.float32)
    low = _bandpass(noise, 120, 520)
    high = _bandpass(noise, 600, 1500)
    gust = 0.55 + 0.45 * _slow_noise(n, 0.25, rs)
    whistle = 0.5 + 0.5 * _slow_noise(n, 0.5, rs)
    out = low * gust + 0.35 * high * gust * whistle
    return _norm(_fade(out, min(1.2, duration / 4), min(1.5, duration / 4)))


def radio_static(duration: float, seed: int = 4) -> np.ndarray:
    rs = _rng(seed)
    n = max(1, int(duration * SR))
    hiss = _bandpass(rs.standard_normal(n).astype(np.float32), 900, 5200)
    crackle = np.zeros(n, np.float32)
    for i in rs.integers(0, n, size=max(1, int(duration * 9))):
        length = int(rs.uniform(0.002, 0.012) * SR)
        crackle[i:i + length] += rs.standard_normal(len(crackle[i:i + length])) * rs.uniform(
            0.5, 1.5)
    hum = 0.12 * np.sin(2 * np.pi * 60 * np.arange(n, dtype=np.float32) / SR)
    out = hiss * (0.7 + 0.3 * _slow_noise(n, 2.0, rs)) + _highpass(crackle, 1500) + hum
    return _norm(_fade(out, 0.15, 0.3))


def creak(duration: float = 1.6, seed: int = 5) -> np.ndarray:
    """Wood creak: stick-slip pulse train with a wandering pitch through a woody body."""
    rs = _rng(seed)
    n = int(duration * SR)
    t = np.arange(n, dtype=np.float32) / SR
    rate = 38 + 70 * (t / duration) ** 1.4 + 14 * _slow_noise(n, 6, rs)
    phase = np.cumsum(np.maximum(rate, 8)) / SR
    pulses = (np.diff(np.floor(phase), prepend=0) > 0).astype(np.float32)
    pulses *= 0.6 + 0.4 * rs.random(n).astype(np.float32)
    body = np.zeros(n, np.float32)
    for freq, q, gain in ((410, 9, 1.0), (930, 12, 0.7), (1650, 14, 0.45), (2600, 10, 0.2)):
        b, a = signal.iirpeak(freq, q, fs=SR)
        body += gain * signal.lfilter(b, a, pulses)
    env = np.sin(np.pi * np.clip(t / duration, 0, 1)) ** 0.7
    env *= 0.6 + 0.4 * (_slow_noise(n, 5, rs) > -0.2)
    return _norm(_fade(body * env, 0.03, 0.2))


def breath_fog(duration: float = 2.2, seed: int = 6) -> np.ndarray:
    """A slow exhale against cold glass: shaped band noise with a soft formant."""
    rs = _rng(seed)
    n = int(duration * SR)
    t = np.arange(n, dtype=np.float32) / SR
    noise = rs.standard_normal(n).astype(np.float32)
    breath = _bandpass(noise, 700, 3200) + 0.45 * _bandpass(noise, 1900, 6500)
    b, a = signal.iirpeak(1250, 2.2, fs=SR)
    breath = breath + 0.8 * signal.lfilter(b, a, noise)
    x = t / duration
    env = np.where(x < 0.3, (x / 0.3) ** 1.5, np.exp(-(x - 0.3) / 0.33))
    flutter = 1.0 + 0.12 * np.sin(2 * np.pi * 7 * t) * (x > 0.3)
    return _norm(_fade(breath * env * flutter, 0.05, 0.3))


def heavy_hit(duration: float = 2.6, seed: int = 7) -> np.ndarray:
    """Twist stinger: reverse-swell air, a dropping sub boom, a metallic impact tail."""
    rs = _rng(seed)
    n = int(duration * SR)
    t = np.arange(n, dtype=np.float32) / SR
    pre = int(0.16 * SR)
    out = np.zeros(n, np.float32)
    swell = _bandpass(rs.standard_normal(pre).astype(np.float32), 300, 4000)
    out[:pre] += 0.35 * swell * np.linspace(0, 1, pre) ** 3
    tb = t[pre:] - t[pre]
    f = 34 + 95 * np.exp(-tb / 0.07)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tb / 0.75)
    out[pre:] += 1.0 * boom
    crack = rs.standard_normal(len(tb)).astype(np.float32) * np.exp(-tb / 0.045)
    out[pre:] += 0.55 * _lowpass(crack, 3200)
    for freq, decay, gain in ((187, 1.1, 0.16), (263, 0.9, 0.12), (411, 0.7, 0.08),
                              (97, 1.4, 0.22)):
        out[pre:] += gain * np.sin(2 * np.pi * freq * tb + rs.uniform(0, 6.28)) * np.exp(
            -tb / decay)
    rumble = _lowpass(rs.standard_normal(len(tb)).astype(np.float32), 110)
    out[pre:] += 0.5 * rumble * np.exp(-tb / 0.9)
    return _norm(_fade(np.tanh(out * 1.3), 0.0, 0.5))


KNOCK_GAP = 0.34
KNOCK_LEN = 0.3


def knock_span(count: int = 3, gap: float = KNOCK_GAP) -> float:
    """Seconds from the first knock's onset until the last one has died away."""
    return gap * (max(1, int(count)) - 1) + KNOCK_LEN


def knock(count: int = 3, gap: float = KNOCK_GAP, seed: int = 8) -> np.ndarray:
    """Dull knuckle knocks on wood, as if from the other side of a mirror."""
    rs = _rng(seed)
    count = max(1, min(int(count), 8))
    one_len = KNOCK_LEN
    n = int((gap * (count - 1) + one_len + 0.3) * SR)
    out = np.zeros(n, np.float32)
    for k in range(count):
        m = int(one_len * SR)
        t = np.arange(m, dtype=np.float32) / SR
        hit = np.zeros(m, np.float32)
        for freq, decay, gain in ((118, 0.07, 1.0), (236, 0.045, 0.6), (392, 0.03, 0.35),
                                  (640, 0.02, 0.18)):
            hit += gain * np.sin(2 * np.pi * freq * (1 + rs.uniform(-0.03, 0.03)) * t) * np.exp(
                -t / decay)
        click = rs.standard_normal(m).astype(np.float32) * np.exp(-t / 0.004)
        hit += 0.35 * _lowpass(click, 2400)
        start = int((k * gap + rs.uniform(-0.015, 0.015) + 0.02) * SR)
        out[start:start + m] += hit * (0.85 + 0.15 * rs.random())
    return _norm(_lowpass(out, 1800))


def generate(name: str, duration: float | None = None, seed: int | None = None,
             **params) -> np.ndarray:
    """Dispatch by cue name. Beds need a duration; one-shots have natural lengths."""
    if name not in SFX_NAMES:
        raise KeyError(f"unknown sfx {name!r}; choose from {', '.join(SFX_NAMES)}")
    kwargs = dict(params)
    if seed is not None:
        kwargs["seed"] = seed
    if name == "knock":
        return knock(int(kwargs.pop("count", 3)), **kwargs)
    fn = {"drone": drone, "heartbeat": heartbeat, "wind": wind, "radio_static": radio_static,
          "creak": creak, "breath_fog": breath_fog, "heavy_hit": heavy_hit}[name]
    if duration is not None:
        kwargs["duration"] = float(duration)
    elif name in BEDS:
        kwargs["duration"] = 8.0
    return fn(**kwargs)
