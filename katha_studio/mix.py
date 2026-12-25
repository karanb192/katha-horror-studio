"""Safe mixing: loudness-normalised dialogue, ducked beds and effects, peak limiting.

The voice always wins. Every line is first brought within a few dB of the
others, so a whisper or a quiet export cannot sink under the effects. Beds
(drone, heartbeat, wind, static) sit well under the dialogue and duck further
whenever someone speaks; one-shots duck a little less so a stinger still
lands. A lookahead limiter guarantees headroom.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy import ndimage, signal

from . import sfx
from .audio import SR, save_wav
from .util import write_json

DIALOGUE_LUFS = -16.0
TARGET_LUFS = -14.0
CEILING = 0.89  # about -1 dBFS

# Level of each effect relative to the dialogue's own loudness, in dB.
BED_LEVEL_DB = {"drone": -17.0, "heartbeat": -13.0, "wind": -20.0, "radio_static": -22.0}
SHOT_LEVEL_DB = {"creak": -9.0, "breath_fog": -9.0, "heavy_hit": -3.5, "knock": -6.0}
BED_DUCK_DB = -9.0
SHOT_DUCK_DB = -5.0

# Per-line level matching: a line may sit this far from the median line, and
# no line is pushed further than the boost or cut limit to get there.
LINE_WINDOW_DB = 6.0
LINE_MAX_BOOST_DB = 18.0
LINE_MAX_CUT_DB = 12.0


def db_to_gain(db: float) -> float:
    return float(10 ** (db / 20.0))


def _k_weight(x: np.ndarray, sr: int) -> np.ndarray:
    """ITU-R BS.1770 K-weighting: high shelf then a 38 Hz high-pass."""
    f0, g, q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    k = np.tan(np.pi * f0 / sr)
    vh = 10 ** (g / 20.0)
    vb = vh ** 0.4996667741545416
    a0 = 1.0 + k / q + k * k
    b = np.array([(vh + vb * k / q + k * k) / a0, 2.0 * (k * k - vh) / a0,
                  (vh - vb * k / q + k * k) / a0])
    a = np.array([1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0])
    y = signal.lfilter(b, a, x)
    f0, q = 38.13547087602444, 0.5003270373238773
    k = np.tan(np.pi * f0 / sr)
    a0 = 1.0 + k / q + k * k
    a = np.array([1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0])
    return signal.lfilter(np.array([1.0, -2.0, 1.0]), a, y)


def loudness(x: np.ndarray, sr: int = SR) -> float:
    """Integrated loudness in LUFS (gated, mono), following BS.1770."""
    x = np.asarray(x, np.float64)
    block, hop = int(0.4 * sr), int(0.1 * sr)
    if len(x) < block:
        ms = float(np.mean(_k_weight(x, sr) ** 2)) if len(x) else 0.0
        return -0.691 + 10 * np.log10(ms) if ms > 0 else -120.0
    y2 = _k_weight(x, sr) ** 2
    csum = np.concatenate(([0.0], np.cumsum(y2)))
    starts = np.arange(0, len(x) - block + 1, hop)
    ms = (csum[starts + block] - csum[starts]) / block
    lk = -0.691 + 10 * np.log10(np.maximum(ms, 1e-12))
    keep = ms[lk > -70.0]
    if keep.size == 0:
        return -120.0
    rel = -0.691 + 10 * np.log10(np.mean(keep)) - 10.0
    keep = ms[(lk > -70.0) & (lk > rel)]
    if keep.size == 0:
        return -120.0
    return float(-0.691 + 10 * np.log10(np.mean(keep)))


def normalize_loudness(x: np.ndarray, target: float, sr: int = SR,
                       max_gain_db: float = 30.0) -> tuple[np.ndarray, float]:
    """Scale to a target LUFS. Returns (samples, applied gain in dB)."""
    current = loudness(x, sr)
    if current <= -100:
        return np.asarray(x, np.float32), 0.0
    gain_db = float(np.clip(target - current, -max_gain_db, max_gain_db))
    return (np.asarray(x, np.float32) * db_to_gain(gain_db)).astype(np.float32), gain_db


def _line_slices(lines, total: int, sr: int) -> list[slice]:
    return [slice(max(0, int(line["start"] * sr)), min(total, int(line["end"] * sr)))
            for line in lines or []]


def line_levels(voice: np.ndarray, lines: list[dict], sr: int = SR) -> list[float | None]:
    """Speech level of each timeline line in dB (RMS of its voiced part), None if silent."""
    out: list[float | None] = []
    for span in _line_slices(lines, len(voice), sr):
        seg = np.asarray(voice[span], np.float64)
        if seg.size < int(0.03 * sr):
            out.append(None)
            continue
        power = ndimage.uniform_filter1d(seg ** 2, int(0.03 * sr), mode="constant")
        loud = power[power > power.max() * 0.01] if power.max() > 0 else power[:0]
        out.append(float(10 * np.log10(loud.mean())) if loud.size and loud.mean() > 1e-12
                   else None)
    return out


def match_line_levels(voice: np.ndarray, lines: list[dict], sr: int = SR
                      ) -> tuple[np.ndarray, list[float], list[int]]:
    """Pull every line to within LINE_WINDOW_DB of the median line level.

    Returns (samples, gain in dB per line, indices of lines still too quiet).
    Characters keep their dynamics inside the window; only outliers move, and
    never by more than the boost or cut limit.
    """
    voice = np.asarray(voice, np.float32)
    levels = line_levels(voice, lines, sr)
    known = [level for level in levels if level is not None]
    gains = [0.0] * len(levels)
    quiet: list[int] = []
    if len(known) < 2:
        return voice, gains, quiet
    median = float(np.median(known))
    curve = np.zeros(len(voice), np.float32)
    for i, (level, span) in enumerate(zip(levels, _line_slices(lines, len(voice), sr))):
        if level is None:
            quiet.append(lines[i]["index"])
            continue
        if level < median - LINE_WINDOW_DB:
            gains[i] = float(min(LINE_MAX_BOOST_DB, median - LINE_WINDOW_DB - level))
            if level + gains[i] < median - LINE_WINDOW_DB - 1.0:
                quiet.append(lines[i]["index"])
        elif level > median + LINE_WINDOW_DB:
            gains[i] = -float(min(LINE_MAX_CUT_DB, level - median - LINE_WINDOW_DB))
        curve[span] = gains[i]
    if not any(gains):
        return voice, gains, quiet
    curve = ndimage.uniform_filter1d(curve, int(0.03 * sr))
    return (voice * 10 ** (curve / 20.0)).astype(np.float32), gains, quiet


def speech_envelope(voice: np.ndarray, sr: int = SR, lines: list[dict] | None = None
                    ) -> np.ndarray:
    """0..1 'someone is speaking' control signal with fast attack, slow release.

    The level detector alone misses a line that is much quieter than the rest,
    so timeline `lines` count as speech for their whole span as well.
    """
    win = int(0.03 * sr)
    power = ndimage.uniform_filter1d(np.asarray(voice, np.float64) ** 2, win, mode="constant")
    rms = np.sqrt(np.maximum(power, 0.0))
    ref = np.percentile(rms[rms > 1e-5], 90) if np.any(rms > 1e-5) else 1.0
    active = (rms > ref * 0.06).astype(np.float32)
    for span in _line_slices(lines, len(active), sr):
        active[span] = 1.0
    # Hold through short gaps between words, then smooth both edges.
    held = ndimage.maximum_filter1d(active, int(0.28 * sr))
    return ndimage.uniform_filter1d(held, int(0.12 * sr)).astype(np.float32)


def duck(track: np.ndarray, envelope: np.ndarray, depth_db: float) -> np.ndarray:
    """Lower `track` by up to depth_db where the envelope says speech is present."""
    n = min(len(track), len(envelope))
    gain = 10 ** ((depth_db * envelope[:n]) / 20.0)
    out = np.asarray(track, np.float32).copy()
    out[:n] *= gain
    return out


def limit(x: np.ndarray, ceiling: float = CEILING, sr: int = SR,
          lookahead_ms: float = 5.0) -> np.ndarray:
    """Lookahead peak limiter. The output never exceeds `ceiling`."""
    x = np.asarray(x, np.float32)
    if x.size == 0:
        return x
    w = max(3, int(lookahead_ms * 0.001 * sr) | 1)
    peak = ndimage.maximum_filter1d(np.abs(x), w)
    need = np.minimum(1.0, ceiling / np.maximum(peak, 1e-9))
    # A slow release keeps the gain from pumping; min then mean never overshoots.
    release = max(w, int(0.06 * sr) | 1)
    gain = ndimage.uniform_filter1d(ndimage.minimum_filter1d(need, release), release)
    return np.clip(x * np.minimum(gain, need), -ceiling, ceiling).astype(np.float32)


def _place(dst: np.ndarray, clip: np.ndarray, at_s: float, gain: float, sr: int) -> None:
    i = int(round(at_s * sr))
    if i >= len(dst) or i + len(clip) <= 0:
        return
    a = max(0, i)
    b = min(len(dst), i + len(clip))
    dst[a:b] += clip[a - i:b - i] * gain


def _bed_ranges(cues: list[dict], name: str) -> list[tuple[float, float]]:
    """Merge adjacent scenes that use a bed into continuous spans."""
    spans = sorted((c["scene_start"], c["scene_end"]) for c in cues if c["name"] == name)
    merged: list[list[float]] = []
    for a, b in spans:
        if merged and a <= merged[-1][1] + 0.05:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def build_effects(timeline: dict, sr: int = SR) -> tuple[np.ndarray, np.ndarray]:
    """Render (beds, one_shots) tracks at unit reference level from the cue list."""
    total = int(round(timeline["duration"] * sr))
    beds = np.zeros(total, np.float32)
    shots = np.zeros(total, np.float32)
    cues = timeline.get("sfx_cues", [])
    for k, name in enumerate(sfx.BEDS):
        for a, b in _bed_ranges(cues, name):
            start = max(0.0, a - 0.3)
            span = min(timeline["duration"], b + 0.6) - start
            if span <= 0.2:
                continue
            clip = sfx.generate(name, duration=span, seed=11 + k)
            _place(beds, clip, start, db_to_gain(BED_LEVEL_DB[name]), sr)
    for k, cue in enumerate(c for c in cues if c["name"] in sfx.ONE_SHOTS):
        params = {"count": cue["count"]} if cue["name"] == "knock" and "count" in cue else {}
        clip = sfx.generate(cue["name"], seed=101 + k, **params)
        at = cue["time"] - (0.16 if cue["name"] == "heavy_hit" else 0.0)
        gain = db_to_gain(SHOT_LEVEL_DB[cue["name"]] + cue.get("gain_db", 0.0))
        _place(shots, clip, max(0.0, at), gain, sr)
    return beds, shots


def mix_story(voice: np.ndarray, timeline: dict, sr: int = SR) -> tuple[np.ndarray, dict]:
    """Full soundtrack for a timeline. Returns (mono mix, report)."""
    total = int(round(timeline["duration"] * sr))
    lines = timeline.get("lines", [])
    dialogue = np.zeros(total, np.float32)
    dialogue[:min(total, len(voice))] = voice[:total]
    dialogue, line_gains, quiet_lines = match_line_levels(dialogue, lines, sr)
    dialogue, voice_gain_db = normalize_loudness(dialogue, DIALOGUE_LUFS, sr)
    # Tame stray peaks so normalising a quiet take cannot clip on its own.
    dialogue = limit(dialogue, CEILING, sr)
    envelope = speech_envelope(dialogue, sr, lines)
    beds, shots = build_effects(timeline, sr)
    ref = db_to_gain(DIALOGUE_LUFS + 14.0)
    beds_d = duck(beds * ref, envelope, BED_DUCK_DB)
    shots_d = duck(shots * ref, envelope, SHOT_DUCK_DB)
    effects = beds_d + shots_d
    mixed = dialogue + effects
    current = loudness(mixed, sr)
    if current > -100:
        mixed = mixed * db_to_gain(float(np.clip(TARGET_LUFS - current, -12.0, 6.0)))
    final = limit(mixed, CEILING, sr)
    fade = int(0.35 * sr)
    if len(final) > fade * 2:
        final[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32) ** 2
    speaking = envelope > 0.6
    balance = []
    for line, gain, span in zip(lines, line_gains, _line_slices(lines, total, sr)):
        mask = np.zeros(total, bool)
        mask[span] = True
        balance.append({"index": line["index"], "gain_db": round(gain, 2),
                        "voice_over_effects_db": round(_ratio_db(dialogue, effects, mask), 2)})
    worst = min(balance, key=lambda row: row["voice_over_effects_db"], default=None)
    report = {
        "duration": round(len(final) / sr, 3),
        "peak": round(float(np.max(np.abs(final))), 4),
        "peak_dbfs": round(20 * np.log10(float(np.max(np.abs(final))) + 1e-9), 2),
        "ceiling": CEILING,
        "loudness_lufs": round(loudness(final, sr), 2),
        "dialogue_gain_db": round(voice_gain_db, 2),
        "speech_seconds": round(float(np.mean(speaking)) * len(final) / sr, 2),
        "voice_over_effects_db": round(_ratio_db(dialogue, effects, speaking), 2),
        "worst_line": worst["index"] if worst else None,
        "worst_line_voice_over_effects_db": worst["voice_over_effects_db"] if worst else None,
        "line_balance": balance,
        "quiet_lines": quiet_lines,
        "clipped_samples": int(np.sum(np.abs(final) >= 0.999)),
        "source_clipped_samples": int((timeline.get("voice") or {})
                                      .get("source_clipped_samples", 0)),
        "sfx_cues": len(timeline.get("sfx_cues", [])),
    }
    return final, report


def _ratio_db(a: np.ndarray, b: np.ndarray, mask: np.ndarray) -> float:
    if not np.any(mask):
        return 0.0
    ra = float(np.sqrt(np.mean(a[mask] ** 2)) + 1e-9)
    rb = float(np.sqrt(np.mean(b[mask] ** 2)) + 1e-9)
    return float(20 * np.log10(ra / rb))


def render_mix(project_dir, voice: np.ndarray, timeline: dict, sr: int = SR) -> dict:
    """Write `audio/mix.wav` and `mix_report.json` for a project."""
    project_dir = Path(project_dir)
    final, report = mix_story(voice, timeline, sr)
    save_wav(project_dir / "audio" / "mix.wav", final, sr)
    write_json(project_dir / "mix_report.json", report)
    return report
