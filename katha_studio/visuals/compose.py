"""Per-frame compositor shared by keyframes, the contact sheet and the video renderer.

A frame is built from a scene's lit layers: Ken Burns crop per layer (with
parallax), flame flicker, animated flame sprites, fog, flash, vignette, grain
and finally the caption. Everything here is Pillow C code on whole images, so a
1080x1920 frame costs tens of milliseconds.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageChops

from ..util import clamp, ease_in_out, ease_out, open_image, read_json, smoothstep
from . import captions as cap
from . import lighting, props
from .svg import (CANVAS_H, CANVAS_W, CANVAS_X0, CANVAS_Y0, DESIGN_H, DESIGN_W, document,
                  rasterize)

CAMERAS = ("static", "zoom_in", "zoom_out", "slow_push", "pan_up", "pan_down", "pan_left",
           "pan_right", "shake")
OVERLAYS = ("fog", "shake", "flash")


@dataclass
class LoadedLayer:
    name: str
    image: Image.Image
    parallax: float = 1.0
    move: tuple[float, float] = (0.0, 0.0)
    fade: tuple[float, float] | None = None
    opaque: bool = False
    content: tuple[int, int, int, int] | None = None


@dataclass
class SceneAssets:
    scene_id: str
    layers: list[LoadedLayer]
    glow: Image.Image | None
    flames: list[dict]
    focus: tuple[float, float]
    roi: tuple[float, float, float, float]
    mood: str
    canvas_scale: float
    meta: dict = field(default_factory=dict)


def load_scene(scene_dir) -> SceneAssets:
    scene_dir = Path(scene_dir)
    meta = read_json(scene_dir / "meta.json")
    layers = []
    for info in meta["layers"]:
        img = open_image(scene_dir / info["file"], "RGB" if info.get("opaque") else "RGBA")
        content = None
        if not info.get("opaque"):
            bounds = img.getchannel("A").getbbox()
            if bounds is None:
                continue
            content = (max(0, bounds[0] - 2), max(0, bounds[1] - 2),
                       min(img.width, bounds[2] + 2), min(img.height, bounds[3] + 2))
        layers.append(LoadedLayer(info["name"], img, info.get("parallax", 1.0),
                                  tuple(info.get("move", (0, 0))),
                                  tuple(info["fade"]) if info.get("fade") else None,
                                  bool(info.get("opaque")), content))
    glow = None
    if meta.get("glow"):
        glow = open_image(scene_dir / meta["glow"], "RGB")
    return SceneAssets(meta["scene_id"], layers, glow, meta.get("flames", []),
                       tuple(meta.get("focus", (540, 800))), tuple(meta.get("roi", (90, 260,
                                                                                    990, 1300))),
                       meta.get("mood", "diya_warm"), float(meta["canvas_scale"]), meta)


def flicker(t: float, phase: float = 0.0) -> float:
    """Flame brightness around 1.0; deterministic so renders are reproducible."""
    v = (0.085 * math.sin(2 * math.pi * 1.7 * t + phase)
         + 0.055 * math.sin(2 * math.pi * 4.3 * t + 1.1 + phase * 2)
         + 0.04 * math.sin(2 * math.pi * 9.1 * t + 2.3)
         + 0.03 * math.sin(2 * math.pi * 14.7 * t + 0.4))
    dip = math.sin(2 * math.pi * 0.37 * t + phase)
    if dip > 0.93:
        v -= 0.16 * (dip - 0.93) / 0.07
    return 1.0 + v


def camera_state(kind: str, u: float, t: float, focus: tuple[float, float],
                 hits: tuple = (), shake_all: bool = False
                 ) -> tuple[float, float, float]:
    """Camera centre (design px) and zoom at scene progress u (0..1), scene time t."""
    fx, fy = focus
    e = ease_in_out(u)
    cx, cy, zoom = DESIGN_W / 2, DESIGN_H / 2, 1.0
    if kind == "zoom_in":
        zoom = 1.0 + 0.16 * e
    elif kind == "zoom_out":
        zoom = 1.15 - 0.15 * e
    elif kind == "slow_push":
        zoom = 1.02 + 0.075 * u
    elif kind in ("pan_up", "pan_down"):
        zoom = 1.07
        delta = 64 * (1 - 2 * e)
        cy += delta if kind == "pan_up" else -delta
    elif kind in ("pan_left", "pan_right"):
        zoom = 1.07
        delta = 34 * (1 - 2 * e)
        cx += delta if kind == "pan_left" else -delta
    elif kind == "shake":
        zoom = 1.06 + 0.03 * e
    else:
        zoom = 1.0 + 0.02 * u
    if kind in ("zoom_in", "zoom_out", "slow_push", "shake", "static"):
        cx = fx - (fx - cx) / zoom
        cy = fy - (fy - cy) / zoom
    amp = 0.0
    if kind == "shake" or shake_all:
        amp = 7.0 + 9.0 * math.exp(-t / 0.5)
    for hit in hits:
        when, strength = hit if isinstance(hit, (tuple, list)) else (hit, 30.0)
        if 0 <= t - when < 0.7:
            amp += strength * math.exp(-(t - when) / 0.16)
    if amp:
        cx += amp * (math.sin(t * 71.3) * 0.6 + math.sin(t * 43.7 + 1.3) * 0.4)
        cy += amp * (math.sin(t * 59.9 + 0.7) * 0.6 + math.sin(t * 37.1 + 2.1) * 0.4)
    return cx, cy, zoom


def _layer_view(cx: float, cy: float, zoom: float, parallax: float
                ) -> tuple[float, float, float, float]:
    """Design-space view rectangle (x0, y0, w, h) for a layer, kept inside the canvas."""
    z = max(1.0 + (zoom - 1.0) * parallax, 1.0 / (1 + 0.19))
    lx = DESIGN_W / 2 + (cx - DESIGN_W / 2) * parallax
    ly = DESIGN_H / 2 + (cy - DESIGN_H / 2) * parallax
    vw, vh = DESIGN_W / z, DESIGN_H / z
    x0 = clamp(lx - vw / 2, CANVAS_X0, CANVAS_X0 + CANVAS_W - vw)
    y0 = clamp(ly - vh / 2, CANVAS_Y0, CANVAS_Y0 + CANVAS_H - vh)
    return x0, y0, vw, vh


def _sample(img: Image.Image, box: tuple[float, float, float, float],
            out_size: tuple[int, int], resample,
            content: tuple[int, int, int, int] | None = None
            ) -> tuple[Image.Image, tuple[int, int]] | None:
    """Resize the part of `box` that holds pixels and say where to paste it.

    Only the overlap of the view box with the image (or with `content`, the
    layer's non-transparent bounds) is resampled. The overlap is snapped to
    whole output pixels and mapped back to an exact source box, so a partial
    layer lands on the same sub-pixel grid as a full one and never shimmers.
    Returns None when nothing is visible.
    """
    x0, y0, x1, y1 = box
    iw, ih = img.size
    out_w, out_h = out_size
    sx, sy = out_w / (x1 - x0), out_h / (y1 - y0)
    lx0, ly0, lx1, ly1 = content or (0, 0, iw, ih)
    eps = 1e-6
    ox0 = max(0, math.floor((lx0 - x0) * sx), math.ceil(-x0 * sx - eps))
    oy0 = max(0, math.floor((ly0 - y0) * sy), math.ceil(-y0 * sy - eps))
    ox1 = min(out_w, math.ceil((lx1 - x0) * sx), math.floor((iw - x0) * sx + eps))
    oy1 = min(out_h, math.ceil((ly1 - y0) * sy), math.floor((ih - y0) * sy + eps))
    if ox1 <= ox0 or oy1 <= oy0:
        return None
    src = (max(0.0, x0 + ox0 / sx), max(0.0, y0 + oy0 / sy),
           min(float(iw), x0 + ox1 / sx), min(float(ih), y0 + oy1 / sy))
    return img.resize((ox1 - ox0, oy1 - oy0), resample, box=src), (ox0, oy0)


class Compositor:
    """Holds per-output caches (vignettes, grain, fog, flame sprites)."""

    def __init__(self, out_size: tuple[int, int], *, grain: bool = True,
                 resample=Image.BILINEAR):
        self.out_size = out_size
        self.resample = resample
        self.unit = out_size[0] / DESIGN_W
        self._vignettes: dict[str, Image.Image] = {}
        self._grain = lighting.grain_frames(out_size) if grain else []
        self._fog: Image.Image | None = None
        self._flames: list[Image.Image] | None = None
        self._halo: Image.Image | None = None
        self._luts: dict[int, list[int]] = {}

    def _vignette(self, mood_name: str) -> Image.Image:
        if mood_name not in self._vignettes:
            mood = lighting.mood_of(mood_name)
            tint = (0.09, 0.0, 0.0) if mood.get("flash") else (0.0, 0.0, 0.0)
            self._vignettes[mood_name] = lighting.vignette(self.out_size, mood["vignette"],
                                                           tint)
        return self._vignettes[mood_name]

    def _flame_sprites(self) -> list[Image.Image]:
        if self._flames is None:
            size = max(24, int(200 * self.unit))
            self._flames = [
                rasterize(document(props.flame(i), view=(-50, -100, 100, 112)),
                          int(size * 100 / 112), size) for i in range(6)]
            h = max(32, int(560 * self.unit))
            halo = Image.new("RGBA", (h, h), (255, 170, 70, 0))
            mask = Image.radial_gradient("L").resize((h, h))
            halo.putalpha(ImageChops.invert(mask).point(lambda v: int((v / 255.0) ** 2.2 * 150)))
            self._halo = halo
        return self._flames

    def _scaled(self, img: Image.Image, factor: float) -> Image.Image:
        key = int(clamp(factor, 0.0, 4.0) * 256)
        if key not in self._luts:
            self._luts[key] = [min(255, (v * key) >> 8) for v in range(256)]
        return img.point(self._luts[key] * len(img.getbands()))

    def frame(self, scene: SceneAssets, u: float, t: float, *, camera: str = "static",
              overlays: tuple[str, ...] = (), hits: tuple = (),
              caption: tuple[Image.Image, tuple[int, int]] | None = None,
              caption_age: float = 1.0, t_global: float | None = None,
              frame_index: int = 0, fade: float = 1.0) -> Image.Image:
        """Compose one RGB frame at scene progress u and scene time t (seconds)."""
        out_w, out_h = self.out_size
        cs = scene.canvas_scale
        tg = t if t_global is None else t_global
        cx, cy, zoom = camera_state(camera, u, t, scene.focus, hits, "shake" in overlays)
        frame = Image.new("RGB", self.out_size, (0, 0, 0))
        views: dict[str, tuple[float, float, float, float]] = {}
        for layer in scene.layers:
            vx, vy, vw, vh = _layer_view(cx, cy, zoom, layer.parallax)
            views[layer.name] = (vx, vy, vw, vh)
            mx, my = layer.move
            if mx or my:
                k = 1.0 - ease_in_out(clamp(u / 0.85, 0.0, 1.0))
                vx, vy = vx - mx * k, vy - my * k
            box = ((vx - CANVAS_X0) * cs, (vy - CANVAS_Y0) * cs,
                   (vx + vw - CANVAS_X0) * cs, (vy + vh - CANVAS_Y0) * cs)
            sampled = _sample(layer.image, box, self.out_size, self.resample, layer.content)
            if sampled is None:
                continue
            part, offset = sampled
            if layer.opaque:
                frame.paste(part, offset)
                continue
            alpha = part.getchannel("A")
            if layer.fade:
                f0, f1 = layer.fade
                opacity = smoothstep((u - f0) / max(1e-6, f1 - f0))
                if opacity <= 0.003:
                    continue
                if opacity < 0.997:
                    alpha = self._scaled(alpha, opacity)
            frame.paste(part, offset, alpha)
        k = flicker(tg)
        mood = lighting.mood_of(scene.mood)
        if scene.glow is not None:
            vx, vy, vw, vh = views.get("bg", next(iter(views.values())))
            gs = scene.glow.width / CANVAS_W
            gbox = ((vx - CANVAS_X0) * gs, (vy - CANVAS_Y0) * gs,
                    (vx + vw - CANVAS_X0) * gs, (vy + vh - CANVAS_Y0) * gs)
            delta = self._scaled(scene.glow.resize(self.out_size, Image.BILINEAR, box=gbox),
                                 abs(k - 1.0) * 1.6)
            frame = (ImageChops.add(frame, delta) if k >= 1.0
                     else ImageChops.subtract(frame, delta))
        if scene.flames:
            sprites = self._flame_sprites()
            sprite = sprites[int(tg * 11) % len(sprites)]
            for fl in scene.flames:
                vx, vy, vw, vh = views.get(fl.get("layer", "bg"), views[scene.layers[0].name])
                s = out_w / vw
                px, py = (fl["x"] - vx) * s, (fl["y"] - vy) * s
                fs = fl.get("scale", 1.0) * s / self.unit
                halo_d = int(self._halo.width * fs * (0.8 + 0.3 * k))
                if halo_d > 4:
                    halo = self._halo.resize((halo_d, halo_d), Image.BILINEAR)
                    frame.paste(halo, (int(px - halo_d / 2), int(py - halo_d * 0.56)), halo)
                sw = max(2, int(sprite.width * fs * 0.42))
                sh = max(2, int(sprite.height * fs * 0.42 * (0.9 + 0.25 * (k - 0.85))))
                spr = sprite.resize((sw, sh), Image.BILINEAR)
                frame.paste(spr, (int(px - sw / 2), int(py - sh * (100 / 112))), spr)
        if "fog" in overlays:
            if self._fog is None:
                self._fog = lighting.fog_texture()
            fog = self._fog
            span = fog.width - fog.width // 2
            phase = (tg * 16.0) % (2 * span)
            off = phase if phase < span else 2 * span - phase
            mask = fog.resize(self.out_size, Image.BILINEAR,
                              box=(off, 0, off + fog.width // 2, fog.height))
            mask = self._scaled(mask, 0.5 * smoothstep(u / 0.2))
            frame.paste((196, 222, 228), (0, 0), mask)
        frame = ImageChops.multiply(frame, self._vignette(scene.mood))
        if mood.get("flash") or "flash" in overlays:
            a = 0.85 * math.exp(-t / 0.13)
            if a > 0.02:
                frame = Image.blend(frame, Image.new("RGB", self.out_size, (236, 246, 250)), a)
        if self._grain:
            frame = ImageChops.add(frame, self._grain[frame_index % len(self._grain)],
                                   1.0, -128)
        if caption is not None:
            img, (px, py) = caption
            pop = ease_out(clamp(caption_age / 0.14, 0.0, 1.0))
            if pop < 0.995:
                scale = 0.8 + 0.2 * pop
                w, h = max(1, int(img.width * scale)), max(1, int(img.height * scale))
                small = img.resize((w, h), Image.BILINEAR)
                frame.paste(small, (px + (img.width - w) // 2, py + (img.height - h) // 2),
                            small)
            else:
                frame.paste(img, (px, py), img)
        if fade < 0.999:
            frame = self._scaled(frame, max(0.0, fade))
        return frame


def keyframe(comp: Compositor, scene: SceneAssets, *, camera: str = "static",
             overlays: tuple[str, ...] = (), caption_text: str | None = None,
             highlights: tuple[str, ...] = (), u: float = 0.62,
             duration: float = 3.0) -> Image.Image:
    """A representative still of a scene, exactly as the video renderer draws it."""
    caption = None
    if caption_text:
        caption = cap.caption_image(caption_text, tuple(highlights), *comp.out_size)
    return comp.frame(scene, u, u * duration, camera=camera, overlays=overlays,
                      caption=caption, t_global=1.234)
