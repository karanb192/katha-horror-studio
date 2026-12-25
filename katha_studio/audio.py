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
from .util import StudioError, require_tool, run, write_json

SR = 44100
TIMELINE_SCHEMA = "katha.timeline/1"
AUDIO_EXTS = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".aiff", ".aif")

LEAD_IN = 0.45
TAIL = 1.1
DEFAULT_GAP = 0.42
SCENE_GAP = 0.2


# --- file io ----------------------------------------------------------------

def load_audio(path, sr: int = SR) -> np.ndarray:
    """Decode any ffmpeg-readable file to mono float32 at `sr`."""
    path = Path(path)
    if not path.is_file():
        raise StudioError(f"audio file not found: {path}")
    require_tool("ffmpeg")
    proc = run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1",
                "-ar", str(sr), "-f", "f32le", "-"])
    data = np.frombuffer(proc.stdout, dtype="<f4").astype(np.float32)
    if data.size == 0:
        raise StudioError(f"no audio samples decoded from {path}")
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


def align_lines(weights: list[float], silences: list[tuple[float, float]],
                total: float) -> list[dict]:
    """Place N lines on one continuous voiceover using the measured pauses.

    Each line should take a share of the *voiced* time proportional to its
    weight. Line boundaries snap to real pauses with dynamic programming, which
    prefers pauses near the expected position and longer pauses; where no pause
    fits, the boundary is interpolated inside the speech.
    """
    n = len(weights)
    if n == 0:
        return []
    start, end = speech_bounds(silences, total)
    voiced, voiced_total = _voiced_map(silences, start, end)
    if n == 1 or voiced_total <= 0:
        return [{"start": round(start, 3), "end": round(end, 3), "aligned": "exact"}] + [
            {"start": round(end, 3), "end": round(end, 3), "aligned": "interpolated"}
            for _ in range(n - 1)]
    total_w = float(sum(weights)) or 1.0
    expected = np.cumsum(weights)[:-1] / total_w
    sigma = float(np.clip(0.6 / n, 0.02, 0.08))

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

    def local_cost(i: int, cand: dict) -> float | None:
        if cand["virtual"] is None:
            return ((cand["frac"] - expected[i]) / sigma) ** 2 - 1.2 * min(cand["len"], 1.0)
        return 3.0 if cand["virtual"] == i else None

    inf = float("inf")
    m = len(cands)
    cost = np.full((n - 1, m), inf)
    back = np.full((n - 1, m), -1, dtype=int)
    for i in range(n - 1):
        best, best_j = inf, -1
        for j, cand in enumerate(cands):
            if i > 0 and j > 0 and cost[i - 1, j - 1] < best:
                best, best_j = cost[i - 1, j - 1], j - 1
            base = 0.0 if i == 0 else best
            local = local_cost(i, cand)
            if local is None or base == inf:
                continue
            cost[i, j] = base + local
            back[i, j] = best_j
    j = int(np.argmin(cost[n - 2]))
    chosen = [0] * (n - 1)
    for i in range(n - 2, -1, -1):
        chosen[i] = j
        j = int(back[i, j])
    out, cursor = [], start
    for i in range(n):
        if i < n - 1:
            c = cands[chosen[i]]
            line_end, next_start = c["start"], c["end"]
            how = "interpolated" if c["virtual"] is not None else "pause"
        else:
            line_end, next_start, how = end, end, "pause"
        out.append({"start": round(cursor, 3), "end": round(max(cursor, line_end), 3),
                    "aligned": how})
        cursor = next_start
    return out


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


