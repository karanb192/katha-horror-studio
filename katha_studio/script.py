"""Multi-character script engine: JSON schema, Markdown round trip, validation.

A story is a list of scenes. Each scene has a beat, a visual preset, camera
motion, lighting mood, SFX cues and one or more spoken lines. Each line has a
speaker tag, the spoken text, a short on-screen caption with highlight keywords,
and optionally a voice effect such as `behind_glass`.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata

from . import sfx as sfx_mod
from .topics import FICTION_LABEL, STYLES, get_topic
from .util import StudioError, slugify
from .visuals.captions import MAX_CHUNK_CHARS, MAX_CHUNK_WORDS, auto_caption, split_chunks
from .visuals.characters import EXPRESSIONS, LOOKS
from .visuals.compose import CAMERAS, OVERLAYS
from .visuals.lighting import MOODS
from .visuals.scenes import PRESETS

SCHEMA = "katha.story/1"
LANGUAGES = ("hinglish", "hindi", "english")
BEATS = ("hook", "setup", "escalation", "twist_1", "twist_2", "outro", "sting")
VOICE_FX = ("behind_glass", "radio")
VOICES = ("narrator", "female", "female_low", "elder_female", "male", "elder_male", "child")
SFX_NAMES = sfx_mod.SFX_NAMES
SPEAKER_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,23}$")
SCENE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")
# The slug names the MP4 and the ZIP, so it must be a plain file name stem.
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
RESERVED_SLUGS = ("sample",)  # `<slug>.mp4` would overwrite the preview, `sample.mp4`

# Limits sized for short-form video; they keep one bad file from eating memory.
MAX_SCENES = 60
MAX_LINES_PER_SCENE = 8
MAX_CUES_PER_SCENE = 12
MAX_HOLD_S = 30.0
MAX_CUE_AT_S = 120.0
MAX_KNOCKS = 8
CUE_GAIN_DB = (-24.0, 12.0)

# Original fiction must never be presented as fact.
TRUE_STORY_RE = re.compile(
    r"true\s+stor(y|ies)|based\s+on\s+(a\s+)?(true|real)|real\s+(life\s+)?(story|incident|"
    r"events?)|actual\s+events|sac+h+i\s+(ghatna|kahani|kahaani)|asli\s+(ghatna|kahani)|"
    r"real\s+ghatna|सच्ची\s+(घटना|कहानी)|सत्य\s+(घटना|कथा)|असली\s+(घटना|कहानी)",
    re.IGNORECASE)
# The same claims with the spaces squeezed out, as hashtags and joined words write them.
_JOINED_CLAIMS = (
    "truestory", "truestories", "basedontrue", "basedonatrue", "basedonreal", "basedonareal",
    "realstory", "reallifestory", "realincident", "realevent", "actualevent", "sacchighatna",
    "sachighatna", "sacchikahani", "sachikahani", "sacchikahaani", "aslighatna", "aslikahani",
    "realghatna", "सच्चीघटना", "सच्चीकहानी", "सत्यघटना", "सत्यकथा", "असलीघटना", "असलीकहानी")


# Words that merely end in "real" or "true"; they are not claims about the story.
_NOT_CLAIMS = re.compile(r"(?:sur|un|ethe|ce|bo|fune|cor)real|untrue|construe", re.IGNORECASE)


def claims_true(text) -> bool:
    """True when text presents the story as real, however the claim is decorated.

    Caption stars, hashtags, underscores, hyphens and CamelCase are flattened
    first, so `*TRUE* STORY`, `#TrueStory` and `true_story` are all caught.
    """
    text = unicodedata.normalize("NFKC", str(text))
    text = re.sub("[\u200b-\u200d\ufeff]", "", text)
    text = _NOT_CLAIMS.sub("x", text)
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    spaced = re.sub(r"[*_#~`|/\\\-\u2013]+", " ", spaced)
    if TRUE_STORY_RE.search(spaced):
        return True
    for token in text.lower().split():
        joined = re.sub(r"[^\w\u0900-\u097f]+|_", "", token)
        if any(claim in joined for claim in _JOINED_CLAIMS):
            return True
    return False

WORDS_PER_SECOND = {"hinglish": 2.7, "hindi": 2.7, "english": 2.9}
DEFAULT_VOICE = {"maa": "female_low", "dadi": "elder_female", "amma": "elder_female",
                 "chintu": "child", "papa": "male", "ranger": "female", "nurse": "female",
                 "keeper": "elder_male", "traveller": "male"}


def split_marks(caption: str) -> tuple[str, list[str]]:
    """`EK HI *AAINA* THA` -> (`EK HI AAINA THA`, [`AAINA`])."""
    marked = [m.strip() for m in re.findall(r"\*([^*]+)\*", caption) if m.strip()]
    plain = re.sub(r"\s+", " ", caption.replace("*", "")).strip()
    # A keyword lights up everywhere it appears, so one entry per keyword is enough.
    return plain, list(dict.fromkeys(marked))


def add_marks(caption: str, highlights) -> str:
    """Inverse of split_marks for the Markdown view."""
    tokens = caption.split(" ")

    def norm(word: str) -> str:
        return word.strip(".,!?…|").upper()

    marked = [False] * len(tokens)
    for phrase in highlights or []:
        words = [norm(w) for w in str(phrase).split()]
        if not words:
            continue
        for i in range(len(tokens) - len(words) + 1):
            if [norm(t) for t in tokens[i:i + len(words)]] == words:
                marked[i:i + len(words)] = [True] * len(words)
    out = []
    for i, token in enumerate(tokens):
        if marked[i]:
            start = "*" if i == 0 or not marked[i - 1] else ""
            end = "*" if i == len(tokens) - 1 or not marked[i + 1] else ""
            token = f"{start}{token}{end}"
        out.append(token)
    return " ".join(out)


def make_line(speaker: str, text: str, caption: str | None = None, *,
              voice_fx: str | None = None, pause_after: float | None = None) -> dict:
    cap_text, highlights = split_marks(caption if caption else auto_caption(text))
    line = {"speaker": speaker, "text": text, "caption": cap_text, "highlight": highlights}
    if voice_fx:
        line["voice_fx"] = voice_fx
    if pause_after is not None:
        line["pause_after"] = round(float(pause_after), 2)
    return line


def story_lines(story: dict) -> list[dict]:
    """Flat list of spoken lines with `index` (1-based) and `scene` id added."""
    out = []
    for scene in story.get("scenes", []):
        for line in scene.get("lines", []) or []:
            out.append({**line, "index": len(out) + 1, "scene": scene["id"]})
    return out


def word_count(text: str) -> int:
    return len([w for w in re.split(r"\s+", text.strip()) if re.search(r"\w", w)])


def estimate_duration(story: dict) -> float:
    """Rough spoken length in seconds, including pauses and silent holds."""
    rate = WORDS_PER_SECOND.get(story.get("language", "hinglish"), 2.4)
    total = 0.4
    for scene in story.get("scenes", []):
        for line in scene.get("lines", []) or []:
            total += word_count(line.get("text", "")) / rate
            total += line.get("text", "").count("...") * 0.35
            pause = line.get("pause_after")
            total += 0.4 if pause is None else float(pause)
        if not scene.get("lines"):
            total += float(scene.get("hold_s", 0) or 0)
    return round(total, 1)


def _number(value) -> float | None:
    """A finite real number, else None. Booleans and numeric strings do not count."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def normalize_cue(cue) -> dict:
    """A cue string or dict -> {name, at, gain_db[, count]}; raises StudioError when malformed.

    String form: `name[@seconds|@after_line] [xCOUNT] [GAINdB]`, for example
    `drone`, `heavy_hit@0.2` or `knock@after_line x2 -9dB`.
    """
    if isinstance(cue, dict):
        name, at, gain, count = (cue.get("name"), cue.get("at", 0.0), cue.get("gain_db", 0.0),
                                 cue.get("count"))
        unknown = sorted(set(cue) - {"name", "at", "gain_db", "count"})
        if unknown:
            raise StudioError(f"sfx cue has unknown field(s) {', '.join(unknown)}")
    elif isinstance(cue, str) and cue.strip():
        head, *extras = cue.split()
        name, has_at, at = head.partition("@")
        at = at if has_at else 0.0
        gain, count = 0.0, None
        for token in extras:
            is_count = re.fullmatch(r"[xX](\d+)", token)
            is_gain = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)[dD][bB]", token)
            if is_count:
                count = int(is_count.group(1))
            elif is_gain:
                gain = float(is_gain.group(1))
            else:
                raise StudioError(f"cannot read `{token}` in sfx cue `{cue}`; write "
                                  f"name@seconds, then optionally x2 and -6dB")
    else:
        raise StudioError(f"sfx cue must be text such as `knock@1.2` or an object, not "
                          f"{cue!r}")
    if name not in SFX_NAMES:
        raise StudioError(f"unknown sfx `{name}`; use {', '.join(SFX_NAMES)}")
    if isinstance(at, str):
        if at.strip() in ("after_line", "after"):
            at = "after_line"
        else:
            try:
                at = float(at)
            except ValueError:
                at = None
    when = at if at == "after_line" else _number(at)
    if when is None or (when != "after_line" and not 0 <= when <= MAX_CUE_AT_S):
        raise StudioError(f"sfx `{name}` timing must be seconds into the scene (0 to "
                          f"{MAX_CUE_AT_S:.0f}) or `after_line`")
    gain = _number(gain)
    if gain is None or not CUE_GAIN_DB[0] <= gain <= CUE_GAIN_DB[1]:
        raise StudioError(f"sfx `{name}` gain_db must be between {CUE_GAIN_DB[0]:.0f} and "
                          f"{CUE_GAIN_DB[1]:.0f}")
    out = {"name": name, "at": when, "gain_db": gain}
    if count is not None:
        if name != "knock":
            raise StudioError(f"sfx `{name}` takes no count; only `knock` does")
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_KNOCKS:
            raise StudioError(f"sfx `knock` count must be a whole number from 1 to "
                              f"{MAX_KNOCKS}")
        out["count"] = count
    return out


