"""Render scene art to disk, then build keyframes and the QA contact sheet."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .. import HEIGHT, WIDTH, __version__, fonts
from ..util import fmt_time, open_image, read_json, write_json
from . import captions as cap
from . import lighting, scenes
from .compose import Compositor, SceneAssets, keyframe, load_scene
from .svg import CANVAS_H, CANVAS_W, document, rasterize

ASSET_EXTS = (".png", ".jpg", ".jpeg", ".webp")
GLOW_DIV = 4


def canvas_size(scale: float) -> tuple[int, int]:
    return int(round(CANVAS_W * scale)), int(round(CANVAS_H * scale))


def output_size(scale: float) -> tuple[int, int]:
    w, h = int(round(WIDTH * scale)), int(round(HEIGHT * scale))
    return w - w % 2, h - h % 2


def find_asset(assets_dir, scene: dict) -> Path | None:
    """A creator-painted background for this scene: `<scene id>.*` or `<preset>.*`."""
    if not assets_dir:
        return None
    root = Path(assets_dir)
    names = [scene["id"], scene.get("visual", {}).get("preset", "")]
    for name in names:
        for ext in ASSET_EXTS:
            path = root / f"{name}{ext}"
            if name and path.is_file():
                return path
    return None


def _cover(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    w, h = size
    ratio = max(w / img.width, h / img.height)
    resized = img.resize((max(w, int(round(img.width * ratio))),
                          max(h, int(round(img.height * ratio)))), Image.LANCZOS)
    left, top = (resized.width - w) // 2, (resized.height - h) // 2
    return resized.crop((left, top, left + w, top + h))


def _scene_key(story: dict, scene: dict, scale: float, asset: Path | None) -> str:
    payload = {
        "v": __version__, "visual": scene.get("visual"), "mood": scene.get("mood"),
        "style": story.get("style"), "title": story.get("title"), "scale": scale,
        "story": story.get("id"), "scene": scene.get("id"),
        "asset": [str(asset), asset.stat().st_mtime_ns, asset.stat().st_size] if asset else None,
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:20]


def render_scene(story: dict, scene: dict, out_dir, scale: float = 1.0,
                 assets_dir=None, force: bool = False) -> Path:
    """Render one scene's layers into `out_dir/<scene id>/` and return that folder."""
    scene_dir = Path(out_dir) / scene["id"]
    asset = find_asset(assets_dir, scene)
    key = _scene_key(story, scene, scale, asset)
    meta_path = scene_dir / "meta.json"
    if not force and meta_path.is_file():
        try:
            if read_json(meta_path).get("key") == key:
                return scene_dir
        except (OSError, ValueError):
            pass
    scene_dir.mkdir(parents=True, exist_ok=True)
    ctx = {"seed": f'{story.get("id", "story")}:{scene["id"]}', "style": story.get("style"),
           "title": story.get("title", ""), "language": story.get("language")}
    art = scenes.build(scene.get("visual", {}), ctx)
    mood_name = scene.get("mood", "diya_warm")
    mood = lighting.mood_of(mood_name)
    size = canvas_size(scale)
    steady, flick = lighting.light_fields(art.lights, mood, size)
    texture = lighting.brush_texture(size, ctx["seed"])

    raw: list[Image.Image] = []
    for layer in art.layers:
        if layer.svg:
            raw.append(rasterize(document(layer.svg), *size))
        else:
            raw.append(Image.new("RGBA", size, (0, 0, 0, 0)))
    strength = [1.0] * len(art.layers)
    if asset is not None:
        painted = _cover(open_image(asset, "RGB"), size).convert("RGBA")
        raw[0] = painted
        strength[0] = 0.45

    shadows: list[np.ndarray | None] = [None] * len(art.layers)
    for i, layer in enumerate(art.layers):
        if not layer.casts_shadow:
            continue
        mask = lighting.soft_shadow(raw[i].getchannel("A"), (16 * scale, 26 * scale),
                                    30 * scale, 0.5)
        for j in range(i):
            shadows[j] = mask if shadows[j] is None else np.maximum(shadows[j], mask)

    glow_acc = np.zeros((size[1], size[0], 3), np.float32)
    layer_meta = []
    for i, layer in enumerate(art.layers):
        img = raw[i]
        if layer.lit:
            img, glow = lighting.light_layer(
                img, steady, flick, mood,
                texture=texture if strength[i] >= 1.0 else None,
                shadow=shadows[i], strength=strength[i])
            alpha = np.asarray(img.getchannel("A"), np.float32)[..., None] / 255.0
            glow_acc = glow_acc * (1.0 - alpha) + glow
        if layer.emit:
            emit = rasterize(document(layer.emit), *size)
            img = lighting.add_emissive(img, emit, 22 * scale)
        if layer.paint is not None:
            img = layer.paint(img, scale)
        opaque = i == 0
        if opaque and img.getchannel("A").getextrema()[0] < 255:
            # Edge pixels can be partly transparent at fractional scales.
            base = Image.new("RGBA", img.size, (0, 0, 0, 255))
            img = Image.alpha_composite(base, img)
        file_name = f"{layer.name}.png"
        (img.convert("RGB") if opaque else img).save(scene_dir / file_name, compress_level=1)
        layer_meta.append({"name": layer.name, "file": file_name, "parallax": layer.parallax,
                           "move": list(layer.move),
                           "fade": list(layer.fade) if layer.fade else None,
                           "opaque": opaque})
    glow_name = None
    if float(glow_acc.max()) > 0.004:
        small = Image.fromarray((np.clip(glow_acc, 0, 1) * 255).astype(np.uint8), "RGB")
        small = small.resize((max(8, size[0] // GLOW_DIV), max(8, size[1] // GLOW_DIV)),
                             Image.BILINEAR)
        glow_name = "glow.png"
        small.save(scene_dir / glow_name, compress_level=1)
    write_json(meta_path, {
        "key": key, "scene_id": scene["id"], "mood": mood_name, "canvas_scale": scale,
        "preset": scene.get("visual", {}).get("preset"), "layers": layer_meta,
        "glow": glow_name, "flames": art.flames, "focus": list(art.focus),
        "roi": list(art.roi), "asset": str(asset) if asset else None,
    })
    return scene_dir


def render_all(story: dict, out_dir, scale: float = 1.0, assets_dir=None,
               force: bool = False, progress=None) -> dict[str, Path]:
    dirs = {}
    for i, scene in enumerate(story["scenes"]):
        dirs[scene["id"]] = render_scene(story, scene, out_dir, scale, assets_dir, force)
        if progress:
            progress(i + 1, len(story["scenes"]), scene["id"])
    return dirs


def scene_keyframe(comp: Compositor, assets: SceneAssets, scene: dict,
                   duration: float = 3.0) -> Image.Image:
    lines = scene.get("lines") or []
    text, highlights = None, ()
    if lines:
        caption = lines[0].get("caption") or cap.auto_caption(lines[0].get("text", ""))
        chunks = cap.split_chunks(caption)
        if chunks:
            text = chunks[-1]
            highlights = tuple(lines[0].get("highlight") or ())
    return keyframe(comp, assets, camera=scene.get("camera", "static"),
                    overlays=tuple(o for o in scene.get("overlays", []) if o != "shake"),
                    caption_text=text, highlights=highlights, duration=duration)


def render_keyframes(story: dict, stills_dir, scale: float = 1.0,
                     timeline: dict | None = None) -> list[tuple[dict, Path]]:
    """Write `keyframes/<scene>.jpg` for every scene; returns (scene, path) pairs."""
    stills_dir = Path(stills_dir)
    key_dir = stills_dir / "keyframes"
    key_dir.mkdir(parents=True, exist_ok=True)
    comp = Compositor(output_size(scale), grain=True)
    spans = {s["id"]: s for s in (timeline or {}).get("scenes", [])}
    out = []
    for scene in story["scenes"]:
        assets = load_scene(stills_dir / scene["id"])
        span = spans.get(scene["id"])
        duration = (span["end"] - span["start"]) if span else 3.0
        img = scene_keyframe(comp, assets, scene, duration)
        path = key_dir / f'{scene["id"]}.jpg'
        img.save(path, quality=90)
        out.append((scene, path))
    return out


def contact_sheet(story: dict, keyframes: list[tuple[dict, Path]], out_path,
                  timeline: dict | None = None, columns: int = 4) -> Path:
    """One JPEG with every scene keyframe, labelled with scene number and timestamps."""
    spans = {s["id"]: s for s in (timeline or {}).get("scenes", [])}
    thumb_w, thumb_h, label_h, gap, header = 270, 480, 78, 18, 96
    rows = (len(keyframes) + columns - 1) // columns
    width = gap + columns * (thumb_w + gap)
    height = header + rows * (thumb_h + label_h + gap) + gap
    sheet = Image.new("RGB", (width, height), (16, 20, 22))
    draw = ImageDraw.Draw(sheet)
    title_font = fonts.load(fonts.role_for(story.get("title", ""), "display"), 44)
    label_font = fonts.load("body", 22)
    small_font = fonts.load("body", 18)
    total = (timeline or {}).get("duration")
    head = story.get("title", "Contact sheet")
    draw.text((gap, 8), head, font=title_font, fill=(255, 214, 10))
    info = f'{len(keyframes)} scenes  |  {story.get("language", "")}'
    if total:
        info += f"  |  {fmt_time(total)} total"
    else:
        info += "  |  timings appear after analyze-audio"
    draw.text((gap, 62), info, font=label_font, fill=(190, 200, 200))
    for i, (scene, path) in enumerate(keyframes):
        col, row = i % columns, i // columns
        x = gap + col * (thumb_w + gap)
        y = header + row * (thumb_h + label_h + gap)
        thumb = open_image(path, "RGB").resize((thumb_w, thumb_h), Image.LANCZOS)
        sheet.paste(thumb, (x, y))
        draw.rectangle((x, y + thumb_h, x + thumb_w, y + thumb_h + label_h), fill=(30, 36, 38))
        span = spans.get(scene["id"])
        stamp = (f'{fmt_time(span["start"])} to {fmt_time(span["end"])}' if span
                 else "not timed yet")
        draw.text((x + 10, y + thumb_h + 8), f'{i + 1:02d}  {scene["id"]}  {stamp}',
                  font=label_font, fill=(255, 255, 255))
        detail = (f'{scene.get("visual", {}).get("preset", "")} | '
                  f'{scene.get("camera", "static")} | {scene.get("mood", "")}')
        draw.text((x + 10, y + thumb_h + 42), detail[:34], font=small_font,
                  fill=(160, 176, 176))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=88)
    return out_path

