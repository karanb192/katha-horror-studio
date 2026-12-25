"""Set pieces drawn as SVG fragments: room, mirror, red cloth, hands, diya, door, cot."""

from __future__ import annotations

from .svg import (CANVAS_H, CANVAS_W, CANVAS_X0, CANVAS_Y0, OUTLINE, clip, group, linear,
                  rng, stroke)

WOOD = "#b4651f"
WOOD_DARK = "#7a3f12"
WOOD_DEEP = "#4f270b"
WOOD_LIGHT = "#d98a35"
CLOTH = "#c22a20"
CLOTH_DARK = "#8c1a15"
CLOTH_LIGHT = "#e2513a"
GOLD = "#f0c04a"
CLAY = "#a8542b"
CLAY_LIGHT = "#c9743f"
GLASS_TOP = "#123540"
GLASS_BOTTOM = "#1f5560"


def diya(x: float, y: float, s: float = 1.0) -> str:
    """Clay oil lamp; the flame is animated separately and sits at (x, y - 14 * s)."""
    body = (f'<path d="M -48,-4 Q -44,34 0,38 Q 44,34 48,-4 Z" fill="{CLAY}" {stroke(6)}/>'
            f'<ellipse cx="0" cy="-4" rx="48" ry="11" fill="{CLAY_LIGHT}" {stroke(6)}/>'
            f'<ellipse cx="0" cy="-3" rx="34" ry="6" fill="#5a2a10"/>'
            f'<path d="M -30,18 Q 0,28 30,18" fill="none" stroke="#7d3a1a" stroke-width="5" '
            f'stroke-linecap="round"/>'
            f'<path d="M 0,-4 L 0,-14" fill="none" stroke="#2a1608" stroke-width="5" '
            f'stroke-linecap="round"/>')
    return group(body, x, y, s)


def flame(variant: int = 0) -> str:
    """One frame of the flame, base at the origin, about 80 units tall."""
    sway = (-9, -4, 0, 5, 9, 2)[variant % 6]
    tall = (1.0, 1.1, 0.92, 1.06, 0.96, 1.14)[variant % 6]
    tip = -78 * tall

    def drop(scale: float, fill: str, opacity: float = 1.0) -> str:
        w = 25 * scale
        t = tip * scale
        return (f'<path d="M {sway * scale:.1f},{t:.1f} C {w + sway * 0.4:.1f},{t * 0.42:.1f} '
                f'{w:.1f},{-4 * scale:.1f} 0,{6 * scale:.1f} C {-w:.1f},{-4 * scale:.1f} '
                f'{-w + sway * 0.4:.1f},{t * 0.42:.1f} {sway * scale:.1f},{t:.1f} Z" '
                f'fill="{fill}" opacity="{opacity}"/>')

    return drop(1.0, "#ff8a1f") + drop(0.68, "#ffc440") + drop(0.36, "#fff3c4")


def arch_path(x0: float, y0: float, x1: float, y1: float, arch: float) -> str:
    cx, w = (x0 + x1) / 2, x1 - x0
    return (f"M {x0:.1f},{y1:.1f} L {x0:.1f},{y0 + arch:.1f} C {x0:.1f},{y0 + arch * 0.3:.1f} "
            f"{cx - w * 0.27:.1f},{y0:.1f} {cx:.1f},{y0:.1f} C {cx + w * 0.27:.1f},{y0:.1f} "
            f"{x1:.1f},{y0 + arch * 0.3:.1f} {x1:.1f},{y0 + arch:.1f} L {x1:.1f},{y1:.1f} Z")


