"""Original 2D characters: bold outlines, big readable eyes, swappable looks.

Everything is drawn in local units with the head centred on (0, 0) and a head
roughly 200 units wide. `character()` places a bust in design space and returns
the SVG plus anchors (for example the flame of a hand-held diya).
"""

from __future__ import annotations

from .svg import OUTLINE, clip, group, stroke

LOOKS: dict[str, dict] = {
    "maa": dict(age="adult", female=True, skin="#c98d5e", shade="#a56c44", hair="#1d1311",
                hair_style="parted", outfit="saree", cloth="#7b2552", cloth_shade="#571838",
                border="#e3a93b", blouse="#3f1730", pallu=True, bindi=True, sindoor=True,
                nose_pin=True, earrings=True),
    "dadi": dict(age="elder", female=True, skin="#b98359", shade="#93613f", hair="#ded9d0",
                 brow="#9a9388", hair_style="parted", outfit="saree", cloth="#d9cdb3",
                 cloth_shade="#aa9d81", border="#3e4b7c", blouse="#8e8470", pallu=True,
                 wrinkles=True, earrings=True),
    "chintu": dict(age="child", skin="#d29c6d", shade="#b07a4e", hair="#17100e",
                   hair_style="boy", outfit="kurta", cloth="#e7dcc2", cloth_shade="#bfb295",
                   border="#b5472a", amulet=True),
    "papa": dict(age="adult", skin="#b9804f", shade="#935f38", hair="#1a1210",
                 hair_style="short", outfit="kurta", cloth="#d8d2c4", cloth_shade="#aaa392",
                 border="#6b6557", mustache=True, gamcha="#b5472a"),
    "amma": dict(age="elder", female=True, skin="#c08a5f", shade="#986645", hair="#8f8a84",
                 brow="#6f6a64", hair_style="parted", outfit="saree", cloth="#b9652a",
                 cloth_shade="#8a4819", border="#2f5d50", blouse="#5b2f14", pallu=True,
                 bindi=True, wrinkles=True, nose_pin=True),
    "ranger": dict(age="adult", skin="#d8a888", shade="#b08062", hair="#5a3a22",
                   hair_style="short", hat="ranger", outfit="jacket", cloth="#46593b",
                   cloth_shade="#33432b", border="#c9b37a", stubble=True),
    "nurse": dict(age="adult", female=True, skin="#8f5c3e", shade="#6f4329", hair="#1c1210",
                  hair_style="tied", outfit="scrubs", cloth="#3f7f86", cloth_shade="#2c5d63",
                  border="#d9e6e4", lanyard=True),
    "keeper": dict(age="elder", skin="#d2a184", shade="#aa7b60", hair="#cfcac2",
                   brow="#a8a39b", hair_style="short", hat="beanie", outfit="coat",
                   cloth="#3b4652", cloth_shade="#2a333d", border="#8a6a3a", beard=True,
                   wrinkles=True),
    "traveller": dict(age="adult", skin="#cfa07e", shade="#a7795a", hair="#2a1c14",
                      hair_style="short", outfit="coat", cloth="#5a4636",
                      cloth_shade="#403126", border="#b08a4a"),
}

EXPRESSIONS: dict[str, dict] = {
    "neutral": dict(eye=1.0, iris=1.0, brow=(0, 0), mouth="flat", lid=0.12),
    "stern": dict(eye=0.82, iris=1.0, brow=(12, -8), mouth="frown", lid=0.34),
    "worried": dict(eye=1.05, iris=0.92, brow=(-12, 6), mouth="frown_small", lid=0.0),
    "scared": dict(eye=1.3, iris=0.7, brow=(-16, 4), mouth="o_small", lid=0.0, sweat=True),
    "shocked": dict(eye=1.45, iris=0.58, brow=(-20, -10), mouth="o_big", lid=0.0),
    "crying": dict(eye=0.6, iris=0.95, brow=(-18, 10), mouth="cry", lid=0.42, tears=True),
    "sad": dict(eye=0.88, iris=1.0, brow=(-14, 8), mouth="frown", lid=0.28),
    "smile": dict(eye=0.9, iris=1.0, brow=(0, 0), mouth="smile", lid=0.15),
    "creepy_smile": dict(eye=1.28, iris=0.56, brow=(2, -6), mouth="smile_wide", lid=0.0),
    "grin": dict(eye=1.42, iris=0.42, brow=(8, -12), mouth="grin", lid=0.0),
    "asleep": dict(eye=0.0, iris=1.0, brow=(0, 0), mouth="flat", lid=0.0),
    "asleep_smile": dict(eye=0.0, iris=1.0, brow=(0, 0), mouth="smile_wide", lid=0.0),
    "blank": dict(eye=1.1, iris=0.78, brow=None, mouth="flat", lid=0.0),
}

