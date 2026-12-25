"""Audio ingestion, silence measurement, script alignment and voice effects.

Three ways in:

* one voiceover file (WAV/MP3 from any TTS or a real recording),
* a folder of numbered per-line clips (`01.wav`, `02.mp3`, ...),
* the built-in offline fallback narration, so the pipeline runs with no keys.

All of them end in the same place: a dialogue track plus `timeline.json` with
real timestamps for every line and scene.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from scipy import ndimage, signal

from . import script as script_mod
from . import sfx as sfx_mod
from .util import StudioError, ffprobe, require_tool, run, write_json

SR = 44100
TIMELINE_SCHEMA = "katha.timeline/2"
AUDIO_EXTS = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".aiff", ".aif")

LEAD_IN = 0.45
TAIL = 1.1
DEFAULT_GAP = 0.42
SCENE_GAP = 0.2
AFTER_LINE_DELAY = 0.12   # an `after_line` cue starts this long after the speech ends

# Limits sized for shorts: a whole voiceover, and one per-line clip.
MAX_TAKE_S = 600.0
MAX_CLIP_S = 120.0
MIN_LEVEL = 0.003         # about -50 dBFS RMS; below this a file holds no usable voice
MIN_VOICED_S = 0.08
MIN_LINE_S = 0.05
VOICE_PEAK = 0.98         # the dialogue track is scaled under this before 16-bit export


# --- file io ----------------------------------------------------------------

def probe_duration(path) -> float | None:
    """Container duration in seconds, or None when ffprobe cannot tell."""
    try:
        value = float(ffprobe(path).get("format", {}).get("duration"))
    except (StudioError, TypeError, ValueError):
        return None
    return value if np.isfinite(value) else None


def load_audio(path, sr: int = SR, max_seconds: float | None = None) -> np.ndarray:
    """Decode any ffmpeg-readable file to mono float32 at `sr`.

    The whole file is held in memory, so callers that read creator files pass
    `max_seconds`; a longer file is refused before it is decoded.
    """
    path = Path(path)
    if not path.is_file():
        raise StudioError(f"audio file not found: {path}")
    require_tool("ffmpeg")
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1",
           "-ar", str(sr), "-f", "f32le"]
    if max_seconds is not None:
        too_long = StudioError(
            f"{path.name} is longer than {max_seconds / 60:.0f} minutes; this studio makes "
            f"shorts, so trim the recording first")
        duration = probe_duration(path)
        if duration is not None and duration > max_seconds:
            raise too_long
        # The header can be wrong or missing, so the decode itself is bounded too.
        cmd += ["-t", f"{max_seconds + 1:.3f}"]
    proc = run(cmd + ["-"])
    data = np.frombuffer(proc.stdout, dtype="<f4").astype(np.float32)
    if data.size == 0:
        raise StudioError(f"no audio samples decoded from {path}")
    if max_seconds is not None and data.size > max_seconds * sr:
        raise too_long
    return data


def save_wav(path, samples: np.ndarray, sr: int = SR) -> Path:
    """Write 16-bit PCM WAV. Mono for 1-D input, stereo for an (n, 2) array."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.clip(np.asarray(samples, np.float32), -1.0, 1.0)
    pcm = (data * 32767.0).round().astype("<i2")
    with wave.open(str(path), "wb") as fh:
        fh.setnchannels(1 if pcm.ndim == 1 else pcm.shape[1])
        fh.setsampwidth(2)
        fh.setframerate(sr)
        fh.writeframes(pcm.tobytes())
    return path


def duration_of(samples: np.ndarray, sr: int = SR) -> float:
    return len(samples) / float(sr)


# --- silence and pause measurement -------------------------------------------

def rms_envelope(samples: np.ndarray, sr: int = SR, win: float = 0.025,
                 hop: float = 0.010) -> tuple[np.ndarray, float]:
    """RMS level per hop. Returns (envelope, hop_seconds)."""
    hop_n = max(1, int(round(hop * sr)))
    win_n = max(hop_n, int(round(win * sr)))
    power = ndimage.uniform_filter1d(np.asarray(samples, np.float64) ** 2, win_n,
                                     mode="constant")
    env = np.sqrt(np.maximum(power[::hop_n], 0.0))
    return env.astype(np.float32), hop_n / float(sr)


def silence_threshold(env: np.ndarray) -> float:
    """Adaptive linear threshold between the noise floor and speech level."""
    active = env[env > 1e-5]
    if active.size == 0:
        return 1e-4
    ref_db = 20 * np.log10(np.percentile(active, 95) + 1e-9)
    floor_db = 20 * np.log10(np.percentile(env, 5) + 1e-9)
    thr_db = max(ref_db - 34.0, min(floor_db + 8.0, ref_db - 12.0))
    return float(10 ** (thr_db / 20))


def detect_silences(samples: np.ndarray, sr: int = SR, min_silence: float = 0.16,
                    threshold: float | None = None) -> list[tuple[float, float]]:
    """Silent spans as (start, end) seconds, found on the RMS envelope."""
    env, hop = rms_envelope(samples, sr)
    thr = silence_threshold(env) if threshold is None else threshold
    quiet = env < thr
    spans: list[tuple[float, float]] = []
    edges = np.flatnonzero(np.diff(np.concatenate(([0], quiet.view(np.int8), [0]))))
    total = len(samples) / float(sr)
    for start, end in zip(edges[::2], edges[1::2]):
        a, b = start * hop, min(end * hop, total)
        if b - a >= min_silence:
            spans.append((round(float(a), 3), round(float(b), 3)))
    return spans


