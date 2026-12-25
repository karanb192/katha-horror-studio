"""Numpy lighting and painterly post-processing.

The SVG layers are flat albedo. Here they get mood lighting (ambient plus point
and area lights), brush texture, soft shadows, emissive glow and a colour grade.
cairosvg has no blur filters, so every soft effect lives in this module.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

from .svg import CANVAS_H, CANVAS_W, CANVAS_X0, CANVAS_Y0

MOODS: dict[str, dict] = {
    "diya_warm": dict(ambient=(0.30, 0.43, 0.47), amb=0.66, diya=1.7, lamp=1.5, mirror=0.3,
                      moon=0.45, key=0.0, vignette=0.52, desat=0.0, tint=(1.04, 1.0, 0.95),
                      label="Warm oil-lamp glow"),
    "mirror_cold": dict(ambient=(0.24, 0.38, 0.48), amb=0.56, diya=0.5, lamp=0.5, mirror=1.05,
                        moon=0.7, key=0.0, vignette=0.6, desat=0.08, tint=(0.93, 1.0, 1.07),
                        label="Cold light spilling from the glass"),
    "reveal_flash": dict(ambient=(0.52, 0.58, 0.64), amb=0.72, diya=0.45, lamp=0.5,
                         mirror=0.9, moon=0.6, key=1.45, vignette=0.72, desat=0.12,
                         tint=(1.0, 0.97, 0.97), flash=True,
                         label="Hard pale flash for a reveal"),
    "dark_dread": dict(ambient=(0.2, 0.29, 0.36), amb=0.56, diya=0.66, lamp=0.6, mirror=0.42,
                       moon=0.95, key=0.0, vignette=0.8, desat=0.26, tint=(0.95, 1.0, 1.05),
                       label="Almost no light, heavy vignette"),
    "moon_blue": dict(ambient=(0.30, 0.41, 0.62), amb=0.6, diya=1.3, lamp=1.45, mirror=0.6,
                      moon=1.0, key=0.0, vignette=0.6, desat=0.05, tint=(0.96, 1.0, 1.06),
                      label="Blue night exterior with small warm lights"),
}

LIGHT_COLORS = {
    "diya": (1.0, 0.62, 0.27),
    "lamp": (1.0, 0.72, 0.4),
    "mirror": (0.52, 0.88, 1.0),
    "moon": (0.62, 0.76, 1.0),
    "key": (0.93, 1.0, 1.0),
}
LIGHT_RADIUS = {"diya": 430.0, "lamp": 520.0, "mirror": 300.0, "moon": 900.0, "key": 760.0}
FLICKER_KINDS = ("diya", "lamp")

_FIELD_DIV = 4


def mood_of(name: str) -> dict:
    return MOODS.get(name, MOODS["diya_warm"])


def _design_grid(w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    xs = CANVAS_X0 + (np.arange(w, dtype=np.float32) + 0.5) * (CANVAS_W / w)
    ys = CANVAS_Y0 + (np.arange(h, dtype=np.float32) + 0.5) * (CANVAS_H / h)
    return np.meshgrid(xs, ys)


def light_fields(lights: list[dict], mood: dict, size: tuple[int, int]
                 ) -> tuple[np.ndarray, np.ndarray]:
    """Return (steady, flicker) light fields as float32 HxWx3 at canvas size.

    `steady` is ambient plus lights that do not flicker; `flicker` is the part a
    flame controls, so the renderer can modulate it per frame.
    """
    w, h = size
    fw, fh = max(8, w // _FIELD_DIV), max(8, h // _FIELD_DIV)
    gx, gy = _design_grid(fw, fh)
    steady = np.empty((fh, fw, 3), np.float32)
    steady[:] = np.asarray(mood["ambient"], np.float32) * mood["amb"]
    flicker = np.zeros((fh, fw, 3), np.float32)
    for light in lights:
        kind = light.get("kind", "diya")
        power = mood.get(kind, 0.0) * light.get("power", 1.0)
        if power <= 0:
            continue
        radius = light.get("r", LIGHT_RADIUS.get(kind, 400.0))
        if "rect" in light:
            x0, y0, x1, y1 = light["rect"]
            dx = np.maximum(np.maximum(x0 - gx, gx - x1), 0)
            dy = np.maximum(np.maximum(y0 - gy, gy - y1), 0)
            d2 = dx * dx + dy * dy
        else:
            d2 = (gx - light["x"]) ** 2 + (gy - light["y"]) ** 2
        fall = power / (1.0 + d2 / (radius * radius))
        color = np.asarray(light.get("color", LIGHT_COLORS.get(kind, (1, 1, 1))), np.float32)
        target = flicker if kind in FLICKER_KINDS and light.get("flicker", True) else steady
        target += fall[..., None] * color
    return _upscale(steady, w, h), _upscale(flicker, w, h)


def _upscale(field: np.ndarray, w: int, h: int) -> np.ndarray:
    zoom = (h / field.shape[0], w / field.shape[1], 1)
    return ndimage.zoom(field, zoom, order=1, mode="nearest", grid_mode=True)[:h, :w]


def brush_texture(size: tuple[int, int], seed: str) -> np.ndarray:
    """Multiplicative paint texture around 1.0: blotches, long strokes, fine tooth."""
    w, h = size
    rs = np.random.default_rng(abs(hash_str(seed)) % (2 ** 32))

    def field(div: int, sigma) -> np.ndarray:
        small = rs.standard_normal((max(4, h // div), max(4, w // div))).astype(np.float32)
        small = ndimage.gaussian_filter(small, sigma)
        small /= (small.std() + 1e-6)
        img = Image.fromarray(small, "F").resize((w, h), Image.BICUBIC)
        return np.asarray(img, np.float32)

    blotch = field(16, 3.2)
    strokes = field(3, (1.2, 9.0))
    cross = field(3, (7.0, 1.0))
    tooth = field(1, 0.7)
    return 1.0 + 0.07 * blotch + 0.034 * strokes + 0.02 * cross + 0.014 * tooth


def hash_str(text: str) -> int:
    value = 2166136261
    for ch in text.encode("utf-8"):
        value = ((value ^ ch) * 16777619) & 0xFFFFFFFF
    return value


def _shoulder(x: np.ndarray) -> np.ndarray:
    knee = 0.72
    over = np.maximum(x - knee, 0.0)
    return np.minimum(x, knee) + (1.0 - knee) * np.tanh(over / (1.0 - knee))


def grade(rgb: np.ndarray, mood: dict) -> np.ndarray:
    desat = mood.get("desat", 0.0)
    if desat:
        luma = rgb @ np.asarray((0.299, 0.587, 0.114), np.float32)
        rgb = rgb + (luma[..., None] - rgb) * desat
    return rgb * np.asarray(mood.get("tint", (1, 1, 1)), np.float32)


def light_layer(albedo: Image.Image, steady: np.ndarray, flicker: np.ndarray, mood: dict,
                texture: np.ndarray | None = None, shadow: np.ndarray | None = None,
                strength: float = 1.0) -> tuple[Image.Image, np.ndarray]:
    """Light one RGBA albedo layer.

    Returns (lit RGBA image, flicker contribution as float HxWx3 in 0..1) so the
    caller can build the per-frame flicker delta map. `strength` below 1 blends
    toward the unlit input, used for externally painted backgrounds.
    """
    arr = np.asarray(albedo.convert("RGBA"), np.float32) / 255.0
    rgb, alpha = arr[..., :3], arr[..., 3]
    if texture is not None:
        rgb = rgb * texture[..., None]
    if shadow is not None:
        rgb = rgb * (1.0 - shadow[..., None])
    field = steady + flicker
    if strength < 1.0:
        field = 1.0 + (field - 1.0) * strength
        flick = flicker * strength
    else:
        flick = flicker
    lit = grade(_shoulder(rgb * field), mood)
    glow = np.clip(rgb * flick, 0.0, 1.0) * alpha[..., None]
    out = np.dstack([np.clip(lit, 0.0, 1.0), alpha])
    return Image.fromarray((out * 255.0 + 0.5).astype(np.uint8), "RGBA"), glow


def add_emissive(lit: Image.Image, emit: Image.Image, bloom_px: float) -> Image.Image:
    """Screen-blend an emissive pass and its bloom over a lit layer."""
    base = np.asarray(lit, np.float32) / 255.0
    em = np.asarray(emit.convert("RGBA"), np.float32) / 255.0
    bloom_img = emit.filter(ImageFilter.GaussianBlur(max(1.0, bloom_px)))
    bl = np.asarray(bloom_img, np.float32) / 255.0
    add = em[..., :3] * em[..., 3:4] + 0.75 * bl[..., :3] * bl[..., 3:4]
    rgb = 1.0 - (1.0 - base[..., :3]) * (1.0 - np.clip(add, 0, 1))
    alpha = np.maximum(base[..., 3], np.maximum(em[..., 3], 0.75 * bl[..., 3]))
    out = np.dstack([rgb, alpha])
    return Image.fromarray((np.clip(out, 0, 1) * 255.0 + 0.5).astype(np.uint8), "RGBA")


def soft_shadow(alpha: Image.Image, offset_px: tuple[float, float], blur_px: float,
                opacity: float = 0.5) -> np.ndarray:
    """Blurred, offset copy of a layer's alpha, as a darkening mask in 0..opacity."""
    shifted = Image.new("L", alpha.size, 0)
    shifted.paste(alpha, (int(offset_px[0]), int(offset_px[1])))
    blurred = shifted.filter(ImageFilter.GaussianBlur(max(1.0, blur_px)))
    return np.asarray(blurred, np.float32) / 255.0 * opacity