GEOMETRY = {
    "adult": dict(rx=98, ry=114, eye_y=-6, eye_dx=41, erx=25, ery=17, mouth_y=62, nose_y=10,
                  iris=14, body=1.0),
    "child": dict(rx=104, ry=102, eye_y=2, eye_dx=45, erx=29, ery=23, mouth_y=58, nose_y=22,
                  iris=17, body=0.78),
    "elder": dict(rx=96, ry=112, eye_y=-4, eye_dx=40, erx=23, ery=14, mouth_y=64, nose_y=12,
                  iris=13, body=0.94),
}

EYE_WHITE = "#f4ecdd"
MOUTH_DARK = "#3b0f10"
TEETH = "#f3ead6"
TEAR = "#cfeefa"


def look_of(who: str) -> dict:
    return LOOKS.get(who, LOOKS["maa"])


def _face_path(rx: float, ry: float) -> str:
    return (f"M {-rx},-8 C {-rx},{-ry * 1.36:.1f} {rx},{-ry * 1.36:.1f} {rx},-8 "
            f"C {rx},{ry * 0.6:.1f} {rx * 0.5:.1f},{ry} 0,{ry} "
            f"C {-rx * 0.5:.1f},{ry} {-rx},{ry * 0.6:.1f} {-rx},-8 Z")


