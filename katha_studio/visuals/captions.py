"""Burned-in captions: bold, outlined, yellow keywords, inside the Reels safe zone."""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFilter

from .. import fonts

WHITE = (255, 255, 255)
YELLOW = (255, 214, 10)
OUTLINE = (12, 8, 6)

# Fractions of the frame. Instagram and YouTube Shorts cover the top bar, the
# right-hand action rail and the bottom caption area; captions stay clear of them.
SAFE_LEFT = 0.09
SAFE_RIGHT = 0.91
SAFE_TOP = 0.58
SAFE_BOTTOM = 0.80
CAPTION_CENTER_Y = 0.70
CAPTION_SIZE = 0.088
CAPTION_MIN_SIZE = 0.02  # smallest caption font, as a fraction of the frame width

MAX_CHUNK_WORDS = 5
MAX_CHUNK_CHARS = 30


def split_chunks(caption: str) -> list[str]:
    return [part.strip() for part in caption.split("|") if part.strip()]


def strip_marks(text: str) -> str:
    return text.replace("*", "")


def _norm(word: str) -> str:
    return re.sub(r"[^\w\u0900-\u097f]", "", word, flags=re.UNICODE).upper()


def parse_words(text: str, highlights=()) -> list[tuple[str, bool]]:
    """Split into (word, highlighted). `*marked words*` and listed keywords are yellow."""
    wanted = {_norm(w) for h in highlights for w in str(h).split()}
    out: list[tuple[str, bool]] = []
    marked = False
    for token in text.split():
        word = token.replace("*", "")
        if not word:
            marked = not marked
            continue
        opens = token.startswith("*")
        closes = token.rstrip(".,!?…").endswith("*")
        out.append((word, marked or opens or _norm(word) in wanted))
        if closes:
            marked = False
        elif opens:
            marked = True
    return out


def auto_caption(text: str, words_per_chunk: int = 4) -> str:
    """Fallback caption: the line itself, uppercased, in short chunks."""
    words = [w for w in re.sub(r"[\"“”]", "", text).split() if w.strip(".…")]
    chunks = [" ".join(words[i:i + words_per_chunk])
              for i in range(0, len(words), words_per_chunk)]
    return " | ".join(chunk.upper().rstrip(",") for chunk in chunks)


def _wrap(words, font, max_width, draw, space) -> list[list[tuple[str, bool, float]]]:
    lines: list[list[tuple[str, bool, float]]] = [[]]
    width = 0.0
    for word, hl in words:
        w = draw.textlength(word, font=font)
        extra = w if not lines[-1] else space + w
        if lines[-1] and width + extra > max_width:
            lines.append([])
            width, extra = 0.0, w
        lines[-1].append((word, hl, w))
        width += extra
    return _balance([ln for ln in lines if ln], max_width, space)


def _balance(lines, max_width, space):
    """Even out a two-line caption so a single word is never left dangling."""
    if len(lines) != 2:
        return lines
    words = lines[0] + lines[1]

    def width(part) -> float:
        return sum(w for _, _, w in part) + space * (len(part) - 1)

    best = min(range(1, len(words)),
               key=lambda k: max(width(words[:k]), width(words[k:])))
    if max(width(words[:best]), width(words[best:])) <= max_width:
        return [words[:best], words[best:]]
    return lines