def format_cue(cue) -> str:
    """The Markdown spelling of a cue; `normalize_cue` reads it back unchanged."""
    c = normalize_cue(cue)
    text = c["name"]
    if c["at"] == "after_line":
        text += "@after_line"
    elif c["at"]:
        text += f'@{c["at"]:g}'
    if "count" in c:
        text += f' x{c["count"]}'
    if c["gain_db"]:
        text += f' {c["gain_db"]:+g}dB'
    return text


def rendered_text(story: dict):
    """Every string that is drawn into a picture: titles, captions, on-screen words."""
    yield str(story.get("title", ""))
    yield str(story.get("thumbnail_text", ""))
    for scene in story.get("scenes", []):
        for _, text in _walk_strings(scene.get("visual"), ""):
            yield text
        for line in scene.get("lines") or []:
            yield str(line.get("caption", ""))


def safe_slug(story: dict) -> str:
    """The story's output file stem, or a StudioError if it could leave the project."""
    slug = story.get("slug")
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        raise StudioError(f"slug `{slug}` must be lowercase letters, digits and `-` only "
                          f"(it names the MP4 and the ZIP)")
    if slug in RESERVED_SLUGS:
        raise StudioError(f"slug `{slug}` is reserved for the studio's own files; pick "
                          f"another")
    return slug