def room_wall(seed: str = "room", floor_y: float = 1540, dado: bool = True,
              wall: tuple[str, str] = ("#256661", "#143f41")) -> str:
    """Mud-plaster wall with an ochre band, plus a packed-earth floor."""
    r = rng("wall", seed)
    gid, defs = linear([(0, wall[0]), (1, wall[1])])
    fid, fdefs = linear([(0, "#4b3525"), (1, "#241812")])
    out = [defs, fdefs,
           f'<rect x="{CANVAS_X0 - 40}" y="{CANVAS_Y0 - 40}" width="{CANVAS_W + 80}" '
           f'height="{CANVAS_H + 80}" fill="url(#{gid})"/>']
    for _ in range(16):
        cx = r.uniform(CANVAS_X0, CANVAS_X0 + CANVAS_W)
        cy = r.uniform(CANVAS_Y0, floor_y - 120)
        tone = "#3d8a82" if r.random() < 0.5 else "#0b2a2c"
        out.append(f'<ellipse cx="{cx:.0f}" cy="{cy:.0f}" rx="{r.uniform(90, 260):.0f}" '
                   f'ry="{r.uniform(50, 150):.0f}" fill="{tone}" '
                   f'opacity="{r.uniform(0.08, 0.2):.2f}" '
                   f'transform="rotate({r.uniform(-30, 30):.0f} {cx:.0f} {cy:.0f})"/>')
    for _ in range(4):
        x, y = r.uniform(-60, 1140), r.uniform(-100, floor_y - 500)
        d = f"M {x:.0f},{y:.0f}"
        for _ in range(r.randint(3, 5)):
            x += r.uniform(-46, 46)
            y += r.uniform(40, 96)
            d += f" L {x:.0f},{y:.0f}"
        out.append(f'<path d="{d}" fill="none" stroke="#0a2224" stroke-width="4" '
                   f'opacity="0.5" stroke-linecap="round" stroke-linejoin="round"/>')
    if dado:
        out.append(f'<rect x="{CANVAS_X0}" y="{floor_y - 170}" width="{CANVAS_W}" '
                   f'height="170" fill="#7a3d22"/>'
                   f'<path d="M {CANVAS_X0},{floor_y - 170} L {CANVAS_X0 + CANVAS_W},'
                   f'{floor_y - 170}" fill="none" {stroke(6)}/>'
                   f'<path d="M {CANVAS_X0},{floor_y - 196} L {CANVAS_X0 + CANVAS_W},'
                   f'{floor_y - 196}" fill="none" stroke="#e9dcc0" stroke-width="9" '
                   f'stroke-dasharray="2 26" stroke-linecap="round" opacity="0.8"/>')
    out.append(f'<rect x="{CANVAS_X0 - 40}" y="{floor_y}" width="{CANVAS_W + 80}" '
               f'height="{CANVAS_Y0 + CANVAS_H - floor_y + 40}" fill="url(#{fid})"/>'
               f'<path d="M {CANVAS_X0},{floor_y} L {CANVAS_X0 + CANVAS_W},{floor_y}" '
               f'fill="none" {stroke(8)}/>')
    for _ in range(12):
        x, y = r.uniform(-80, 1100), r.uniform(floor_y + 40, 2080)
        out.append(f'<path d="M {x:.0f},{y:.0f} l {r.uniform(50, 150):.0f},0" fill="none" '
                   f'stroke="#1c120c" stroke-width="5" opacity="0.5" '
                   f'stroke-linecap="round"/>')
    return "".join(out)


def niche(cx: float, top: float, w: float = 210, h: float = 290) -> tuple[str, tuple]:
    """Arched wall recess (taak) holding a diya. Returns (svg, flame_xy)."""
    x0, x1, y1 = cx - w / 2, cx + w / 2, top + h
    inner = arch_path(x0, top, x1, y1, w * 0.5)
    svg = (f'<path d="{inner}" fill="#0b2628" {stroke(7)}/>'
           f'<path d="{arch_path(x0 + 16, top + 18, x1 - 16, y1, w * 0.46)}" fill="#123a3b" '
           f'opacity="0.7"/>'
           f'<rect x="{x0 - 16}" y="{y1 - 6}" width="{w + 32}" height="26" rx="6" '
           f'fill="#2f7a72" {stroke(7)}/>')
    dy = y1 - 40
    return svg + diya(cx, dy, 1.25), (cx, dy - 17)