def vignette(size: tuple[int, int], strength: float, tint=(0.0, 0.0, 0.0)) -> Image.Image:
    """RGB multiply map: 255 in the centre, darker toward the corners."""
    w, h = size
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xs - w / 2) / (w / 2)
    ny = (ys - h / 2) / (h / 2)
    d = np.sqrt(nx * nx * 0.9 + ny * ny * 0.75)
    fall = np.clip((d - 0.38) / 0.95, 0.0, 1.0) ** 1.6
    mult = 1.0 - strength * fall
    rgb = np.dstack([mult + (1 - mult) * t for t in tint])
    return Image.fromarray((np.clip(rgb, 0, 1) * 255).astype(np.uint8), "RGB")


def grain_frames(size: tuple[int, int], count: int = 6, amount: float = 5.5,
                 seed: int = 7) -> list[Image.Image]:
    """Film grain as mid-grey RGB images for ImageChops.add(..., offset=-128)."""
    w, h = size
    rs = np.random.default_rng(seed)
    frames = []
    for _ in range(count):
        noise = rs.standard_normal((h, w)).astype(np.float32)
        noise = ndimage.gaussian_filter(noise, 0.8) * amount * 2.0
        g = np.clip(128.0 + noise, 0, 255).astype(np.uint8)
        frames.append(Image.merge("RGB", (Image.fromarray(g),) * 3))
    return frames


def fog_texture(size: tuple[int, int] = (540, 960), seed: int = 11) -> Image.Image:
    """Tileable-ish soft noise used as a drifting fog alpha mask (mode L)."""
    w, h = size
    rs = np.random.default_rng(seed)
    acc = np.zeros((h, w * 2), np.float32)
    for div, weight in ((48, 1.0), (20, 0.55), (8, 0.25)):
        small = rs.standard_normal((max(2, h // div), max(2, w * 2 // div))).astype(np.float32)
        small = ndimage.gaussian_filter(small, 1.2, mode="wrap")
        img = Image.fromarray(small, "F").resize((w * 2, h), Image.BICUBIC)
        acc += weight * np.asarray(img, np.float32)
    acc = (acc - acc.min()) / (acc.max() - acc.min() + 1e-6)
    ramp = np.linspace(0.25, 1.0, h, dtype=np.float32)[:, None] ** 1.3
    return Image.fromarray((np.clip(acc * ramp, 0, 1) * 255).astype(np.uint8), "L")