def speech_bounds(silences: list[tuple[float, float]], total: float) -> tuple[float, float]:
    start, end = 0.0, total
    if silences and silences[0][0] <= 0.02:
        start = silences[0][1]
    if silences and silences[-1][1] >= total - 0.02:
        end = silences[-1][0]
    return (start, end) if end > start else (0.0, total)


def voiced_seconds(samples: np.ndarray, sr: int = SR) -> float:
    """Seconds above the silence threshold; 0.0 when nothing rises above -50 dBFS.

    This tells silence and a quiet noise floor from a recording. It cannot tell
    loud noise from a voice.
    """
    env, hop = rms_envelope(samples, sr)
    if env.size == 0 or float(env.max()) < MIN_LEVEL:
        return 0.0
    return float(np.count_nonzero(env >= silence_threshold(env)) * hop)


def clipped_samples(samples: np.ndarray, level: float = 0.9999, run_length: int = 3) -> int:
    """Samples inside flat runs at the full-scale rail, the mark of a clipped recording.

    A clean signal only touches the rail for a sample at a time, even when it is
    normalised to full scale; a clipped one sits on it.
    """
    hot = np.abs(np.asarray(samples)) >= level
    if not hot.any():
        return 0
    edges = np.flatnonzero(np.diff(np.concatenate(([0], hot.view(np.int8), [0]))))
    lengths = edges[1::2] - edges[::2]
    return int(lengths[lengths >= run_length].sum())


def trim_silence(samples: np.ndarray, sr: int = SR, keep: float = 0.03) -> np.ndarray:
    """Drop leading and trailing silence from a clip, keeping a few milliseconds."""
    silences = detect_silences(samples, sr, min_silence=0.05)
    start, end = speech_bounds(silences, len(samples) / sr)
    a = max(0, int((start - keep) * sr))
    b = min(len(samples), int((end + keep) * sr))
    return samples[a:b] if b > a else samples


# --- alignment ---------------------------------------------------------------

_DEVANAGARI_VOWELS = "अआइईउऊऋएऐओऔािीुूृेैोौॉ"


def syllables(text: str) -> int:
    """Rough syllable count for Roman and Devanagari text; never less than 1."""
    roman = len(re.findall(r"[aeiouy]+", text.lower()))
    deva = sum(1 for ch in text if ch in _DEVANAGARI_VOWELS)
    consonants = sum(1 for ch in text if "\u0915" <= ch <= "\u0939")
    viramas = text.count("\u094d")
    matras = sum(1 for ch in text if ch in "ािीुूृेैोौॉ")
    inherent = max(0, consonants - viramas - matras) * 0.6
    return max(1, int(round(roman + deva + inherent)))


def line_weight(text: str) -> float:
    return float(syllables(text)) + 0.3 * len(re.findall(r"[,;:]", text))


def _voiced_map(silences, start: float, end: float):
    """Voiced intervals inside [start, end] and the total voiced time."""
    voiced, cursor = [], start
    for a, b in silences:
        if b <= start or a >= end:
            continue
        if a > cursor:
            voiced.append((cursor, a))
        cursor = max(cursor, b)
    if cursor < end:
        voiced.append((cursor, end))
    return voiced, sum(b - a for a, b in voiced)


def _time_at_voiced(voiced, amount: float) -> float:
    for a, b in voiced:
        if amount <= b - a:
            return a + amount
        amount -= b - a
    return voiced[-1][1] if voiced else 0.0


PAUSE_COUNT_MIN_S = 0.3
PAUSE_COUNT_RATIO = 1.5


def _pause_count_cuts(weights: list[float], voiced, voiced_total: float):
    """Line boundaries when exactly N-1 pauses stand out, else None.

    A take recorded with a clear pause after every line shows it in the pause
    lengths alone: the N-1 longest are well above the rest. Those are the line
    breaks whatever each speaker's pace, as long as no line ends up absurdly
    long or short for its text.
    """
    n = len(weights)
    gaps = []
    spoken = 0.0
    for (a, b), (next_a, _) in zip(voiced, voiced[1:]):
        spoken += b - a
        gaps.append((next_a - b, b, next_a, spoken))
    if len(gaps) < n - 1:
        return None
    ranked = sorted(gaps, reverse=True)
    weakest = ranked[n - 2][0]
    runner_up = ranked[n - 1][0] if len(ranked) >= n else 0.0
    if weakest < PAUSE_COUNT_MIN_S or weakest < PAUSE_COUNT_RATIO * runner_up:
        return None
    chosen = sorted(ranked[:n - 1], key=lambda gap: gap[1])
    total_w = float(sum(weights)) or 1.0
    marks = [0.0] + [gap[3] for gap in chosen] + [voiced_total]
    for weight, lo, hi in zip(weights, marks, marks[1:]):
        expected = voiced_total * weight / total_w
        if not 0.4 * expected - 0.3 <= hi - lo <= 2.5 * expected + 0.75:
            return None
    return [(gap[1], gap[2]) for gap in chosen]


def _rows(cuts: list[tuple[float, float, str]], start: float, end: float,
          method: str) -> list[dict]:
    """Line rows from boundaries given as (line end, next line start, how it was found)."""
    out, cursor = [], start
    for line_end, next_start, how in cuts + [(end, end, "pause")]:
        out.append({"start": round(float(cursor), 3),
                    "end": round(float(max(cursor, line_end)), 3),
                    "aligned": how, "method": method})
        cursor = next_start
    return out