def shelf(x: float, y: float, w: float = 330) -> str:
    """Wooden wall shelf with a brass lota, clay pots and a tin."""
    plank = (f'<rect x="{x}" y="{y}" width="{w}" height="24" rx="5" fill="{WOOD}" '
             f'{stroke(7)}/>'
             f'<path d="M {x + 30},{y + 24} l 0,44 l 34,-44 M {x + w - 30},{y + 24} l 0,44 '
             f'l -34,-44" fill="{WOOD_DARK}" {stroke(6)}/>')
    matka = (f'<path d="M {x + 44},{y - 4} C {x + 4},{y - 30} {x + 10},{y - 104} {x + 52},'
             f'{y - 112} L {x + 48},{y - 132} L {x + 116},{y - 132} L {x + 112},{y - 112} '
             f'C {x + 154},{y - 104} {x + 160},{y - 30} {x + 120},{y - 4} Z" fill="{CLAY}" '
             f'{stroke(7)}/>'
             f'<path d="M {x + 40},{y - 70} Q {x + 82},{y - 56} {x + 124},{y - 70}" '
             f'fill="none" stroke="#7d3a1a" stroke-width="6"/>')
    lota = (f'<path d="M {x + 186},{y - 2} C {x + 160},{y - 24} {x + 166},{y - 62} {x + 190},'
            f'{y - 68} L {x + 182},{y - 86} L {x + 246},{y - 86} L {x + 238},{y - 68} '
            f'C {x + 262},{y - 62} {x + 268},{y - 24} {x + 242},{y - 2} Z" fill="#d9a23a" '
            f'{stroke(7)}/>'
            f'<path d="M {x + 196},{y - 54} q -8,20 2,36" fill="none" stroke="#f6dc8a" '
            f'stroke-width="6" stroke-linecap="round"/>')
    tin = (f'<rect x="{x + w - 62}" y="{y - 70}" width="48" height="68" rx="6" '
           f'fill="#8c9aa0" {stroke(6)}/>'
           f'<rect x="{x + w - 66}" y="{y - 82}" width="56" height="16" rx="5" '
           f'fill="#aab6ba" {stroke(6)}/>')
    return plank + matka + lota + tin


def window_night(cx: float, top: float, w: float = 300, h: float = 380) -> tuple[str, str]:
    """Barred window. Returns (albedo_svg, emissive_svg) so the moon stays bright."""
    x0 = cx - w / 2
    albedo = (f'<rect x="{x0}" y="{top}" width="{w}" height="{h}" fill="#0c1a33" '
              f'{stroke(8)}/>')
    bars = "".join(f'<path d="M {x0 + w * k / 4:.0f},{top} l 0,{h}" fill="none" '
                   f'stroke="{WOOD_DEEP}" stroke-width="13"/>' for k in (1, 2, 3))
    frame = (f'<rect x="{x0 - 16}" y="{top - 16}" width="{w + 32}" height="{h + 32}" '
             f'fill="none" stroke="{WOOD_DARK}" stroke-width="22"/>'
             f'<rect x="{x0 - 27}" y="{top - 27}" width="{w + 54}" height="{h + 54}" '
             f'fill="none" {stroke(6)}/>')
    emit = (f'<rect x="{x0}" y="{top}" width="{w}" height="{h}" fill="#1b3566" '
            f'opacity="0.9"/>'
            f'<circle cx="{cx + w * 0.18:.0f}" cy="{top + h * 0.3:.0f}" r="{w * 0.14:.0f}" '
            f'fill="#e9f1ff"/>')
    return albedo, emit + bars + frame


def _palm_shapes() -> list[str]:
    shapes = ['<rect x="-40" y="-24" width="80" height="88" rx="26"/>']
    for cx, length in ((-30, 60), (-10, 76), (10, 72), (30, 54)):
        shapes.append(f'<rect x="{cx - 9}" y="{-18 - length}" width="18" height="{length + 14}" '
                      f'rx="9"/>')
    shapes.append('<rect x="-12" y="-58" width="21" height="62" rx="10" '
                  'transform="translate(-44,22) rotate(-42)"/>')
    return shapes


