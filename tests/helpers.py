"""Shared fixtures for the test suite."""

from __future__ import annotations

import numpy as np

from katha_studio import script
from katha_studio.audio import SR


def short_story() -> dict:
    """A four-scene story that exercises every stage in a few seconds."""
    return script.finalize({
        "id": "test-kahani", "title": "Test Kahani", "language": "hinglish",
        "style": "indian_village", "thumbnail_text": "ANDAR *KAUN* HAI?",
        "target_duration_s": 9,
        "characters": {"MAA": {"look": "maa", "voice": "female_low"}},
        "scenes": [
            {"id": "s01", "beat": "hook", "visual": {"preset": "mirror_covered"},
             "camera": "slow_push", "mood": "diya_warm", "sfx": ["drone"],
             "lines": [script.make_line("NARRATOR", "Ghar mein ek hi aaina tha.",
                                        "EK HI *AAINA* THA")]},
            {"id": "s02", "beat": "twist_1",
             "visual": {"preset": "closeup", "who": "chintu", "expression": "scared"},
             "camera": "zoom_in", "mood": "mirror_cold",
             "sfx": ["drone", "heartbeat", "heavy_hit"],
             "lines": [script.make_line("MAA", "Kapda mat hatana, beta.",
                                        "KAPDA *MAT HATANA*", voice_fx="behind_glass")]},
            {"id": "s03", "beat": "twist_2",
             "visual": {"preset": "mirror_reflection", "reflection": {
                 "kind": "character", "who": "dadi", "expression": "crying"}},
             "camera": "shake", "mood": "reveal_flash",
             "sfx": ["drone", "knock@after_line"], "overlays": ["fog"],
             "lines": [script.make_line("NARRATOR", "Par andar koi aur tha.",
                                        "ANDAR *KOI AUR* THA", pause_after=0.9)]},
            {"id": "s04", "beat": "sting", "visual": {"preset": "end_card", "cta": "FOLLOW"},
             "camera": "static", "mood": "dark_dread", "sfx": ["heavy_hit"], "lines": [],
             "hold_s": 1.0},
        ],
    })


def tone(seconds: float, freq: float = 220.0, amp: float = 0.4) -> np.ndarray:
    n = int(seconds * SR)
    t = np.arange(n, dtype=np.float32) / SR
    edge = max(1, min(n // 2, int(0.01 * SR)))
    env = np.ones(n, np.float32)
    env[:edge] = np.linspace(0, 1, edge)
    env[-edge:] = np.linspace(1, 0, edge)
    return (amp * np.sin(2 * np.pi * freq * t) * env).astype(np.float32)


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(seconds * SR), np.float32)


def band_energy(x: np.ndarray, lo: float, hi: float, sr: int = SR) -> float:
    spectrum = np.abs(np.fft.rfft(x)) ** 2
    freqs = np.fft.rfftfreq(len(x), 1.0 / sr)
    return float(spectrum[(freqs >= lo) & (freqs < hi)].sum())