# Weighted alignment: a line may run this far from its expected length (as a share of
# that length, plus a fixed slack) before the cost reaches 1; a real pause earns a small
# reward per second; an invented boundary costs a flat amount. The values were chosen
# on synthetic takes with known line breaks and are not sensitive.
ALIGN_TOLERANCE = 0.35
ALIGN_SLACK_S = 0.15
ALIGN_PAUSE_REWARD = 0.6
ALIGN_INVENTED_COST = 3.0


def _weighted_cuts(weights: list[float], voiced, voiced_total: float
                   ) -> list[tuple[float, float, str]]:
    """Boundaries by dynamic programming over pauses, each line sized by its weight.

    The cost is per line: how far each line's voiced length is from the length
    its text predicts. A pause inside a line is a poor boundary because it makes
    one line too short and its neighbour too long, however the speakers' pace
    drifts over the take. Where no pause fits, the boundary is invented at the
    expected position and marked `interpolated`.
    """
    n = len(weights)
    share = np.asarray(weights, np.float64) / (float(sum(weights)) or 1.0)
    expected = np.cumsum(share)[:-1]

    # Candidates: real pauses, plus one virtual candidate per boundary.
    cands = []
    acc = 0.0
    for (a, b), (next_a, _) in zip(voiced, voiced[1:]):
        acc += b - a
        cands.append({"frac": acc / voiced_total, "start": b, "end": next_a,
                      "len": next_a - b, "virtual": None})
    for i, frac in enumerate(expected):
        t = _time_at_voiced(voiced, frac * voiced_total)
        cands.append({"frac": float(frac), "start": t, "end": t, "len": 0.0, "virtual": i})
    cands.sort(key=lambda c: (c["start"], c["virtual"] is not None))
    m = len(cands)
    pos = np.array([c["frac"] for c in cands])
    slack = ALIGN_SLACK_S / voiced_total

    def line_cost(i: int, length):
        return ((length - share[i]) / (ALIGN_TOLERANCE * share[i] + slack)) ** 2

    def boundary_cost(i: int) -> np.ndarray:
        return np.array([-ALIGN_PAUSE_REWARD * min(c["len"], 1.0) if c["virtual"] is None
                         else ALIGN_INVENTED_COST if c["virtual"] == i else np.inf
                         for c in cands])

    span = pos[None, :] - pos[:, None]          # voiced share between candidates j' and j
    later = np.triu(np.ones((m, m), bool), 1)   # a line must end after the previous one
    cost = line_cost(0, pos) + boundary_cost(0)
    back = np.zeros((n - 1, m), dtype=int)
    for i in range(1, n - 1):
        step = cost[:, None] + line_cost(i, span)
        step[~later] = np.inf
        back[i] = step.argmin(axis=0)
        cost = step.min(axis=0) + boundary_cost(i)
    j = int(np.argmin(cost + line_cost(n - 1, 1.0 - pos)))
    chosen = [0] * (n - 1)
    for i in range(n - 2, -1, -1):
        chosen[i] = j
        j = int(back[i][j])
    return [(cands[k]["start"], cands[k]["end"],
             "interpolated" if cands[k]["virtual"] is not None else "pause") for k in chosen]


def align_lines(weights: list[float], silences: list[tuple[float, float]],
                total: float) -> list[dict]:
    """Place N lines on one continuous voiceover using the measured pauses.

    Two readings of the pauses are made. The weighted one gives each line a
    share of the *voiced* time proportional to its weight and picks the real
    pauses that keep every line near its expected length, interpolating inside
    the speech where no pause fits. The pause-count one applies when exactly
    N-1 pauses stand out, and takes those as the line breaks whatever each
    speaker's pace.

    When both agree the result is certain. When they disagree, the weighted
    reading wins if it found a real pause for every boundary; if it had to
    invent a boundary while N-1 clear pauses exist, the pauses win. Either way
    the lines the two readings place differently are marked `check`, so a
    disagreement is never silent.
    """
    n = len(weights)
    if n == 0:
        return []
    start, end = speech_bounds(silences, total)
    voiced, voiced_total = _voiced_map(silences, start, end)
    if voiced_total <= 0:
        raise StudioError("the recording has no speech to align the script to")
    if n == 1:
        return _rows([], start, end, "pause_count")
    weighted = _rows(_weighted_cuts(weights, voiced, voiced_total), start, end, "weighted")
    counted = _pause_count_cuts(weights, voiced, voiced_total)
    if counted is None:
        return weighted
    by_count = _rows([(a, b, "pause") for a, b in counted], start, end, "pause_count")
    differ = [i for i, (a, b) in enumerate(zip(weighted, by_count))
              if abs(a["start"] - b["start"]) > 0.02 or abs(a["end"] - b["end"]) > 0.02]
    if not differ:
        return by_count
    invented = any(row["aligned"] == "interpolated" for row in weighted)
    rows = by_count if invented else weighted
    for i in differ:
        rows[i]["check"] = True
    return rows


# --- voice effects -------------------------------------------------------------