def palm(x: float, y: float, s: float = 1.0, rot: float = 0, fill: str = "#c98d5e",
         line: str = OUTLINE, line_w: float = 7, creases: bool = True,
         flip: bool = False) -> str:
    """Open palm facing the viewer, fingers up."""
    shapes = _palm_shapes()
    outline = "".join(sh.replace("/>", f' fill="{line}" stroke="{line}" '
                                        f'stroke-width="{line_w * 2}" '
                                        f'stroke-linejoin="round"/>') for sh in shapes)
    filled = "".join(sh.replace("/>", f' fill="{fill}"/>') for sh in shapes)
    lines = ""
    if creases:
        lines = (f'<path d="M -26,6 Q 0,-8 28,10 M -24,30 Q 2,20 26,36" fill="none" '
                 f'stroke="{line}" stroke-width="4" opacity="0.45" stroke-linecap="round"/>')
    return group(outline + filled + lines, x, y, s, rot, flip=flip)


def grip_hand(x: float, y: float, s: float = 1.0, rot: float = 0, flip: bool = False,
              skin: str = "#d29c6d", shade: str = "#b07a4e",
              sleeve: str = "#e7dcc2") -> str:
    """Back of a hand gripping a hem at (x, y), forearm reaching down out of frame."""
    arm = (f'<path d="M -40,40 L -58,1500 L 74,1500 L 44,40 Z" fill="{skin}" {stroke(7)}/>'
           f'<path d="M -66,330 L -92,1500 L 104,1500 L 70,330 Q 0,300 -66,330 Z" '
           f'fill="{sleeve}" {stroke(7)}/>')
    back = (f'<path d="M -46,58 C -56,6 -44,-30 -34,-42 L 36,-42 C 48,-28 56,8 46,58 Z" '
            f'fill="{skin}" {stroke(7)}/>')
    fingers = "".join(
        f'<rect x="{cx - 10}" y="-78" width="20" height="46" rx="10" fill="{skin}" '
        f'{stroke(6)}/>' for cx in (-27, -9, 9, 27))
    thumb = (f'<path d="M -44,-6 C -70,-18 -74,-48 -54,-58 C -40,-62 -34,-44 -34,-24 Z" '
             f'fill="{skin}" {stroke(6)}/>')
    knuckles = (f'<path d="M -26,-22 q 4,8 0,14 M -8,-24 q 4,8 0,14 M 10,-24 q 4,8 0,14 '
                f'M 28,-22 q 4,8 0,14" fill="none" stroke="{shade}" stroke-width="4" '
                f'stroke-linecap="round"/>')
    return group(arm + thumb + back + fingers + knuckles, x, y, s, rot, flip=flip)


