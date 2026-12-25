"""Thumbnail, vertical cover, upload kit and the final ZIP package."""

from __future__ import annotations

import zipfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from . import fonts, script as script_mod
from .topics import FICTION_LABEL
from .util import StudioError, fmt_time
from .visuals import lighting, stills
from .visuals.captions import WHITE, YELLOW, draw_text_block, split_chunks
from .visuals.compose import Compositor, load_scene

THUMB_SIZE = (1280, 720)
COVER_SIZE = (1080, 1920)
BADGE_TEXT = "FULL STORY"
BADGE_RED = (212, 28, 24)
_PANEL_SCALE = 0.6


def thumbnail_specs(story: dict) -> tuple[dict, dict]:
    """(left, right) panel specs: a character reaction and the story's key image."""
    spec = story.get("thumbnail") or {}
    scenes = story["scenes"]

    def from_scene(scene: dict) -> dict:
        return {"visual": scene["visual"], "mood": scene.get("mood", "diya_warm")}

    left = spec.get("left")
    if not left:
        faces = [s for s in scenes if s["visual"].get("preset") in ("closeup",
                                                                    "room_characters")]
        left = from_scene(faces[0] if faces else scenes[0])
    right = spec.get("right")
    if not right:
        twists = [s for s in scenes if s.get("beat") == "twist_1"
                  and s["visual"].get("preset") != left["visual"].get("preset")]
        fallback = [s for s in scenes if s["visual"] != left["visual"]
                    and s["visual"].get("preset") != "end_card"]
        right = from_scene((twists or fallback or scenes)[0])
    return left, right


def _panel(story: dict, spec: dict, name: str, work_dir: Path) -> Image.Image:
    """Render one visual and return its region of interest as an RGB image."""
    scene = {"id": name, "visual": spec["visual"], "mood": spec.get("mood", "diya_warm")}
    scene_dir = stills.render_scene(story, scene, work_dir, _PANEL_SCALE)
    assets = load_scene(scene_dir)
    comp = Compositor(stills.output_size(_PANEL_SCALE), grain=False)
    frame = comp.frame(assets, 0.0, 0.0, camera="none", t_global=1.234)
    x0, y0, x1, y1 = (int(v * _PANEL_SCALE) for v in assets.roi)
    return frame.crop((max(0, x0), max(0, y0), min(frame.width, x1), min(frame.height, y1)))


def _cover_fit(img: Image.Image, size: tuple[int, int], anchor_y: float = 0.4) -> Image.Image:
    w, h = size
    ratio = max(w / img.width, h / img.height)
    resized = img.resize((max(w, int(img.width * ratio + 0.5)),
                          max(h, int(img.height * ratio + 0.5))), Image.LANCZOS)
    left = (resized.width - w) // 2
    top = int((resized.height - h) * anchor_y)
    return resized.crop((left, top, left + w, top + h))