def _digest(payload) -> str:
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _scene_audio_inputs(scene: dict) -> dict:
    visual = scene.get("visual") or {}
    lines = []
    for line in scene.get("lines") or []:
        pause = line.get("pause_after")
        lines.append([line.get("speaker"), line.get("text"), line.get("voice_fx") or None,
                      None if pause is None else float(pause)])
    return {"id": scene.get("id"), "lines": lines,
            "hold_s": float(scene.get("hold_s") or 0),
            "sfx": [normalize_cue(cue) for cue in scene.get("sfx") or []],
            "knock": visual.get("knock")}


def audio_fingerprint(story: dict) -> dict:
    """Digests of every story field that shapes line timing and the soundtrack.

    `timeline.json` stores this; a later mismatch means the timeline is stale.
    Captions and pictures are left out on purpose: they need no new audio pass.
    """
    voices = {tag: (info or {}).get("voice") for tag, info in
              (story.get("characters") or {}).items()}
    scenes = story.get("scenes") or []
    return {"story": _digest({"language": story.get("language"), "voices": voices,
                              "order": [scene.get("id") for scene in scenes]}),
            "scenes": {scene["id"]: _digest(_scene_audio_inputs(scene)) for scene in scenes}}


# Fields that only the package stage reads; editing them needs no new render.
_PACKAGE_ONLY = ("upload", "thumbnail", "thumbnail_text", "target_duration_s", "draft",
                 "needs_translation")


def render_fingerprint(story: dict) -> str:
    """Digest of everything in the story that the rendered video shows or plays."""
    return _digest({k: v for k, v in story.items() if k not in _PACKAGE_ONLY})