def apply_voice_fx_span(track: np.ndarray, start: float, end: float, fx: str,
                        sr: int = SR, pad: float = 0.06) -> None:
    """Apply an effect to [start, end] of a continuous track in place, crossfaded."""
    fn = VOICE_FX_FUNCS.get(fx)
    if fn is None:
        return
    a = max(0, int((start - pad) * sr))
    b = min(len(track), int((end + pad + 0.12) * sr))
    if b - a < 64:
        return
    wet = fn(track[a:b].copy(), sr)
    ramp = min(int(pad * sr), (b - a) // 2)
    mix = np.ones(b - a, np.float32)
    if ramp > 0:
        mix[:ramp] = np.linspace(0, 1, ramp)
        mix[-ramp:] = np.linspace(1, 0, ramp)
    track[a:b] = track[a:b] * (1 - mix) + wet * mix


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
    """Per-line narration clips with no external service. Returns (clips, engine)."""
    lines = script_mod.story_lines(story)
    characters = story.get("characters") or {}
    language = story.get("language", "hinglish")
    clips: list[np.ndarray] = []
    engine = "formant"
    use_system = tts in ("auto", "system")
    for line in lines:
        voice = (characters.get(line["speaker"]) or {}).get("voice", "narrator")
        clip = None
        if use_system:
            clip = system_tts(line["text"], language, voice, sr)
            if clip is None:
                use_system = False
            else:
                engine = "system"
        if clip is None:
            if tts == "system" and engine != "system":
                raise StudioError("no local TTS binary found (espeak-ng, say or flite)")
            clip = trim_silence(synth_line(line["text"], voice, sr, seed=line["index"]),
                                sr)
        clips.append(clip)
    return clips, engine


# --- timeline assembly --------------------------------------------------------------

def find_clips(folder, count: int) -> list[Path]:
    """Numbered per-line clips in order: 01.wav, 2.mp3, 003_dadi.wav ..."""
    folder = Path(folder)
    found: dict[int, Path] = {}
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() not in AUDIO_EXTS:
            continue
        match = re.match(r"^(\d+)", path.stem)
        if match:
            found.setdefault(int(match.group(1)), path)
    missing = [i for i in range(1, count + 1) if i not in found]
    if missing:
        raise StudioError(
            f"{folder} is missing clips for line(s) {', '.join(f'{i:02d}' for i in missing)}; "
            f"the script has {count} lines, named 01 to {count:02d}")
    return [found[i] for i in range(1, count + 1)]


def _gap_after(line: dict, next_line: dict | None) -> float:
    if line.get("pause_after") is not None:
        return float(line["pause_after"])
    gap = DEFAULT_GAP
    if next_line is not None and next_line["scene"] != line["scene"]:
        gap += SCENE_GAP
    return gap


def assemble_clips(story: dict, clips: list[np.ndarray], sr: int = SR
                   ) -> tuple[np.ndarray, list[dict]]:
    """Lay per-line clips on one track with script pauses. Timestamps are exact."""
    lines = script_mod.story_lines(story)
    if len(clips) != len(lines):
        raise StudioError(f"got {len(clips)} clips for {len(lines)} script lines")
    pieces = [np.zeros(int(LEAD_IN * sr), np.float32)]
    timed, cursor = [], LEAD_IN
    for i, (line, clip) in enumerate(zip(lines, clips)):
        clip = np.asarray(clip, np.float32)
        fx = VOICE_FX_FUNCS.get(line.get("voice_fx") or "")
        if fx is not None:
            clip = fx(np.concatenate([clip, np.zeros(int(0.12 * sr), np.float32)]), sr)
        start = cursor
        speech_len = len(clip) / sr
        pieces.append(clip)
        gap = _gap_after(line, lines[i + 1] if i + 1 < len(lines) else None)
        pieces.append(np.zeros(int(gap * sr), np.float32))
        timed.append({"start": round(start, 3), "end": round(start + speech_len, 3),
                      "aligned": "exact"})
        cursor = start + speech_len + gap
    return np.concatenate(pieces), timed


def build_timeline(story: dict, voice: np.ndarray, timed: list[dict], source: dict,
                   sr: int = SR) -> tuple[dict, np.ndarray]:
    """Scene spans, SFX cue times and the final (padded) dialogue track."""
    lines = script_mod.story_lines(story)
    scenes = story["scenes"]
    voice_len = len(voice) / sr
    last_speech = timed[-1]["end"] if timed else 0.0
    silent_tail = sum(float(s.get("hold_s", 0) or 0) for s in scenes if not s.get("lines"))
    total = max(voice_len, last_speech + TAIL) + silent_tail
    by_scene: dict[str, list[dict]] = {}
    out_lines = []
    for line, t in zip(lines, timed):
        row = {"index": line["index"], "scene": line["scene"], "speaker": line["speaker"],
               "text": line["text"], "caption": line.get("caption", ""),
               "highlight": line.get("highlight", []), "voice_fx": line.get("voice_fx"),
               "start": t["start"], "end": t["end"], "aligned": t["aligned"]}
        out_lines.append(row)
        by_scene.setdefault(line["scene"], []).append(row)
    spans = []
    for i, scene in enumerate(scenes):
        rows = by_scene.get(scene["id"])
        if i == 0:
            start = 0.0
        elif rows:
            prev_end = spans[-1]["last_speech"]
            gap = max(0.0, rows[0]["start"] - prev_end)
            start = max(prev_end + min(0.08, gap), rows[0]["start"] - min(0.22, gap * 0.6))
        else:
            start = max(spans[-1]["last_speech"] + 0.25, total - silent_tail)
        spans.append({"id": scene["id"], "start": round(start, 3), "end": None,
                      "last_speech": rows[-1]["end"] if rows else start,
                      "beat": scene.get("beat")})
    for i, span in enumerate(spans):
        span["end"] = round(spans[i + 1]["start"] if i + 1 < len(spans) else total, 3)
    for span in spans:
        span["end"] = max(span["end"], round(span["start"] + 0.2, 3))
    total = max(total, spans[-1]["end"])
    cues = []
    for scene, span in zip(scenes, spans):
        for cue in scene.get("sfx", []) or []:
            c = script_mod.normalize_cue(cue)
            if c["at"] == "after_line":
                at = span["last_speech"] + 0.12
            else:
                at = span["start"] + float(c["at"])
            row = {"name": c["name"], "scene": scene["id"], "time": round(at, 3),
                   "scene_start": span["start"], "scene_end": span["end"],
                   "gain_db": c["gain_db"]}
            if "count" in c:
                row["count"] = c["count"]
            elif c["name"] == "knock":
                row["count"] = int((scene.get("visual") or {}).get("knock", 3) or 3)
            cues.append(row)
    n_total = int(round(total * sr))
    track = np.zeros(n_total, np.float32)
    track[:min(n_total, len(voice))] = voice[:n_total]
    silences = detect_silences(track, sr)
    timeline = {
        "schema": TIMELINE_SCHEMA, "story_id": story.get("id"),
        "language": story.get("language"), "source": source, "sample_rate": sr,
        "duration": round(total, 3), "voice_duration": round(voice_len, 3),
        "speech": {"start": out_lines[0]["start"] if out_lines else 0.0,
                   "end": out_lines[-1]["end"] if out_lines else 0.0},
        "silences": [list(s) for s in silences],
        "pauses": pause_report(out_lines),
        "lines": out_lines,
        "scenes": [{k: v for k, v in span.items() if k != "last_speech"} for span in spans],
        "sfx_cues": cues,
    }
    return timeline, track


def pause_report(timed_lines: list[dict]) -> list[dict]:
    """Measured gap after every line, so pacing problems are easy to spot."""
    out = []
    for a, b in zip(timed_lines, timed_lines[1:]):
        out.append({"after_line": a["index"], "seconds": round(max(0.0, b["start"] - a["end"]),
                                                               3)})
    return out


def analyze(story: dict, project_dir, audio=None, tts: str = "auto", sr: int = SR) -> dict:
    """Run stage 3 end to end and write `audio/voice.wav` plus `timeline.json`."""
    project_dir = Path(project_dir)
    lines = script_mod.story_lines(story)
    if not lines:
        raise StudioError("the script has no spoken lines")
    if audio is None:
        clips, engine = fallback_clips(story, tts, sr)
        voice, timed = assemble_clips(story, clips, sr)
        source = {"mode": "fallback", "engine": engine,
                  "note": "placeholder narration; replace with a real voiceover"}
    else:
        path = Path(audio)
        if path.is_dir():
            files = find_clips(path, len(lines))
            clips = [trim_silence(load_audio(f, sr), sr) for f in files]
            voice, timed = assemble_clips(story, clips, sr)
            source = {"mode": "clips", "path": str(path), "files": [f.name for f in files]}
        elif path.is_file():
            voice = load_audio(path, sr)
            silences = detect_silences(voice, sr)
            timed = align_lines([line_weight(line["text"]) for line in lines], silences,
                                len(voice) / sr)
            for line, t in zip(lines, timed):
                if line.get("voice_fx"):
                    apply_voice_fx_span(voice, t["start"], t["end"], line["voice_fx"], sr)
            source = {"mode": "single", "path": str(path),
                      "interpolated_lines": [line["index"] for line, t in zip(lines, timed)
                                             if t["aligned"] == "interpolated"]}
        else:
            raise StudioError(f"audio path not found: {path}")
    timeline, track = build_timeline(story, voice, timed, source, sr)
    save_wav(project_dir / "audio" / "voice.wav", track, sr)
    write_json(project_dir / "timeline.json", timeline)
    return timeline
