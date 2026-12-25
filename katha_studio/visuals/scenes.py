"""Visual presets: each one turns a small params dict into layered scene art.

A preset returns a `SceneArt` holding flat SVG layers plus the lights, flames
and camera focus the compositor needs. Layers:

* `bg`  opaque backdrop (replaceable with `--assets-dir` paintings)
* `fg`  characters and foreground props, moves slightly more than `bg`
* `fx`  optional animated layer (sliding cloth, fog that fades in, title text)

What a painted background replaces depends on the preset (`Preset.painted`):
`all` of the generated backdrop, only the `room` behind a subject that is
drawn into the backdrop (a reflection, a sleeper), or `none` of it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .. import fonts
from . import props
from .characters import LOOKS, character, figure_back, head
from .svg import (CANVAS_X0, CANVAS_Y0, DESIGN_H, DESIGN_W, full_rect, group, linear, rng,
                  stroke)


@dataclass
class Layer:
    name: str
    svg: str = ""
    # The part of `svg` that holds the scene's subject. It is drawn again on top
    # of a painted background, so a creator's painting swaps the room, not the story.
    keep: str = ""
    emit: str = ""
    parallax: float = 1.0
    move: tuple[float, float] = (0.0, 0.0)
    fade: tuple[float, float] | None = None
    paint: Callable[[Image.Image, float], Image.Image] | None = None
    lit: bool = True
    casts_shadow: bool = False


@dataclass
class SceneArt:
    layers: list[Layer]
    lights: list[dict] = field(default_factory=list)
    flames: list[dict] = field(default_factory=list)
    focus: tuple[float, float] = (DESIGN_W / 2, DESIGN_H * 0.42)
    roi: tuple[float, float, float, float] = (90, 260, 990, 1300)


@dataclass
class Preset:
    name: str
    fn: Callable[[dict, dict], SceneArt]
    summary: str
    style: str
    params: str
    painted: str = "all"


PAINTED_MODES = {
    "all": "a painted file replaces the whole generated set, props included; characters "
           "on their own layer, lighting and captions stay",
    "room": "a painted file replaces the room; the generated subject is drawn on top of it",
    "none": "the picture is the subject, so a painted file is ignored",
}
PRESETS: dict[str, Preset] = {}


def preset(name: str, summary: str, style: str = "indian_village", params: str = "",
           painted: str = "all"):
    def wrap(fn):
        PRESETS[name] = Preset(name, fn, summary, style, params, painted)
        return fn
    return wrap


def build(visual: dict, ctx: dict) -> SceneArt:
    name = visual.get("preset", "")
    if name not in PRESETS:
        raise KeyError(f"unknown visual preset: {name!r}")
    return PRESETS[name].fn(visual, ctx)


def design_to_canvas(x: float, y: float, canvas_scale: float) -> tuple[float, float]:
    return (x - CANVAS_X0) * canvas_scale, (y - CANVAS_Y0) * canvas_scale


def _flame(x: float, y: float, scale: float = 1.0, layer: str = "bg") -> dict:
    return {"x": x, "y": y, "scale": scale, "layer": layer}


def _diya_light(x: float, y: float, power: float = 1.0, r: float | None = None) -> dict:
    light = {"kind": "diya", "x": x, "y": y, "power": power}
    if r:
        light["r"] = r
    return light


def _char_spec(spec, default_who: str = "maa") -> dict:
    if isinstance(spec, str):
        return {"who": spec}
    out = dict(spec or {})
    out.setdefault("who", default_who)
    return out


def _draw_character(spec: dict, x: float, y: float, scale: float) -> tuple[str, dict]:
    return character(
        spec["who"], spec.get("expression", "neutral"),
        spec.get("x", x), spec.get("y", y), spec.get("scale", scale),
        flip=bool(spec.get("flip", False)), gaze=tuple(spec.get("gaze", (0, 0))),
        glow_eyes=bool(spec.get("glow_eyes", False)),
        hold_diya=bool(spec.get("hold_diya", False)), tilt=float(spec.get("tilt", 0)),
        tint=spec.get("tint"))


def _viewer(who: str | None, x: float = 800, y: float = 1730, scale: float = 2.0) -> str:
    if not who or who not in LOOKS:
        return ""
    return figure_back(who, x, y, scale)


@preset("mirror_covered", "Wall mirror hidden under a red cloth, diya in a wall niche",
        params="knock:int, handprints:int, viewer:look")
def mirror_covered(p: dict, ctx: dict) -> SceneArt:
    cx, top, w, h = 570.0, 330.0, 540.0, 900.0
    seed = ctx.get("seed", "s")
    niche_svg, flame_xy = props.niche(150, 700)
    mirror_svg, meta = props.mirror(cx, top, w, h, seed=seed)
    rope = (f'<path d="M {cx},{top - 60} L {cx},{top - 190}" fill="none" stroke="#6b4a2a" '
            f'stroke-width="9"/><circle cx="{cx}" cy="{top - 194}" r="13" fill="#2a2a2a" '
            f'{stroke(5)}/>')
    cloth = props.cloth_drape(cx, top - 8, w + 30, top + h * 0.76, seed=seed,
                              handprints=int(p.get("handprints", 0)))
    bg = props.room_wall(seed) + niche_svg + rope + mirror_svg + cloth
    emit = props.knock_lines(cx, top, w, h, int(p["knock"])) if p.get("knock") else ""
    layers = [Layer("bg", bg, emit=emit)]
    viewer = _viewer(p.get("viewer"))
    if viewer:
        layers.append(Layer("fg", viewer, parallax=1.5, casts_shadow=True))
    return SceneArt(
        layers,
        lights=[_diya_light(*flame_xy), {"kind": "mirror", "rect": meta["glass"],
                                         "power": 0.5}],
        flames=[_flame(*flame_xy, scale=1.25)],
        focus=(cx, top + h * 0.45), roi=(180, 250, 960, 1290))


@preset("room_characters", "One to three characters in the lamp-lit room",
        params="characters:[{who, expression, hold_diya, gaze, glow_eyes}], window:bool")
def room_characters(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    specs = [_char_spec(c) for c in (p.get("characters") or [{"who": "maa"}])][:3]
    niche_svg, flame_xy = props.niche(150, 520)
    bg = props.room_wall(seed) + niche_svg + props.shelf(700, 430)
    slots = {1: [(540, 800, 2.3)], 2: [(450, 720, 2.1), (810, 1170, 1.7)],
             3: [(290, 700, 1.8), (800, 700, 1.8), (540, 1180, 1.5)]}[len(specs)]
    if len(specs) > 1 and specs[0].get("hold_diya"):
        specs[0].setdefault("flip", True)
    lights = [_diya_light(*flame_xy)]
    flames = [_flame(*flame_xy, scale=1.25)]
    body = []
    order = sorted(range(len(specs)), key=lambda i: specs[i].get("y", slots[i][1]))
    for i in order:
        svg, anchors = _draw_character(specs[i], *slots[i])
        body.append(svg)
        if "flame" in anchors:
            fx, fy = anchors["flame"]
            lights.append(_diya_light(fx, fy, power=0.9, r=360))
            flames.append(_flame(fx, fy, anchors["flame_scale"], "fg"))
    first = specs[order[-1]]
    focus = (first.get("x", slots[order[-1]][0]), first.get("y", slots[order[-1]][1]))
    return SceneArt([Layer("bg", bg), Layer("fg", "".join(body), parallax=1.35,
                                            casts_shadow=True)],
                    lights=lights, flames=flames, focus=focus, roi=(60, 330, 1020, 1400))


@preset("closeup", "Tight face close-up for reactions and the grin reveal",
        style="any", params="who, expression, glow_eyes, gaze, tilt, hold_diya")
def closeup(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    spec = _char_spec(p, "chintu")
    scale = float(p.get("scale", 2.7))
    wall = ("#1f5753", "#0f3436") if ctx.get("style") != "western_documentary" else (
        "#2b3540", "#141b22")
    bg = props.room_wall(seed, floor_y=2300, dado=False, wall=wall)
    svg, anchors = _draw_character(spec, 540, 830, scale)
    lights = [_diya_light(120, 1340, power=1.0, r=560),
              {"kind": "mirror", "rect": (1040, 200, 1300, 1400), "power": 1.0, "r": 420},
              {"kind": "key", "x": 540, "y": 420}]
    flames = []
    if "flame" in anchors:
        fx, fy = anchors["flame"]
        lights.append(_diya_light(fx, fy, power=0.9, r=380))
        flames.append(_flame(fx, fy, anchors["flame_scale"], "fg"))
    return SceneArt([Layer("bg", bg), Layer("fg", svg, parallax=1.3, casts_shadow=True)],
                    lights=lights, flames=flames, focus=(540, 830),
                    roi=(110, 360, 970, 1320))


@preset("hands_lift_cloth", "Two small hands lift the red cloth off the mirror",
        params="who (face in the glass), expression, hands:look", painted="room")
def hands_lift_cloth(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    cx, top, w, h = 540.0, 210.0, 800.0, 1300.0
    who = p.get("who", "dadi")
    hands = LOOKS.get(p.get("hands", "chintu"), LOOKS["chintu"])
    face, _ = character(who, p.get("expression", "crying"), cx, 1100, 2.5, tint="#3fb6d4")
    content = (f'<rect x="0" y="0" width="1080" height="1700" fill="#0c2b33"/>{face}'
               f'<rect x="0" y="0" width="1080" height="1700" fill="#061a22" opacity="0.3"/>')
    mirror_svg, meta = props.mirror(cx, top, w, h, content=content, seed=seed)
    static_cloth = props.cloth_drape(cx, top - 8, w + 90, 930, seed=seed)
    subject = mirror_svg + static_cloth
    bg = props.room_wall(seed, floor_y=2300, dado=False) + subject
    moving = props.cloth_drape(cx, top, w + 90, 960, seed=seed + "m", top_y=470)
    for hx, flip, rot in ((300, False, -7), (780, True, 7)):
        moving += props.grip_hand(hx, 962, 1.7, rot, flip, skin=hands["skin"],
                                  shade=hands["shade"], sleeve=hands["cloth"])
    return SceneArt(
        [Layer("bg", bg, keep=subject), Layer("fx", moving, move=(0.0, 400.0))],
        lights=[_diya_light(40, 1560, power=1.0, r=620),
                {"kind": "mirror", "rect": meta["glass"], "power": 0.9}],
        focus=(cx, 1080), roi=(120, 420, 960, 1460))


def _reflection_content(p: dict, ctx: dict) -> tuple[str, list[dict]]:
    ref = p.get("reflection") or {"kind": "character", "who": "dadi", "expression": "crying"}
    flames: list[dict] = []
    if ref.get("kind") == "empty_door":
        wid, wdefs = linear([(0, "#16444a"), (1, "#0b2a30")])
        door_svg, _ = props.door(560, 600, 300, 640)
        body = (f'{wdefs}<rect x="0" y="0" width="1080" height="1700" fill="url(#{wid})"/>'
                f'<rect x="0" y="1286" width="1080" height="500" fill="#2a1d15"/>'
                f'<path d="M 0,1286 L 1080,1286" fill="none" {stroke(7)}/>{door_svg}')
        if ref.get("floating_diya", True):
            body += props.diya(560, 1010, 1.0)
            flames.append(_flame(560, 996, 1.0, "bg"))
        return body + ('<rect x="0" y="0" width="1080" height="1700" fill="#3fb6d4" '
                       'opacity="0.1"/>'), flames
    who = ref.get("who", "dadi")
    face, _ = character(who, ref.get("expression", "crying"), 540, 800, 2.5,
                        glow_eyes=bool(ref.get("glow_eyes", False)), tint="#3fb6d4")
    wid, wdefs = linear([(0, "#17474e"), (1, "#0a252b")])
    body = (f'{wdefs}<rect x="0" y="0" width="1080" height="1700" fill="url(#{wid})"/>{face}')
    if ref.get("hands_on_glass", True):
        skin = "#e2b08a"
        body += (props.palm(318, 1190, 1.75, -12, fill=skin)
                 + props.palm(762, 1190, 1.75, 12, fill=skin, flip=True))
    return body + ('<rect x="0" y="0" width="1080" height="1700" fill="#3fb6d4" '
                   'opacity="0.08"/>'), flames


@preset("mirror_reflection", "The uncovered mirror and what it shows",
        params="reflection:{kind: character|empty_door, who, expression, hands_on_glass, "
               "glow_eyes, floating_diya}, cloth: aside|none, viewer:look", painted="room")
def mirror_reflection(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    cx, top, w, h = 540.0, 250.0, 800.0, 1230.0
    content, flames = _reflection_content(p, ctx)
    mirror_svg, meta = props.mirror(cx, top, w, h, content=content, seed=seed)
    subject = mirror_svg
    if p.get("cloth", "aside") == "aside":
        subject += props.cloth_aside(cx, top, w, h)
    layers = [Layer("bg", props.room_wall(seed, floor_y=1640) + subject, keep=subject)]
    viewer = _viewer(p.get("viewer"), x=820, y=1760, scale=2.1)
    if viewer:
        layers.append(Layer("fg", viewer, parallax=1.5, casts_shadow=True))
    return SceneArt(
        layers,
        lights=[{"kind": "mirror", "rect": meta["glass"]},
                _diya_light(20, 1500, power=0.9, r=560)],
        flames=flames, focus=(cx, 800), roi=(120, 300, 960, 1380))


def _fog_painter(text: str, seed: str) -> Callable[[Image.Image, float], Image.Image]:
    def paint(img: Image.Image, scale: float) -> Image.Image:
        w, h = img.size
        r = rng("fog", seed)
        cx, cy = design_to_canvas(540, 800, scale)
        mask = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(mask)
        for _ in range(34):
            ex = cx + r.uniform(-300, 300) * scale
            ey = cy + r.uniform(-250, 250) * scale
            er = r.uniform(170, 330) * scale
            d.ellipse((ex - er, ey - er * 0.8, ex + er, ey + er * 0.8),
                      fill=int(r.uniform(170, 255)))
        mask = mask.filter(ImageFilter.GaussianBlur(48 * scale))
        letters = Image.new("L", (w, h), 0)
        ld = ImageDraw.Draw(letters)
        label = (text or "").strip()
        if label:
            role = fonts.role_for(label, "hand")
            size = int(330 * scale)
            font = fonts.load(role, size)
            while size > 40 * scale and ld.textlength(label, font=font) > 720 * scale:
                size = int(size * 0.92)
                font = fonts.load(role, size)
            box = ld.textbbox((0, 0), label, font=font, stroke_width=int(10 * scale))
            tx = cx - (box[0] + box[2]) / 2
            ty = cy - (box[1] + box[3]) / 2
            ld.text((tx, ty), label, font=font, fill=255, stroke_width=int(10 * scale),
                    stroke_fill=255)
            bottom = ty + box[3]
            for _ in range(7):
                dx = r.uniform(tx + box[0] + 20 * scale, tx + box[2] - 20 * scale)
                length = r.uniform(70, 260) * scale
                width = r.uniform(9, 17) * scale
                top_y = bottom - r.uniform(30, 120) * scale
                ld.rounded_rectangle((dx - width / 2, top_y, dx + width / 2,
                                      bottom + length), radius=width / 2, fill=235)
            letters = letters.filter(ImageFilter.GaussianBlur(2.2 * scale))
        alpha = ImageChops.multiply(mask, ImageChops.invert(
            letters.point(lambda v: int(v * 0.96))))
        alpha = alpha.point(lambda v: int(v * 0.9))
        fog = Image.new("RGBA", (w, h), (214, 236, 242, 0))
        fog.putalpha(alpha)
        return Image.alpha_composite(img, fog)
    return paint


@preset("fog_glass", "Breath fogs the glass from inside and a finger writes a word",
        params="text, who", painted="none")
def fog_glass(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    cx, top, w, h = 540.0, -150.0, 1190.0, 2140.0
    who = p.get("who", "dadi")
    face, _ = character(who, p.get("expression", "crying"), 540, 700, 2.9, tint="#3fb6d4")
    wid, wdefs = linear([(0, "#15434a"), (1, "#08222a")])
    content = (f'{wdefs}<rect x="-200" y="-300" width="1500" height="2500" '
               f'fill="url(#{wid})"/>{face}'
               f'<rect x="-200" y="-300" width="1500" height="2500" fill="#03121a" '
               f'opacity="0.74"/>'
               + props.palm(230, 1560, 1.8, -16, fill="#8fb4bc", creases=False)
               + props.palm(850, 1580, 1.8, 14, fill="#8fb4bc", creases=False, flip=True))
    mirror_svg, meta = props.mirror(cx, top, w, h, content=content, seed=seed)
    bg = full_rect("#0b2a2c") + mirror_svg
    fx = Layer("fx", "", fade=(0.05, 0.6), lit=False,
               paint=_fog_painter(str(p.get("text", "")), seed))
    return SceneArt([Layer("bg", bg), fx],
                    lights=[{"kind": "mirror", "rect": meta["glass"], "r": 500, "power": 0.8}],
                    focus=(540, 800), roi=(100, 330, 980, 1280))


@preset("sleeping_cot", "Someone asleep on a rope cot under a window",
        params="who, expression: asleep|asleep_smile|creepy_smile, viewer:look",
        painted="room")
def sleeping_cot(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    who = p.get("who", "dadi")
    look = LOOKS.get(who, LOOKS["dadi"])
    win, win_emit = props.window_night(790, 330)
    cot_y = 1250.0
    pillow = (f'<path d="M 40,{cot_y - 170} C 20,{cot_y - 330} 420,{cot_y - 350} 450,'
              f'{cot_y - 190} C 470,{cot_y - 60} 60,{cot_y - 40} 40,{cot_y - 170} Z" '
              f'fill="#d9d2c0" {stroke(8)}/>')
    blanket = (f'<path d="M 250,{cot_y - 30} C 300,{cot_y - 120} 420,{cot_y - 250} 700,'
               f'{cot_y - 240} C 860,{cot_y - 200} 1000,{cot_y - 150} 1030,{cot_y - 40} '
               f'L 1020,{cot_y + 10} L 250,{cot_y + 10} Z" fill="#5d4170" {stroke(8)}/>'
               f'<path d="M 420,{cot_y - 250} L 470,{cot_y} M 600,{cot_y - 262} L 640,{cot_y} '
               f'M 790,{cot_y - 214} L 800,{cot_y} M 320,{cot_y - 130} Q 660,{cot_y - 190} '
               f'1010,{cot_y - 90}" fill="none" stroke="#3c2a4a" stroke-width="7" '
               f'stroke-dasharray="18 12" stroke-linecap="round"/>'
               f'<rect x="486" y="{cot_y - 200}" width="96" height="76" rx="8" fill="#b5472a" '
               f'{stroke(6)} transform="rotate(8 534 {cot_y - 160})"/>'
               f'<rect x="700" y="{cot_y - 150}" width="88" height="70" rx="8" fill="#d9a23a" '
               f'{stroke(6)} transform="rotate(-6 744 {cot_y - 115})"/>')
    face = head(who, p.get("expression", "asleep"))
    hood = (f'<path d="M -122,-10 C -132,-170 132,-170 122,-10 C 126,70 96,130 50,150 '
            f'L -50,150 C -96,130 -126,70 -122,-10 Z" fill="{look["cloth"]}" {stroke(7)}/>'
            if look.get("pallu") else "")
    sleeper = group(hood + face, 300, cot_y - 230, 1.75, rot=-22)
    floor_diya = props.diya(900, 1610, 1.1)
    flame_xy = (900, 1594)
    # The window glows and lights the cot, so it stays with the subject.
    subject = win + props.charpai(540, cot_y, 980) + pillow + sleeper + blanket + floor_diya
    layers = [Layer("bg", props.room_wall(seed) + subject, keep=subject, emit=win_emit)]
    viewer = _viewer(p.get("viewer"), x=250, y=1760, scale=2.0)
    if viewer:
        layers.append(Layer("fg", viewer, parallax=1.5, casts_shadow=True))
    return SceneArt(
        layers,
        lights=[_diya_light(*flame_xy, power=0.8, r=380),
                {"kind": "moon", "x": 790, "y": 480, "r": 620}],
        flames=[_flame(*flame_xy, scale=1.1)], focus=(400, 1040), roi=(40, 640, 1040, 1500))


@preset("doorway", "A figure standing in the dark doorway, lit from below by a diya",
        params="who, expression, hold_diya:bool, glow_eyes:bool, empty:bool")
def doorway(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    r = rng("door", seed)
    stars = "".join(f'<circle cx="{r.uniform(300, 780):.0f}" cy="{r.uniform(360, 900):.0f}" '
                    f'r="{r.uniform(2, 5):.1f}" fill="#b9cde6" opacity="0.6"/>'
                    for _ in range(18))
    door_svg, meta = props.door(540, 330, 520, 1210, inside=stars)
    bg = props.room_wall(seed) + door_svg
    layers = [Layer("bg", bg)]
    lights: list[dict] = [{"kind": "moon", "x": 540, "y": 700, "r": 520, "power": 0.5}]
    flames: list[dict] = []
    if not p.get("empty"):
        spec = _char_spec(p, "maa")
        spec.setdefault("hold_diya", True)
        svg, anchors = _draw_character(spec, 540, 800, 2.0)
        layers.append(Layer("fg", svg, parallax=1.3, casts_shadow=True))
        if "flame" in anchors:
            fx, fy = anchors["flame"]
            lights.append(_diya_light(fx, fy, power=1.1, r=400))
            flames.append(_flame(fx, fy, anchors["flame_scale"], "fg"))
    else:
        lights.append(_diya_light(100, 1500, power=0.6, r=500))
    return SceneArt(layers, lights=lights, flames=flames, focus=(540, 800),
                    roi=(140, 300, 940, 1400))


def _title_painter(title: str, cta: str) -> Callable[[Image.Image, float], Image.Image]:
    def paint(img: Image.Image, scale: float) -> Image.Image:
        from .captions import draw_text_block
        cx, cy = design_to_canvas(540, 800, scale)
        words = title.split()
        marked = title if "*" in title or len(words) < 3 else " ".join(
            words[:-2] + ["*" + words[-2], words[-1] + "*"])
        block = draw_text_block(marked.upper(), max_width=int(880 * scale),
                                size=int(150 * scale), max_lines=4)
        img.alpha_composite(block, (int(cx - block.width / 2), int(cy - block.height / 2)))
        if cta:
            tag = draw_text_block(cta, max_width=int(820 * scale), size=int(62 * scale),
                                  max_lines=2, fill=(255, 255, 255), highlight=(255, 255, 255))
            pad = int(26 * scale)
            pill = Image.new("RGBA", (tag.width + pad * 2, tag.height + pad), (0, 0, 0, 0))
            ImageDraw.Draw(pill).rounded_rectangle(
                (0, 0, pill.width - 1, pill.height - 1), radius=int(26 * scale),
                fill=(196, 30, 24, 255), outline=(20, 10, 8, 255), width=max(2, int(6 * scale)))
            pill.alpha_composite(tag, (pad, pad // 2))
            py = int(cy + block.height / 2 + 70 * scale)
            img.alpha_composite(pill, (int(cx - pill.width / 2), py))
        return img
    return paint


@preset("end_card", "Closing card with the story title and a follow prompt", style="any",
        params="title, cta")
def end_card(p: dict, ctx: dict) -> SceneArt:
    seed = ctx.get("seed", "s")
    mirror_svg, meta = props.mirror(540, 300, 620, 1040, seed=seed)
    cloth = props.cloth_drape(540, 292, 704, 1230, seed=seed)
    bg = (props.room_wall(seed, floor_y=2300, dado=False, wall=("#16403f", "#0a2325"))
          + group(mirror_svg + cloth, 0, 0, opacity=0.5)
          + full_rect("#04090a", 0.45))
    title = str(p.get("title") or ctx.get("title") or "")
    fx = Layer("fx", "", lit=False, fade=(0.0, 0.18),
               paint=_title_painter(title, str(p.get("cta", ""))))
    return SceneArt([Layer("bg", bg), fx],
                    lights=[_diya_light(540, 1900, power=0.7, r=700)],
                    focus=(540, 860), roi=(90, 300, 990, 1400))


from . import scenes_extra  # noqa: E402,F401  (registers the remaining presets)