def cloth_drape(cx: float, top: float, w: float, hem_y: float, *, seed: str = "cloth",
                handprints: int = 0, top_y: float | None = None) -> str:
    """Red cloth hanging from above the mirror down to a scalloped hem."""
    r = rng("cloth", seed)
    x0, x1 = cx - w / 2, cx + w / 2
    start_y = top if top_y is None else top_y
    if top_y is None:
        head = (f"M {x0:.0f},{top + 150:.0f} C {x0 - 10:.0f},{top + 10:.0f} "
                f"{cx - w * 0.22:.0f},{top - 44:.0f} {cx:.0f},{top - 44:.0f} "
                f"C {cx + w * 0.22:.0f},{top - 44:.0f} {x1 + 10:.0f},{top + 10:.0f} "
                f"{x1:.0f},{top + 150:.0f}")
    else:
        head = f"M {x0:.0f},{top_y:.0f} L {x1:.0f},{top_y:.0f}"
    scallops = 7
    step = (x1 + 14 - (x0 - 14)) / scallops
    hem = f"L {x1 + 14:.0f},{hem_y - 30:.0f}"
    hem_line = f"M {x1 + 14:.0f},{hem_y - 70:.0f}"
    for k in range(scallops):
        xa = x1 + 14 - step * k
        dip = r.uniform(8, 30)
        hem += (f" Q {xa - step / 2:.0f},{hem_y + dip:.0f} {xa - step:.0f},"
                f"{hem_y - 30:.0f}")
        hem_line += (f" Q {xa - step / 2:.0f},{hem_y - 40 + dip:.0f} {xa - step:.0f},"
                     f"{hem_y - 70:.0f}")
    shape = f"{head} {hem} Z"
    cid, defs = clip(f'<path d="{shape}"/>')
    folds = []
    for k in range(1, scallops):
        fx = x0 - 14 + step * k + r.uniform(-10, 10)
        bend = r.uniform(-36, 36)
        folds.append(f'<path d="M {fx:.0f},{start_y + 40:.0f} C {fx + bend:.0f},'
                     f'{(start_y + hem_y) / 2:.0f} {fx - bend:.0f},{hem_y - 200:.0f} '
                     f'{fx + bend * 0.3:.0f},{hem_y - 20:.0f}" fill="none" '
                     f'stroke="{CLOTH_DARK}" stroke-width="{r.uniform(9, 18):.0f}" '
                     f'stroke-linecap="round" opacity="0.85"/>')
        folds.append(f'<path d="M {fx + 26:.0f},{start_y + 90:.0f} C {fx + 26 + bend:.0f},'
                     f'{(start_y + hem_y) / 2:.0f} {fx + 26 - bend:.0f},{hem_y - 220:.0f} '
                     f'{fx + 30:.0f},{hem_y - 90:.0f}" fill="none" stroke="{CLOTH_LIGHT}" '
                     f'stroke-width="7" stroke-linecap="round" opacity="0.55"/>')
    prints = ""
    if handprints:
        span = w * 0.46
        for k in range(handprints):
            px = cx + (k - (handprints - 1) / 2) * span / max(1, handprints - 1) * (
                2 if handprints > 1 else 0) * 0.5
            py = (start_y + hem_y) / 2 + r.uniform(-60, 60) + 40
            prints += palm(px, py, 1.5, r.uniform(-14, 14), fill=CLOTH_LIGHT,
                           line=CLOTH_DARK, line_w=6, creases=False)
    return (f'{defs}<path d="{shape}" fill="{CLOTH}"/>'
            f'<g clip-path="url(#{cid})">{"".join(folds)}{prints}'
            f'<path d="{hem_line}" fill="none" stroke="{GOLD}" stroke-width="11" '
            f'stroke-dasharray="3 22" stroke-linecap="round"/>'
            f'<path d="{hem_line}" fill="none" stroke="{GOLD}" stroke-width="3" '
            f'transform="translate(0,-22)" opacity="0.8"/></g>'
            f'<path d="{shape}" fill="none" {stroke(8)}/>')