def draw_text_block(text: str, max_width: int, size: int, max_lines: int = 2,
                    fill=WHITE, highlight=YELLOW, highlights=(), min_size: int = 18,
                    align: str = "center") -> Image.Image:
    """Render outlined, shadowed text into a tight transparent RGBA image."""
    words = parse_words(text, highlights)
    role = fonts.role_for(text)
    probe = ImageDraw.Draw(Image.new("L", (8, 8)))
    if role == "devanagari":
        # Devanagari faces sit smaller on the em square than condensed Latin caps.
        size = int(size * 1.2)
    size = max(min_size, int(size))
    while True:
        font = fonts.load(role, size)
        space = probe.textlength(" ", font=font) or size * 0.25
        lines = _wrap(words, font, max_width, probe, space)
        widest = max((sum(w for _, _, w in ln) + space * (len(ln) - 1) for ln in lines),
                     default=0)
        if (len(lines) <= max_lines and widest <= max_width) or size <= min_size:
            break
        size = max(min_size, int(size * 0.93))
    try:
        ascent, descent = font.getmetrics()
    except AttributeError:
        ascent, descent = size, size // 4
    line_h = int((ascent + descent) * (1.08 if role == "devanagari" else 0.98))
    stroke = max(2, int(size * 0.085))
    pad = stroke + int(size * 0.14)
    block_w = int(widest) + pad * 2
    block_h = line_h * len(lines) + pad * 2
    text_layer = Image.new("RGBA", (block_w, block_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(text_layer)
    for i, line in enumerate(lines):
        line_w = sum(w for _, _, w in line) + space * (len(line) - 1)
        x = pad + ((widest - line_w) / 2 if align == "center" else 0)
        y = pad + i * line_h
        for word, hl, w in line:
            draw.text((x, y), word, font=font, fill=highlight if hl else fill,
                      stroke_width=stroke, stroke_fill=OUTLINE)
            x += w + space
    shadow = Image.new("RGBA", (block_w, block_h), (0, 0, 0, 0))
    alpha = text_layer.getchannel("A")
    offset = Image.new("L", (block_w, block_h), 0)
    offset.paste(alpha, (0, max(1, int(size * 0.07))))
    shadow.putalpha(offset.filter(ImageFilter.GaussianBlur(max(1.0, size * 0.05)))
                    .point(lambda v: int(v * 0.7)))
    return Image.alpha_composite(shadow, text_layer)


@dataclass(frozen=True)
class CaptionCue:
    start: float
    end: float
    text: str
    highlights: tuple[str, ...] = ()


def caption_cues(story_lines: list[dict], timed_lines: list[dict]) -> list[CaptionCue]:
    """Spread each line's caption chunks across that line's audio span."""
    cues: list[CaptionCue] = []
    for i, (line, timed) in enumerate(zip(story_lines, timed_lines)):
        caption = line.get("caption") or auto_caption(line.get("text", ""))
        chunks = split_chunks(caption)
        if not chunks:
            continue
        start, end = float(timed["start"]), float(timed["end"])
        hold_to = end + 0.25
        if i + 1 < len(timed_lines):
            hold_to = min(hold_to, float(timed_lines[i + 1]["start"]))
        hold_to = max(hold_to, end)
        weights = [max(4, len(strip_marks(c))) for c in chunks]
        total = float(sum(weights))
        t = start
        for k, chunk in enumerate(chunks):
            span = (end - start) * weights[k] / total
            cue_end = hold_to if k == len(chunks) - 1 else t + span
            cues.append(CaptionCue(round(t, 3), round(cue_end, 3), chunk,
                                   tuple(line.get("highlight") or ())))
            t += span
    return cues


@functools.lru_cache(maxsize=256)
def caption_image(text: str, highlights: tuple[str, ...], frame_w: int, frame_h: int
                  ) -> tuple[Image.Image, tuple[int, int]]:
    """Caption sprite and its top-left position, guaranteed inside the safe zone."""
    left, top, right, bottom = safe_zone(frame_w, frame_h)
    max_w, max_h = right - left, bottom - top
    size = int(frame_w * CAPTION_SIZE)
    floor = max(6, int(frame_w * CAPTION_MIN_SIZE))
    img = draw_text_block(text, max_w, size, max_lines=2, highlights=highlights,
                          min_size=floor)
    while (img.width > max_w or img.height > max_h) and size > floor:
        size = max(floor, int(size * 0.9))
        img = draw_text_block(text, max_w - 8, size, max_lines=2, highlights=highlights,
                              min_size=floor)
    if img.width > max_w or img.height > max_h:
        # One unbreakable word can be too wide even at the smallest font: scale the sprite.
        ratio = min(max_w / img.width, max_h / img.height)
        img = img.resize((max(1, int(img.width * ratio)), max(1, int(img.height * ratio))),
                         Image.LANCZOS)
    center_x = frame_w * (SAFE_LEFT + SAFE_RIGHT) / 2
    x = int(center_x - img.width / 2)
    y = int(frame_h * CAPTION_CENTER_Y - img.height / 2)
    x = max(left, min(x, right - img.width))
    y = max(top, min(y, bottom - img.height))
    return img, (x, y)


def safe_zone(frame_w: int, frame_h: int) -> tuple[int, int, int, int]:
    return (int(frame_w * SAFE_LEFT), int(frame_h * SAFE_TOP),
            int(frame_w * SAFE_RIGHT), int(frame_h * SAFE_BOTTOM))


def cue_at(cues: list[CaptionCue], t: float) -> CaptionCue | None:
    for cue in cues:
        if cue.start <= t < cue.end:
            return cue
    return None