def _eye(cx, cy, rx, ry, expr, side, look, geo, gaze, glow) -> str:
    opening = expr["eye"]
    lash = ""
    if look.get("female"):
        ox = cx + side * rx
        lash = (f'<path d="M {ox:.1f},{cy - 2:.1f} l {side * 13},{-11}" fill="none" '
                f'{stroke(6)}/>')
    if opening <= 0:
        return (f'<path d="M {cx - rx},{cy} Q {cx},{cy + ry * 0.9:.1f} {cx + rx},{cy}" '
                f'fill="none" {stroke(7)}/>{lash}')
    h = ry * opening
    cid, defs = clip(f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{h:.1f}"/>')
    iris_r = geo["iris"] * expr.get("iris", 1.0)
    ix = cx + gaze[0] * rx * 0.38
    iy = cy + gaze[1] * h * 0.32
    white = "#fff3bf" if glow else EYE_WHITE
    iris_fill = "#f4c21c" if glow else "#2a1508"
    pupil = (f'<circle cx="{ix:.1f}" cy="{iy:.1f}" r="{iris_r * 0.34:.1f}" fill="#120806"/>'
             if glow else "")
    lid = ""
    if expr.get("lid", 0) > 0:
        lid_h = 2 * h * expr["lid"]
        ly = cy - h + lid_h
        lid = (f'<rect x="{cx - rx - 3}" y="{cy - h - 3:.1f}" width="{2 * rx + 6}" '
               f'height="{lid_h + 3:.1f}" fill="{look["skin"]}"/>'
               f'<path d="M {cx - rx - 3},{ly:.1f} L {cx + rx + 3},{ly:.1f}" fill="none" '
               f'{stroke(6)}/>')
    return (
        f'{defs}<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{h:.1f}" fill="{white}"/>'
        f'<g clip-path="url(#{cid})">'
        f'<circle cx="{ix:.1f}" cy="{iy:.1f}" r="{iris_r:.1f}" fill="{iris_fill}"/>{pupil}'
        f'<circle cx="{ix - iris_r * 0.34:.1f}" cy="{iy - iris_r * 0.38:.1f}" '
        f'r="{max(2.2, iris_r * 0.26):.1f}" fill="#ffffff" opacity="0.92"/>{lid}</g>'
        f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{h:.1f}" fill="none" {stroke(5)}/>'
        f'<path d="M {cx - rx},{cy} Q {cx},{cy - 2 * h:.1f} {cx + rx},{cy}" fill="none" '
        f'{stroke(8)}/>{lash}'
    )


def _brows(expr, geo, look) -> str:
    if expr.get("brow") is None:
        return ""
    inner_dy, outer_dy = expr["brow"]
    base = geo["eye_y"] - geo["ery"] * max(expr["eye"], 0.8) - 20
    color = look.get("brow", look["hair"])
    width = 9 if look.get("female") or look["age"] == "elder" else 11
    out = []
    for s in (-1, 1):
        x_in, x_out = s * (geo["eye_dx"] - 27), s * (geo["eye_dx"] + 27)
        y_in, y_out = base + inner_dy, base + outer_dy + 4
        cx, cy = s * geo["eye_dx"], (y_in + y_out) / 2 - 9
        out.append(f'<path d="M {x_in},{y_in:.1f} Q {cx},{cy:.1f} {x_out},{y_out:.1f}" '
                   f'fill="none" stroke="{color}" stroke-width="{width}" '
                   f'stroke-linecap="round"/>')
    return "".join(out)


def _mouth(kind: str, my: float) -> str:
    if kind == "smile":
        return f'<path d="M -26,{my - 4} Q 0,{my + 18} 26,{my - 4}" fill="none" {stroke(6)}/>'
    if kind == "frown":
        return f'<path d="M -24,{my + 7} Q 0,{my - 10} 24,{my + 7}" fill="none" {stroke(6)}/>'
    if kind == "frown_small":
        return f'<path d="M -15,{my + 5} Q 0,{my - 5} 15,{my + 5}" fill="none" {stroke(6)}/>'
    if kind == "o_small":
        return (f'<ellipse cx="0" cy="{my + 3}" rx="13" ry="11" fill="{MOUTH_DARK}" '
                f'{stroke(5)}/>')
    if kind == "o_big":
        return (f'<ellipse cx="0" cy="{my + 8}" rx="22" ry="29" fill="{MOUTH_DARK}" '
                f'{stroke(6)}/>'
                f'<path d="M -14,{my - 12} Q 0,{my - 4} 14,{my - 12}" fill="none" '
                f'stroke="{TEETH}" stroke-width="7" stroke-linecap="round"/>'
                f'<ellipse cx="0" cy="{my + 26}" rx="11" ry="7" fill="#a33a3a"/>')
    if kind == "cry":
        return (f'<path d="M -30,{my + 13} Q 0,{my - 20} 30,{my + 13} Q 0,{my + 27} '
                f'-30,{my + 13} Z" fill="{MOUTH_DARK}" {stroke(6)}/>'
                f'<path d="M -14,{my + 30} Q 0,{my + 36} 14,{my + 30}" fill="none" '
                f'{stroke(4)} opacity="0.6"/>')
    if kind == "smile_wide":
        return (f'<path d="M -56,{my - 12} Q 0,{my + 34} 56,{my - 12}" fill="none" '
                f'{stroke(7)}/>'
                f'<path d="M -64,{my - 24} q 2,12 12,14 M 64,{my - 24} q -2,12 -12,14" '
                f'fill="none" {stroke(5)}/>')
    if kind == "grin":
        shape = (f"M -68,{my - 24} Q 0,{my + 54} 68,{my - 24} Q 0,{my + 10} "
                 f"-68,{my - 24} Z")
        cid, defs = clip(f'<path d="{shape}"/>')
        teeth = "".join(f'<path d="M {x},{my - 30} L {x},{my + 40}" fill="none" '
                        f'stroke="{OUTLINE}" stroke-width="3"/>' for x in range(-60, 61, 12))
        return (f'{defs}<path d="{shape}" fill="{TEETH}"/>'
                f'<g clip-path="url(#{cid})">{teeth}'
                f'<path d="M -66,{my - 20} Q 0,{my + 32} 66,{my - 20}" fill="none" '
                f'stroke="{OUTLINE}" stroke-width="3"/></g>'
                f'<path d="{shape}" fill="none" {stroke(6)}/>'
                f'<path d="M -76,{my - 38} q 0,14 10,18 M 76,{my - 38} q 0,14 -10,18" '
                f'fill="none" {stroke(5)}/>')
    return f'<path d="M -19,{my} Q 0,{my + 4} 19,{my}" fill="none" {stroke(6)}/>'


def _hair_front(look, geo) -> str:
    rx, ry, hair = geo["rx"], geo["ry"], look["hair"]
    style = look.get("hair_style", "parted")
    top = -ry - 4
    if style in ("parted", "tied"):
        lobe = (f"M 0,{top} C {-rx * 0.5:.0f},{top - 8} {-rx - 8},{-ry * 0.74:.0f} "
                f"{-rx - 3},-12 C {-rx * 0.94:.0f},{-ry * 0.46:.0f} {-rx * 0.6:.0f},"
                f"{-ry * 0.7:.0f} -5,{-ry * 0.74:.0f} Z")
        out = (f'<path d="{lobe}" fill="{hair}" {stroke(6)}/>'
               f'<g transform="scale(-1,1)"><path d="{lobe}" fill="{hair}" {stroke(6)}/></g>')
        if look.get("sindoor"):
            out += (f'<path d="M 0,{top + 4} L 0,{-ry * 0.76:.0f}" fill="none" '
                    f'stroke="#d3261f" stroke-width="8" stroke-linecap="round"/>')
        return out
    if style == "boy":
        fringe = (f"M {-rx - 5},-14 C {-rx - 14},{-ry * 1.38:.0f} {rx + 14},{-ry * 1.38:.0f} "
                  f"{rx + 5},-14 C {rx * 0.86:.0f},-46 {rx * 0.66:.0f},-60 {rx * 0.5:.0f},-56 "
                  f"L {rx * 0.38:.0f},-78 L {rx * 0.2:.0f},-54 L 4,-80 L {-rx * 0.16:.0f},-54 "
                  f"L {-rx * 0.34:.0f},-78 L {-rx * 0.5:.0f},-56 C {-rx * 0.68:.0f},-60 "
                  f"{-rx * 0.88:.0f},-46 {-rx - 5},-14 Z")
        tuft = (f'<path d="M -8,{top - 6} C -10,{top - 34} 8,{top - 46} 26,{top - 40} '
                f'C 14,{top - 30} 14,{top - 14} 18,{top - 4} Z" fill="{hair}" {stroke(6)}/>')
        return f'{tuft}<path d="{fringe}" fill="{hair}" {stroke(6)}/>'
    fringe = (f"M {-rx - 4},-18 C {-rx - 10},{-ry * 1.36:.0f} {rx + 10},{-ry * 1.36:.0f} "
              f"{rx + 4},-18 C {rx * 0.8:.0f},-58 {rx * 0.4:.0f},-74 0,-70 "
              f"C {-rx * 0.4:.0f},-74 {-rx * 0.8:.0f},-58 {-rx - 4},-18 Z")
    return f'<path d="{fringe}" fill="{hair}" {stroke(6)}/>'


def _hair_back(look, geo) -> str:
    rx, ry, hair = geo["rx"], geo["ry"], look["hair"]
    style = look.get("hair_style", "parted")
    if style in ("parted", "tied") and not look.get("pallu"):
        return (f'<circle cx="0" cy="{-ry - 26}" r="46" fill="{hair}" {stroke(6)}/>'
                f'<ellipse cx="0" cy="-10" rx="{rx + 10}" ry="{ry + 6}" fill="{hair}" '
                f'{stroke(6)}/>')
    if style == "parted":
        return f'<ellipse cx="0" cy="-12" rx="{rx + 8}" ry="{ry + 4}" fill="{hair}"/>'
    return ""


def _pallu_hood(look) -> str:
    cloth, border = look["cloth"], look["border"]
    hood = ("M -128,-10 C -140,-176 140,-176 128,-10 C 142,96 188,170 262,250 "
            "L 262,330 L -262,330 L -262,250 C -188,170 -142,96 -128,-10 Z")
    return (f'<path d="{hood}" fill="{cloth}" {stroke(7)}/>'
            f'<path d="M -150,120 C -170,180 -210,230 -250,262 M 150,120 C 170,180 210,230 '
            f'250,262" fill="none" stroke="{look["cloth_shade"]}" stroke-width="7" '
            f'stroke-linecap="round"/>'
            f'<path d="M -118,-10 C -128,-160 128,-160 118,-10" fill="none" stroke="{border}" '
            f'stroke-width="9"/>')


def _pallu_front(look) -> str:
    band = ("M -116,-22 C -124,-166 124,-166 116,-22 L 103,-30 C 100,-124 -100,-124 "
            "-103,-30 Z")
    return (f'<path d="{band}" fill="{look["cloth"]}" {stroke(6)}/>'
            f'<path d="M -106,-34 C -102,-124 102,-124 106,-34" fill="none" '
            f'stroke="{look["border"]}" stroke-width="8"/>')


def _hat(look, geo) -> str:
    kind, ry = look.get("hat"), geo["ry"]
    if kind == "ranger":
        return (f'<path d="M -92,{-ry * 0.62:.0f} C -86,{-ry - 86} 86,{-ry - 86} 92,'
                f'{-ry * 0.62:.0f} Z" fill="#6a5a3a" {stroke(7)}/>'
                f'<ellipse cx="0" cy="{-ry * 0.6:.0f}" rx="176" ry="30" fill="#7a6944" '
                f'{stroke(7)}/>'
                f'<path d="M -92,{-ry * 0.72:.0f} Q 0,{-ry * 0.56:.0f} 92,{-ry * 0.72:.0f}" '
                f'fill="none" stroke="#2f2616" stroke-width="13"/>')
    if kind == "beanie":
        return (f'<path d="M -104,{-ry * 0.42:.0f} C -112,{-ry - 96} 112,{-ry - 96} 104,'
                f'{-ry * 0.42:.0f} Z" fill="#7a2f2a" {stroke(7)}/>'
                f'<rect x="-110" y="{-ry * 0.62:.0f}" width="220" height="40" rx="14" '
                f'fill="#5c211d" {stroke(7)}/>')
    if kind == "top":
        return (f'<rect x="-74" y="{-ry - 150}" width="148" height="150" rx="8" '
                f'fill="#141a1d" {stroke(7)}/>'
                f'<ellipse cx="0" cy="{-ry * 0.74:.0f}" rx="132" ry="20" fill="#141a1d" '
                f'{stroke(7)}/>')
    return ""


def _wrinkles(look, geo) -> str:
    c, ey, dx = look["shade"], geo["eye_y"], geo["eye_dx"]
    return (f'<g fill="none" stroke="{c}" stroke-width="4.5" stroke-linecap="round">'
            f'<path d="M -46,{ey - 62} Q 0,{ey - 72} 46,{ey - 62}"/>'
            f'<path d="M -34,{ey - 78} Q 0,{ey - 86} 34,{ey - 78}"/>'
            f'<path d="M {-dx - 34},{ey - 4} l -12,-7 M {-dx - 35},{ey + 5} l -13,4"/>'
            f'<path d="M {dx + 34},{ey - 4} l 12,-7 M {dx + 35},{ey + 5} l 13,4"/>'
            f'<path d="M {-dx - 16},{ey + 24} Q {-dx},{ey + 33} {-dx + 18},{ey + 25}"/>'
            f'<path d="M {dx + 16},{ey + 24} Q {dx},{ey + 33} {dx - 18},{ey + 25}"/>'
            f'<path d="M -30,{ey + 44} q -13,20 -9,40 M 30,{ey + 44} q 13,20 9,40"/></g>')


def _tears(geo, expr) -> str:
    out = []
    ey, dx = geo["eye_y"], geo["eye_dx"]
    h = geo["ery"] * expr["eye"]
    for s in (-1, 1):
        x, y = s * dx, ey + h + 3
        out.append(
            f'<path d="M {x - s * 3},{y} C {x - s * 12},{y + 34} {x - s * 2},{y + 62} '
            f'{x - s * 13},{y + 96}" fill="none" stroke="{TEAR}" stroke-width="10" '
            f'stroke-linecap="round" opacity="0.92"/>'
            f'<path d="M {x + s * 15},{y - 4} C {x + s * 23},{y + 22} {x + s * 19},{y + 40} '
            f'{x + s * 25},{y + 58}" fill="none" stroke="{TEAR}" stroke-width="6" '
            f'stroke-linecap="round" opacity="0.8"/>'
            f'<ellipse cx="{x - s * 13}" cy="{y + 104}" rx="7.5" ry="10" fill="{TEAR}" '
            f'opacity="0.95"/>')
    return "".join(out)


def _body(look, geo) -> str:
    w = geo["body"]
    cloth, shade, border = look["cloth"], look["cloth_shade"], look["border"]
    skin = look["skin"]
    torso = (f"M {-58 * w:.0f},138 C {-150 * w:.0f},148 {-236 * w:.0f},182 {-262 * w:.0f},"
             f"300 L {-300 * w:.0f},1150 L {300 * w:.0f},1150 L {262 * w:.0f},300 "
             f"C {236 * w:.0f},182 {150 * w:.0f},148 {58 * w:.0f},138 Z")
    neck = (f'<path d="M -36,84 L -40,158 Q 0,186 40,158 L 36,84 Z" fill="{skin}" '
            f'{stroke(6)}/>'
            f'<path d="M -36,100 Q 0,136 36,100 L 36,84 L -36,84 Z" fill="{look["shade"]}" '
            f'opacity="0.75"/>')
    outfit = look.get("outfit", "kurta")
    if outfit == "saree":
        out = (f'<path d="{torso}" fill="{look.get("blouse", shade)}" {stroke(7)}/>{neck}'
               f'<path d="M {-170 * w:.0f},150 L {-36 * w:.0f},150 L {310 * w:.0f},640 '
               f'L {310 * w:.0f},1150 L {-300 * w:.0f},1150 L {-262 * w:.0f},300 '
               f'C {-250 * w:.0f},220 {-220 * w:.0f},176 {-170 * w:.0f},150 Z" '
               f'fill="{cloth}" {stroke(7)}/>'
               f'<path d="M {-36 * w:.0f},150 L {310 * w:.0f},640" fill="none" '
               f'stroke="{border}" stroke-width="16"/>'
               f'<path d="M {-150 * w:.0f},260 L {120 * w:.0f},640 M {-220 * w:.0f},330 '
               f'L {-20 * w:.0f},700 M {-250 * w:.0f},470 L {-120 * w:.0f},760" fill="none" '
               f'stroke="{shade}" stroke-width="7" stroke-linecap="round"/>')
    elif outfit == "kurta":
        out = (f'<path d="{torso}" fill="{cloth}" {stroke(7)}/>{neck}'
               f'<path d="M -44,146 Q 0,196 44,146" fill="none" stroke="{border}" '
               f'stroke-width="10" stroke-linecap="round"/>'
               f'<path d="M 0,176 L 0,420" fill="none" stroke="{shade}" stroke-width="7"/>'
               f'<circle cx="0" cy="236" r="6" fill="{border}"/>'
               f'<circle cx="0" cy="300" r="6" fill="{border}"/>'
               f'<path d="M {-200 * w:.0f},330 q 20,180 6,380 M {200 * w:.0f},330 '
               f'q -20,180 -6,380" fill="none" stroke="{shade}" stroke-width="7" '
               f'stroke-linecap="round"/>')
        if look.get("gamcha"):
            out += (f'<path d="M {-210 * w:.0f},176 L {-120 * w:.0f},150 L {-70 * w:.0f},'
                    f'640 L {-190 * w:.0f},640 Z" fill="{look["gamcha"]}" {stroke(7)}/>')
    elif outfit == "scrubs":
        out = (f'<path d="{torso}" fill="{cloth}" {stroke(7)}/>{neck}'
               f'<path d="M -52,142 L 0,250 L 52,142" fill="{skin}" {stroke(7)}/>'
               f'<path d="M -52,142 L 0,250 L 52,142" fill="none" stroke="{border}" '
               f'stroke-width="5"/>'
               f'<rect x="{60 * w:.0f}" y="330" width="96" height="64" rx="8" '
               f'fill="{shade}" {stroke(5)}/>')
        if look.get("lanyard"):
            out += ('<path d="M -40,150 L 0,360 L 40,150" fill="none" stroke="#d7a531" '
                    'stroke-width="6"/><rect x="-26" y="352" width="52" height="68" rx="6" '
                    f'fill="#efe9da" {stroke(5)}/>')
    else:
        out = (f'<path d="{torso}" fill="{cloth}" {stroke(7)}/>{neck}'
               f'<path d="M -70,134 L -18,260 L 0,196 L 18,260 L 70,134 L 40,150 Q 0,176 '
               f'-40,150 Z" fill="{shade}" {stroke(7)}/>'
               f'<path d="M 0,196 L 0,1150" fill="none" stroke="{border}" '
               f'stroke-width="6"/>'
               f'<path d="M {-190 * w:.0f},320 q 16,200 4,420 M {190 * w:.0f},320 '
               f'q -16,200 -4,420" fill="none" stroke="{shade}" stroke-width="7"/>')
    if look.get("amulet"):
        out += ('<path d="M -38,150 Q 0,214 38,150" fill="none" stroke="#141010" '
                'stroke-width="5"/><rect x="-10" y="186" width="20" height="24" rx="4" '
                f'fill="#c9a544" {stroke(4)}/>')
    return out


def _held_diya(look) -> str:
    """A raised hand cupping a diya at cheek height, forearm dropping out of frame."""
    from .props import diya
    skin = look["skin"]
    arm = (f'<path d="M -50,52 L -78,1000 L 92,1000 L 50,52 Z" fill="{skin}" {stroke(6)}/>'
           f'<path d="M -70,250 L -98,1000 L 112,1000 L 74,250 Q 0,226 -70,250 Z" '
           f'fill="{look["cloth"]}" {stroke(6)}/>')
    hand = (f'<path d="M -70,30 C -76,2 -48,-8 -32,8 L 32,8 C 48,-8 76,2 70,30 '
            f'C 64,70 -64,70 -70,30 Z" fill="{skin}" {stroke(6)}/>'
            f'<path d="M -36,36 q 4,14 0,24 M -10,38 q 4,14 0,24 M 16,38 q 4,14 0,24" '
            f'fill="none" stroke="{look["shade"]}" stroke-width="4" stroke-linecap="round"/>')
    return arm + hand + diya(0, 0, 1.15)


def head(who: str, expression: str = "neutral", *, gaze=(0.0, 0.0),
         glow_eyes: bool = False, tint: str | None = None) -> str:
    """Head only, centred on the origin."""
    look = look_of(who)
    geo = GEOMETRY[look["age"]]
    expr = EXPRESSIONS.get(expression, EXPRESSIONS["neutral"])
    rx, ry = geo["rx"], geo["ry"]
    skin = look["skin"]
    face = _face_path(rx, ry)
    cid, defs = clip(f'<path d="{face}"/>')
    parts = [defs]
    for s in (-1, 1):
        parts.append(f'<ellipse cx="{s * (rx - 2)}" cy="10" rx="17" ry="26" fill="{skin}" '
                     f'{stroke(6)}/>')
        if look.get("earrings"):
            parts.append(f'<circle cx="{s * (rx + 4)}" cy="40" r="9" fill="#e3a93b" '
                         f'{stroke(4)}/>')
    parts.append(f'<path d="{face}" fill="{skin}"/>')
    parts.append(f'<g clip-path="url(#{cid})">'
                 f'<ellipse cx="{rx * 0.95:.0f}" cy="30" rx="{rx * 0.5:.0f}" ry="{ry}" '
                 f'fill="{look["shade"]}" opacity="0.55"/>'
                 f'<ellipse cx="0" cy="{ry + 26}" rx="{rx}" ry="46" fill="{look["shade"]}" '
                 f'opacity="0.5"/></g>')
    if look.get("stubble") or look.get("beard"):
        beard = "#d9d4cc" if look.get("beard") else "#6b4a34"
        op = 0.95 if look.get("beard") else 0.32
        parts.append(f'<g clip-path="url(#{cid})"><path d="M {-rx},20 Q 0,{ry * 0.52:.0f} '
                     f'{rx},20 L {rx},{ry + 10} L {-rx},{ry + 10} Z" fill="{beard}" '
                     f'opacity="{op}"/></g>')
    parts.append(f'<path d="{face}" fill="none" {stroke(7)}/>')
    if look.get("wrinkles"):
        parts.append(_wrinkles(look, geo))
    parts.append(_hair_front(look, geo))
    if look.get("pallu"):
        parts.append(_pallu_front(look))
    parts.append(_hat(look, geo))
    parts.append(_brows(expr, geo, look))
    for s in (-1, 1):
        parts.append(_eye(s * geo["eye_dx"], geo["eye_y"], geo["erx"], geo["ery"], expr, s,
                          look, geo, gaze, glow_eyes))
    ny = geo["nose_y"]
    if look["age"] == "child":
        parts.append(f'<path d="M -8,{ny} q 8,8 16,0" fill="none" {stroke(5)}/>')
    else:
        parts.append(f'<path d="M -3,{ny - 14} q -12,26 2,32 q 9,3 14,-3" fill="none" '
                     f'{stroke(5)}/>')
    if look.get("nose_pin"):
        parts.append(f'<circle cx="-13" cy="{ny + 14}" r="4.5" fill="#f0c04a" {stroke(2)}/>')
    if look.get("mustache"):
        parts.append(f'<path d="M -40,{geo["mouth_y"] - 14} Q -18,{geo["mouth_y"] - 30} 0,'
                     f'{geo["mouth_y"] - 18} Q 18,{geo["mouth_y"] - 30} 40,'
                     f'{geo["mouth_y"] - 14} Q 18,{geo["mouth_y"] - 6} 0,'
                     f'{geo["mouth_y"] - 10} Q -18,{geo["mouth_y"] - 6} -40,'
                     f'{geo["mouth_y"] - 14} Z" fill="{look["hair"]}" {stroke(5)}/>')
    parts.append(_mouth(expr["mouth"], geo["mouth_y"]))
    if look.get("bindi"):
        parts.append(f'<circle cx="0" cy="{geo["eye_y"] - geo["ery"] - 30}" r="9" '
                     f'fill="#d3261f" {stroke(3)}/>')
    if expr.get("tears"):
        parts.append(_tears(geo, expr))
    if expr.get("sweat"):
        parts.append(f'<path d="M {rx - 22},{geo["eye_y"] - 52} q 12,20 0,30 q -12,-10 0,-30 '
                     f'Z" fill="{TEAR}" {stroke(3)} opacity="0.9"/>')
    if tint:
        parts.append(f'<path d="{face}" fill="{tint}" opacity="0.28"/>')
    return "".join(parts)


def character(who: str, expression: str = "neutral", x: float = 540, y: float = 760,
              scale: float = 2.2, *, flip: bool = False, gaze=(0.0, 0.0),
              glow_eyes: bool = False, hold_diya: bool = False, tilt: float = 0.0,
              tint: str | None = None, body: bool = True) -> tuple[str, dict]:
    """A bust in design space. Returns (svg, anchors)."""
    look = look_of(who)
    geo = GEOMETRY[look["age"]]
    parts = []
    if look.get("pallu"):
        parts.append(_pallu_hood(look))
    if body:
        parts.append(_body(look, geo))
    head_svg = _hair_back(look, geo) + head(who, expression, gaze=gaze, glow_eyes=glow_eyes,
                                           tint=tint)
    if tilt:
        head_svg = f'<g transform="rotate({tilt:.1f} 0 110)">{head_svg}</g>'
    parts.append(head_svg)
    anchors: dict = {"head": (x, y), "head_radius": geo["rx"] * scale}
    if hold_diya:
        hx, hy = 186 * geo["body"], 196
        parts.append(group(_held_diya(look), hx, hy))
        sign = -1 if flip else 1
        anchors["flame"] = (x + sign * hx * scale, y + (hy - 20) * scale)
        anchors["flame_scale"] = scale * 1.15
    return group("".join(parts), x, y, scale, flip=flip), anchors


def figure_back(who: str, x: float, y: float, scale: float = 2.0) -> str:
    """Back-of-head silhouette used as a foreground viewer."""
    look = look_of(who)
    geo = GEOMETRY[look["age"]]
    rx, ry, w = geo["rx"], geo["ry"], geo["body"]
    torso = (f"M {-58 * w:.0f},138 C {-150 * w:.0f},148 {-236 * w:.0f},182 {-262 * w:.0f},"
             f"300 L {-300 * w:.0f},1150 L {300 * w:.0f},1150 L {262 * w:.0f},300 "
             f"C {236 * w:.0f},182 {150 * w:.0f},148 {58 * w:.0f},138 Z")
    parts = []
    if look.get("pallu"):
        parts.append(_pallu_hood(look))
        parts.append(f'<path d="{torso}" fill="{look["cloth"]}" {stroke(7)}/>')
        parts.append(f'<path d="M -128,-10 C -140,-176 140,-176 128,-10 C 120,90 -120,90 '
                     f'-128,-10 Z" fill="{look["cloth"]}" {stroke(7)}/>'
                     f'<path d="M -60,-120 C -30,-40 -40,40 -70,80 M 50,-126 C 40,-40 60,30 '
                     f'84,70" fill="none" stroke="{look["cloth_shade"]}" stroke-width="7" '
                     f'stroke-linecap="round"/>')
    else:
        parts.append(f'<path d="{torso}" fill="{look["cloth"]}" {stroke(7)}/>')
        parts.append(f'<path d="M -34,84 L -38,160 L 38,160 L 34,84 Z" fill="{look["skin"]}" '
                     f'{stroke(6)}/>')
        for s in (-1, 1):
            parts.append(f'<ellipse cx="{s * (rx - 2)}" cy="10" rx="17" ry="26" '
                         f'fill="{look["skin"]}" {stroke(6)}/>')
        parts.append(f'<path d="{_face_path(rx, ry)}" fill="{look["skin"]}" {stroke(7)}/>')
        parts.append(f'<path d="M {-rx - 5},20 C {-rx - 14},{-ry * 1.4:.0f} {rx + 14},'
                     f'{-ry * 1.4:.0f} {rx + 5},20 C {rx * 0.7:.0f},{ry * 0.62:.0f} '
                     f'{-rx * 0.7:.0f},{ry * 0.62:.0f} {-rx - 5},20 Z" fill="{look["hair"]}" '
                     f'{stroke(7)}/>')
        if look.get("hair_style") == "boy":
            parts.append(f'<path d="M -8,{-ry - 10} C -10,{-ry - 38} 8,{-ry - 50} 26,'
                         f'{-ry - 44} C 14,{-ry - 34} 14,{-ry - 18} 18,{-ry - 8} Z" '
                         f'fill="{look["hair"]}" {stroke(6)}/>')
    return group("".join(parts), x, y, scale)