def behind_glass(samples: np.ndarray, sr: int = SR) -> np.ndarray:
    """Muffled voice from behind a mirror: 350-2400 Hz bandpass plus short slapback."""
    x = np.asarray(samples, np.float32)
    if x.size < 32:
        return x
    sos = signal.butter(4, [350, 2400], "bandpass", fs=sr, output="sos")
    band = signal.sosfiltfilt(sos, x).astype(np.float32)
    out = band.copy()
    echo_lp = signal.butter(2, 1500, "lowpass", fs=sr, output="sos")
    for delay_s, gain in ((0.055, 0.34), (0.097, 0.17)):
        d = int(delay_s * sr)
        if d < len(band):
            echo = signal.sosfilt(echo_lp, band[:-d]).astype(np.float32)
            out[d:] += gain * echo
    in_rms = float(np.sqrt(np.mean(x ** 2)) + 1e-9)
    out_rms = float(np.sqrt(np.mean(out ** 2)) + 1e-9)
    out *= min(4.0, in_rms / out_rms) * 0.9
    return out.astype(np.float32)


def radio_voice(samples: np.ndarray, sr: int = SR) -> np.ndarray:
    """Narrow, slightly crunchy two-way radio voice."""
    x = np.asarray(samples, np.float32)
    if x.size < 32:
        return x
    sos = signal.butter(3, [480, 2900], "bandpass", fs=sr, output="sos")
    band = signal.sosfiltfilt(sos, x)
    peak = float(np.max(np.abs(band)) + 1e-9)
    driven = np.tanh(band / peak * 2.6) * peak * 0.75
    hiss = np.random.default_rng(31).standard_normal(len(x)) * peak * 0.012
    return (driven + signal.sosfilt(sos, hiss)).astype(np.float32)


VOICE_FX_FUNCS = {"behind_glass": behind_glass, "radio": radio_voice}
FX_TAIL = 0.12   # echoes ring this long after the line they belong to
FX_EDGE = 0.012
FX_PAD = 0.06


def _with_fx_tail(clip: np.ndarray, fn, sr: int) -> tuple[np.ndarray, np.ndarray]:
    """Run an effect on one isolated line. Returns (line, tail that rings past its end)."""
    clip = np.asarray(clip, np.float32)
    tail = int(FX_TAIL * sr)
    wet = fn(np.concatenate([clip, np.zeros(tail, np.float32)]), sr)
    ring = wet[len(clip):] * np.linspace(1.0, 0.0, tail, dtype=np.float32)
    return wet[:len(clip)], ring


