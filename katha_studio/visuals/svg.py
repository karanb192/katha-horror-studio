"""Minimal SVG building blocks and the cairosvg rasterizer.

Scenes are drawn in a 1080x1920 design space with a bleed margin on every side
so the camera can pan and zoom without ever showing an edge.
"""

from __future__ import annotations

import io
import itertools
import random

import cairosvg
from PIL import Image

DESIGN_W = 1080
DESIGN_H = 1920
BLEED = 0.10
CANVAS_X0 = -DESIGN_W * BLEED
CANVAS_Y0 = -DESIGN_H * BLEED
CANVAS_W = DESIGN_W * (1 + 2 * BLEED)
CANVAS_H = DESIGN_H * (1 + 2 * BLEED)

OUTLINE = "#160e0c"

_ids = itertools.count(1)


def uid(prefix: str = "k") -> str:
    return f"{prefix}{next(_ids)}"


def group(body: str, x: float = 0, y: float = 0, s: float = 1.0, rot: float = 0,
          flip: bool = False, opacity: float | None = None) -> str:
    sx = -s if flip else s
    tf = f"translate({x:.1f},{y:.1f})"
    if rot:
        tf += f" rotate({rot:.1f})"
    if s != 1.0 or flip:
        tf += f" scale({sx:.4f},{s:.4f})"
    op = f' opacity="{opacity:.3f}"' if opacity is not None else ""
    return f'<g transform="{tf}"{op}>{body}</g>'


def stroke(width: float = 7, color: str = OUTLINE) -> str:
    return (f'stroke="{color}" stroke-width="{width}" stroke-linejoin="round" '
            f'stroke-linecap="round"')


def linear(stops: list[tuple[float, str]], x1=0, y1=0, x2=0, y2=1) -> tuple[str, str]:
    """Return (id, defs) for a bounding-box linear gradient."""
    gid = uid("lg")
    body = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in stops)
    return gid, (f'<defs><linearGradient id="{gid}" x1="{x1}" y1="{y1}" x2="{x2}" '
                 f'y2="{y2}">{body}</linearGradient></defs>')


def radial(stops: list[tuple[float, str, float]], cx=0.5, cy=0.5, r=0.5) -> tuple[str, str]:
    gid = uid("rg")
    body = "".join(
        f'<stop offset="{o}" stop-color="{c}" stop-opacity="{a}"/>' for o, c, a in stops)
    return gid, (f'<defs><radialGradient id="{gid}" cx="{cx}" cy="{cy}" r="{r}">{body}'
                 f'</radialGradient></defs>')


def clip(shape_svg: str) -> tuple[str, str]:
    cid = uid("cp")
    return cid, f'<defs><clipPath id="{cid}">{shape_svg}</clipPath></defs>'


def full_rect(fill: str, opacity: float = 1.0) -> str:
    """A rect that overshoots the canvas so its edge never antialiases into view."""
    return (f'<rect x="{CANVAS_X0 - 40}" y="{CANVAS_Y0 - 40}" width="{CANVAS_W + 80}" '
            f'height="{CANVAS_H + 80}" fill="{fill}" opacity="{opacity}"/>')


def document(body: str, view: tuple[float, float, float, float] | None = None) -> str:
    x, y, w, h = view or (CANVAS_X0, CANVAS_Y0, CANVAS_W, CANVAS_H)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {w} {h}">'
            f'{body}</svg>')


def rasterize(svg: str, width: int, height: int) -> Image.Image:
    png = cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=int(width),
                           output_height=int(height))
    with Image.open(io.BytesIO(png)) as image:
        return image.convert("RGBA")


def rng(*seed_parts) -> random.Random:
    return random.Random("|".join(str(p) for p in seed_parts))