def cloth_aside(cx: float, top: float, w: float, h: float) -> str:
    """The cloth pulled off and left hanging from the top-left corner of the frame."""
    x0 = cx - w / 2
    shape = (f"M {x0 - 40:.0f},{top + 170:.0f} C {x0 - 60:.0f},{top + 20:.0f} "
             f"{x0 + 60:.0f},{top - 50:.0f} {cx - 30:.0f},{top - 46:.0f} "
             f"C {cx + 60:.0f},{top - 44:.0f} {cx + 140:.0f},{top - 10:.0f} "
             f"{cx + 170:.0f},{top + 40:.0f} C {cx + 40:.0f},{top + 20:.0f} "
             f"{x0 + 120:.0f},{top + 60:.0f} {x0 + 70:.0f},{top + 190:.0f} "
             f"C {x0 + 50:.0f},{top + 360:.0f} {x0 + 76:.0f},{top + h * 0.5:.0f} "
             f"{x0 + 30:.0f},{top + h * 0.62:.0f} L {x0 - 20:.0f},{top + h * 0.56:.0f} "
             f"L {x0 - 66:.0f},{top + h * 0.63:.0f} "
             f"C {x0 - 40:.0f},{top + h * 0.4:.0f} {x0 - 70:.0f},{top + 320:.0f} "
             f"{x0 - 40:.0f},{top + 170:.0f} Z")
    return (f'<path d="{shape}" fill="{CLOTH}" {stroke(8)}/>'
            f'<path d="M {x0 - 4:.0f},{top + 150:.0f} C {x0 - 30:.0f},{top + 320:.0f} '
            f'{x0 + 20:.0f},{top + 420:.0f} {x0 - 20:.0f},{top + h * 0.54:.0f} '
            f'M {x0 + 40:.0f},{top + 120:.0f} C {x0 + 20:.0f},{top + 300:.0f} '
            f'{x0 + 56:.0f},{top + 400:.0f} {x0 + 24:.0f},{top + h * 0.58:.0f}" fill="none" '
            f'stroke="{CLOTH_DARK}" stroke-width="13" stroke-linecap="round"/>'
            f'<path d="M {x0 + 20:.0f},{top + 30:.0f} Q {cx - 60:.0f},{top - 26:.0f} '
            f'{cx + 110:.0f},{top + 8:.0f}" fill="none" stroke="{CLOTH_LIGHT}" '
            f'stroke-width="8" stroke-linecap="round" opacity="0.6"/>')


def mirror(cx: float, top: float, w: float, h: float, *, content: str = "",
           seed: str = "mirror") -> tuple[str, dict]:
    """Arched wooden mirror. `content` is drawn inside the glass, clipped to it.

    Returns (svg, meta) where meta holds the glass rectangle and frame box.
    """
    r = rng("mirror", seed)
    x0, x1, y1 = cx - w / 2, cx + w / 2, top + h
    t = max(34.0, w * 0.085)
    arch = w * 0.42
    outer = arch_path(x0, top, x1, y1, arch)
    gx0, gx1, gy0, gy1 = x0 + t, x1 - t, top + t, y1 - t
    inner = arch_path(gx0, gy0, gx1, gy1, arch - t * 0.4)
    wid, wdefs = linear([(0, WOOD_LIGHT), (0.45, WOOD), (1, WOOD_DARK)], x1=0, y1=0, x2=1,
                        y2=1)
    gid, gdefs = linear([(0, GLASS_TOP), (1, GLASS_BOTTOM)])
    cid, cdefs = clip(f'<path d="{inner}"/>')
    grain = []
    for _ in range(9):
        side = r.choice((x0 + t * 0.5, x1 - t * 0.5))
        gy = r.uniform(top + arch, y1 - 120)
        grain.append(f'<path d="M {side + r.uniform(-8, 8):.0f},{gy:.0f} q '
                     f'{r.uniform(-7, 7):.0f},{r.uniform(40, 90):.0f} 0,'
                     f'{r.uniform(90, 170):.0f}" fill="none" stroke="{WOOD_DEEP}" '
                     f'stroke-width="4" opacity="0.6" stroke-linecap="round"/>')
    studs = "".join(
        f'<circle cx="{sx:.0f}" cy="{sy:.0f}" r="{t * 0.2:.0f}" fill="{GOLD}" {stroke(4)}/>'
        for sx, sy in ((x0 + t / 2, y1 - t / 2), (x1 - t / 2, y1 - t / 2),
                       (x0 + t / 2, top + arch), (x1 - t / 2, top + arch)))
    crest = (f'<path d="M {cx - 46:.0f},{top + 6:.0f} L {cx:.0f},{top - 58:.0f} '
             f'L {cx + 46:.0f},{top + 6:.0f} Z" fill="{WOOD}" {stroke(7)}/>'
             f'<circle cx="{cx:.0f}" cy="{top - 18:.0f}" r="11" fill="{GOLD}" {stroke(4)}/>')
    ledge = (f'<rect x="{x0 - 26:.0f}" y="{y1 - 8:.0f}" width="{w + 52:.0f}" height="40" '
             f'rx="8" fill="{WOOD_DARK}" {stroke(8)}/>')
    shine = (f'<g clip-path="url(#{cid})" fill="#ffffff">'
             f'<path d="M {gx0 + (gx1 - gx0) * 0.12:.0f},{gy1:.0f} L '
             f'{gx0 + (gx1 - gx0) * 0.62:.0f},{gy0:.0f} l 60,0 L '
             f'{gx0 + (gx1 - gx0) * 0.12 + 60:.0f},{gy1:.0f} Z" opacity="0.07"/>'
             f'<path d="M {gx0 + (gx1 - gx0) * 0.4:.0f},{gy1:.0f} L '
             f'{gx0 + (gx1 - gx0) * 0.9:.0f},{gy0:.0f} l 24,0 L '
             f'{gx0 + (gx1 - gx0) * 0.4 + 24:.0f},{gy1:.0f} Z" opacity="0.05"/></g>')
    svg = (f'{wdefs}{gdefs}{cdefs}{crest}'
           f'<path d="{outer}" fill="url(#{wid})" {stroke(9)}/>'
           f'{"".join(grain)}{studs}'
           f'<path d="{inner}" fill="url(#{gid})"/>'
           f'<g clip-path="url(#{cid})">{content}</g>{shine}'
           f'<path d="{inner}" fill="none" stroke="{WOOD_DEEP}" stroke-width="16" '
           f'opacity="0.55"/>'
           f'<path d="{inner}" fill="none" {stroke(7)}/>{ledge}')
    meta = {"glass": (gx0, gy0, gx1, gy1), "frame": (x0, top, x1, y1), "clip": cid,
            "arch": arch}
    return svg, meta


