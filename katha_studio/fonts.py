"""Font discovery with safe fallbacks.

Roles: `display` (bold condensed Latin for captions and thumbnails),
`devanagari` (bold Devanagari-capable), `hand` (handwritten, for finger-on-glass
text) and `body`. Fonts are looked up with `fc-list`; when nothing matches the
studio falls back to DejaVu and finally to Pillow's built-in font.
"""

from __future__ import annotations

import functools
import os
import shutil
import subprocess

from PIL import ImageFont, features

ROLE_PREFERENCES = {
    "display": [
        ("Anton", "Regular"), ("Bebas Neue", "Regular"), ("Fjalla One", "Regular"),
        ("Archivo Black", "Regular"), ("Poppins", "Black"), ("Oswald", "Bold"),
        ("Liberation Sans Narrow", "Bold"), ("DejaVu Sans Condensed", "Bold"),
        ("DejaVu Sans", "Bold"), ("Liberation Sans", "Bold"),
    ],
    "devanagari": [
        ("Khand", "Bold"), ("Mukta", "ExtraBold"), ("Poppins", "Black"), ("Mukta", "Bold"),
        ("Hind", "Bold"), ("Noto Sans Devanagari", "Bold"), ("Lohit Devanagari", ""),
        ("Nirmala UI", "Bold"), ("Kohinoor Devanagari", "Bold"),
    ],
    "hand": [
        ("Kalam", "Bold"), ("Caveat Brush", "Regular"), ("Permanent Marker", "Regular"),
        ("Patrick Hand", "Regular"), ("Comic Neue", "Bold"), ("DejaVu Sans", "Bold"),
    ],
    "body": [
        ("Poppins", "SemiBold"), ("Mukta", "SemiBold"), ("DejaVu Sans", "Bold"),
        ("Liberation Sans", "Bold"),
    ],
}

_COMMON_FILES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


@functools.lru_cache(maxsize=1)
def _catalog() -> list[tuple[str, str, str]]:
    """Every installed font as (families, styles, file), lowercase names."""
    if not shutil.which("fc-list"):
        return []
    try:
        out = subprocess.run(
            ["fc-list", "--format", "%{family}|%{style}|%{file}\n"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30,
        ).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return []
    rows = []
    for line in out.splitlines():
        parts = line.split("|")
        if len(parts) == 3 and parts[2].lower().endswith((".ttf", ".otf", ".ttc")):
            rows.append((parts[0].lower(), parts[1].lower(), parts[2]))
    return rows


def _match(family: str, style: str) -> str | None:
    family, style = family.lower(), style.lower()
    best = None
    for families, styles, path in _catalog():
        if family not in [f.strip() for f in families.split(",")]:
            continue
        style_names = [s.strip() for s in styles.split(",")]
        if not style or style in style_names:
            # Static files beat variable ones: Pillow opens a variable font at its
            # default weight, which is usually not the bold we asked for.
            if "variablefont" not in path.lower():
                return path
            best = best or path
    return best


_DEVANAGARI_PROBE = "कखगदवमआ"


def covers_devanagari(path: str) -> bool:
    """True when a font file draws real Devanagari letters, not its missing-glyph box."""
    try:
        font = ImageFont.truetype(path, 40, layout_engine=ImageFont.Layout.BASIC)
    except OSError:
        return False

    def glyph(ch: str) -> tuple:
        mask = font.getmask(ch)
        return (mask.size, bytes(mask)) if mask.getbbox() else ()

    missing = glyph("\uffff")
    glyphs = [glyph(ch) for ch in _DEVANAGARI_PROBE]
    # A font without the script draws the same box (or nothing) for every letter.
    return all(g and g != missing for g in glyphs) and len(set(glyphs)) == len(glyphs)


def _hindi_fonts() -> list[str]:
    """Any installed font that fontconfig lists for Hindi, as a last resort."""
    if not shutil.which("fc-list"):
        return []
    try:
        out = subprocess.run(["fc-list", ":lang=hi", "--format", "%{file}\n"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30
                             ).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted(line for line in out.splitlines()
                  if line.lower().endswith((".ttf", ".otf", ".ttc")))


@functools.lru_cache(maxsize=None)
def font_path(role: str) -> str | None:
    """Best available font file for a role, or None when only the built-in font exists."""
    override = os.environ.get(f"KATHA_FONT_{role.upper()}")
    if override and os.path.exists(override):
        return override
    needs_script = role == "devanagari"
    for family, style in ROLE_PREFERENCES.get(role, ROLE_PREFERENCES["display"]):
        path = _match(family, style)
        if path and (not needs_script or covers_devanagari(path)):
            return path
    if needs_script:
        for path in _hindi_fonts():
            if covers_devanagari(path):
                return path
    for path in _COMMON_FILES:
        if os.path.exists(path):
            return path
    return None


@functools.lru_cache(maxsize=256)
def load(role: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = font_path(role)
    size = max(6, int(size))
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def has_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in text)


@functools.lru_cache(maxsize=1)
def devanagari_problem() -> str | None:
    """Why Devanagari text cannot be drawn correctly on this machine, or None if it can."""
    path = font_path("devanagari")
    if not path or not covers_devanagari(path):
        return (f"no font with Devanagari letters was found (checked {path or 'no font'}), so "
                f"Hindi text would be drawn as empty boxes. Install one, for example Noto "
                f"Sans Devanagari, or set KATHA_FONT_DEVANAGARI to a .ttf file that has the "
                f"script. Hinglish captions need no extra font.")
    if not features.check("raqm"):
        return ("this Pillow build has no complex text shaping (libraqm), so Hindi vowel "
                "signs and conjuncts would be drawn in the wrong order. Install Pillow with "
                "raqm support, or write the captions in Hinglish.")
    return None


def can_shape_devanagari() -> bool:
    """Devanagari needs complex shaping (raqm) and a font that really has the glyphs."""
    return devanagari_problem() is None


def identity() -> dict:
    """Which font files and shaping engine draw text here; part of the stills cache key."""
    return {"raqm": bool(features.check("raqm")),
            **{role: font_path(role) for role in ROLE_PREFERENCES}}


def reset_cache() -> None:
    """Forget resolved fonts, for example after KATHA_FONT_* changes."""
    for cached in (_catalog, font_path, load, devanagari_problem):
        cached.cache_clear()


def role_for(text: str, base: str = "display") -> str:
    return "devanagari" if has_devanagari(text) else base