def apply_voice_fx_span(track: np.ndarray, start: float, end: float, fx: str,
                        sr: int = SR, lead: float = 0.0, trail: float = 0.0) -> None:
    """Apply an effect to one line of a continuous track, in place.

    Only [start - lead, end + trail] is filtered. `lead` and `trail` may reach
    into the silence around the line, never into a neighbour's speech. The
    echo tail is added on top of whatever follows, which itself stays dry.
    """
    fn = VOICE_FX_FUNCS.get(fx)
    a = max(0, int(round((start - lead) * sr)))
    b = min(len(track), int(round((end + trail) * sr)))
    if fn is None or b - a < 64:
        return
    line = track[a:b].copy()
    edge = min(int(FX_EDGE * sr), (b - a) // 2)
    if edge > 0:
        # Cutting a line out of running speech needs short fades, or the cut clicks.
        line[:edge] *= np.linspace(0.0, 1.0, edge, dtype=np.float32)
        line[-edge:] *= np.linspace(1.0, 0.0, edge, dtype=np.float32)
    wet, ring = _with_fx_tail(line, fn, sr)
    track[a:b] = wet
    stop = min(len(track), b + len(ring))
    track[b:stop] += ring[:stop - b]


# --- offline fallback narration ---------------------------------------------------

VOICE_PRESETS = {
    "narrator": dict(f0=104.0, formant=1.0, rate=1.0, breath=0.05, tremor=0.0),
    "male": dict(f0=122.0, formant=1.02, rate=1.0, breath=0.05, tremor=0.0),
    "elder_male": dict(f0=98.0, formant=0.98, rate=0.9, breath=0.09, tremor=0.03),
    "female": dict(f0=205.0, formant=1.16, rate=1.0, breath=0.07, tremor=0.0),
    "female_low": dict(f0=182.0, formant=1.13, rate=0.96, breath=0.06, tremor=0.0),
    "elder_female": dict(f0=168.0, formant=1.1, rate=0.86, breath=0.11, tremor=0.045),
    "child": dict(f0=292.0, formant=1.28, rate=1.08, breath=0.06, tremor=0.0),
}
_FORMANTS = {"a": (760, 1220, 2600), "e": (520, 1880, 2550), "i": (300, 2250, 3000),
             "o": (540, 900, 2500), "u": (330, 860, 2350)}
_DEVA_TO_VOWEL = {"ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "े": "e", "ै": "e",
                  "ो": "o", "ौ": "o", "ृ": "i", "ॉ": "o", "अ": "a", "आ": "a", "इ": "i",
                  "ई": "i", "उ": "u", "ऊ": "u", "ए": "e", "ऐ": "e", "ओ": "o", "औ": "o"}
SYNTH_SR = 22050
SYLLABLE_S = 0.166


def _syllable_plan(text: str) -> list[tuple[str, float, bool]]:
    """Turn text into (vowel or '_' for a pause, seconds, sharp onset) units."""
    units: list[tuple[str, float, bool]] = []
    for token in re.findall(r"\.\.\.|…|[,;:!?.।]|[^\s,;:!?.।…]+", text):
        if token in ("...", "…"):
            units.append(("_", 0.42, False))
        elif token in ",;:":
            units.append(("_", 0.2, False))
        elif token in ".!?।":
            units.append(("_", 0.36, False))
        else:
            word: list[tuple[str, float, bool]] = []
            if re.search(r"[\u0900-\u097f]", token):
                for i, ch in enumerate(token):
                    if ch in _DEVA_TO_VOWEL:
                        long_v = ch in "ाीूेैोौआईऊएऐओऔ"
                        if word and "\u093e" <= ch <= "\u094c" and word[-1][0] == "a":
                            word.pop()
                        word.append((_DEVA_TO_VOWEL[ch], 1.0 if long_v else 0.8, True))
                    elif "\u0915" <= ch <= "\u0939":
                        nxt = token[i + 1] if i + 1 < len(token) else ""
                        if nxt != "\u094d" and i + 1 < len(token) or len(token) <= 2:
                            word.append(("a", 0.66, ch in "कखगघचछजझटठडढतथदधपफबभ"))
            else:
                for m in re.finditer(r"([^aeiouy]*)([aeiouy]+)", token.lower()):
                    vowels = m.group(2)
                    v = vowels[0] if vowels[0] in _FORMANTS else "i"
                    word.append((v, 1.25 if len(vowels) > 1 else 0.95,
                                 bool(re.search(r"[kgtdpbcjq]", m.group(1)))))
            if not word:
                word = [("a", 0.8, False)]
            units.extend(word)
            units.append(("_", 0.035, False))
    return units


def synth_line(text: str, voice: str = "narrator", sr: int = SR, seed: int = 0) -> np.ndarray:
    """Formant-synth placeholder speech: speech-paced vowel babble, not real words.

    It exists so timing, mixing and rendering can be built and reviewed offline.
    Replace it with a real voiceover before publishing.
    """
    vp = VOICE_PRESETS.get(voice, VOICE_PRESETS["narrator"])
    rs = np.random.default_rng(1000 + seed)
    units = _syllable_plan(text)
    step = SYLLABLE_S / vp["rate"]
    times, f_targets, amps = [0.0], [_FORMANTS["a"]], [0.0]
    t = 0.0
    for vowel, length, sharp in units:
        if vowel == "_":
            t += length
            times.append(t)
            f_targets.append(f_targets[-1])
            amps.append(0.0)
            continue
        dur = step * length * rs.uniform(0.9, 1.1)
        onset = 0.028 if sharp else 0.05
        for dt, amp in ((onset, 1.0), (dur * 0.7, 0.9), (dur, 0.22)):
            times.append(t + dt)
            f_targets.append(_FORMANTS[vowel])
            amps.append(amp)
        t += dur
    total = t + 0.08
    n = int(total * SYNTH_SR)
    grid = np.arange(n, dtype=np.float32) / SYNTH_SR
    times_a = np.asarray(times, np.float32)
    amp = np.interp(grid, times_a, np.asarray(amps, np.float32))
    amp = ndimage.uniform_filter1d(amp, int(0.012 * SYNTH_SR) or 1)
    formants = [np.interp(grid, times_a, np.asarray([f[k] for f in f_targets], np.float32))
                * vp["formant"] for k in range(3)]
    # Pitch: falling phrase contour, small per-syllable movement, optional tremor.
    contour = 1.1 - 0.2 * (grid / max(total, 1e-3))
    wander = np.interp(grid, np.linspace(0, total, max(4, len(units))),
                       rs.uniform(-0.035, 0.035, max(4, len(units))))
    tremor = vp["tremor"] * np.sin(2 * np.pi * 5.6 * grid)
    f0 = vp["f0"] * (contour + wander + tremor)
    phase = 2 * np.pi * np.cumsum(f0) / SYNTH_SR
    out = np.zeros(n, np.float32)
    max_h = int(min(40, (SYNTH_SR * 0.42) // vp["f0"]))
    bw = (90.0, 120.0, 170.0)
    gains = (1.0, 0.6, 0.28)
    for h in range(1, max_h + 1):
        fh = f0 * h
        env = np.zeros(n, np.float32)
        for k in range(3):
            env += gains[k] / (1.0 + ((fh - formants[k]) / bw[k]) ** 2)
        out += (env / h ** 0.55) * np.sin(h * phase)
    breath = rs.standard_normal(n).astype(np.float32)
    breath = signal.sosfilt(signal.butter(2, [900, 4200], "bandpass", fs=SYNTH_SR,
                                          output="sos"), breath)
    out = (out + vp["breath"] * breath * 6.0) * amp
    out = signal.resample_poly(out, sr, SYNTH_SR).astype(np.float32) if sr != SYNTH_SR else out
    peak = float(np.max(np.abs(out)) + 1e-9)
    return (out / peak * 0.7).astype(np.float32)


def system_tts(text: str, language: str, voice: str, sr: int = SR) -> np.ndarray | None:
    """Use a local TTS binary when one exists. Returns None if unavailable or failing."""
    lang = "hi" if language in ("hindi", "hinglish") else "en"
    with tempfile.TemporaryDirectory(prefix="katha_tts_") as tmp:
        out = Path(tmp) / "line.wav"
        cmd = None
        if shutil.which("espeak-ng") or shutil.which("espeak"):
            binary = shutil.which("espeak-ng") or shutil.which("espeak")
            pitch = {"child": "75", "female": "60", "female_low": "52",
                     "elder_female": "48"}.get(voice, "32")
            cmd = [binary, "-v", lang, "-s", "138", "-p", pitch, "-w", str(out), text]
        elif shutil.which("say"):
            out = Path(tmp) / "line.aiff"
            cmd = ["say", "-o", str(out), text]
        elif shutil.which("flite") and lang == "en":
            cmd = ["flite", "-t", text, "-o", str(out)]
        if cmd is None:
            return None
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=120)
            return trim_silence(load_audio(out, sr), sr)
        except (OSError, subprocess.SubprocessError, StudioError):
            return None


def fallback_clips(story: dict, tts: str = "auto", sr: int = SR
                   ) -> tuple[list[np.ndarray], str]:
    """Per-line narration clips with no external service. Returns (clips, engine).

    One engine voices the whole story. `auto` uses a local TTS binary only if it
    succeeds on every line; `system` fails instead of mixing in the formant synth.
    """
    lines = script_mod.story_lines(story)
    characters = story.get("characters") or {}
    language = story.get("language", "hinglish")

    def voice_of(line: dict) -> str:
        return (characters.get(line["speaker"]) or {}).get("voice", "narrator")

    if tts in ("auto", "system"):
        clips: list[np.ndarray] | None = []
        for line in lines:
            clip = system_tts(line["text"], language, voice_of(line), sr)
            if clip is None or voiced_seconds(clip, sr) < MIN_VOICED_S:
                if tts == "system":
                    raise StudioError(
                        f'local TTS (espeak-ng, say or flite) is missing or failed on line '
                        f'{line["index"]:02d}; use --tts formant or install one')
                clips = None
                break
            clips.append(clip)
        if clips is not None:
            return clips, "system"
    return [trim_silence(synth_line(line["text"], voice_of(line), sr, seed=line["index"]), sr)
            for line in lines], "formant"


# --- timeline assembly --------------------------------------------------------------

def find_clips(folder, count: int, warnings: list[str] | None = None) -> list[Path]:
    """Numbered per-line clips in order: 01.wav, 2.mp3, 003_dadi.wav ...

    Two files with the same number are an error, because picking one silently
    can drop a corrected take. Clips numbered past the script are reported in
    `warnings` and left out.
    """
    folder = Path(folder)
    found: dict[int, list[Path]] = {}
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.suffix.lower() not in AUDIO_EXTS:
            continue
        match = re.match(r"^(\d+)", path.stem)
        if match:
            found.setdefault(int(match.group(1)), []).append(path)
    clashes = [f'{number:02d}: {", ".join(p.name for p in paths)}'
               for number, paths in sorted(found.items()) if len(paths) > 1]
    if clashes:
        raise StudioError(f"{folder} has more than one clip for the same line "
                          f"({'; '.join(clashes)}); keep one file per number")
    missing = [i for i in range(1, count + 1) if i not in found]
    if missing:
        raise StudioError(
            f"{folder} is missing clips for line(s) {', '.join(f'{i:02d}' for i in missing)}; "
            f"the script has {count} lines, named 01 to {count:02d}")
    extra = [paths[0].name for number, paths in sorted(found.items())
             if not 1 <= number <= count]
    if extra and warnings is not None:
        warnings.append(f"ignored extra clip(s) {', '.join(extra)}: the script has {count} "
                        f"lines")
    return [found[i][0] for i in range(1, count + 1)]


def _knock_count(cue: dict, scene: dict) -> int:
    if "count" in cue:
        return int(cue["count"])
    return int((scene.get("visual") or {}).get("knock", 3) or 3)


def _after_line_room(scene: dict) -> float:
    """Seconds an `after_line` knock needs after the scene's last word (0 if none)."""
    room = 0.0
    for cue in scene.get("sfx", []) or []:
        c = script_mod.normalize_cue(cue)
        if c["name"] == "knock" and c["at"] == "after_line":
            room = max(room, AFTER_LINE_DELAY + sfx_mod.knock_span(_knock_count(c, scene)))
    return room


def _gap_after(line: dict, next_line: dict | None, scene: dict | None = None) -> float:
    if line.get("pause_after") is not None:
        gap = float(line["pause_after"])
    else:
        gap = DEFAULT_GAP
        if next_line is not None and next_line["scene"] != line["scene"]:
            gap += SCENE_GAP
    if scene is not None and (next_line is None or next_line["scene"] != line["scene"]):
        # Knocks that answer a line must finish before anyone speaks again.
        room = _after_line_room(scene)
        if room:
            gap = max(gap, room + 0.1)
    return gap


def assemble_clips(story: dict, clips: list[np.ndarray], sr: int = SR
                   ) -> tuple[np.ndarray, list[dict]]:
    """Lay per-line clips on one track with script pauses. Timestamps are exact.

    A line ends where its speech ends; a voice effect's echo tail rings into
    the pause after it and is not counted as part of the line.
    """
    lines = script_mod.story_lines(story)
    if len(clips) != len(lines):
        raise StudioError(f"got {len(clips)} clips for {len(lines)} script lines")
    scenes = {scene["id"]: scene for scene in story["scenes"]}
    placed: list[tuple[float, np.ndarray]] = []
    timed, cursor = [], LEAD_IN
    for i, (line, clip) in enumerate(zip(lines, clips)):
        clip = np.asarray(clip, np.float32)
        speech_len = len(clip) / sr
        fx = VOICE_FX_FUNCS.get(line.get("voice_fx") or "")
        if fx is not None:
            clip = np.concatenate(_with_fx_tail(clip, fx, sr))
        placed.append((cursor, clip))
        gap = _gap_after(line, lines[i + 1] if i + 1 < len(lines) else None,
                         scenes[line["scene"]])
        timed.append({"start": round(cursor, 3), "end": round(cursor + speech_len, 3),
                      "aligned": "exact"})
        cursor += speech_len + gap
    total = max([cursor] + [start + len(clip) / sr for start, clip in placed])
    track = np.zeros(int(round(total * sr)), np.float32)
    for start, clip in placed:
        at = int(round(start * sr))
        track[at:at + len(clip)] += clip[:len(track) - at]
    return track, timed


def build_timeline(story: dict, voice: np.ndarray, timed: list[dict], source: dict,
                   sr: int = SR) -> tuple[dict, np.ndarray]:
    """Scene spans, SFX cue times and the final (padded) dialogue track."""
    lines = script_mod.story_lines(story)
    scenes = story["scenes"]
    voice_len = len(voice) / sr
    last_speech = timed[-1]["end"] if timed else 0.0
    silent_tail = sum(float(s.get("hold_s", 0) or 0) for s in scenes if not s.get("lines"))
    spoken_scenes = [s for s in scenes if s.get("lines")]
    last_room = _after_line_room(spoken_scenes[-1]) if spoken_scenes else 0.0
    total = max(voice_len, last_speech + TAIL, last_speech + last_room + 0.1) + silent_tail
    by_scene: dict[str, list[dict]] = {}
    out_lines = []
    for line, t in zip(lines, timed):
        row = {"index": line["index"], "scene": line["scene"], "speaker": line["speaker"],
               "text": line["text"], "caption": line.get("caption", ""),
               "highlight": line.get("highlight", []), "voice_fx": line.get("voice_fx"),
               "start": t["start"], "end": t["end"], "aligned": t["aligned"]}
        if t.get("check"):
            row["check"] = True
        out_lines.append(row)
        by_scene.setdefault(line["scene"], []).append(row)
    warnings: list[str] = []
    spans = []
    for i, scene in enumerate(scenes):
        rows = by_scene.get(scene["id"])
        if i == 0:
            start = 0.0
        elif rows:
            prev_end = spans[-1]["last_speech"]
            gap = max(0.0, rows[0]["start"] - prev_end)
            start = max(prev_end + min(0.08, gap), rows[0]["start"] - min(0.22, gap * 0.6))
            # Hold the cut until the previous scene's knocks are done, when there is room.
            room = spans[-1]["room"]
            if room:
                start = max(start, min(prev_end + room, rows[0]["start"] - 0.05))
                if gap < room - 0.05:
                    warnings.append(
                        f'the knocks after line {by_scene[spans[-1]["id"]][-1]["index"]:02d} '
                        f'need {room:.1f}s but the audio has {gap:.1f}s before line '
                        f'{rows[0]["index"]:02d}, so they run over it. Leave a longer pause '
                        f'there or use one clip per line.')
        else:
            start = max(spans[-1]["last_speech"] + 0.25, total - silent_tail)
        spans.append({"id": scene["id"], "start": round(start, 3), "end": None,
                      "last_speech": rows[-1]["end"] if rows else start,
                      "room": _after_line_room(scene) if rows else 0.0,
                      "beat": scene.get("beat")})
    for i, span in enumerate(spans):
        span["end"] = round(spans[i + 1]["start"] if i + 1 < len(spans) else total, 3)
    cues = []
    for scene, span in zip(scenes, spans):
        for cue in scene.get("sfx", []) or []:
            c = script_mod.normalize_cue(cue)
            if c["at"] == "after_line":
                at = span["last_speech"] + AFTER_LINE_DELAY
            else:
                at = span["start"] + float(c["at"])
            row = {"name": c["name"], "scene": scene["id"], "time": round(at, 3),
                   "scene_start": span["start"], "scene_end": span["end"],
                   "gain_db": c["gain_db"]}
            if c["name"] == "knock":
                row["count"] = _knock_count(c, scene)
            cues.append(row)
    n_total = int(round(total * sr))
    track = np.zeros(n_total, np.float32)
    track[:min(n_total, len(voice))] = voice[:n_total]
    silences = detect_silences(track, sr)
    timeline = {
        "schema": TIMELINE_SCHEMA, "story_id": story.get("id"),
        "language": story.get("language"), "inputs": script_mod.audio_fingerprint(story),
        "source": source, "sample_rate": sr,
        "duration": round(total, 3), "voice_duration": round(voice_len, 3),
        "speech": {"start": out_lines[0]["start"] if out_lines else 0.0,
                   "end": out_lines[-1]["end"] if out_lines else 0.0},
        "silences": [list(s) for s in silences],
        "pauses": pause_report(out_lines),
        "lines": out_lines,
        "scenes": [{k: v for k, v in span.items() if k not in ("last_speech", "room")}
                   for span in spans],
        "sfx_cues": cues,
        "warnings": warnings,
    }
    return timeline, track


def check_timeline(timeline: dict) -> None:
    """Refuse a timeline whose lines or scenes could not be placed on the audio."""
    problems = []
    lines, scenes = timeline.get("lines", []), timeline.get("scenes", [])
    for prev, line in zip([None] + lines, lines):
        if line["end"] - line["start"] < MIN_LINE_S:
            problems.append(f'line {line["index"]:02d} has no audio of its own')
        elif prev is not None and line["start"] < prev["end"] - 1e-6:
            problems.append(f'line {line["index"]:02d} starts before line '
                            f'{prev["index"]:02d} ends')
    spans = {scene["id"]: scene for scene in scenes}
    for line in lines:
        span = spans.get(line["scene"])
        if span is None or line["start"] < span["start"] - 1e-6 or line["end"] > span[
                "end"] + 1e-6:
            problems.append(f'line {line["index"]:02d} falls outside scene {line["scene"]}')
    for prev, scene in zip([None] + scenes, scenes):
        if scene["end"] - scene["start"] < 0.1:
            problems.append(f'scene {scene["id"]} has no screen time')
        if prev is not None and abs(scene["start"] - prev["end"]) > 1e-6:
            problems.append(f'scene {scene["id"]} does not start where {prev["id"]} ends')
    if scenes and (scenes[0]["start"] != 0.0
                   or abs(scenes[-1]["end"] - timeline["duration"]) > 1e-6):
        problems.append("the scenes do not cover the whole soundtrack")
    if problems:
        raise StudioError(
            "the audio does not fit the script: " + "; ".join(dict.fromkeys(problems))
            + ". The recording is too short or has no clear speech for those lines. Record "
              "again with a pause between lines, or use one clip per line.")


def pause_report(timed_lines: list[dict]) -> list[dict]:
    """Measured gap after every line, so pacing problems are easy to spot."""
    out = []
    for a, b in zip(timed_lines, timed_lines[1:]):
        out.append({"after_line": a["index"], "seconds": round(max(0.0, b["start"] - a["end"]),
                                                               3)})
    return out


def _usable_voice(samples: np.ndarray, what: str, sr: int) -> None:
    if voiced_seconds(samples, sr) < MIN_VOICED_S:
        raise StudioError(f"{what} is silent: no voice was found in it. Check the export "
                          f"and try again.")


def analyze(story: dict, project_dir, audio=None, tts: str = "auto", sr: int = SR) -> dict:
    """Run stage 3 end to end and write `audio/voice.wav` plus `timeline.json`."""
    project_dir = Path(project_dir)
    lines = script_mod.story_lines(story)
    if not lines:
        raise StudioError("the script has no spoken lines")
    notes: list[str] = []
    source_clipped = 0
    if audio is None:
        clips, engine = fallback_clips(story, tts, sr)
        voice, timed = assemble_clips(story, clips, sr)
        source = {"mode": "fallback", "engine": engine,
                  "note": "placeholder narration; replace with a real voiceover"}
    else:
        path = Path(audio)
        if path.is_dir():
            files = find_clips(path, len(lines), notes)
            clips = []
            for line, file in zip(lines, files):
                raw = load_audio(file, sr, max_seconds=MAX_CLIP_S)
                _usable_voice(raw, f'{file.name} (line {line["index"]:02d})', sr)
                source_clipped += clipped_samples(raw)
                clips.append(trim_silence(raw, sr))
            voice, timed = assemble_clips(story, clips, sr)
            source = {"mode": "clips", "path": str(path), "files": [f.name for f in files]}
        elif path.is_file():
            voice = load_audio(path, sr, max_seconds=MAX_TAKE_S)
            _usable_voice(voice, path.name, sr)
            source_clipped = clipped_samples(voice)
            silences = detect_silences(voice, sr)
            timed = align_lines([line_weight(line["text"]) for line in lines], silences,
                                len(voice) / sr)
            for i, (line, t) in enumerate(zip(lines, timed)):
                if not line.get("voice_fx"):
                    continue
                before = t["start"] - (timed[i - 1]["end"] if i else 0.0)
                after = (timed[i + 1]["start"] if i + 1 < len(timed)
                         else len(voice) / sr) - t["end"]
                apply_voice_fx_span(voice, t["start"], t["end"], line["voice_fx"], sr,
                                    lead=min(FX_PAD, max(0.0, before) / 2),
                                    trail=min(FX_PAD, max(0.0, after) / 2))
            unsure = [line["index"] for line, t in zip(lines, timed) if t.get("check")]
            source = {"mode": "single", "path": str(path),
                      "alignment": ("pause_count" if all(t["method"] == "pause_count"
                                                         for t in timed) else "weighted"),
                      "interpolated_lines": [line["index"] for line, t in zip(lines, timed)
                                             if t["aligned"] == "interpolated"],
                      "check_lines": unsure}
            if unsure:
                notes.append(
                    "the pauses in this recording can be read two ways (by the longest "
                    "pauses, or by how long each line should take). Check the captions on "
                    f"line(s) {', '.join(f'{i:02d}' for i in unsure)}, or send one clip per "
                    "line for exact timing.")
        else:
            raise StudioError(f"audio path not found: {path}")
    timeline, track = build_timeline(story, voice, timed, source, sr)
    check_timeline(timeline)
    # Effects can push peaks past full scale. Scaling the whole track keeps the
    # waveform intact for 16-bit export; the mixer sets the final loudness anyway.
    peak = float(np.max(np.abs(track))) if track.size else 0.0
    scale = VOICE_PEAK / peak if peak > VOICE_PEAK else 1.0
    if scale != 1.0:
        track = track * np.float32(scale)
    if source_clipped:
        notes.append(f"the recording itself is clipped ({source_clipped} samples at full "
                     f"scale); export it again at a lower level for a clean voice")
    timeline["voice"] = {"peak": round(peak, 4),
                         "scaled_db": round(float(20 * np.log10(scale)), 2),
                         "source_clipped_samples": source_clipped}
    timeline["warnings"] = notes + timeline["warnings"]
    save_wav(project_dir / "audio" / "voice.wav", track, sr)
    write_json(project_dir / "timeline.json", timeline)
    return timeline
