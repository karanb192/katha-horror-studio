"""Presets beyond the flagship story: village exteriors, props and western documentary sets."""

from __future__ import annotations

import math
import re

from . import props
from .characters import LOOKS
from .scenes import Layer, SceneArt, _diya_light, _flame, _viewer, preset
from .svg import OUTLINE, clip, full_rect, group, linear, radial, rng, stroke

# Oversize extents: a little past the canvas bleed so strokes never show an end.
X0, X1, Y0, Y1 = -140.0, 1220.0, -220.0, 2140.0

Point = tuple[float, float]


def _num(p: dict, key: str, default: float, lo: float, hi: float) -> float:
    try:
        value = float(p.get(key, default))
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, value)) if math.isfinite(value) else default


def _flag(p: dict, key: str, default: bool = False) -> bool:
    value = p.get(key, default)
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() not in ("", "0", "false", "no", "off", "none")
    return bool(value)


def _look(value) -> str | None:
    return value if isinstance(value, str) and value in LOOKS else None


def _p(d: str, fill: str = "none", sw: float = 7, line: str = OUTLINE, extra: str = "") -> str:
    pen = stroke(sw, line) if sw else ""
    return f'<path d="{d}" fill="{fill}" {pen} {extra}/>'


def _r(x: float, y: float, w: float, h: float, fill: str, sw: float = 7, rx: float = 0,
       extra: str = "") -> str:
    pen = stroke(sw) if sw else ""
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" '
            f'fill="{fill}" {pen} {extra}/>')


def _e(cx: float, cy: float, rx: float, ry: float, fill: str, sw: float = 7,
       extra: str = "") -> str:
    pen = stroke(sw) if sw else ""
    return (f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
            f'fill="{fill}" {pen} {extra}/>')


def _poly(points: list[Point]) -> str:
    return "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in points) + " Z"


def _mask(art: str) -> str:
    """Repaint art in black for the emissive pass, where black hides the glow behind it."""
    return re.sub(r'(fill|stroke)="(?!none)[^"]*"', r'\1="#000000"', art)


def _halo(x: float, y: float, r: float, color: str, power: float = 0.6) -> str:
    gid, defs = radial([(0, color, power), (0.35, color, power * 0.4), (1, color, 0)])
    return defs + _e(x, y, r, r, f"url(#{gid})", 0)


def _mist(seed: str, y0: float, y1: float, count: int = 8, color: str = "#c9d8e6",
          power: float = 0.4) -> str:
    r = rng("mist", seed, y0)
    gid, defs = radial([(0, color, power), (0.6, color, power * 0.5), (1, color, 0)])
    return defs + "".join(
        _e(r.uniform(X0, X1), r.uniform(y0, y1), r.uniform(260, 520), r.uniform(28, 64),
           f"url(#{gid})", 0) for _ in range(count))


def _sky(seed: str, horizon: float, moon: tuple[float, float, float] | None = None,
         top: str = "#263c68", low: str = "#7f9cc0", stars: int = 60) -> tuple[str, str]:
    """Night sky as (albedo, emissive)."""
    r = rng("sky", seed)
    gid, defs = linear([(0, top), (1, low)])
    albedo = defs + full_rect(low) + _r(X0, Y0, X1 - X0, horizon - Y0, f"url(#{gid})", 0)
    emit = "".join(
        f'<circle cx="{r.uniform(X0, X1):.0f}" cy="{r.uniform(Y0, horizon - 160):.0f}" '
        f'r="{r.uniform(1.8, 4.6):.1f}" fill="#dce8ff" opacity="{r.uniform(0.35, 0.95):.2f}"/>'
        for _ in range(stars))
    if moon:
        mx, my, mr = moon
        emit += _halo(mx, my, mr * 2.8, "#8fb0e8", 0.45) + _e(mx, my, mr, mr, "#eaf0f7", 0)
        for dx, dy, cr in ((-0.35, -0.2, 0.2), (0.25, 0.3, 0.26), (0.3, -0.42, 0.13),
                           (-0.2, 0.5, 0.12)):
            emit += _e(mx + dx * mr, my + dy * mr, cr * mr, cr * mr * 0.85, "#bccbdd", 0)
    return albedo, emit


def _ridge(seed: str, y: float, amp: float, fill: str, sw: float = 6, step: float = 170) -> str:
    r = rng("ridge", seed, y)
    x, d = X0 - 40, f"M {X0 - 40},{Y1} L {X0 - 40},{y}"
    while x < X1 + 40:
        nx = x + step * r.uniform(0.8, 1.3)
        d += (f" Q {(x + nx) / 2:.0f},{y - amp * r.uniform(0.5, 1.6):.0f} {nx:.0f},"
              f"{y + amp * r.uniform(-0.25, 0.25):.0f}")
        x = nx
    return _p(f"{d} L {x:.0f},{Y1} Z", fill, sw)


def _pine(x: float, base: float, h: float, fill: str = "#2f4d45", light: str = "#47685a",
          sw: float = 6) -> str:
    w = h * 0.24
    out = _r(x - h * 0.03, base - h * 0.14, h * 0.06, h * 0.16, "#4a3526", sw * 0.7)
    for k in range(4):
        ty = base - h + h * 0.19 * k
        by = ty + h * 0.32
        half = w * (0.42 + 0.2 * k)
        out += _p(f"M {x:.0f},{ty:.0f} L {x + half:.0f},{by:.0f} L {x + half * 0.45:.0f},"
                  f"{by - h * 0.025:.0f} L {x:.0f},{by + h * 0.02:.0f} L {x - half * 0.45:.0f},"
                  f"{by - h * 0.025:.0f} L {x - half:.0f},{by:.0f} Z", fill, sw)
        out += _p(f"M {x - half * 0.12:.0f},{ty + h * 0.08:.0f} L {x - half * 0.5:.0f},"
                  f"{by - h * 0.05:.0f}", sw=max(2, sw * 0.7), line=light)
    return out


def _foliage(circles: list[tuple[float, float, float]], fill: str, light: str) -> str:
    """Leaf mass: one shared outline around overlapping blobs, with lit upper curves."""
    out = "".join(_e(x, y, r + 8, r * 0.86 + 8, OUTLINE, 0) for x, y, r in circles)
    out += "".join(_e(x, y, r, r * 0.86, fill, 0) for x, y, r in circles)
    return out + "".join(
        _p(f"M {x - r * 0.6:.0f},{y - r * 0.12:.0f} q {r * 0.12:.0f},{-r * 0.42:.0f} "
           f"{r * 0.52:.0f},{-r * 0.46:.0f} M {x + r * 0.1:.0f},{y + r * 0.2:.0f} "
           f"q {r * 0.2:.0f},{r * 0.12:.0f} {r * 0.36:.0f},{-r * 0.06:.0f}",
           sw=7, line=light, extra='opacity="0.75"') for x, y, r in circles)


def _bare_tree(seed: str, x: float, y: float, h: float, color: str, lean: float = 0) -> str:
    r = rng("bare", seed, x)
    out: list[str] = []

    def grow(x: float, y: float, ang: float, length: float, width: float, depth: int) -> None:
        nx, ny = x + math.cos(ang) * length, y + math.sin(ang) * length
        bx = (x + nx) / 2 + r.uniform(-0.12, 0.12) * length
        out.append(_p(f"M {x:.0f},{y:.0f} Q {bx:.0f},{(y + ny) / 2:.0f} {nx:.0f},{ny:.0f}",
                      sw=round(width, 1), line=color))
        if depth <= 0:
            return
        spread = [-r.uniform(0.35, 0.75), r.uniform(0.35, 0.75)]
        if r.random() < 0.55:
            spread.append(r.uniform(-0.2, 0.2))
        for da in spread:
            grow(nx, ny, ang + da, length * r.uniform(0.62, 0.8), width * 0.6, depth - 1)

    grow(x, y, -math.pi / 2 + lean, h * 0.34, h * 0.065, 5)
    return "".join(out)


def _grass(seed: str, y: float, h: float, fill: str = "#26382c", count: int = 46) -> str:
    """Foreground strip of grass blades running off the bottom of the canvas."""
    r = rng("grass", seed, y)
    d = f"M {X0},{Y1} L {X0},{y:.0f}"
    step = (X1 - X0) / count
    for k in range(count):
        x = X0 + step * k
        d += (f" L {x + step * r.uniform(-0.6, 1.4):.0f},{y - h * r.uniform(0.35, 1):.0f} "
              f"L {x + step:.0f},{y + r.uniform(-8, 16):.0f}")
    return _p(f"{d} L {X1},{Y1} Z", fill, 6)


def _ground(y: float, top: str, low: str, seed: str, marks: str = "#33402f") -> str:
    r = rng("ground", seed)
    gid, defs = linear([(0, top), (1, low)])
    out = defs + _p(f"M {X0},{y + 14} Q 260,{y - 16} 560,{y} T {X1},{y - 6} L {X1},{Y1} "
                    f"L {X0},{Y1} Z", f"url(#{gid})", 7)
    for _ in range(26):
        x, gy = r.uniform(X0, X1), r.uniform(y + 50, 2060)
        out += _p(f"M {x:.0f},{gy:.0f} l -9,-22 M {x + 8:.0f},{gy:.0f} l 2,-30 "
                  f"M {x + 16:.0f},{gy:.0f} l 12,-20", sw=5, line=marks)
    return out


def _person(x: float, foot: float, h: float, fill: str = "#10141c", extra: str = "") -> str:
    """Small shawled standing figure, seen as a silhouette."""
    s = h / 200
    body = _p("M -17,-8 L -19,-56 L 19,-56 L 17,-8 L 22,0 L 3,0 L 1,-50 L -1,-50 L -3,0 L -22,0 Z",
              fill, 5)
    body += _p("M -27,-44 C -35,-84 -40,-122 -22,-140 C -14,-148 -15,-154 -19,-164 "
               "C -24,-204 24,-204 19,-164 C 15,-154 14,-148 22,-140 C 40,-122 35,-84 27,-44 "
               "Q 12,-36 -4,-46 Q -16,-38 -27,-44 Z", fill, 6)
    return f"<g {extra}>{group(body, x, foot, s)}</g>"


def _wall(floor_y: float, seed: str, wall: tuple[str, str], floor: tuple[str, str],
          line: str) -> str:
    """Interior or mud wall with a floor, in colours the shared teal room does not offer."""
    r = rng("plain-wall", seed)
    wid, wdefs = linear([(0, wall[0]), (1, wall[1])])
    fid, fdefs = linear([(0, floor[0]), (1, floor[1])])
    out = wdefs + fdefs + full_rect(wall[1]) + _r(X0, Y0, X1 - X0, floor_y - Y0,
                                                f"url(#{wid})", 0)
    for _ in range(14):
        out += _e(r.uniform(X0, X1), r.uniform(Y0, floor_y - 80), r.uniform(80, 240),
                  r.uniform(30, 100), line, 0, f'opacity="{r.uniform(0.05, 0.14):.2f}"')
    for _ in range(5):
        x, y = r.uniform(-60, 1140), r.uniform(-100, floor_y - 320)
        d = f"M {x:.0f},{y:.0f}"
        for _ in range(4):
            x, y = x + r.uniform(-40, 40), y + r.uniform(26, 66)
            d += f" L {x:.0f},{y:.0f}"
        out += _p(d, sw=4, line=line, extra='opacity="0.55"')
    out += _r(X0, floor_y, X1 - X0, Y1 - floor_y, f"url(#{fid})", 8)
    for _ in range(14):
        out += _p(f"M {r.uniform(X0, X1):.0f},{r.uniform(floor_y + 40, 2080):.0f} "
                  f"l {r.uniform(40, 140):.0f},0", sw=5, line=line, extra='opacity="0.5"')
    return out


