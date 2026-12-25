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


@functools.lru_cache(maxsize=None)
def font_path(role: str) -> str | None:
    """Best available font file for a role, or None when only the built-in font exists."""
    override = os.environ.get(f"KATHA_FONT_{role.upper()}")
    if override and os.path.exists(override):
        return override
    for family, style in ROLE_PREFERENCES.get(role, ROLE_PREFERENCES["display"]):
        path = _match(family, style)
        if path:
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


def can_shape_devanagari() -> bool:
    """Devanagari needs complex shaping (raqm) and a font that covers it."""
    if not features.check("raqm"):
        return False
    path = font_path("devanagari")
    if not path:
        return False
    try:
        return ImageFont.truetype(path, 40).getmask("क").getbbox() is not None
    except OSError:
        return False


def role_for(text: str, base: str = "display") -> str:
    return "devanagari" if has_devanagari(text) else base