def knock_lines(cx: float, top: float, w: float, h: float, count: int = 3) -> str:
    """Impact ticks around the frame, drawn on the emissive pass so they glow."""
    out = []
    x0, x1 = cx - w / 2, cx + w / 2
    for k in range(count):
        y = top + h * (0.3 + 0.2 * k)
        for side, x in ((-1, x0 - 40), (1, x1 + 40)):
            out.append(f'<path d="M {x:.0f},{y:.0f} l {side * 64},-26 M {x:.0f},{y + 36:.0f} '
                       f'l {side * 76},0 M {x:.0f},{y + 72:.0f} l {side * 64},26" '
                       f'fill="none" stroke="#f4e9c8" stroke-width="10" '
                       f'stroke-linecap="round" opacity="0.85"/>')
    return "".join(out)


def door(cx: float, top: float, w: float, h: float, *, inside: str = "",
         is_open: bool = True) -> tuple[str, dict]:
    """Wooden door frame. When open, `inside` is drawn in the dark opening."""
    x0, x1, y1 = cx - w / 2, cx + w / 2, top + h
    t = w * 0.09
    did, ddefs = linear([(0, "#05090d"), (0.7, "#0b1722"), (1, "#152838")])
    cid, cdefs = clip(f'<rect x="{x0}" y="{top}" width="{w}" height="{h}"/>')
    frame = (f'<rect x="{x0 - t:.0f}" y="{top - t:.0f}" width="{w + 2 * t:.0f}" '
             f'height="{h + t:.0f}" fill="{WOOD_DARK}" {stroke(9)}/>'
             f'<rect x="{x0 - t - 24:.0f}" y="{top - t - 34:.0f}" width="{w + 2 * t + 48:.0f}" '
             f'height="38" rx="6" fill="{WOOD}" {stroke(8)}/>')
    if is_open:
        opening = (f'{ddefs}{cdefs}<rect x="{x0}" y="{top}" width="{w}" height="{h}" '
                   f'fill="url(#{did})"/><g clip-path="url(#{cid})">{inside}</g>'
                   f'<rect x="{x0}" y="{top}" width="{w}" height="{h}" fill="none" '
                   f'{stroke(8)}/>'
                   f'<path d="M {x1:.0f},{top:.0f} L {x1 + w * 0.3:.0f},{top + 50:.0f} '
                   f'L {x1 + w * 0.3:.0f},{y1 + 46:.0f} L {x1:.0f},{y1:.0f} Z" '
                   f'fill="{WOOD}" {stroke(8)}/>'
                   f'<path d="M {x1 + w * 0.1:.0f},{top + 60:.0f} l 0,{h - 60:.0f} '
                   f'M {x1 + w * 0.2:.0f},{top + 70:.0f} l 0,{h - 50:.0f}" fill="none" '
                   f'stroke="{WOOD_DEEP}" stroke-width="5" opacity="0.7"/>')
    else:
        planks = "".join(f'<path d="M {x0 + w * k / 5:.0f},{top} l 0,{h}" fill="none" '
                         f'stroke="{WOOD_DEEP}" stroke-width="6"/>' for k in range(1, 5))
        opening = (f'<rect x="{x0}" y="{top}" width="{w}" height="{h}" fill="{WOOD}" '
                   f'{stroke(8)}/>{planks}'
                   f'<rect x="{x0}" y="{top + h * 0.2:.0f}" width="{w}" height="34" '
                   f'fill="{WOOD_DARK}" {stroke(6)}/>'
                   f'<rect x="{x0}" y="{top + h * 0.72:.0f}" width="{w}" height="34" '
                   f'fill="{WOOD_DARK}" {stroke(6)}/>')
    step = (f'<rect x="{x0 - t - 40:.0f}" y="{y1:.0f}" width="{w + 2 * t + 80:.0f}" '
            f'height="46" rx="6" fill="#5b4a3c" {stroke(8)}/>')
    return frame + opening + step, {"opening": (x0, top, x1, y1)}