def _badge(height: int) -> Image.Image:
    font = fonts.load("display", int(height * 0.62))
    probe = ImageDraw.Draw(Image.new("L", (8, 8)))
    text_w = int(probe.textlength(BADGE_TEXT, font=font))
    pad = int(height * 0.42)
    badge = Image.new("RGBA", (text_w + pad * 2, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(badge)
    draw.rounded_rectangle((0, 0, badge.width - 1, height - 1), radius=int(height * 0.24),
                           fill=BADGE_RED + (255,), outline=(255, 255, 255, 255),
                           width=max(2, height // 18))
    draw.text((badge.width / 2, height / 2), BADGE_TEXT, font=font, fill=(255, 255, 255),
              anchor="mm")
    return badge.rotate(-3, resample=Image.BICUBIC, expand=True)


def _hook_block(text: str, max_width: int, size: int) -> Image.Image:
    """Stacked hook lines: white by default, yellow for *marked* words."""
    lines = split_chunks(text) or [text]
    blocks = [draw_text_block(line.upper() if not fonts.has_devanagari(line) else line,
                              max_width, size, max_lines=2, fill=WHITE, highlight=YELLOW)
              for line in lines]
    if not any("*" in line for line in lines) and len(blocks) > 1:
        blocks[-1] = draw_text_block(lines[-1].upper(), max_width, size, max_lines=2,
                                     fill=YELLOW, highlight=YELLOW)
    gap = -int(size * 0.3)
    height = sum(b.height for b in blocks) + gap * (len(blocks) - 1)
    out = Image.new("RGBA", (max(b.width for b in blocks), height), (0, 0, 0, 0))
    y = 0
    for block in blocks:
        out.alpha_composite(block, (0, y))
        y += block.height + gap
    return out


def _fit_hook(text: str, max_width: int, max_height: int, size: int) -> Image.Image:
    block = _hook_block(text, max_width, size)
    while (block.height > max_height or block.width > max_width) and size > 36:
        size = int(size * 0.92)
        block = _hook_block(text, max_width, size)
    return block


def _split_mask(size: tuple[int, int], top_x: float, bottom_x: float, right_side: bool
                ) -> Image.Image:
    w, h = size
    mask = Image.new("L", size, 0)
    points = ([(top_x, 0), (w, 0), (w, h), (bottom_x, h)] if right_side
              else [(0, 0), (top_x, 0), (bottom_x, h), (0, h)])
    ImageDraw.Draw(mask).polygon(points, fill=255)
    return mask


def _finish(canvas: Image.Image, strength: float = 0.5) -> Image.Image:
    out = ImageChops.multiply(canvas, lighting.vignette(canvas.size, strength))
    grain = lighting.grain_frames(canvas.size, count=1, amount=5.0, seed=3)[0]
    return ImageChops.add(out, grain, 1.0, -128)


def render_thumbnail(story: dict, project_dir, out_path=None, cover_path=None
                     ) -> tuple[Path, Path]:
    """Write the 1280x720 thumbnail and the 1080x1920 cover. Returns both paths."""
    project_dir = Path(project_dir)
    out_path = Path(out_path or project_dir / "thumbnail.jpg")
    cover_path = Path(cover_path or project_dir / "cover.jpg")
    left_spec, right_spec = thumbnail_specs(story)
    work = project_dir / "stills" / "_thumb"
    left = _panel(story, left_spec, "left", work)
    right = _panel(story, right_spec, "right", work)
    hook = story.get("thumbnail_text") or story.get("title", "")

    # Landscape: hook text on the left, character and key image split on the right.
    w, h = THUMB_SIZE
    canvas = Image.new("RGB", THUMB_SIZE, (9, 16, 18))
    art_x = int(w * 0.36)
    art_w = w - art_x
    split_top, split_bottom = art_w * 0.56, art_w * 0.42
    art = Image.new("RGB", (art_w, h))
    art.paste(_cover_fit(left, (int(art_w * 0.52), h), 0.25), (0, 0))
    right_img = _cover_fit(right, (int(art_w * 0.62), h), 0.3)
    full_right = Image.new("RGB", (art_w, h))
    full_right.paste(right_img, (art_w - right_img.width, 0))
    art.paste(full_right, (0, 0), _split_mask((art_w, h), split_top, split_bottom, True))
    ImageDraw.Draw(art).line([(split_top, -4), (split_bottom, h + 4)], fill=(255, 236, 170),
                             width=10)
    fade = Image.linear_gradient("L").rotate(90, expand=True).resize((art_w, h))
    fade = fade.point(lambda v: min(255, int(v * 5.2)))
    canvas.paste(art, (art_x, 0), fade)
    glow = Image.new("RGB", THUMB_SIZE, (120, 14, 10))
    glow_mask = Image.radial_gradient("L").resize((int(w * 0.9), int(h * 1.6)))
    mask = Image.new("L", THUMB_SIZE, 0)
    mask.paste(ImageChops.invert(glow_mask).point(lambda v: int(v * 0.5)),
               (-int(w * 0.3), -int(h * 0.3)))
    text_side = Image.new("L", THUMB_SIZE, 255)
    text_side.paste(ImageChops.invert(fade), (art_x, 0))
    canvas = Image.composite(glow, canvas, ImageChops.multiply(mask, text_side))
    canvas = _finish(canvas, 0.45).convert("RGBA")
    block = _fit_hook(hook, int(w * 0.47), int(h * 0.66), 150)
    canvas.alpha_composite(block, (int(w * 0.03), int(h * 0.06)))
    badge = _badge(86)
    canvas.alpha_composite(badge, (int(w * 0.04), h - badge.height - int(h * 0.06)))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, quality=92)

    # Vertical cover: split art on top, hook text and badge below.
    cw, ch = COVER_SIZE
    cover = Image.new("RGB", COVER_SIZE, (9, 16, 18))
    art_h = int(ch * 0.62)
    top = Image.new("RGB", (cw, art_h))
    top.paste(_cover_fit(left, (int(cw * 0.5), art_h), 0.3), (0, 0))
    r_img = _cover_fit(right, (int(cw * 0.58), art_h), 0.3)
    full_r = Image.new("RGB", (cw, art_h))
    full_r.paste(r_img, (cw - r_img.width, 0))
    top.paste(full_r, (0, 0), _split_mask((cw, art_h), cw * 0.56, cw * 0.44, True))
    ImageDraw.Draw(top).line([(cw * 0.56, -4), (cw * 0.44, art_h + 4)],
                             fill=(255, 236, 170), width=10)
    v_fade = Image.linear_gradient("L").resize((cw, art_h))
    v_fade = ImageChops.invert(v_fade).point(lambda v: min(255, int(v * 4.2)))
    cover.paste(top, (0, 0), v_fade)
    cover = _finish(cover, 0.5).convert("RGBA")
    c_block = _fit_hook(hook, int(cw * 0.88), int(ch * 0.27), 190)
    cover.alpha_composite(c_block, ((cw - c_block.width) // 2, int(ch * 0.6)))
    c_badge = _badge(120)
    cover.alpha_composite(c_badge, ((cw - c_badge.width) // 2,
                                    int(ch * 0.6) + c_block.height + 30))
    cover.convert("RGB").save(cover_path, quality=92)
    return out_path, cover_path


# --- upload kit ---------------------------------------------------------------

_DEFAULT_TAGS = {
    "indian_village": ["#horrorstory", "#hindihorror", "#darawnikahani", "#gaonkikahani",
                       "#animatedhorror", "#horrorshorts", "#shorts", "#reels"],
    "western_documentary": ["#horrorstory", "#scarystories", "#animatedhorror",
                            "#creepypasta", "#horrorshorts", "#shorts", "#reels"],
}


def upload_copy(story: dict) -> dict:
    """Titles, description, hashtags and pinned comment, with sensible defaults."""
    given = story.get("upload") or {}
    title = story.get("title", "Untitled")
    hook = " ".join(split_chunks(story.get("thumbnail_text", "").replace("*", "")))
    english = story.get("language") == "english"
    titles = list(given.get("titles") or [])
    defaults = [f"{title} | Animated Horror Story" if english else f"{title} | Horror Story",
                f"{hook.title() if english else hook} | {title}",
                f"{title} #shorts"]
    for candidate in defaults:
        if len(titles) >= 3:
            break
        if candidate not in titles:
            titles.append(candidate)
    first = (story["scenes"][0].get("lines") or [{}])[0].get("text", "")
    fiction = ("This is an original work of fiction, made for entertainment." if english
               else "Yeh ek kalpanik kahani hai (original fiction), manoranjan ke liye.")
    description = given.get("description") or f"{first}\n\n{fiction}"
    comment = given.get("pinned_comment") or (
        "What do you think happens next? Tell me below, and follow for part 2." if english
        else "Aapko kya lagta hai, aage kya hua? Comment mein batao. Part 2 ke liye follow "
             "kar lo.")
    tags = list(given.get("hashtags") or _DEFAULT_TAGS.get(story.get("style"), []))
    return {"titles": titles[:3], "description": description, "hashtags": tags,
            "pinned_comment": comment}


def write_upload_kit(story: dict, project_dir, timeline: dict | None = None,
                     video: dict | None = None, mix_report: dict | None = None,
                     out_path=None) -> Path:
    """Write `upload_kit.txt`: 3 titles, description, hashtags, pinned comment, checklist."""
    project_dir = Path(project_dir)
    out_path = Path(out_path or project_dir / "upload_kit.txt")
    copy = upload_copy(story)
    for field, values in (("title", copy["titles"]), ("description", [copy["description"]]),
                          ("pinned comment", [copy["pinned_comment"]]),
                          ("hashtags", copy["hashtags"])):
        if any(script_mod.claims_true(value) for value in values):
            raise StudioError(f"upload kit {field} calls the story true or real; it is "
                              f"original fiction")
    source = (timeline or {}).get("source", {})
    # The label is fixed. A story file cannot swap it for a true-story badge.
    out = [f'UPLOAD KIT: {story.get("title", "")}',
           f'Label: {FICTION_LABEL} ({story.get("language", "")}, {story.get("style", "")})',
           ""]
    if video:
        out.append(f'Video: {video.get("width")}x{video.get("height")}, '
                   f'{fmt_time(video.get("duration", 0))}, {video.get("video_codec")} + '
                   f'{video.get("audio_codec")}, {video.get("fps", 0):.0f} fps')
    if mix_report:
        out.append(f'Audio: {mix_report.get("loudness_lufs")} LUFS, peak '
                   f'{mix_report.get("peak_dbfs")} dBFS, voice '
                   f'{mix_report.get("voice_over_effects_db")} dB above effects while '
                   f'speaking')
    out += ["", "TITLE OPTIONS (pick one)"]
    out += [f"{i}. {title}" for i, title in enumerate(copy["titles"], start=1)]
    out += ["", "DESCRIPTION", copy["description"], "", "HASHTAGS", " ".join(copy["hashtags"]),
            "", "PINNED COMMENT", copy["pinned_comment"], "", "PRE-UPLOAD CHECKLIST"]
    checks = [
        "Watch the full video once WITH SOUND ON. Check that every caption matches the "
        "spoken line (sync) and that the drone, heartbeat and hits never cover the voice "
        "(mix balance).",
        "Check the commercial licence terms of your voice tool (ElevenLabs, Google AI "
        "Studio or any other TTS) before you monetise. Free tiers often do not allow "
        "commercial use.",
        "This is original fiction. Do not add a 'true story' or 'real incident' label "
        "in the title, description, thumbnail or comments.",
        "Open thumbnail.jpg at phone size. The hook text must be readable in one glance.",
        "Captions sit inside the Reels and Shorts safe zone. If you add platform stickers, "
        "keep them off the lower third.",
    ]
    size = (video.get("width"), video.get("height")) if video else COVER_SIZE
    checks.append(f"Post natively: upload the MP4 as it is ({size[0]}x{size[1]}, H.264 + "
                  f"AAC); do not re-export through an editor that recompresses it.")
    for note in (timeline or {}).get("warnings", []):
        checks.insert(0, f"Audio note: {note}")
    if (mix_report or {}).get("quiet_lines"):
        quiet = ", ".join(f"{i:02d}" for i in mix_report["quiet_lines"])
        checks.insert(0, f"Line(s) {quiet} are far quieter than the rest, even after level "
                         f"matching. Export those lines louder and run analyze-audio again.")
    if video and (size != COVER_SIZE or video.get("fps", 30) < 24):
        checks.insert(0, f'THIS IS A DRAFT RENDER ({size[0]}x{size[1]}, '
                         f'{video.get("fps", 0):.0f} fps). Render again with the default '
                         f"--scale and --fps (1080x1920, 30 fps) before you upload.")
    if source.get("mode") == "fallback":
        checks.insert(0, "THIS RENDER USES THE PLACEHOLDER NARRATION. Record or generate a "
                         "real voiceover, run analyze-audio with it and render again before "
                         "you upload.")
    if source.get("interpolated_lines"):
        lines = ", ".join(str(i) for i in source["interpolated_lines"])
        checks.insert(0, f"Lines {lines} had no clear pause in the voiceover, so their "
                         f"timing was estimated. Check those captions first.")
    out += [f"[ ] {item}" for item in checks]
    out_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return out_path


def build_package(story: dict, project_dir, video_path, thumbnail_path, kit_path,
                  extra: tuple = ()) -> Path:
    """Bundle the MP4, thumbnail and upload kit into `<slug>_package.zip`."""
    project_dir = Path(project_dir)
    video_path = Path(video_path)
    for path in (video_path, Path(thumbnail_path), Path(kit_path)):
        if not path.is_file():
            raise StudioError(f"cannot package: {path.name} is missing")
    zip_path = project_dir / f"{script_mod.safe_slug(story)}_package.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.write(video_path, video_path.name, compress_type=zipfile.ZIP_STORED)
        for path in (Path(thumbnail_path), Path(kit_path), *[Path(p) for p in extra]):
            if path.is_file():
                zf.write(path, path.name, compress_type=zipfile.ZIP_DEFLATED)
    return zip_path