def _hut(x: float, base: float, w: float, seed: str, lit: bool) -> tuple[str, str]:
    """Thatched mud hut centred on x. Returns (albedo, emissive window)."""
    r = rng("hut", seed, x)
    h, half = w * 0.5, w / 2
    top = base - h
    roof = _p(f"M {x - half * 1.32:.0f},{top + h * 0.2:.0f} Q {x - half * 0.7:.0f},"
              f"{top - h * 0.3:.0f} {x - half * 0.3:.0f},{top - h * 0.86:.0f} "
              f"Q {x:.0f},{top - h * 0.98:.0f} {x + half * 0.3:.0f},{top - h * 0.86:.0f} "
              f"Q {x + half * 0.7:.0f},{top - h * 0.3:.0f} {x + half * 1.32:.0f},"
              f"{top + h * 0.2:.0f} Q {x:.0f},{top + h * 0.34:.0f} {x - half * 1.32:.0f},"
              f"{top + h * 0.2:.0f} Z", "#b08c4e", 8)
    straw = ""
    for k in range(-5, 6):
        jitter = r.uniform(-6, 6)
        straw += (f"M {x + k * half * 0.06:.0f},{top - h * 0.74:.0f} Q "
                  f"{x + k * half * 0.12 + jitter:.0f},{top - h * 0.3:.0f} "
                  f"{x + k * half * 0.22:.0f},{top + h * 0.13:.0f} ")
    roof += _p(straw, sw=max(3, w * 0.012), line="#6f5427")
    wall = _p(f"M {x - half:.0f},{top:.0f} L {x + half:.0f},{top:.0f} L {x + half * 1.05:.0f},"
              f"{base:.0f} L {x - half * 1.05:.0f},{base:.0f} Z", "#a8744c", 8)
    wall += _r(x - half * 1.05, base - h * 0.16, w * 1.05, h * 0.16, "#74492f", 5)
    dw, wx, wy, ws = w * 0.2, x + half * 0.28, base - h * 0.68, w * 0.18
    wall += _r(x - half * 0.56, base - h * 0.68, dw, h * 0.68, "#2a1a12", 6)
    wall += _r(wx, wy, ws, ws, "#1b1a20", 6)
    emit = ""
    if lit:
        emit = (_r(wx, wy, ws, ws, "#ffbd55", 0) + _halo(wx + ws / 2, wy + ws / 2, ws * 1.9,
                                                       "#ff9a3c", 0.5)
                + _p(f"M {wx + ws / 2:.0f},{wy:.0f} l 0,{ws:.0f} M {wx:.0f},{wy + ws / 2:.0f} "
                     f"l {ws:.0f},0", sw=max(4, w * 0.018), line="#000000"))
    return wall + roof, emit


@preset("village_night", "Moonlit village of thatched mud huts under a huge tree",
        params="lit_window:bool, figure:bool")