def charpai(cx: float, y: float, w: float = 900) -> str:
    """Rope cot seen from the side, slightly from above."""
    x0, x1 = cx - w / 2, cx + w / 2
    top = (f'<path d="M {x0 + 60:.0f},{y - 70:.0f} L {x1 - 20:.0f},{y - 70:.0f} '
           f'L {x1:.0f},{y:.0f} L {x0:.0f},{y:.0f} Z" fill="#c9b184" {stroke(8)}/>')
    weave = "".join(f'<path d="M {x0 + 60 + k * 44:.0f},{y - 70:.0f} l -56,70" fill="none" '
                    f'stroke="#8f7a52" stroke-width="5"/>' for k in range(1, int(w / 44)))
    rail = (f'<rect x="{x0 - 10:.0f}" y="{y - 6:.0f}" width="{w + 20:.0f}" height="36" '
            f'rx="10" fill="{WOOD}" {stroke(8)}/>')
    legs = "".join(f'<rect x="{lx:.0f}" y="{y + 22:.0f}" width="40" height="170" rx="8" '
                   f'fill="{WOOD_DARK}" {stroke(8)}/>' for lx in (x0 + 6, x1 - 46))
    return legs + top + weave + rail


def lantern(x: float, y: float, s: float = 1.0) -> str:
    """Hurricane lantern body; flame is the animated sprite at (x, y - 40 * s)."""
    body = (f'<rect x="-44" y="18" width="88" height="40" rx="10" fill="#3a444a" '
            f'{stroke(6)}/>'
            f'<path d="M -34,18 C -52,-30 -30,-96 0,-100 C 30,-96 52,-30 34,18 Z" '
            f'fill="#f6d27a" opacity="0.35" {stroke(6)}/>'
            f'<rect x="-30" y="-122" width="60" height="26" rx="8" fill="#3a444a" '
            f'{stroke(6)}/>'
            f'<path d="M -52,-110 C -80,-190 80,-190 52,-110" fill="none" {stroke(6)}/>')
    return group(body, x, y, s)