def _walk_strings(value, path: str):
    """Every string inside a nested value, with a readable path to it."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _walk_strings(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            yield from _walk_strings(item, f"{path}[{i + 1}]")


def _known(value, options) -> bool:
    """Membership test that is safe for any JSON value (lists and objects are not names)."""
    return isinstance(value, str) and value in options


def _check_person(spec, where: str, errors: list[str], look_keys=("who",)) -> None:
    """Looks, expressions and numbers shared by every preset that draws a character."""
    for key in look_keys:
        value = spec.get(key)
        if value is not None and not _known(value, LOOKS):
            errors.append(f"{where}: `{key}` must be one of {', '.join(LOOKS)}")
    expression = spec.get("expression")
    if expression is not None and not _known(expression, EXPRESSIONS):
        errors.append(f"{where}: expression must be one of {', '.join(EXPRESSIONS)}")
    for key in ("x", "y", "scale", "tilt"):
        if key in spec and _number(spec[key]) is None:
            errors.append(f"{where}: `{key}` must be a number")
    gaze = spec.get("gaze")
    if gaze is not None and not (isinstance(gaze, (list, tuple)) and len(gaze) == 2
                                 and all(_number(v) is not None for v in gaze)):
        errors.append(f"{where}: gaze must be two numbers, for example [-0.7, 0.2]")


def _check_visual(visual, where: str, errors: list[str], story: dict) -> None:
    if not isinstance(visual, dict) or not _known(visual.get("preset"), PRESETS):
        errors.append(f"{where}: visual.preset must be one of {', '.join(sorted(PRESETS))}")
        return
    before = len(errors)
    _check_person(visual, f"{where} visual", errors, ("who", "viewer", "hands"))
    for key in ("knock", "handprints"):
        value = visual.get(key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)
                                  or not 0 <= value <= MAX_KNOCKS):
            errors.append(f"{where}: visual `{key}` must be a whole number from 0 to "
                          f"{MAX_KNOCKS}")
    for key in ("text", "title", "cta"):
        if key in visual and not isinstance(visual[key], str):
            errors.append(f"{where}: visual `{key}` must be text")
    if not _known(visual.get("cloth", "aside"), ("aside", "none")):
        errors.append(f"{where}: visual `cloth` must be aside or none")
    reflection = visual.get("reflection")
    if reflection is not None:
        if not isinstance(reflection, dict):
            errors.append(f"{where}: visual `reflection` must be an object such as "
                          f'{{"kind": "character", "who": "dadi"}}')
        else:
            if not _known(reflection.get("kind", "character"), ("character", "empty_door")):
                errors.append(f"{where}: reflection kind must be character or empty_door")
            _check_person(reflection, f"{where} reflection", errors)
    people = visual.get("characters")
    if people is not None:
        if not isinstance(people, list) or not 1 <= len(people) <= 3:
            errors.append(f"{where}: visual `characters` must list one to three characters")
        else:
            for k, person in enumerate(people, start=1):
                spec = {"who": person} if isinstance(person, str) else person
                if not isinstance(spec, dict):
                    errors.append(f"{where}: character {k} must be a look name or an object")
                else:
                    _check_person(spec, f"{where} character {k}", errors)
    if len(errors) > before:
        return
    # Last net for every preset: build the art (SVG text only, nothing is rasterized).
    try:
        PRESETS[visual["preset"]].fn(visual, {"seed": "validate", "style": story.get("style"),
                                              "title": str(story.get("title", "")),
                                              "language": story.get("language")})
    except Exception as exc:  # noqa: BLE001 (any failure here is a bad parameter)
        errors.append(f"{where}: visual parameters cannot be drawn "
                      f"({type(exc).__name__}: {exc})")


def _check_line(line, lw: str, characters: dict, errors: list[str], warnings: list[str]
                ) -> None:
    if not isinstance(line, dict):
        errors.append(f"{lw}: must be an object with speaker and text")
        return
    speaker = line.get("speaker", "")
    if not isinstance(speaker, str) or not SPEAKER_RE.match(speaker):
        errors.append(f"{lw}: speaker tag `{speaker}` must look like [NARRATOR]")
    elif speaker != "NARRATOR" and speaker not in characters:
        warnings.append(f"{lw}: speaker `{speaker}` is not in `characters`; a default voice "
                        f"will be used")
    text = line.get("text", "")
    if not isinstance(text, str) or not text.strip():
        errors.append(f"{lw}: text is empty")
    if line.get("voice_fx") and not _known(line["voice_fx"], VOICE_FX):
        errors.append(f"{lw}: voice_fx must be one of {', '.join(VOICE_FX)}")
    caption = line.get("caption", "")
    if not isinstance(caption, str):
        errors.append(f"{lw}: caption must be text")
        caption = ""
    chunks = split_chunks(caption)
    if not chunks:
        warnings.append(f"{lw}: no caption; one will be generated from the text")
    for chunk in chunks:
        if "*" in chunk:
            errors.append(f"{lw}: caption still has `*` marks; list keywords in `highlight`")
        if len(chunk.split()) > MAX_CHUNK_WORDS or len(chunk) > MAX_CHUNK_CHARS:
            errors.append(f"{lw}: caption chunk `{chunk}` is too long (max {MAX_CHUNK_WORDS} "
                          f"words, {MAX_CHUNK_CHARS} characters)")
    highlight = line.get("highlight") or []
    if not isinstance(highlight, list) or not all(isinstance(w, str) for w in highlight):
        errors.append(f"{lw}: highlight must be a list of words")
    else:
        flat = " ".join(chunks).upper()
        for word in highlight:
            if word.upper() not in flat:
                errors.append(f"{lw}: highlight `{word}` is not in the caption")
    pause = line.get("pause_after")
    if pause is not None and not 0 <= (_number(pause) if _number(pause) is not None
                                       else -1) <= 5:
        errors.append(f"{lw}: pause_after must be a number between 0 and 5 seconds")


def validate_story(story: dict) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). An empty error list means the story can be rendered."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(story, dict):
        return ["story must be a JSON object"], warnings
    for key in ("id", "title", "language", "style", "scenes"):
        if not story.get(key):
            errors.append(f"missing required field `{key}`")
    for key in ("id", "title", "language", "style"):
        if story.get(key) and not isinstance(story[key], str):
            errors.append(f"`{key}` must be text")
    if isinstance(story.get("language"), str) and story["language"] not in LANGUAGES:
        errors.append(f'language must be one of {", ".join(LANGUAGES)}')
    if isinstance(story.get("style"), str) and story["style"] not in STYLES:
        errors.append(f'style must be one of {", ".join(STYLES)}')
    if not isinstance(story.get("thumbnail_text", ""), str):
        errors.append("`thumbnail_text` must be text")
    if "slug" in story:
        try:
            safe_slug(story)
        except StudioError as exc:
            errors.append(str(exc))
    if story.get("fiction_label", FICTION_LABEL) != FICTION_LABEL:
        errors.append(f"fiction_label is fixed at `{FICTION_LABEL}`; remove the field or "
                      f"restore that value")
    target = story.get("target_duration_s")
    if target is not None and not 5 <= (_number(target) or 0) <= 600:
        errors.append("target_duration_s must be a number of seconds between 5 and 600")
        target = None
    for key in ("upload", "thumbnail"):
        if story.get(key) is not None and not isinstance(story[key], dict):
            errors.append(f"`{key}` must be an object")
    upload = story.get("upload") if isinstance(story.get("upload"), dict) else {}
    for key in ("description", "pinned_comment"):
        if upload.get(key) is not None and not isinstance(upload[key], str):
            errors.append(f"upload.{key} must be text")
    for key in ("titles", "hashtags"):
        value = upload.get(key)
        if value is not None and not (isinstance(value, list)
                                      and all(isinstance(item, str) for item in value)):
            errors.append(f"upload.{key} must be a list of text")
    thumbnail = story.get("thumbnail") if isinstance(story.get("thumbnail"), dict) else {}
    for side in ("left", "right"):
        panel = thumbnail.get(side)
        if panel is None:
            continue
        if not isinstance(panel, dict):
            errors.append(f"thumbnail.{side} must be an object with a visual")
            continue
        _check_visual(panel.get("visual"), f"thumbnail.{side}", errors, story)
        if not _known(panel.get("mood", "diya_warm"), MOODS):
            errors.append(f"thumbnail.{side}: mood must be one of {', '.join(MOODS)}")
    scenes = story.get("scenes") or []
    if not isinstance(scenes, list) or not scenes:
        errors.append("story needs at least one scene")
        return errors, warnings
    if len(scenes) > MAX_SCENES:
        errors.append(f"{len(scenes)} scenes is too many for a short; the limit is "
                      f"{MAX_SCENES}")
        return errors, warnings

    characters = story.get("characters") or {}
    if not isinstance(characters, dict):
        errors.append("`characters` must be an object of TAG: {look, voice}")
        characters = {}
    for tag, info in characters.items():
        if not SPEAKER_RE.match(str(tag)):
            errors.append(f"character tag `{tag}` must be UPPER_SNAKE_CASE")
        if not isinstance(info, dict):
            errors.append(f"character `{tag}` must be an object with look and voice")
            continue
        if info.get("voice") and not _known(info["voice"], VOICES):
            errors.append(f"character `{tag}` voice must be one of {', '.join(VOICES)}")
        if info.get("look") and not _known(info["look"], LOOKS):
            warnings.append(f"character `{tag}` look `{info['look']}` is not a built-in "
                            f"look ({', '.join(LOOKS)})")

    seen_ids: set[str] = set()
    beats: list = []
    for n, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            errors.append(f"scene {n}: must be an object")
            beats.append(None)
            continue
        sid = scene.get("id", "")
        where = f"scene {n} ({sid or 'no id'})"
        if not isinstance(sid, str) or not SCENE_ID_RE.match(sid):
            errors.append(f"{where}: id must be lowercase letters, digits, `-` or `_`")
        elif sid in seen_ids:
            errors.append(f"{where}: duplicate scene id")
        else:
            seen_ids.add(sid)
        beat = scene.get("beat")
        beats.append(beat)
        if not _known(beat, BEATS):
            errors.append(f"{where}: beat must be one of {', '.join(BEATS)}")
        _check_visual(scene.get("visual"), where, errors, story)
        if not _known(scene.get("camera", "static"), CAMERAS):
            errors.append(f"{where}: camera must be one of {', '.join(CAMERAS)}")
        if not _known(scene.get("mood", "diya_warm"), MOODS):
            errors.append(f"{where}: mood must be one of {', '.join(MOODS)}")
        cues = scene.get("sfx") or []
        if not isinstance(cues, list):
            errors.append(f"{where}: sfx must be a list of cues")
        elif len(cues) > MAX_CUES_PER_SCENE:
            errors.append(f"{where}: {len(cues)} sfx cues; the limit is {MAX_CUES_PER_SCENE}")
        else:
            for cue in cues:
                try:
                    normalize_cue(cue)
                except StudioError as exc:
                    errors.append(f"{where}: {exc}")
        overlays = scene.get("overlays") or []
        for overlay in overlays if isinstance(overlays, list) else [overlays]:
            if not _known(overlay, OVERLAYS):
                errors.append(f"{where}: unknown overlay `{overlay}`; use "
                              f"{', '.join(OVERLAYS)}")
        hold = scene.get("hold_s")
        hold_ok = hold is None or 0 <= (_number(hold) if _number(hold) is not None
                                        else -1) <= MAX_HOLD_S
        if not hold_ok:
            errors.append(f"{where}: hold_s must be a number of seconds from 0 to "
                          f"{MAX_HOLD_S:.0f}")
        lines = scene.get("lines") or []
        if not isinstance(lines, list):
            errors.append(f"{where}: lines must be a list")
            continue
        if not lines:
            if n != len(scenes):
                errors.append(f"{where}: only the final scene may be silent")
            elif hold_ok and not hold:
                errors.append(f"{where}: a silent final scene needs `hold_s` above 0")
        if len(lines) > MAX_LINES_PER_SCENE:
            errors.append(f"{where}: {len(lines)} lines in one scene; the limit is "
                          f"{MAX_LINES_PER_SCENE}")
        elif len(lines) > 3:
            warnings.append(f"{where}: {len(lines)} lines in one scene; split it so the "
                            f"picture changes more often")
        for k, line in enumerate(lines, start=1):
            _check_line(line, f"{where} line {k}", characters, errors, warnings)

    if beats and beats[0] != "hook":
        errors.append("the first scene must be the `hook` beat")
    if "twist_1" not in beats or "twist_2" not in beats:
        errors.append("a double-twist story needs both a `twist_1` and a `twist_2` beat")
    elif beats.index("twist_1") > beats.index("twist_2"):
        errors.append("`twist_1` must come before `twist_2`")

    # Every string a viewer or the platform could see, wherever it sits in the story.
    for n, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            continue
        lines = scene.get("lines") if isinstance(scene.get("lines"), list) else []
        for k, line in enumerate(lines, start=1):
            for path, value in _walk_strings(line, ""):
                if claims_true(value):
                    errors.append(f'scene {n} ({scene.get("id")}) line {k} {path}: this is '
                                  f"original fiction, so it must not be called a true or "
                                  f"real story")
        for path, value in _walk_strings({k: v for k, v in scene.items() if k != "lines"},
                                         ""):
            if claims_true(value):
                errors.append(f'scene {n} ({scene.get("id")}) {path}: this is original '
                              f"fiction, so it must not be called a true or real story")
    for path, value in _walk_strings({k: v for k, v in story.items() if k != "scenes"}, ""):
        if claims_true(value):
            errors.append(f"{path}: this is original fiction, so it must not be called a "
                          f"true or real story")
    if errors:
        return errors, warnings
    if target:
        est = estimate_duration(story)
        if est < target * 0.65 or est > target * 1.35:
            warnings.append(f"estimated duration {est:.0f}s is far from the {target:.0f}s "
                            f"target")
    first_lines = scenes[0].get("lines") or []
    if first_lines and word_count(first_lines[0].get("text", "")) > 22:
        warnings.append("the hook line is long; open with one short, strange fact")
    return errors, warnings


def ensure_valid(story: dict) -> list[str]:
    errors, warnings = validate_story(story)
    if errors:
        raise StudioError("script is not valid:\n- " + "\n- ".join(errors))
    return warnings


def finalize(story: dict) -> dict:
    """Fill defaults so downstream stages can rely on every field.

    Malformed parts are left alone for `validate_story` to report.
    """
    if not isinstance(story, dict):
        return story
    story.setdefault("schema", SCHEMA)
    story.setdefault("fiction_label", FICTION_LABEL)
    story.setdefault("slug", slugify(f'{story.get("id", "story")}-{story.get("language", "")}'))
    story.setdefault("characters", {})
    scenes = story.get("scenes")
    for scene in scenes if isinstance(scenes, list) else []:
        if not isinstance(scene, dict):
            continue
        scene.setdefault("camera", "static")
        scene.setdefault("mood", "diya_warm")
        scene.setdefault("sfx", [])
        scene.setdefault("overlays", [])
        scene.setdefault("lines", [])
        for line in scene["lines"] if isinstance(scene["lines"], list) else []:
            if not isinstance(line, dict) or not isinstance(line.get("text"), str):
                continue
            caption = line.get("caption")
            if not caption:
                line["caption"], line["highlight"] = split_marks(auto_caption(line["text"]))
            elif isinstance(caption, str) and "*" in caption:
                plain, marks = split_marks(caption)
                line["caption"] = plain
                line["highlight"] = list(dict.fromkeys((line.get("highlight") or []) + marks))
            line.setdefault("highlight", [])
    return story


def scaffold(topic_id: str, language: str | None = None) -> dict:
    """Build a renderable draft story for any catalog topic from its beat sheet."""
    from . import stories
    topic = get_topic(topic_id)
    language = language or topic.language
    if language not in LANGUAGES:
        raise StudioError(f'language must be one of {", ".join(LANGUAGES)}')
    ready = stories.flagship(topic_id, language)
    if ready is not None:
        return finalize(ready)
    scenes = []
    for i, beat in enumerate(topic.beats, start=1):
        line = make_line(beat["speaker"], beat["text"], beat["caption"],
                         voice_fx=beat.get("voice_fx"), pause_after=beat.get("pause_after"))
        scenes.append({"id": f"s{i:02d}", "beat": beat["beat"], "visual": dict(beat["visual"]),
                       "camera": beat["camera"], "mood": beat["mood"],
                       "sfx": list(beat["sfx"]), "overlays": list(beat.get("overlays", [])),
                       "lines": [line]})
    scenes.append({"id": f"s{len(scenes) + 1:02d}", "beat": "sting",
                   "visual": {"preset": "end_card", "cta": topic.cta}, "camera": "slow_push",
                   "mood": "dark_dread", "sfx": ["heavy_hit"], "overlays": [], "lines": [],
                   "hold_s": 2.2})
    story = {
        "schema": SCHEMA, "id": topic.id, "title": topic.title, "language": language,
        "style": topic.style, "fiction_label": FICTION_LABEL,
        "thumbnail_text": topic.thumbnail_text,
        "target_duration_s": topic.recommended_duration_s,
        "characters": {tag: {"look": look, "voice": DEFAULT_VOICE.get(look, "narrator")}
                       for tag, look in topic.cast.items()},
        "scenes": scenes,
        "draft": True,
    }
    if language != topic.language:
        story["needs_translation"] = (
            f"Draft lines are in {topic.language}; rewrite every `text` and `caption` in "
            f"{language} before recording audio.")
    return finalize(story)


# --- Markdown view ---------------------------------------------------------

def to_markdown(story: dict) -> str:
    """Human-editable script. `parse_markdown` reads it back."""
    cast = ", ".join(f'{tag}={info.get("look", "")}/{info.get("voice", "narrator")}'
                     for tag, info in (story.get("characters") or {}).items())
    out = [f'# {story.get("title", "Untitled")}', "",
           f'- id: {story.get("id", "")}',
           f'- language: {story.get("language", "")}',
           f'- style: {story.get("style", "")}',
           f'- duration: {story.get("target_duration_s", 60)}',
           f'- thumbnail: {story.get("thumbnail_text", "")}',
           f"- cast: {cast}",
           f'- fiction: {story.get("fiction_label", FICTION_LABEL)}', ""]
    if story.get("needs_translation"):
        out += [f'> TODO: {story["needs_translation"]}', ""]
    for scene in story.get("scenes", []):
        visual = dict(scene.get("visual") or {})
        preset = visual.pop("preset", "")
        cues = [format_cue(cue) for cue in scene.get("sfx", []) or []]
        head = (f'## {scene["id"]} | {scene.get("beat", "")} | {preset} | '
                f'{scene.get("camera", "static")} | {scene.get("mood", "diya_warm")} | '
                f'sfx: {", ".join(cues) or "-"} | '
                f'overlays: {", ".join(scene.get("overlays", []) or []) or "-"}')
        out.append(head)
        if visual:
            out.append("@visual " + json.dumps(visual, ensure_ascii=False))
        if scene.get("hold_s"):
            out.append(f'@hold {scene["hold_s"]}')
        for line in scene.get("lines", []) or []:
            attrs = ""
            if line.get("voice_fx"):
                attrs += f' fx={line["voice_fx"]}'
            if line.get("pause_after") is not None:
                attrs += f' pause={line["pause_after"]}'
            out.append(f'[{line["speaker"]}{attrs}] {line["text"]}')
            out.append("=> " + add_marks(line.get("caption", ""), line.get("highlight")))
        out.append("")
    return "\n".join(out).rstrip() + "\n"


_LINE_RE = re.compile(r"^\[([A-Za-z][A-Za-z0-9_]*)((?:\s+[A-Za-z_]+=[^\s\]]+)*)\s*\]\s*(.*)$")


def markdown_header(text: str) -> dict:
    """The `- key: value` header fields of a Markdown script (before the first scene)."""
    header: dict = {}
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            break
        if line.startswith("- "):
            key, _, value = line[2:].partition(":")
            header[key.strip().lower()] = value.strip()
    return header


def parse_markdown(text: str, base: dict | None = None) -> dict:
    """Parse the Markdown script format into a story dict.

    `base` supplies fields the Markdown view does not carry (thumbnail spec,
    upload copy), typically the story that was exported. Fields that belong to
    another story or another language are not inherited.
    """
    story: dict = {k: v for k, v in (base or {}).items()
                   if k not in ("scenes", "draft", "needs_translation")}
    story.setdefault("schema", SCHEMA)
    scenes: list[dict] = []
    scene: dict | None = None
    last_line: dict | None = None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith(">"):
            # The translation note travels as a quote; deleting it marks the job done.
            note = line[1:].strip()
            if note.upper().startswith("TODO:"):
                story["needs_translation"] = note[5:].strip()
            continue
        where = f'line {number}' + (f' (scene {scene["id"]})' if scene else "")
        if line.startswith("# "):
            story["title"] = line[2:].strip()
        elif line.startswith("## "):
            parts = [p.strip() for p in line[3:].split("|")]
            scene = {"id": parts[0], "beat": parts[1] if len(parts) > 1 else "",
                     "visual": {"preset": parts[2] if len(parts) > 2 else ""},
                     "camera": "static", "mood": "diya_warm", "sfx": [], "overlays": [],
                     "lines": []}
            positional = []
            for part in parts[3:]:
                key, sep, value = part.partition(":")
                key = key.strip().lower()
                if sep and key in ("sfx", "overlays"):
                    items = [v.strip() for v in value.split(",") if v.strip() not in ("", "-")]
                    scene[key] = items
                elif sep and key in ("camera", "mood", "visual"):
                    positional.append((key, value.strip()))
                elif part:
                    positional.append((None, part))
            order = ["camera", "mood"]
            for key, value in positional:
                if key == "visual":
                    scene["visual"]["preset"] = value
                elif key:
                    scene[key] = value
                elif order:
                    scene[order.pop(0)] = value
            scenes.append(scene)
            last_line = None
        elif line.startswith("- ") and scene is None:
            key, _, value = line[2:].partition(":")
            key, value = key.strip().lower(), value.strip()
            if key == "duration":
                try:
                    story["target_duration_s"] = int(float(value))
                except (ValueError, OverflowError) as exc:
                    raise StudioError(f"{where}: duration must be a number of seconds") from exc
            elif key == "thumbnail":
                story["thumbnail_text"] = value
            elif key == "cast":
                cast = {}
                for item in value.split(","):
                    tag, _, rest = item.strip().partition("=")
                    if tag:
                        look, _, voice = rest.partition("/")
                        cast[tag.strip()] = {"look": look.strip(),
                                             "voice": voice.strip() or "narrator"}
                story["characters"] = cast
            elif key in ("id", "language", "style"):
                story[key] = value
            # `- fiction:` is shown for information only; the label cannot be edited.
        elif line.startswith("@visual") and scene is not None:
            try:
                params = json.loads(line[len("@visual"):].strip())
            except ValueError as exc:
                raise StudioError(f"{where}: bad @visual JSON ({exc})") from exc
            if not isinstance(params, dict):
                raise StudioError(f'{where}: @visual needs a JSON object such as '
                                  f'{{"who": "dadi"}}')
            scene["visual"].update(params)
        elif line.startswith("@hold") and scene is not None:
            try:
                scene["hold_s"] = float(line[len("@hold"):].strip())
            except ValueError as exc:
                raise StudioError(f"{where}: @hold needs a number of seconds") from exc
        elif line.startswith("=>") and last_line is not None:
            last_line["caption"], last_line["highlight"] = split_marks(line[2:].strip())
        else:
            match = _LINE_RE.match(line)
            if match and scene is not None:
                attrs = dict(a.split("=", 1) for a in match.group(2).split())
                unknown = sorted(set(attrs) - {"fx", "pause"})
                if unknown:
                    raise StudioError(f"{where}: unknown line option(s) {', '.join(unknown)}; "
                                      f"use fx= and pause=")
                pause = None
                if "pause" in attrs:
                    try:
                        pause = float(attrs["pause"])
                    except ValueError as exc:
                        raise StudioError(f'{where}: pause=`{attrs["pause"]}` must be a '
                                          f"number of seconds") from exc
                    if not math.isfinite(pause):
                        raise StudioError(f"{where}: pause must be a number of seconds")
                last_line = make_line(match.group(1).upper(), match.group(3).strip(),
                                      voice_fx=attrs.get("fx"), pause_after=pause)
                scene["lines"].append(last_line)
            elif match:
                raise StudioError(f"{where}: a spoken line needs a `## scene` header above it")
            elif scene is not None:
                raise StudioError(f"{where}: cannot read line: {raw!r}")
    story["scenes"] = scenes
    if base:
        # Output name and upload copy belong to one story in one language.
        same_story = story.get("id") == base.get("id")
        if not same_story or story.get("language") != base.get("language"):
            story.pop("slug", None)
            story.pop("upload", None)
        if not same_story:
            story.pop("thumbnail", None)
    return finalize(story)


def voiceover_text(story: dict) -> str:
    """Numbered narration sheet to paste into a TTS tool, one line per clip."""
    lines = story_lines(story)
    out = [f'{story.get("title", "")} ({story.get("language", "")})',
           "One numbered line per audio clip. Record or generate them in this order.",
           "Either export ONE file with all lines read in order, or one file per line named "
           "01.wav, 02.wav and so on.", ""]
    for line in lines:
        note = ""
        if line.get("voice_fx") == "behind_glass":
            note = "  (read softly; the studio adds the behind-glass effect)"
        elif line.get("voice_fx") == "radio":
            note = "  (read flat; the studio adds the radio effect)"
        out.append(f'{line["index"]:02d} [{line["speaker"]}] {line["text"]}{note}')
    out += ["", "Plain text for a single-take read:", ""]
    out.append("\n".join(line["text"] for line in lines))
    return "\n".join(out) + "\n"