def village_night(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    lit = _flag(p, "lit_window", True)
    sky, sky_emit = _sky(seed, 900, (690, 330, 104))
    hills = (_ridge(seed + "a", 790, 150, "#5d78a0", 5, 260)
             + _ridge(seed + "b", 860, 90, "#46607c", 6, 200))
    ground = _ground(900, "#7f8a5c", "#3d4a35", seed)
    path = _p("M 560,912 C 520,980 640,1030 580,1130 C 500,1280 250,1500 160,2140 L 900,2140 "
              "C 860,1600 800,1360 740,1200 C 700,1080 620,1000 610,912 Z", "#b59a6d", 6,
              "#6d5a3d")
    h3, _ = _hut(405, 948, 190, seed, False)
    h2, e2 = _hut(890, 1040, 330, seed, lit)
    h1, e1 = _hut(225, 1100, 360, seed, lit)
    trunk = _p("M -60,1120 C 20,900 0,640 -40,360 L 110,300 C 96,460 130,560 100,700 "
               "C 90,860 120,1000 170,1120 Z", "#5a4130", 9)
    trunk += _p("M 20,1080 C 60,880 40,700 34,480 M 78,1060 C 60,900 84,760 76,560", sw=7,
                line="#382619")
    leaves = _foliage([(-60, 130, 210), (150, 40, 200), (330, 130, 150), (60, 300, 170),
                       (240, 270, 130), (-80, 380, 130)], "#2f4a3c", "#5a7a5c")
    roots = _p("M 180,340 q 10,120 -6,210 M 262,340 q -12,90 4,170 M 330,250 q 8,90 -4,150",
               sw=6, line="#4a3728")
    front = hills + ground + path + h3 + _mist(seed, 900, 980, 7) + h2 + trunk + roots + h1
    if _flag(p, "figure"):
        front += (_e(600, 1068, 62, 12, "#1c2018", 0, 'opacity="0.6"')
                  + _person(600, 1068, 150))
    front += leaves + _mist(seed, 1060, 1230, 7, power=0.32)
    fence = "".join(_p(f"M {x},{2140} L {x + 6},{1640 + (x * 7) % 50} l 22,-24 l 20,26 "
                       f"L {x + 46},2140 Z", "#5b4431", 7) for x in range(-130, 1220, 170))
    fence = (_p("M -140,1760 L 1220,1730 M -140,1890 L 1220,1870", sw=30)
             + _p("M -140,1760 L 1220,1730 M -140,1890 L 1220,1870", sw=17, line="#6d533b")
             + fence)
    lights = [{"kind": "moon", "x": 690, "y": 400, "r": 900}]
    if lit:
        lights += [{"kind": "lamp", "x": 306, "y": 1010, "r": 130, "power": 0.6},
                   {"kind": "lamp", "x": 966, "y": 960, "r": 120, "power": 0.6}]
    return SceneArt(
        [Layer("bg", sky + front, emit=sky_emit + _mask(hills + ground + h3 + h2 + trunk + roots
                                                       + h1 + leaves) + e2 + e1),
         Layer("fg", fence + _grass(seed, 1860, 130), parallax=1.4, casts_shadow=True)],
        lights=lights, focus=(560, 860), roi=(60, 200, 1020, 1240))


def _stones(cx: float, top: float, rx: float, ry: float, h: float, seed: str) -> str:
    """Courses of rounded stones wrapped around a cylinder."""
    r = rng("stones", seed)
    out, rows = "", 4
    for row in range(rows):
        t0, t1 = row / rows, (row + 1) / rows
        a = math.pi - (0.12 if row % 2 else 0.0)
        while a > 0.02:
            b = max(0.0, a - r.uniform(0.28, 0.42))
            pts = []
            for ang, t in ((a, t0), ((a + b) / 2, t0), (b, t0), (b, t1), ((a + b) / 2, t1),
                           (a, t1)):
                pts.append((cx + math.cos(ang) * rx, top + math.sin(ang) * ry + h * t))
            out += _p(_poly(pts), r.choice(("#8b9096", "#9ba0a2", "#7b8188", "#a4a49c")), 6)
            a = b
    return out


@preset("well_night", "Old stone well with a pulley frame, rope and bucket under the moon",
        params="rope_taut:bool, hand:bool")
def well_night(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    taut = _flag(p, "rope_taut")
    sky, sky_emit = _sky(seed, 860, (820, 290, 100))
    trees = _bare_tree(seed, 60, 900, 760, "#27323a", 0.06)
    back = (_ridge(seed, 800, 110, "#4c6484", 5, 240) + trees
            + _ground(870, "#77835a", "#38452f", seed))
    cx, rim, rx, ry = 540.0, 850.0, 300.0, 78.0
    frame = ""
    for x, foot in ((250, 866), (830, 866)):
        frame += _p(f"M {x - 22},{foot} L {x - 18},330 L {x + 18},330 L {x + 22},{foot} Z",
                    "#8a5a32", 8)
        frame += _p(f"M {x - 4},400 q 8,160 0,380", sw=5, line="#4f2f17")
    frame += _p("M 250,470 L 350,372 M 830,470 L 730,372", sw=30)
    frame += _p("M 250,470 L 350,372 M 830,470 L 730,372", sw=16, line="#7a4d29")
    frame += _r(180, 326, 720, 48, "#9b6a3c", 8, 8)
    frame += _p("M 220,350 l 180,0 M 640,346 l 210,0", sw=5, line="#5e3a1d")
    wheel = _p("M 540,372 L 540,440", sw=16, line="#2b2f33")
    wheel += _e(cx, 456, 66, 66, "#6a4527", 8) + _e(cx, 456, 48, 48, "#a87543", 6)
    wheel += _p("M 540,412 L 540,500 M 496,456 L 584,456", sw=7) + _e(cx, 456, 13, 13, "#33383c")
    hole = (_e(cx, rim + 330, 390, 80, "#1d261c", 0, 'opacity="0.55"')
            + _stones(cx, rim, rx, ry, 300, seed) + _e(cx, rim, rx + 24, ry + 18, "#b0b3ae", 8)
            + _e(cx, rim + 4, rx - 42, ry - 16, "#0a0f14", 8))
    joints = ""
    for k in range(18):
        a = k / 18 * 2 * math.pi + 0.1
        joints += (f"M {cx + math.cos(a) * (rx - 40):.0f},{rim + 4 + math.sin(a) * (ry - 14):.0f} "
                   f"L {cx + math.cos(a) * (rx + 22):.0f},{rim + math.sin(a) * (ry + 16):.0f} ")
    hole += _p(joints, sw=5)

    def rope(d: str) -> str:
        return (_p(d, sw=20) + _p(d, sw=11, line="#cfa968")
                + _p(d, sw=11, line="#8d6c3a", extra='stroke-dasharray="3 16"'))

    if taut:
        load = rope(f"M 600,456 L 600,{rim + 10}") + rope("M 480,456 L 262,700")
        load += rope("M 236,690 l 34,18 M 232,712 l 38,16 M 232,734 l 38,12")
        load += _p("M 566,560 l 0,110 M 634,540 l 0,130 M 634,712 l 0,60 M 566,706 l 0,50",
                   sw=6, line="#e8eef5", extra='opacity="0.65"')
    else:
        load = rope("M 600,456 L 600,640") + rope("M 480,456 C 470,620 380,640 300,600 "
                                                 "C 250,580 240,660 250,740")
        load += _p("M 546,706 C 550,610 650,610 654,706", sw=9)
        load += _p("M 536,700 L 556,806 Q 600,824 644,806 L 664,700 Z", "#8b959b", 8)
        load += _e(600, 700, 64, 16, "#2c3338", 7)
        load += _p("M 546,748 Q 600,766 654,748", sw=8, line="#5b656b")
    back += frame + hole + wheel + load
    if _flag(p, "hand"):
        back += _well_hand(410, rim + ry - 12)
    fg = _grass(seed, 1800, 210)
    return SceneArt(
        [Layer("bg", sky + back + _mist(seed, 1130, 1300, 6, power=0.3),
               emit=sky_emit + _mask(back)),
         Layer("fg", fg, parallax=1.4, casts_shadow=True)],
        lights=[{"kind": "moon", "x": 760, "y": 420, "r": 900}], focus=(540, 760),
        roi=(120, 220, 960, 1240))


def _well_hand(x: float, y: float) -> str:
    """Pale long-fingered hand coming out of the well and hooked over its near rim."""
    skin, shade = "#dfe6dc", "#94a49c"
    gid, gdefs = linear([(0, "#0a0f14"), (0.4, "#4a595d"), (1, skin)])
    out = gdefs + _p("M 0,-92 L 88,-92 C 78,-66 66,-46 66,-6 L -60,-6 C -58,-40 -20,-60 0,-92 Z",
                     f"url(#{gid})", 0)
    out += _p("M 62,-14 C 100,-18 132,4 136,38 C 136,54 118,56 110,42 C 100,28 84,24 56,24 Z",
              skin, 7)
    for dx, length, lean in ((-50, 84, 13), (-17, 116, 4), (17, 112, -4), (49, 80, -13)):
        body = _p(f"M -17,-20 C -19,10 -13,{length * 0.3:.0f} -14,{length * 0.45:.0f} "
                  f"C -15,{length * 0.6:.0f} -9,{length * 0.8:.0f} -5,{length} "
                  f"Q 0,{length + 12} 5,{length} C 9,{length * 0.8:.0f} 15,{length * 0.6:.0f} "
                  f"14,{length * 0.45:.0f} C 13,{length * 0.3:.0f} 19,10 17,-20 Z", skin, 7)
        body += _p(f"M -7,{length * 0.45:.0f} q 7,6 14,0", sw=4, line=shade)
        body += _p(f"M -5,{length - 14} Q 0,{length - 22} 5,{length - 14} L 2,{length + 6} "
                   f"L -2,{length + 6} Z", "#4b4a4c", 3)
        out += group(body, dx, 0, 1, lean)
    # Covers the finger roots so knuckles read as one hand.
    out += _p("M -62,-8 C -70,-46 -30,-62 0,-60 C 40,-62 74,-44 66,-8 Q 50,14 33,-4 Q 17,14 0,-2 "
              "Q -17,14 -33,-4 Q -50,14 -62,-8 Z", skin, 0)
    out += _p("M -66,6 C -70,-30 -52,-46 -26,-60 M 70,-2 C 70,-26 74,-42 80,-58", sw=7)
    out += _p("M -58,-6 q 8,-12 18,0 M -26,-10 q 9,-12 18,0 M 8,-10 q 9,-12 18,0 "
              "M 40,-6 q 8,-12 18,0 M -16,-24 L 14,-52 M 18,-24 L 34,-56", sw=4, line=shade)
    return group(out, x, y, 1.2)


def _slipper(x: float, y: float, s: float, color: str, flip: bool, rot: float) -> str:
    body = _p("M -30,-70 C -34,-108 28,-116 34,-66 C 38,-30 24,0 26,38 C 26,74 -24,76 -26,38 "
              "C -26,4 -28,-30 -30,-70 Z", "#c79a62", 7)
    body += _p("M -14,40 q 14,14 28,0", sw=4, line="#8a6238")
    body += _p("M -4,-84 C -10,-50 -26,-36 -32,-22 M -4,-84 C 8,-56 24,-44 33,-26", sw=21)
    body += _p("M -4,-84 C -10,-50 -26,-36 -32,-22 M -4,-84 C 8,-56 24,-44 33,-26", sw=11,
               line=color)
    return group(body, x, y, s, rot, flip=flip)


@preset("door_slippers", "Closed door on a mud wall with slippers lined up and a lantern",
        params="pairs:int 1-4, wet:bool")
def door_slippers(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    pairs = int(_num(p, "pairs", 3, 1, 4))
    ground_y = 850.0
    bg = _wall(ground_y, seed, ("#b98256", "#8d5a3a"), ("#8b7354", "#4a3a2b"), "#5a3622")
    bg += _p(f"M {X0},{ground_y - 84} L {X1},{ground_y - 84}", sw=11, line="#efe3c8",
             extra='stroke-dasharray="2 30"')
    door_svg, _ = props.door(540, 220, 420, 620, is_open=False)
    bg += door_svg
    bg += _p("M 540,220 L 540,840", sw=11)
    for x in (512, 568):
        bg += _e(x, 560, 22, 26, "none", 13) + _e(x, 534, 12, 12, "#c79a3a", 5)
    # Marigold and mango-leaf string over the lintel.
    toran = _p("M 300,170 Q 540,264 780,170", sw=6, line="#6d5a2d")
    for k in range(13):
        t = k / 12
        x, y = 300 + 480 * t, 170 + 4 * 47 * t * (1 - t)
        toran += (_p(f"M {x:.0f},{y:.0f} q -16,30 0,58 q 16,-28 0,-58 Z", "#4f7a3a", 5)
                  if k % 2 else _e(x, y + 10, 17, 17, "#eda02c", 5))
    bg += toran
    if _flag(p, "wet"):
        r = rng("wet", seed)
        for k in range(9):
            t = k / 8
            side = -1 if k % 2 else 1
            s = 1.35 - 0.62 * t
            x = 960 - 250 * t ** 1.6 + side * 46 * s
            y = 1690 - 835 * t ** 0.72
            foot = _p("M -20,-34 C -26,-66 24,-70 26,-34 C 28,-8 14,6 18,34 C 18,62 -18,62 "
                      "-18,34 C -16,8 -14,-8 -20,-34 Z", "#2c3034", 0)
            foot += "".join(_e(-20 + 11 * j, -72 - (6, 9, 7, 3, -3)[j], 7.5 - j * 0.6, 9,
                               "#2c3034", 0) for j in range(5))
            foot += _p("M -8,-44 q 8,-12 20,-4", sw=6, line="#c6dcea")
            foot += _e(r.uniform(28, 46), r.uniform(-20, 40), 8, 5, "#2c3034", 0)
            bg += group(foot, x, y, s, -10, flip=side < 0, opacity=0.85)
    colors = ("#b5301f", "#2f6f86", "#d79a2b", "#6a3b7a")
    for k in range(pairs):
        cx = 540 + (k - (pairs - 1) / 2) * 176 - (110 if _flag(p, "wet") else 0)
        y, s = 1010.0, (1.0, 0.95, 0.72, 0.9)[k]
        bg += _e(cx + 8, y + 52 * s, 84 * s, 22, "#2b2016", 0, 'opacity="0.5"')
        bg += (_slipper(cx - 38 * s, y, s, colors[k], False, -3)
               + _slipper(cx + 38 * s, y, s, colors[k], True, 4))
    lx, ly, ls = 910.0, 520.0, 1.35
    bracket = _p(f"M 1010,300 L {lx},300 L {lx},{ly - 160 * ls:.0f}", sw=14, line="#33302e")
    bracket += _p("M 1010,250 L 1010,370 M 1010,360 Q 960,350 950,304", sw=12, line="#33302e")
    bg += bracket + props.lantern(lx, ly, ls)
    flame = (lx, ly + 2)
    return SceneArt(
        [Layer("bg", bg), Layer("fg", _grass(seed, 1930, 110, "#3a3f28"), parallax=1.4,
                                casts_shadow=True)],
        lights=[{"kind": "lamp", "x": lx, "y": ly - 40, "power": 1.0, "r": 560},
                {"kind": "moon", "x": 200, "y": 900, "r": 700, "power": 0.4}],
        flames=[_flame(*flame, scale=1.35)], focus=(540, 860), roi=(120, 160, 1040, 1180))


@preset("kitchen_rotis", "Clay stove with embers beside a brass thali stacked with rotis",
        params="count:int, missing:bool")
def kitchen_rotis(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    r = rng("rotis", seed)
    count = int(_num(p, "count", 7, 1, 14))
    floor_y = 700.0
    bg = _wall(floor_y, seed, ("#8a6a4c", "#6b4a35"), ("#8a6246", "#4a3122"), "#38231a")
    bg += props.shelf(640, 330, 340)
    soot = radial([(0, "#1c120e", 0.75), (1, "#1c120e", 0)])
    bg += soot[1] + _e(270, 430, 330, 420, f"url(#{soot[0]})", 0)
    cx, top = 270.0, 640.0
    stove = _e(cx, 968, 270, 42, "#22140d", 0, 'opacity="0.6"')
    stove += _p(f"M 40,960 C 30,800 40,690 80,{top} L 460,{top} C 500,690 510,800 500,960 Z",
                "#b8683d", 9)
    stove += _e(cx, top, 190, 42, "#cf8152", 8) + _e(cx, top, 140, 28, "#24120c", 7)
    mouth = "M 150,956 L 150,846 C 150,740 390,740 390,846 L 390,956 Z"
    stove += _p(mouth, "#1b0d08", 9)
    stove += _p("M 70,740 q 20,-50 50,-60 M 440,790 q 20,60 10,110", sw=7, line="#7d3f22")
    logs = "".join(_p(f"M {x},{y} l {dx},{dy}", sw=w) + _p(f"M {x},{y} l {dx},{dy}", sw=w - 13,
                                                           line="#7a4a2a")
                   for x, y, dx, dy, w in ((180, 990, 90, -76, 44), (366, 996, -86, -78, 42),
                                           (274, 1010, 4, -86, 46)))
    embers = _halo(cx, 910, 120, "#ff5a1c", 0.6)
    for _ in range(26):
        embers += _e(r.uniform(172, 368), r.uniform(886, 940), r.uniform(9, 20),
                     r.uniform(7, 13), r.choice(("#ff5a1c", "#ff8a2a", "#ffc04a", "#d8360f")), 0)
    tawa = (_p("M 440,596 L 570,560", sw=26) + _p("M 440,596 L 570,560", sw=12, line="#454b50")
            + _e(cx, 612, 196, 44, "#2e3337", 8) + _e(cx, 602, 164, 31, "#474e53", 5)
            + _e(cx, 598, 112, 21, "#e0b878", 6) + _e(240, 596, 16, 5, "#8a5426", 0)
            + _e(306, 602, 20, 5, "#8a5426", 0))
    bg += stove + tawa + logs
    tx, ty = 704.0, 990.0
    thali = (_e(tx + 10, ty + 40, 330, 66, "#22140d", 0, 'opacity="0.6"')
             + _e(tx, ty + 16, 316, 78, "#a8761f", 9) + _e(tx, ty, 316, 78, "#e6b53f", 8)
             + _e(tx, ty + 4, 270, 58, "#c9952c", 6)
             + _p(f"M {tx - 270},{ty - 24} Q {tx - 150},{ty - 66} {tx},{ty - 68}", sw=7,
                  line="#fff0b0"))
    pitch = min(27.0, 230.0 / count)
    for k in range(count):
        x, y = tx + r.uniform(-10, 10), ty - 8 - k * pitch
        rx, ry = 204 + r.uniform(-10, 8), 50.0
        if k == count - 1 and _flag(p, "missing"):
            thali += _torn_roti(x, y - pitch + 8)
            continue
        # The rim is a full pitch thick so each roti shows as exactly one countable band.
        face = y - pitch
        thali += _p(f"M {x - rx:.0f},{face:.0f} L {x - rx:.0f},{y:.0f} A {rx:.0f},{ry} 0 0 0 "
                    f"{x + rx:.0f},{y:.0f} L {x + rx:.0f},{face:.0f} Z", "#d9ab69", 6)
        thali += _e(x, face, rx, ry, "#ecc98c", 6)
        if k == count - 1:
            for dx, dy, sr in ((-96, -8, 24), (-20, 16, 30), (62, -14, 26), (112, 12, 18),
                               (-50, -26, 16), (24, -32, 14)):
                thali += _e(x + dx, face + dy, sr, sr * 0.36, "#9a5f2c", 0)
    tongs = "M 90,1046 C 180,1104 330,1132 470,1126 M 90,1046 C 200,1060 340,1078 474,1096"
    bg += thali + _p(tongs, sw=22) + _p(tongs, sw=11, line="#a9b4ba")
    bg += _e(90, 1046, 17, 14, "#7c868c", 6)
    return SceneArt(
        [Layer("bg", bg, emit=embers + _mask(logs))],
        lights=[_diya_light(cx, 900, power=0.7, r=420),
                {"kind": "lamp", "x": 900, "y": 560, "r": 430, "power": 0.45}],
        flames=[_flame(226, 916, 0.8), _flame(270, 912, 1.15), _flame(314, 917, 0.75)],
        focus=(620, 880), roi=(40, 440, 1050, 1200))


def _torn_roti(x: float, y: float) -> str:
    """Top roti with a toothed bite out of the near side; the stack shows through the gap."""
    d = (f"M {x - 200},{y} A 200,54 0 1 1 {x + 188},{y + 16} L {x + 150},{y + 20} "
         f"q -22,-2 -26,-18 q -24,4 -38,-10 q -20,8 -40,-4 q -22,12 -42,4 q -8,18 -34,18 "
         f"q 2,16 -22,24 L {x - 62},{y + 51} A 200,54 0 0 1 {x - 200},{y} Z")
    out = (_p(d, "#a87438", 7, extra='transform="translate(0,12)"') + _p(d, "#f2d59c", 7))
    for dx, dy, sr in ((-120, 0, 24), (-60, -28, 20), (40, -34, 24), (120, -18, 17)):
        out += _e(x + dx, y + dy, sr, sr * 0.36, "#9a5f2c", 0)
    for dx, dy in ((40, 112), (92, 124), (128, 104), (4, 128)):
        out += _e(x + dx, 918 + dy, 11, 7, "#ecc98c", 4)
    return out


def _curve(points: list[Point], steps: int = 24) -> list[Point]:
    """Catmull-Rom samples through the control points."""
    pts = [points[0], *points, points[-1]]
    out = []
    for i in range(1, len(pts) - 2):
        a, b, c, d = pts[i - 1:i + 3]
        for k in range(steps):
            t = k / steps
            out.append(tuple(
                0.5 * (2 * b[j] + (c[j] - a[j]) * t + (2 * a[j] - 5 * b[j] + 4 * c[j] - d[j])
                       * t * t + (3 * b[j] - a[j] - 3 * c[j] + d[j]) * t ** 3)
                for j in (0, 1)))
    return out + [points[-1]]


def _braid(points: list[Point], w0: float, w1: float) -> str:
    """Three-strand plait along a curve, ending in a red tie and a loose tuft."""
    line = _curve(points)
    total = sum(math.dist(a, b) for a, b in zip(line, line[1:]))
    out, run, due, side = "", 0.0, 0.0, 1
    angle = math.pi / 2
    for (x, y), (nx, ny) in zip(line, line[1:]):
        step = math.dist((x, y), (nx, ny))
        if step > 0.01:
            angle = math.atan2(ny - y, nx - x)
        if run >= due:
            w = w0 + (w1 - w0) * run / total
            lobe = _p(f"M {-w * 0.62:.1f},{side * w * 0.52:.1f} C {-w * 0.3:.1f},"
                      f"{side * w * 0.98:.1f} {w * 0.6:.1f},{side * w * 0.72:.1f} "
                      f"{w * 0.78:.1f},{-side * w * 0.2:.1f} C {w * 0.3:.1f},"
                      f"{-side * w * 0.42:.1f} {-w * 0.4:.1f},{-side * w * 0.1:.1f} "
                      f"{-w * 0.62:.1f},{side * w * 0.52:.1f} Z",
                      "#aaa69e" if side > 0 else "#96928a", max(4, w * 0.12))
            lobe += _p(f"M {-w * 0.3:.1f},{side * w * 0.52:.1f} Q {w * 0.2:.1f},"
                       f"{side * w * 0.46:.1f} {w * 0.52:.1f},0", sw=max(2.5, w * 0.06),
                       line="#64615b")
            out += group(lobe, x, y, 1, math.degrees(angle))
            due += w * 0.62
            side = -side
        run += step
    ex, ey = line[-1]
    end = _p(f"M {w1 * 0.3:.0f},{-w1 * 0.5:.0f} Q {w1 * 1.6:.0f},{-w1 * 0.9:.0f} {w1 * 2.6:.0f},"
             f"{-w1 * 0.1:.0f} Q {w1 * 1.6:.0f},{w1 * 0.8:.0f} {w1 * 0.3:.0f},{w1 * 0.5:.0f} Z",
             "#aaa69e", 6)
    end += _r(-w1 * 0.3, -w1 * 0.62, w1 * 0.75, w1 * 1.24, "#c22a20", 6, 6)
    return out + group(end, ex, ey, 1, math.degrees(angle))


@preset("braid_back", "Old woman sitting with her back to us, grey braid trailing on the floor",
        params="length: long|very_long, moving:bool", painted="room")
def braid_back(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    very = p.get("length") == "very_long"
    look = LOOKS["dadi"]
    bg = props.room_wall(seed, floor_y=800)
    niche_svg, niche_flame = props.niche(150, 300)
    bg += niche_svg
    cloth, shade = "#a5957a", "#6f624e"
    body = _e(500, 1010, 420, 60, "#1a100b", 0, 'opacity="0.6"')
    # Folded knees first, then the torso and arms over them.
    body += _p("M 300,850 C 180,850 70,930 84,1000 C 100,1056 900,1056 916,1000 "
               "C 930,930 820,850 700,850 Z", cloth, 9)
    body += _p("M 90,1004 C 300,1056 700,1056 910,1004", sw=15, line=look["border"])
    body += _p("M 250,900 C 210,930 170,950 150,990 M 340,930 C 320,970 300,990 290,1026 "
               "M 750,900 C 790,930 830,950 850,990 M 660,930 C 680,970 700,990 710,1026",
               sw=8, line=shade)
    torso = ("M 446,486 C 420,520 330,526 288,580 C 246,640 230,760 214,850 C 210,890 260,910 "
             "300,896 C 320,930 680,930 700,896 C 740,910 790,890 786,850 C 770,760 754,640 "
             "712,580 C 670,526 580,520 554,486 Z")
    cid, cdefs = clip(_p(torso, "#000", 0))
    body += cdefs + _p(torso, look["blouse"], 9)
    body += (f'<g clip-path="url(#{cid})">'
             + _p("M 740,540 L 560,480 L 200,800 L 200,960 L 800,960 L 800,700 Z", cloth, 7)
             + _p("M 562,484 L 200,804", sw=17, line=look["border"])
             + _p("M 620,560 C 560,680 460,780 330,860 M 690,620 C 640,740 580,830 470,900 "
                  "M 640,820 C 630,860 610,890 590,910", sw=8, line=shade)
             + "</g>" + _p(torso, "none", 9))
    body += _p("M 330,690 C 322,780 312,850 300,896 M 670,690 C 678,780 688,850 700,896", sw=8)
    neck = _p("M 458,430 L 448,500 Q 500,530 552,500 L 542,430 Z", look["skin"], 7)
    head = "".join(_e(x, 380, 18, 27, look["skin"], 6) + _e(x, 412, 9, 9, "#e3a93b", 4)
                   for x in (392, 608))
    head += _p("M 390,384 C 366,206 634,206 610,384 C 606,440 566,470 530,484 Q 500,500 470,484 "
               "C 434,470 394,440 390,384 Z", "#918d86", 8)
    head += _p("M 500,254 L 500,350 M 470,260 C 420,300 410,370 470,440 M 530,260 C 580,300 "
               "590,370 530,440 M 440,276 C 392,330 398,410 464,466 M 560,276 C 608,330 602,410 "
               "536,466 M 488,258 C 462,310 460,360 484,410 M 512,258 C 538,310 540,360 516,410",
               sw=5, line="#5d5a55")
    spine: list[Point] = [(500, 430), (506, 560), (492, 720), (508, 880), (520, 990)]
    if very:
        tail = [(600, 1080), (800, 1090), (960, 1150), (900, 1260), (640, 1270), (330, 1250),
                (130, 1330), (190, 1500), (470, 1560), (760, 1600)]
        lift = [(930, 1600), (1010, 1430), (960, 1200), (1000, 960), (940, 800), (840, 830),
                (850, 930)]
    else:
        tail = [(590, 1070), (740, 1076)]
        lift = [(890, 1070), (980, 960), (920, 830), (960, 690), (890, 600), (810, 650),
                (840, 730)]
    rest = [] if very else [(860, 1056), (960, 1086)]
    path = spine + tail + (lift if _flag(p, "moving") else rest)
    braid = _braid(path, 46, 26 if very else 30)
    return SceneArt(
        [Layer("bg", bg + body + neck + head + braid, keep=body + neck + head + braid)],
        lights=[_diya_light(*niche_flame, power=0.85, r=460),
                {"kind": "lamp", "x": 860, "y": 860, "r": 480, "power": 0.4}],
        flames=[_flame(*niche_flame, scale=1.25)], focus=(520, 700), roi=(80, 210, 1030, 1240))


def _chain(points: list[Point], size: float = 30) -> str:
    line = _curve(points)
    out, run, due, k = "", 0.0, 0.0, 0
    for a, b in zip(line, line[1:]):
        if run >= due:
            ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            if k % 2:
                link = _r(-size * 0.85, -5, size * 1.7, 12, "#8d989e", 6, 6)
            else:
                shape = (f'x="{-size}" y="{-size * 0.56:.0f}" width="{size * 2}" '
                         f'height="{size * 1.12:.0f}" rx="{size * 0.56:.0f}" fill="none"')
                link = (f'<rect {shape} {stroke(20)}/><rect {shape} '
                        f'{stroke(9, "#a9b4ba")}/>')
            out += group(link, *a, 1, ang)
            due += size * 1.35
            k += 1
        run += math.dist(a, b)
    return out


@preset("locked_door", "Heavy wooden door held shut with a chain and a big padlock",
        params="glow:bool, shadow_feet:bool")
def locked_door(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    feet = _flag(p, "shadow_feet")
    glow = _flag(p, "glow") or feet  # the feet are only visible against the lit gap
    x0, x1, top, bottom, floor_y = 250.0, 830.0, 170.0, 990.0, 1030.0
    bg = props.room_wall(seed, floor_y=floor_y)
    bg += _r(x0 - 58, top - 58, x1 - x0 + 116, floor_y - top + 58, props.WOOD_DARK, 10)
    bg += _r(x0 - 92, top - 104, x1 - x0 + 184, 56, props.WOOD, 9, 6)
    bg += _r(x0, top, x1 - x0, floor_y - top, "#0b0806", 8)
    bg += _r(x0, top, x1 - x0, bottom - top, "#a3602a", 9)
    r = rng("planks", seed)
    for k in range(5):
        px = x0 + (x1 - x0) * k / 5
        if k:
            bg += _p(f"M {px:.0f},{top} L {px:.0f},{bottom}", sw=8, line=props.WOOD_DEEP)
        for _ in range(3):
            gy = r.uniform(top + 30, bottom - 190)
            bg += _p(f"M {px + r.uniform(24, 90):.0f},{gy:.0f} q {r.uniform(-12, 12):.0f},70 "
                     f"0,{r.uniform(90, 150):.0f}", sw=5, line="#6d3a14")
    for y in (260, 840):
        bg += _r(x0 - 6, y, x1 - x0 + 12, 58, "#59636a", 8, 4)
        bg += "".join(_e(x0 + 46 + k * 98, y + 29, 13, 13, "#a3adb2", 5) for k in range(6))
    for x in (x0 - 24, x1 + 24):
        bg += _r(x - 26, 500, 52, 92, "#59636a", 7, 8) + _e(x, 546, 25, 25, "none", 13)
    bg += _chain([(x0 - 24, 552), (380, 470), (540, 520), (700, 470), (x1 + 24, 552)])
    bg += _chain([(x0 - 24, 552), (380, 630), (540, 560), (700, 630), (x1 + 24, 552)])
    lock = _p("M -58,0 L -58,-62 C -58,-138 58,-138 58,-62 L 58,0", sw=40)
    lock += _p("M -58,0 L -58,-62 C -58,-138 58,-138 58,-62 L 58,0", sw=23, line="#b9c2c6")
    lock += _r(-98, -14, 196, 168, "#d3a138", 10, 24)
    lock += _p("M -78,14 L -78,120 M -64,8 L 40,8", sw=8, line="#f7dc8d")
    lock += _e(0, 58, 21, 21, "#1a110b", 5) + _p("M -9,66 L -17,112 L 17,112 L 9,66 Z",
                                                 "#1a110b", 5)
    kx, ky = 770.0, 720.0
    plate = _r(kx - 32, ky - 56, 64, 128, "#59636a", 7, 14)
    hole = f"M {kx - 7},{ky} L {kx - 14},{ky + 42} L {kx + 14},{ky + 42} L {kx + 7},{ky} Z"
    bg += plate + _e(kx, ky - 6, 15, 15, "#120b08", 4) + _p(hole, "#120b08", 4)
    bg += group(lock, 540, 610, 1.12)
    emit, lights = "", [{"kind": "lamp", "x": 60, "y": 420, "r": 560, "power": 0.7},
                       {"kind": "moon", "x": 420, "y": 480, "r": 520, "power": 0.75}]
    if glow:
        gap = _r(x0 + 4, bottom + 4, x1 - x0 - 8, floor_y - bottom - 6, "#ffb347", 0)
        gid, gdefs = linear([(0, "#ff9d3a"), (1, "#000000")])
        spill = gdefs + _p(f"M {x0},{floor_y + 4} L {x1},{floor_y + 4} L {x1 + 150},1330 "
                           f"L {x0 - 150},1330 Z", f"url(#{gid})", 0, extra='opacity="0.6"')
        emit = spill + gap
        if feet:
            for fx, side in ((468, -1), (612, 1)):
                emit += _p(f"M {fx - 44},{bottom} L {fx + 44},{bottom} L {fx + 48},{floor_y + 4} "
                           f"L {fx + 78 + side * 38},1330 L {fx - 78 + side * 38},1330 "
                           f"L {fx - 48},{floor_y + 4} Z", "#000000", 0)
        emit += _halo(kx, ky + 12, 90, "#ff9d3a", 0.7) + _e(kx, ky - 6, 13, 13, "#ffd27a", 0)
        emit += _p(hole, "#ffd27a", 0)
        lights.append({"kind": "lamp", "x": 540, "y": 1050, "r": 170, "power": 0.55})
    return SceneArt([Layer("bg", bg, emit=emit)], lights=lights, focus=(540, 660),
                    roi=(130, 60, 950, 1180))


@preset("swing_tree", "Huge old tree with a rope swing hanging in front of the moon",
        params="occupied:bool, tilt:float degrees")
def swing_tree(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    tilt = _num(p, "tilt", 0, -45, 45)
    sky, sky_emit = _sky(seed, 940, (735, 640, 196))
    land = (_ridge(seed, 900, 90, "#4c6484", 5, 260)
            + _ground(960, "#728057", "#35432f", seed))
    tree = _p("M 40,1110 C 130,1040 160,900 140,720 C 120,560 60,420 40,150 L 330,150 "
              "C 330,250 420,290 560,290 C 760,292 940,250 1220,150 L 1220,232 C 1000,330 800,368 "
              "600,372 C 460,380 380,430 372,560 C 360,760 390,960 500,1090 C 420,1070 380,1090 "
              "340,1120 C 300,1070 240,1070 200,1130 C 160,1090 100,1090 40,1110 Z",
              "#6b4d36", 10)
    tree += _p("M 210,1050 C 240,860 220,640 180,420 M 290,1040 C 290,880 300,700 280,480 "
               "C 270,400 320,340 420,340 M 170,860 q 20,-120 -6,-240 M 336,920 q -20,-90 -10,-200 "
               "M 640,330 q 160,2 300,-34", sw=8, line="#3f2b1c")
    tree += _e(248, 640, 30, 48, "#1d120c", 8)
    pivot, seat = 345.0, 545.0
    ropes = ""
    for x in (-86, 86):
        d = f"M {x},-14 L {x},{seat}"
        ropes += _p(d, sw=17) + _p(d, sw=9, line="#d2ad6c")
        ropes += _r(x - 17, -34, 34, 30, "#b08c4e", 6, 8)
    child = ""
    if _flag(p, "occupied"):
        child = _p("M -58,540 C -62,470 -58,420 -34,398 C -50,392 -56,372 -56,350 C -56,282 "
                   "56,282 56,350 C 56,372 50,392 34,398 C 58,420 62,470 58,540 L 44,556 L 42,664 "
                   "L 14,664 L 6,560 L -6,560 L -14,664 L -42,664 L -44,556 Z", "#1b2536", 5)
        child += _p("M -44,424 L -86,372 M 44,424 L 86,372", sw=24, line="#1b2536")
        child = f'<g opacity="0.72">{child}</g>'
    plank = _r(-124, seat, 248, 34, "#a06a38", 8, 6) + _p(f"M -100,{seat + 16} l 150,0", sw=4,
                                                        line="#5e3a1d")
    swing = group(ropes + child + plank, 735, pivot, 1, tilt)
    leaves = _foliage([(-60, 40, 230), (150, -20, 210), (370, 20, 190), (590, 0, 200),
                       (800, 20, 180), (1000, -10, 210), (1160, 70, 170), (40, 190, 130),
                       (480, 130, 110), (930, 140, 120)], "#2f4a3c", "#5a7a5c")
    vines = _p("M 470,200 q 10,150 -4,240 M 540,180 q -12,90 4,130 M 1010,200 q 10,190 -6,300 "
               "M 1070,190 q -10,120 4,190", sw=7, line="#4a3728")
    front = land + tree + swing + vines + leaves
    shadow = _e(735 - math.sin(math.radians(tilt)) * seat, 1060, 130, 18, "#1c2418", 0,
                'opacity="0.5"')
    return SceneArt(
        [Layer("bg", sky + land + shadow + tree + swing + vines + leaves
               + _mist(seed, 990, 1150, 7, power=0.35), emit=sky_emit + _mask(front)),
         Layer("fg", _grass(seed, 1790, 230), parallax=1.4, casts_shadow=True)],
        lights=[{"kind": "moon", "x": 735, "y": 640, "r": 820}], focus=(680, 700),
        roi=(60, 200, 1040, 1150))


@preset("lookout_tower", "Fire lookout tower over a pine ridge at night",
        style="western_documentary", params="second_light:bool")
def lookout_tower(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    r = rng("pines", seed)
    sky, sky_emit = _sky(seed, 940, (190, 230, 58), "#22375f", "#8aa3bd", stars=110)
    far = _ridge(seed + "f", 760, 170, "#6b86a4", 5, 330)
    mid = _ridge(seed + "m", 900, 80, "#4c6878", 5, 240)
    mid += "".join(_pine(x, 930 + r.uniform(-16, 24), r.uniform(100, 170), "#3f5e62", "#587a78",
                         4) for x in range(-120, 1220, 62))
    near = _ridge(seed + "n", 1090, 50, "#3d5243", 7, 260)
    cx, deck, base = 540.0, 560.0, 1100.0
    tower = ""
    legs = ((cx - 130, cx - 205), (cx + 130, cx + 205))

    def leg_x(k: int, y: float) -> float:
        a, b = legs[k]
        return a + (b - a) * (y - deck) / (base - deck)

    levels = [deck, 730, 910, base]
    braces = ""
    for ya, yb in zip(levels, levels[1:]):
        braces += (f"M {leg_x(0, ya):.0f},{ya} L {leg_x(1, yb):.0f},{yb} M {leg_x(1, ya):.0f},"
                   f"{ya} L {leg_x(0, yb):.0f},{yb} M {leg_x(0, yb):.0f},{yb} "
                   f"L {leg_x(1, yb):.0f},{yb} ")
    tower += _p(braces, sw=21) + _p(braces, sw=10, line="#8d6a47")
    posts = "".join(f"M {a},{deck} L {b},{base} " for a, b in legs)
    tower += _p(posts, sw=38) + _p(posts, sw=22, line="#a37a50")
    ladder = f"M 516,{deck} L 508,{base} M 564,{deck} L 572,{base} " + "".join(
        f"M 514,{y} L 566,{y} " for y in range(590, 1090, 34))
    tower += _p(ladder, sw=8, line="#33251a")
    cabin = _r(cx - 170, 350, 340, 200, "#9c6d43", 9)
    cabin += _r(cx - 170, 498, 340, 52, "#7a5231", 7)
    windows = [(cx - 154 + k * 78, 376, 68, 108) for k in range(4)]
    cabin += "".join(_r(x, y, w, h, "#f0c878", 7) for x, y, w, h in windows)
    roof = (_p(f"M {cx - 232},352 L {cx - 40},238 L {cx + 40},238 L {cx + 232},352 Z", "#6d4a3a",
               9) + _p(f"M {cx - 170},330 L {cx - 28},252 M {cx + 170},330 L {cx + 28},252 "
                       f"M {cx},252 L {cx},334", sw=6, line="#41291f")
            + _p(f"M {cx},238 L {cx},140", sw=9) + _e(cx, 138, 9, 9, "#8c9aa0", 5))
    platform = _r(cx - 240, 548, 480, 34, "#8a623d", 9, 4)
    rail = f"M {cx - 232},470 L {cx - 170},470 M {cx + 170},470 L {cx + 232},470 "
    rail += "".join(f"M {cx + s * d},470 L {cx + s * d},548 " for s in (-1, 1)
                    for d in (180, 206, 232))
    tower += cabin + platform + _p(rail, sw=9, line="#33251a") + roof
    front_pines = "".join(_pine(x, y, h) for x, y, h in (
        (40, 1130, 400), (190, 1150, 300), (300, 1170, 210), (1050, 1130, 430),
        (900, 1160, 310), (790, 1170, 200)))
    emit = sky_emit + _mask(far)
    if _flag(p, "second_light"):
        emit += _halo(925, 672, 74, "#ffb04a", 0.75) + _e(925, 672, 12, 12, "#ffe0a0", 0)
    emit += _mask(mid + near + tower)
    emit += _halo(cx, 430, 330, "#ff9f3e", 0.28)
    emit += "".join(_r(x + 4, y + 4, w - 8, h - 8, "#ffc562", 0) for x, y, w, h in windows)
    # A lone watcher blocks part of one window.
    watcher = _p(f"M {cx + 14},480 C {cx + 12},440 {cx + 24},430 {cx + 32},428 C {cx + 16},400 "
                 f"{cx + 60},400 {cx + 46},428 C {cx + 58},432 {cx + 64},444 {cx + 62},480 Z",
                 "#000000", 0)
    fg = "".join(_pine(x, y, h, "#22362f", "#35504a", 8) for x, y, h in (
        (-20, 2160, 960), (150, 2180, 700), (1110, 2160, 1000), (930, 2190, 740),
        (330, 2200, 520), (740, 2200, 540), (540, 2210, 440)))
    return SceneArt(
        [Layer("bg", sky + far + mid + _mist(seed, 900, 1010, 7) + near + tower + front_pines
               + _mist(seed + "x", 1130, 1330, 7, power=0.3),
               emit=emit + watcher + _mask(front_pines)),
         Layer("fg", fg, parallax=1.4, casts_shadow=True)],
        lights=[{"kind": "moon", "x": 260, "y": 320, "r": 900},
                {"kind": "lamp", "x": cx, "y": 470, "r": 200, "power": 0.7}],
        focus=(540, 520), roi=(80, 100, 1010, 1180))


@preset("radio_desk", "Desk with an old two-way radio, handheld mic, logbook and lamp",
        style="western_documentary", params="signal:bool, who:look")
def radio_desk(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    signal = _flag(p, "signal")
    desk_y = 850.0
    bg = _wall(1500, seed, ("#6f7f86", "#55646c"), ("#4b3a2e", "#2a1f19"), "#2b353c")
    bg += _p(" ".join(f"M {x},{Y0} L {x},1500" for x in range(-60, 1220, 120)), sw=5,
             line="#3b484f")
    wx, wy, ww, wh = 520.0, 40.0, 440.0, 380.0
    bg += _r(wx - 30, wy - 30, ww + 60, wh + 60, "#8a6242", 9)
    bg += _r(wx, wy, ww, wh, "#16294a", 7) + _r(wx - 52, wy + wh + 26, ww + 104, 34, "#9c7350",
                                               8, 4)
    cid, cdefs = clip(_r(wx, wy, ww, wh, "#000", 0))
    pines = "".join(_pine(x, wy + wh + 30, h, "#1c3040", "#2c4658", 4)
                    for x, h in ((560, 200), (640, 150), (720, 230), (810, 170), (910, 240)))
    muntins = _p(f"M {wx + ww / 2},{wy} l 0,{wh} M {wx},{wy + wh / 2} l {ww},0", sw=20)
    muntins += _p(f"M {wx + ww / 2},{wy} l 0,{wh} M {wx},{wy + wh / 2} l {ww},0", sw=9,
                  line="#8a6242")
    emit = (cdefs + f'<g clip-path="url(#{cid})">' + _r(wx, wy, ww, wh, "#1d3560", 0)
            + _e(850, 130, 40, 40, "#e4ecf6", 0)
            + "".join(_e(x, y, 3, 3, "#dce8ff", 0) for x, y in ((570, 90), (640, 150), (700, 80),
                                                                (780, 210), (920, 230)))
            + _mask(pines) + "</g>" + _mask(muntins))
    bg += f'{cdefs}<g clip-path="url(#{cid})">{pines}</g>{muntins}'
    bg += _p(f"M {X0},{desk_y} L {X1},{desk_y} L {X1},1230 L {X0},1230 Z", "#a9713f", 9)
    bg += _p("M -100,920 l 300,0 M 380,1190 l 420,0 M 760,900 l 380,0 M -60,1130 l 180,0",
             sw=6, line="#714625")
    bg += _r(X0, 1230, X1 - X0, 60, "#8a5a30", 9) + _r(X0, 1290, X1 - X0, 900, "#5c3b22", 8)
    for x in (60, 620):
        bg += _r(x, 1350, 400, 230, "#75492a", 8, 8) + _r(x + 140, 1444, 120, 28, "#c9a24a", 7,
                                                         12)
    rx, ry, rw, rh = 410.0, 500.0, 560.0, 400.0
    radio = _e(rx + rw / 2, ry + rh + 12, 330, 30, "#2a190e", 0, 'opacity="0.6"')
    radio += "".join(_r(x, ry + rh - 6, 60, 26, "#22272a", 7, 4) for x in (rx + 40, rx + 460))
    radio += _r(rx, ry, rw, rh, "#6c7c6c", 11, 24) + _r(rx + 24, ry + 24, rw - 48, rh - 48,
                                                      "#8b9b88", 7, 12)
    radio += _p(f"M {rx + 190},{ry} C {rx + 190},{ry - 66} {rx + 370},{ry - 66} {rx + 370},{ry}",
                sw=20)
    radio += _p(f"M {rx + 510},{ry} L {rx + 570},150", sw=13) + _e(rx + 570, 150, 11, 11,
                                                                 "#c2cbd0", 5)
    radio += _e(rx + 135, ry + 150, 92, 92, "#3a4442", 8)
    radio += "".join(_p(f"M {rx + 135 - half},{ry + 150 + dy} l {2 * half},0", sw=9,
                        line="#a9b5aa") for dy, half in ((-56, 58), (-28, 74), (0, 80), (28, 74),
                                                        (56, 58)))
    dx, dy, dw, dh = rx + 254, ry + 56, 256.0, 136.0
    radio += _r(dx, dy, dw, dh, "#5d5a40", 9, 12)
    ticks = "".join(f"M {dx + 24 + k * 23},{dy + 32} l 0,{34 if k % 2 == 0 else 20} "
                    for k in range(10))
    needle = f"M {dx + 168},{dy + 18} L {dx + 150},{dy + dh - 20}"
    radio += _p(ticks, sw=6, line="#1d1c14") + _p(needle, sw=8, line="#c22a20")
    for k, kr in enumerate((34, 26, 26, 34)):
        kx, ky = rx + 100 + k * 120, ry + 312
        radio += _e(kx, ky, kr, kr, "#2c3235", 8)
        radio += _p(f"M {kx},{ky} l {(-12, 14, 0, 16)[k]},{-kr + 8}", sw=6, line="#e8e2cf")
    radio += _e(rx + 274, ry + 228, 11, 11, "#6d211c", 5)
    bg += radio
    if signal:
        emit += (_halo(dx + dw / 2, dy + dh / 2, 270, "#ffb347", 0.55)
                 + _r(dx + 6, dy + 6, dw - 12, dh - 12, "#ffc864", 0, 8)
                 + _p(ticks, sw=6, line="#1d1000") + _p(needle, sw=8, line="#d4200f")
                 + _halo(rx + 274, ry + 228, 44, "#ff3a22", 0.8)
                 + _e(rx + 274, ry + 228, 9, 9, "#ff6a4a", 0))
    cord = "M 436,860 C 380,900 420,960 380,990 C 350,1010 330,990 336,1030"
    bg += _p(cord, sw=22) + _p(cord, sw=12, line="#4b5458", extra='stroke-dasharray="7 9"')
    mic = _p("M -56,-84 C -60,-116 60,-116 56,-84 L 44,86 C 40,112 -40,112 -44,86 Z", "#343b3f",
             9)
    mic += "".join(_p(f"M {-34 + abs(k) * 2},{-58 + k * 15} l {68 - abs(k) * 4},0", sw=6,
                      line="#97a2a7") for k in range(4))
    mic += _r(-68, 8, 22, 64, "#c2453a", 6, 8) + _e(0, 50, 14, 14, "#6a757a", 5)
    bg += _e(318, 1112, 92, 24, "#2a190e", 0, 'opacity="0.55"') + group(mic, 312, 1036, 1.0, -24)
    book = _p("M 470,1130 L 540,962 Q 640,936 722,966 Q 800,936 910,962 L 990,1130 Q 850,1096 "
              "736,1136 Q 610,1096 470,1130 Z", "#efe6cf", 8)
    book += _p("M 722,966 L 736,1136", sw=6)
    book += _p(" ".join(f"M {556 - k * 13},{990 + k * 27} q 70,-16 {140 + k * 3},4 M "
                        f"{752 + k},{994 + k * 27} q 70,-20 {140 + k * 9},-4" for k in range(5)),
               sw=5, line="#7889a0")
    book += _p("M 880,1100 L 1010,1010", sw=20) + _p("M 880,1100 L 1010,1010", sw=9,
                                                   line="#d9a23a")
    mug = (_p("M 1086,922 c 56,-8 56,78 -6,72", sw=22)
           + _p("M 1086,922 c 56,-8 56,78 -6,72", sw=9, line="#d8dcd6")
           + _p("M 988,890 L 996,1006 Q 1040,1024 1084,1006 L 1092,890 Z", "#d8dcd6", 8)
           + _e(1040, 890, 52, 14, "#3a2114", 7)
           + _p("M 994,944 Q 1040,960 1088,944", sw=12, line="#b5472a"))
    lamp = _e(150, 936, 104, 26, "#2f5a4c", 9)
    lamp += _p("M 150,924 L 110,700 L 206,520", sw=27) + _p("M 150,924 L 110,700 L 206,520",
                                                          sw=12, line="#8d989e")
    lamp += _e(110, 700, 18, 18, "#c9a24a", 6)
    lamp += _p("M 176,452 C 210,420 262,436 276,476 L 330,590 Q 220,640 116,600 L 164,492 Z",
               "#3f7a66", 9)
    lamp += _p("M 190,478 L 158,570", sw=9, line="#7fb8a2")
    lamp += _e(224, 600, 100, 22, "#fff0bd", 7, 'transform="rotate(-3 224 600)"')
    bg += group(book, 20, 60, 0.94) + group(mug, -72, 6) + lamp
    emit += (_halo(224, 612, 230, "#ffb95c", 0.45)
             + _e(224, 600, 94, 17, "#ffe2a0", 0, 'transform="rotate(-3 224 600)"'))
    layers = [Layer("bg", bg, emit=emit)]
    viewer = _viewer(_look(p.get("who")), x=760, y=1640, scale=1.9)
    if viewer:
        layers.append(Layer("fg", viewer, parallax=1.4, casts_shadow=True))
    lights = [{"kind": "lamp", "x": 240, "y": 760, "r": 430, "power": 1.0},
              {"kind": "moon", "x": 740, "y": 240, "r": 420, "power": 0.5}]
    if signal:
        lights.append({"kind": "lamp", "x": dx + dw / 2, "y": dy + dh / 2, "r": 200,
                       "power": 0.4})
    return SceneArt(layers, lights=lights, focus=(620, 720), roi=(80, 60, 1060, 1200))


def _carriage(x: float, base: float, s: float) -> tuple[str, str]:
    """Horse and coach coming straight at us. Returns (albedo, lantern glow)."""
    ink, mid = "#0f1218", "#232a36"
    art = _e(0, 6, 250, 26, "#1a1f26", 0, 'opacity="0.55"')
    for sx in (-1, 1):
        art += _e(sx * 172, -112, 27, 114, ink, 9) + _e(sx * 172, -112, 12, 90, mid, 4)
        art += _p(f"M {sx * 172},-216 l 0,208 M {sx * 184},-150 l {-sx * 24},76", sw=5)
    art += _p("M -118,-120 L -142,-400 Q 0,-448 142,-400 L 118,-120 Z", ink, 9)
    art += _p("M -156,-398 Q 0,-466 156,-398 L 150,-380 Q 0,-440 -150,-380 Z", mid, 6)
    art += _p("M -96,-372 L -84,-230 M 96,-372 L 84,-230", sw=6, line="#3b4658")
    art += _p("M -84,-250 C -92,-350 -58,-396 -28,-404 L 28,-404 C 58,-396 92,-350 84,-250 Z",
              ink, 8, "#3b4658")
    art += _e(0, -430, 32, 36, ink, 6) + _e(0, -456, 62, 11, ink, 6) + _r(-36, -532, 72, 78, ink,
                                                                       6, 4)
    for sx in (-1, 1):
        art += _p(f"M {sx * 26},-150 L {sx * 34},-70 L {sx * 28},0 L {sx * 56},0 L {sx * 60},-76 "
                  f"L {sx * 62},-160 Z", ink, 6, "#3b4658")
    art += _p("M -66,-130 C -82,-220 -54,-270 0,-272 C 54,-270 82,-220 66,-130 C 40,-100 -40,-100 "
              "-66,-130 Z", ink, 7, "#3b4658")
    art += _p("M -34,-318 L -42,-368 L -14,-342 L 14,-342 L 42,-368 L 34,-318 C 38,-270 24,-214 "
              "22,-190 C 14,-172 -14,-172 -22,-190 C -24,-214 -38,-270 -34,-318 Z", ink, 7,
              "#4b586c")
    art += _p("M 0,-344 L 0,-262 M -12,-338 L -8,-290 M 12,-338 L 8,-290", sw=6, line="#3b4658")
    art += _p("M -24,-222 L 24,-222 M -26,-214 C -90,-200 -100,-250 -70,-300 M 26,-214 C 90,-200 "
              "100,-250 70,-300", sw=5, line="#56637a")
    glow = "".join(_e(sx * 13, -204, 4, 5, "#8a97ab", 0) for sx in (-1, 1))
    lamps = ""
    for sx in (-1, 1):
        art += _r(sx * 164 - 19, -372, 38, 56, "#c79a3a", 7, 5)
        art += _p(f"M {sx * 164 - 22},-374 L {sx * 164},-396 L {sx * 164 + 22},-374 Z", ink, 6)
        lamps += _halo(sx * 164, -344, 150, "#ffab45", 0.85) + _r(sx * 164 - 13, -366, 26, 44,
                                                                 "#ffdf96", 0, 4)
    return group(art, x, base, s), group(glow + lamps, x, base, s)


@preset("foggy_road", "Country road vanishing into fog between bare trees",
        style="western_documentary", params="carriage:bool, figure:bool")
def foggy_road(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    horizon = 800.0
    sid, sdefs = linear([(0, "#4b607c"), (0.65, "#93a8bb"), (1, "#c6d2da")])
    gid, gdefs = linear([(0, "#a9b7b4"), (0.25, "#6d7c68"), (1, "#36432f")])
    rid, rdefs = linear([(0, "#c0c9cc"), (0.3, "#94928a"), (1, "#5c5146")])
    bg = (full_rect("#93a8bb") + sdefs + _r(X0, Y0, X1 - X0, horizon - Y0 + 4, f"url(#{sid})", 0)
          + gdefs + _r(X0, horizon, X1 - X0, Y1 - horizon, f"url(#{gid})", 0))
    bg += "".join(_bare_tree(seed + "far", x, 830, h, "#a3b3bf", 0) for x, h in (
        (330, 230), (430, 170), (640, 180), (745, 250)))
    bg += _mist(seed + "0", 740, 850, 6, "#d5dfe5", 0.7)
    bg += rdefs + _p(f"M 516,{horizon} L 564,{horizon} C 620,960 860,1400 1120,{Y1} L -40,{Y1} "
                     f"C 220,1400 460,960 516,{horizon} Z", f"url(#{rid})", 0)
    ruts = "M 532,840 C 500,1000 380,1400 230,2140 M 548,840 C 584,1000 700,1400 850,2140"
    bg += _p(ruts, sw=16, line="#4d443b", extra='opacity="0.5"')
    for k in range(7):
        t = (k / 6) ** 1.7
        y, h = 850 + 640 * t, 60 + 170 * t
        for sx in (-1, 1):
            x = 540 + sx * (70 + 440 * t)
            tone = "#8b99a0" if k < 2 else "#5f6a6c" if k < 4 else "#3f4644"
            bg += _p(f"M {x:.0f},{y:.0f} l 0,{-h:.0f}", sw=6 + 18 * t, line=tone)
            if k < 6:
                t2 = ((k + 1) / 6) ** 1.7
                x2 = 540 + sx * (70 + 440 * t2)
                bg += _p(f"M {x:.0f},{y - h * 0.8:.0f} L {x2:.0f},"
                         f"{850 + 640 * t2 - (60 + 170 * t2) * 0.8:.0f}", sw=3 + 7 * t, line=tone)
    for x, y, h, tone, lean in ((265, 900, 520, "#7d8d99", 0.08), (820, 905, 540, "#7d8d99", -0.1),
                                (110, 1030, 860, "#4b5863", 0.12),
                                (985, 1040, 880, "#4b5863", -0.12)):
        bg += _bare_tree(seed, x, y, h, tone, lean)
    bg += _mist(seed + "1", 830, 960, 6, "#d5dfe5", 0.5)
    emit = ""
    lights = [{"kind": "moon", "x": 540, "y": 640, "r": 820}]
    if _flag(p, "carriage"):
        art, glow = _carriage(540, 1070, 1.0)
        bg += art
        emit += glow
        lights += [{"kind": "lamp", "x": 540 + sx * 164, "y": 726, "r": 110, "power": 0.6}
                   for sx in (-1, 1)]
    if _flag(p, "figure"):
        x, foot, h = (300, 1130, 300) if _flag(p, "carriage") else (540, 1050, 330)
        bg += _e(x, foot, h * 0.3, h * 0.06, "#262b2c", 0, 'opacity="0.5"')
        bg += _person(x, foot, h, "#161b24")
    bg += _mist(seed + "2", 1060, 1240, 7, "#d5dfe5", 0.45)
    fg = _bare_tree(seed + "near", -150, 1560, 1050, "#1c2226", -0.1)
    return SceneArt(
        [Layer("bg", bg, emit=emit),
         Layer("fg", fg + _grass(seed, 1890, 170, "#20281f"), parallax=1.4, casts_shadow=True)],
        lights=lights, focus=(540, 830), roi=(80, 220, 1000, 1200))


@preset("corridor_intercom", "Night corridor in one-point perspective with a wall intercom",
        style="western_documentary", params="door_open:bool, led: green|red")
def corridor_intercom(p: dict, ctx: dict) -> SceneArt:
    red = str(p.get("led", "green")).strip().lower() == "red"
    ajar = _flag(p, "door_open")
    wall, up, down, near, end = 0.85, -1.0, 1.2, 0.4, 5.0

    def at(x: float, y: float, z: float) -> Point:
        return 540 + x * 620 / z, 690 + y * 620 / z

    def side(x: float, y0: float, y1: float, z0: float, z1: float) -> str:
        return _poly([at(x, y0, z0), at(x, y0, z1), at(x, y1, z1), at(x, y1, z0)])

    def flat(y: float, xa: float, xb: float, z0: float, z1: float) -> str:
        return _poly([at(xa, y, z0), at(xb, y, z0), at(xb, y, z1), at(xa, y, z1)])

    lid, ldefs = linear([(0, "#7d9698"), (1, "#5a7074")], 0, 0, 1, 0)
    rid, rdefs = linear([(0, "#5a7074"), (1, "#7d9698")], 0, 0, 1, 0)
    bg = full_rect("#4a5b60") + ldefs + rdefs
    bg += _p(side(-wall, up, down, near, end), f"url(#{lid})", 7)
    bg += _p(side(wall, up, down, near, end), f"url(#{rid})", 7)
    bg += _p(flat(up, -wall, wall, near, end), "#8c9a9a", 7)
    depths = [near, 0.52, 0.68, 0.88, 1.15, 1.5, 2.0, 2.7, 3.7, end]
    for i, (za, zb) in enumerate(zip(depths, depths[1:])):
        for j in range(4):
            xa = -wall + 2 * wall * j / 4
            tone = "#b3b5a8" if (i + j) % 2 else "#6b7675"
            bg += _p(flat(down, xa, xa + wall / 2, za, zb), tone, 3)
    for sx in (-1, 1):
        bg += _p(side(sx * wall, 0.42, down, near, end), "#3f6668", 5)
        bg += _p(side(sx * wall, 0.36, 0.42, near, end), "#c8cdbf", 4)
        bg += _p(side(sx * wall, 1.1, down, near, end), "#2b3a3d", 4)
    bg += _box(at(-wall, up, end), at(wall, down, end), "#7f9292", 7)
    ex0, ey0 = at(-0.46, -0.5, end)
    ex1, ey1 = at(0.46, down, end)
    bg += _r(ex0, ey0, ex1 - ex0, ey1 - ey0, "#374b52", 6)
    bg += _p(f"M 540,{ey0:.0f} L 540,{ey1:.0f}", sw=5)
    bg += "".join(_r(x, ey0 + 26, 22, 46, "#14202a", 4) for x in (505, 553))
    for sx, z0, z1, first in ((-1, 1.15, 1.72, True), (1, 1.75, 2.35, False),
                              (-1, 2.25, 2.95, False), (1, 3.05, 3.9, False),
                              (-1, 3.5, 4.4, False)):
        x, opened = sx * wall, first and ajar
        bg += _p(side(x, -0.66, down, z0 - 0.05, z1 + 0.06), "#c2b99f", 6)
        bg += _p(side(x, -0.6, down, z0, z1), "#05080b" if opened else "#96653f", 6)
        if opened:
            hinge, tip = (-wall, z1), (-wall + 0.36, z1 - 0.34)
            leaf = [at(hinge[0], -0.6, hinge[1]), at(tip[0], -0.6, tip[1]),
                    at(tip[0], down, tip[1]), at(hinge[0], down, hinge[1])]
            bg += _p(_poly(leaf), "#96653f", 7)
            hx, hy = at(tip[0] - 0.04, 0.32, tip[1] + 0.04)
            bg += _e(hx, hy, 10, 10, "#d9b45a", 5)
            continue
        zm = (z0 + z1) / 2
        bg += _p(side(x, -0.45, -0.02, zm - (z1 - z0) * 0.16, zm + (z1 - z0) * 0.2), "#1c2a34",
                 5)
        hx, hy = at(x, 0.32, z0 + 0.09)
        bg += _e(hx, hy, 19 / z0, 19 / z0, "#d9b45a", 5)
    panel = flat(up, -0.26, 0.26, 1.35, 1.9)
    far_panel = flat(up, -0.26, 0.26, 2.9, 3.7)
    bg += _p(panel, "#f4f1de", 7) + _p(far_panel, "#7d8580", 5)
    emit = _p(panel, "#ffe9b8", 0) + _halo(540, 300, 300, "#ffdf9e", 0.4)

    def on_wall(y: float, z: float) -> Point:
        return at(wall, y, z)

    bz0, bz1, by0, by1 = 1.06, 1.42, -0.40, 0.22
    box = [on_wall(by0, bz0), on_wall(by0, bz1), on_wall(by1, bz1), on_wall(by1, bz0)]
    lip = [(x - 24, y) for x, y in box]
    bg += _p(_poly([box[1], box[0], lip[0], lip[1], lip[2], box[2]]), "#8d8a7a", 7)
    bg += _p(_poly(lip), "#e9e2c9", 9)

    def inset(u: float, v: float) -> Point:
        top = (lip[1][0] + (lip[0][0] - lip[1][0]) * u, lip[1][1] + (lip[0][1] - lip[1][1]) * u)
        low = (lip[2][0] + (lip[3][0] - lip[2][0]) * u, lip[2][1] + (lip[3][1] - lip[2][1]) * u)
        return top[0] + (low[0] - top[0]) * v, top[1] + (low[1] - top[1]) * v

    for k in range(6):
        (ax, ay), (bx, by) = inset(0.16, 0.12 + 0.065 * k), inset(0.84, 0.12 + 0.065 * k)
        bg += _p(f"M {ax:.0f},{ay:.0f} L {bx:.0f},{by:.0f}", sw=8, line="#3d423f")
    cx, cy = inset(0.5, 0.78)
    bg += _e(cx, cy, 24, 34, "#7b8583", 7) + _e(cx - 3, cy, 14, 22, "#c4cbc6", 4)
    dot = "#ff3b2a" if red else "#4dff86"
    lx, ly = inset(0.5, 0.57)
    bg += _e(lx, ly, 14, 16, "#2a2f2d", 5)
    emit += _halo(lx, ly, 130, dot, 0.75) + _e(lx, ly, 11, 13, dot, 0)
    return SceneArt(
        [Layer("bg", bg, emit=emit)],
        lights=[{"kind": "lamp", "x": 540, "y": 360, "r": 480, "power": 1.1},
                {"kind": "moon", "x": 540, "y": 620, "r": 600, "power": 0.4},
                {"kind": "mirror", "x": lx, "y": ly, "r": 130, "power": 0.7,
                 "color": (1.0, 0.25, 0.18) if red else (0.3, 1.0, 0.5)}],
        focus=(600, 690), roi=(60, 130, 1050, 1180))


def _box(a: Point, b: Point, fill: str, sw: float) -> str:
    return _r(a[0], a[1], b[0] - a[0], b[1] - a[1], fill, sw)


@preset("lighthouse", "Lighthouse on black rocks above a dark sea",
        style="western_documentary", params="beam:bool")
def lighthouse(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    r = rng("sea", seed)
    beam = _flag(p, "beam", True)
    horizon, cx = 830.0, 610.0
    sky, sky_emit = _sky(seed, horizon, (170, 180, 54), "#1f3357", "#7990ab", stars=70)
    clouds = "".join(_e(x, y, w, h, "#5f7796", 0, 'opacity="0.5"') for x, y, w, h in (
        (100, 560, 300, 34), (260, 600, 260, 26), (980, 640, 300, 36), (860, 690, 240, 24)))
    wid, wdefs = linear([(0, "#4d7288"), (0.4, "#2f5269"), (1, "#1c3445")])
    sea = wdefs + _r(X0, horizon, X1 - X0, Y1 - horizon, f"url(#{wid})", 6)
    for _ in range(60):
        t = r.random()
        y, w = horizon + 16 + 1260 * t * t, 40 + 170 * t
        x = r.uniform(X0, X1)
        sea += _p(f"M {x:.0f},{y:.0f} q {w / 4:.0f},{-8 - 18 * t:.0f} {w / 2:.0f},0 "
                  f"q {w / 4:.0f},{8 + 12 * t:.0f} {w / 2:.0f},0", sw=3 + 6 * t,
                  line=r.choice(("#8fb3c4", "#16293a", "#6d95aa")), extra='opacity="0.75"')
    rocks = _p("M 180,1250 L 230,1120 L 330,1080 L 380,990 L 470,960 L 520,925 L 720,925 L 790,975 "
               "L 880,1000 L 930,1090 L 1060,1130 L 1220,1160 L 1220,1290 L 900,1330 L 640,1300 "
               "L 420,1330 Z", "#5d6468", 10)
    rocks += _p("M 330,1080 L 420,1110 L 390,1230 M 470,960 L 540,1040 L 510,1170 L 580,1260 "
                "M 790,975 L 740,1060 L 800,1180 M 930,1090 L 880,1160 L 940,1270 M 540,1040 "
                "L 660,1010", sw=8, line="#2c3236")
    rocks += _p("M 392,1004 L 470,976 M 804,992 L 868,1010 M 246,1130 L 326,1096", sw=9,
                line="#97a1a4")
    foam = "M 150,1262 q 40,-46 84,-8 q 40,-50 92,2 q 50,-40 96,26 q 60,-46 110,-10 q 60,-40 " \
           "110,6 q 56,-46 116,10 q 60,-50 120,-14 q 60,-44 130,-8 q 60,-40 130,0 q 60,-40 130,4"
    rocks += _p(foam, sw=30, line="#8fb3c4") + _p(foam, sw=14, line="#e6f0f2")
    top, base, half_t, half_b = 400.0, 940.0, 66.0, 112.0

    def half(y: float) -> float:
        return half_t + (half_b - half_t) * (y - top) / (base - top)

    tower = ""
    for k in range(6):
        ya, yb = top + 90 * k, top + 90 * (k + 1)
        tower += _p(f"M {cx - half(ya):.0f},{ya:.0f} L {cx + half(ya):.0f},{ya:.0f} "
                    f"L {cx + half(yb):.0f},{yb:.0f} Q {cx},{yb + 18:.0f} {cx - half(yb):.0f},"
                    f"{yb:.0f} Z", "#c23a2c" if k % 2 else "#efe9da", 7)
    tower += _p(f"M {cx + 20},{top} L {cx + half_t},{top} L {cx + half_b},{base} "
                f"L {cx + 44},{base + 10} Z", "#1a2230", 0, extra='opacity="0.28"')
    tower += _arch(cx - 34, 846, 68, 100, "#4a2c1a")
    windows = [(cx - 13, 512), (cx - 13, 690)]
    tower += "".join(_arch(x, y, 26, 46, "#2a2018") for x, y in windows)
    tower += _r(cx - 98, top - 18, 196, 26, "#3b4349", 8, 4)
    rail = f"M {cx - 92},{top - 64} L {cx + 92},{top - 64} " + "".join(
        f"M {cx + d},{top - 64} L {cx + d},{top - 18} " for d in range(-92, 93, 23))
    room = _r(cx - 50, top - 122, 100, 106, "#f3d58a", 8)
    room += _p(f"M {cx - 17},{top - 122} l 0,104 M {cx + 17},{top - 122} l 0,104", sw=6)
    dome = (_p(f"M {cx - 66},{top - 120} C {cx - 56},{top - 196} {cx + 56},{top - 196} "
               f"{cx + 66},{top - 120} Z", "#8c2a20", 9)
            + _p(f"M {cx},{top - 180} l 0,-46", sw=9) + _e(cx, top - 188, 11, 11, "#c9a24a", 5))
    tower += room + _p(rail, sw=7) + dome
    cottage = _r(786, 880, 156, 104, "#d8d2c0", 8) + _p("M 766,884 L 864,806 L 962,884 Z",
                                                      "#5c3a34", 8)
    cottage += _r(846, 912, 38, 40, "#1c2229", 6)
    lx, ly = cx, top - 70
    emit = sky_emit + _mask(rocks + cottage + tower)
    if beam:
        # Bounding-box gradients: each wedge fades from the lamp to its far edge.
        lid, ldefs = linear([(0, "#000000"), (0.35, "#4d4733"), (1, "#fff0b8")], 0, 0, 1, 0)
        rid, rdefs = linear([(0, "#fff0b8"), (0.6, "#4d4733"), (1, "#000000")], 0, 0, 1, 0)
        rays = ldefs + rdefs
        for spread, op in ((1.0, 0.45), (0.55, 0.5)):
            rays += _p(f"M {lx},{ly - 14} L {X0 - 60},{ly + 90 - 210 * spread:.0f} L {X0 - 60},"
                       f"{ly + 90 + 210 * spread:.0f} L {lx},{ly + 14} Z", f"url(#{lid})", 0,
                       extra=f'opacity="{op}"')
            rays += _p(f"M {lx},{ly - 14} L {X1 + 60},{ly - 60 - 150 * spread:.0f} L {X1 + 60},"
                       f"{ly - 60 + 150 * spread:.0f} L {lx},{ly + 14} Z", f"url(#{rid})", 0,
                       extra=f'opacity="{op}"')
        emit += rays + _halo(lx, ly, 210, "#ffe3a0", 0.9) + _e(lx, ly, 34, 38, "#fff8dc", 0)
        emit += "".join(_r(x + 4, y + 10, 18, 32, "#ffbd55", 0) for x, y in windows)
        emit += _r(850, 916, 30, 32, "#ffbd55", 0)
    fg = _p(f"M {X0},1700 L -20,1610 L 90,1660 L 170,1780 L 330,1830 L 420,1950 L 640,1990 "
            f"L 760,1920 L 860,1780 L 990,1740 L 1080,1630 L {X1},1590 L {X1},{Y1} L {X0},{Y1} Z",
            "#3c4448", 10)
    fg += _p("M -20,1610 L 40,1760 L -30,1900 M 170,1780 L 150,1940 M 990,1740 L 1020,1880 "
             "M 1080,1630 L 1120,1790", sw=8, line="#1d2326")
    fg += _p("M 100,1676 L 168,1770 M 872,1786 L 984,1752", sw=9, line="#6d787c")
    lights = [{"kind": "moon", "x": 240, "y": 320, "r": 900, "power": 0.9}]
    if beam:
        lights.append({"kind": "lamp", "x": lx, "y": ly, "r": 190, "power": 0.6,
                       "flicker": False})
    return SceneArt(
        [Layer("bg", sky + clouds + sea + cottage + rocks + tower, emit=emit),
         Layer("fg", fg, parallax=1.4, casts_shadow=True)],
        lights=lights, focus=(600, 600), roi=(80, 140, 1020, 1220))


def _arch(x: float, y: float, w: float, h: float, fill: str) -> str:
    return _p(props.arch_path(x, y, x + w, y + h, w * 0.5), fill, 6)
