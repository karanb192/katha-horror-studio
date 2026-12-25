"""Multi-character script engine: JSON schema, Markdown round trip, validation.

A story is a list of scenes. Each scene has a beat, a visual preset, camera
motion, lighting mood, SFX cues and one or more spoken lines. Each line has a
speaker tag, the spoken text, a short on-screen caption with highlight keywords,
and optionally a voice effect such as `behind_glass`.
"""

from __future__ import annotations

import json
import re

from . import sfx as sfx_mod
from .topics import FICTION_LABEL, STYLES, get_topic
from .util import StudioError, slugify
from .visuals.captions import MAX_CHUNK_CHARS, MAX_CHUNK_WORDS, auto_caption, split_chunks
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

# Original fiction must never be presented as fact.
TRUE_STORY_RE = re.compile(
    r"true\s+stor(y|ies)|based\s+on\s+(a\s+)?(true|real)|real\s+(life\s+)?(story|incident|"
    r"events?)|actual\s+events|sac+h+i\s+(ghatna|kahani|kahaani)|asli\s+(ghatna|kahani)|"
    r"real\s+ghatna|सच्ची\s+(घटना|कहानी)|सत्य\s+(घटना|कथा)|असली\s+(घटना|कहानी)",
    re.IGNORECASE)

WORDS_PER_SECOND = {"hinglish": 2.7, "hindi": 2.7, "english": 2.9}
DEFAULT_VOICE = {"maa": "female_low", "dadi": "elder_female", "amma": "elder_female",
                 "chintu": "child", "papa": "male", "ranger": "female", "nurse": "female",
                 "keeper": "elder_male", "traveller": "male"}


def split_marks(caption: str) -> tuple[str, list[str]]:
    """`EK HI *AAINA* THA` -> (`EK HI AAINA THA`, [`AAINA`])."""
    highlights = [m.strip() for m in re.findall(r"\*([^*]+)\*", caption) if m.strip()]
    plain = re.sub(r"\s+", " ", caption.replace("*", "")).strip()
    return plain, highlights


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
            total += float(line.get("pause_after", 0.4))
        total += float(scene.get("hold_s", 0) or 0)
    return round(total, 1)


def _cue_name(cue) -> str | None:
    if isinstance(cue, str):
        return cue.split("@", 1)[0].strip()
    if isinstance(cue, dict):
        return cue.get("name")
    return None


def normalize_cue(cue) -> dict:
    """`knock@1.2` or a dict -> {name, at, gain_db, count}. `at` may be 'after_line'."""
    if isinstance(cue, dict):
        out = {"name": cue.get("name"), "at": cue.get("at", 0.0),
               "gain_db": float(cue.get("gain_db", 0.0))}
        if "count" in cue:
            out["count"] = int(cue["count"])
        return out
    name, _, at = str(cue).partition("@")
    at = at.strip()
    if at in ("after_line", "after"):
        when: float | str = "after_line"
    else:
        try:
            when = float(at) if at else 0.0
        except ValueError:
            when = 0.0
    return {"name": name.strip(), "at": when, "gain_db": 0.0}


def validate_story(story: dict) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). An empty error list means the story can be rendered."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(story, dict):
        return ["story must be a JSON object"], warnings
    for key in ("id", "title", "language", "style", "scenes"):
        if not story.get(key):
            errors.append(f"missing required field `{key}`")
    if story.get("language") and story["language"] not in LANGUAGES:
        errors.append(f'language must be one of {", ".join(LANGUAGES)}')
    if story.get("style") and story["style"] not in STYLES:
        errors.append(f'style must be one of {", ".join(STYLES)}')
    scenes = story.get("scenes") or []
    if not isinstance(scenes, list) or not scenes:
        errors.append("story needs at least one scene")
        return errors, warnings

    fiction_fields = [("title", story.get("title", "")),
                      ("thumbnail_text", story.get("thumbnail_text", ""))]
    for key, value in (story.get("upload") or {}).items():
        fiction_fields.append((f"upload.{key}", json.dumps(value, ensure_ascii=False)))
    characters = story.get("characters") or {}
    for tag, info in characters.items():
        if not SPEAKER_RE.match(str(tag)):
            errors.append(f"character tag `{tag}` must be UPPER_SNAKE_CASE")
        voice = (info or {}).get("voice") if isinstance(info, dict) else None
        if voice and voice not in VOICES:
            errors.append(f"character `{tag}` voice must be one of {', '.join(VOICES)}")

    seen_ids: set[str] = set()
    beats: list[str] = []
    for n, scene in enumerate(scenes, start=1):
        sid = str(scene.get("id", ""))
        where = f"scene {n} ({sid or 'no id'})"
        if not SCENE_ID_RE.match(sid):
            errors.append(f"{where}: id must be lowercase letters, digits, `-` or `_`")
        elif sid in seen_ids:
            errors.append(f"{where}: duplicate scene id")
        seen_ids.add(sid)
        beat = scene.get("beat")
        beats.append(beat)
        if beat not in BEATS:
            errors.append(f"{where}: beat must be one of {', '.join(BEATS)}")
        visual = scene.get("visual") or {}
        if not isinstance(visual, dict) or visual.get("preset") not in PRESETS:
            errors.append(f"{where}: visual.preset must be one of "
                          f"{', '.join(sorted(PRESETS))}")
        if scene.get("camera", "static") not in CAMERAS:
            errors.append(f"{where}: camera must be one of {', '.join(CAMERAS)}")
        if scene.get("mood", "diya_warm") not in MOODS:
            errors.append(f"{where}: mood must be one of {', '.join(MOODS)}")
        for cue in scene.get("sfx", []) or []:
            if _cue_name(cue) not in SFX_NAMES:
                errors.append(f"{where}: unknown sfx `{cue}`; use {', '.join(SFX_NAMES)}")
        for overlay in scene.get("overlays", []) or []:
            if overlay not in OVERLAYS:
                errors.append(f"{where}: unknown overlay `{overlay}`; use "
                              f"{', '.join(OVERLAYS)}")
        lines = scene.get("lines") or []
        if not lines:
            if n != len(scenes):
                errors.append(f"{where}: only the final scene may be silent")
            elif float(scene.get("hold_s", 0) or 0) <= 0:
                errors.append(f"{where}: a silent final scene needs `hold_s` above 0")
        if len(lines) > 3:
            warnings.append(f"{where}: {len(lines)} lines in one scene; split it so the "
                            f"picture changes more often")
        for k, line in enumerate(lines, start=1):
            lw = f"{where} line {k}"
            speaker = str(line.get("speaker", ""))
            if not SPEAKER_RE.match(speaker):
                errors.append(f"{lw}: speaker tag `{speaker}` must look like [NARRATOR]")
            elif speaker != "NARRATOR" and speaker not in characters:
                warnings.append(f"{lw}: speaker `{speaker}` is not in `characters`; a "
                                f"default voice will be used")
            text = str(line.get("text", "")).strip()
            if not text:
                errors.append(f"{lw}: text is empty")
            fiction_fields.append((lw, text))
            if line.get("voice_fx") and line["voice_fx"] not in VOICE_FX:
                errors.append(f"{lw}: voice_fx must be one of {', '.join(VOICE_FX)}")
            caption = str(line.get("caption", "")).strip()
            fiction_fields.append((f"{lw} caption", caption))
            chunks = split_chunks(caption)
            if not chunks:
                warnings.append(f"{lw}: no caption; one will be generated from the text")
            for chunk in chunks:
                if "*" in chunk:
                    errors.append(f"{lw}: caption still has `*` marks; list keywords in "
                                  f"`highlight`")
                if len(chunk.split()) > MAX_CHUNK_WORDS or len(chunk) > MAX_CHUNK_CHARS:
                    errors.append(f"{lw}: caption chunk `{chunk}` is too long (max "
                                  f"{MAX_CHUNK_WORDS} words, {MAX_CHUNK_CHARS} characters)")
            flat = " ".join(chunks).upper()
            for word in line.get("highlight", []) or []:
                if str(word).upper() not in flat:
                    errors.append(f"{lw}: highlight `{word}` is not in the caption")
            pause = line.get("pause_after")
            if pause is not None and not 0 <= float(pause) <= 5:
                errors.append(f"{lw}: pause_after must be between 0 and 5 seconds")

    if beats and beats[0] != "hook":
        errors.append("the first scene must be the `hook` beat")
    if "twist_1" not in beats or "twist_2" not in beats:
        errors.append("a double-twist story needs both a `twist_1` and a `twist_2` beat")
    elif beats.index("twist_1") > beats.index("twist_2"):
        errors.append("`twist_1` must come before `twist_2`")
    for where, value in fiction_fields:
        if value and TRUE_STORY_RE.search(value):
            errors.append(f"{where}: this is original fiction, so it must not be called a "
                          f"true or real story")
    target = float(story.get("target_duration_s", 0) or 0)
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
    """Fill defaults so downstream stages can rely on every field."""
    story.setdefault("schema", SCHEMA)
    story.setdefault("fiction_label", FICTION_LABEL)
    story.setdefault("slug", slugify(f'{story.get("id", "story")}-{story.get("language", "")}'))
    story.setdefault("characters", {})
    for scene in story.get("scenes", []):
        scene.setdefault("camera", "static")
        scene.setdefault("mood", "diya_warm")
        scene.setdefault("sfx", [])
        scene.setdefault("overlays", [])
        scene.setdefault("lines", [])
        for line in scene["lines"]:
            if not line.get("caption"):
                line["caption"], line["highlight"] = split_marks(auto_caption(line["text"]))
            elif "*" in line["caption"]:
                plain, marks = split_marks(line["caption"])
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
        cues = []
        for cue in scene.get("sfx", []) or []:
            c = normalize_cue(cue)
            cues.append(c["name"] if c["at"] in (0, 0.0) else f'{c["name"]}@{c["at"]}')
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


_LINE_RE = re.compile(r"^\[([A-Za-z][A-Za-z0-9_]*)((?:\s+[a-z_]+=[^\s\]]+)*)\s*\]\s*(.*)$")


def parse_markdown(text: str, base: dict | None = None) -> dict:
    """Parse the Markdown script format into a story dict.

    `base` supplies fields the Markdown view does not carry (thumbnail spec,
    upload copy), typically the story that was exported.
    """
    story: dict = {k: v for k, v in (base or {}).items() if k not in ("scenes", "draft")}
    story.setdefault("schema", SCHEMA)
    scenes: list[dict] = []
    scene: dict | None = None
    last_line: dict | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(">"):
            continue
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
                except ValueError:
                    pass
            elif key == "thumbnail":
                story["thumbnail_text"] = value
            elif key == "fiction":
                story["fiction_label"] = value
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
        elif line.startswith("@visual") and scene is not None:
            try:
                scene["visual"].update(json.loads(line[len("@visual"):].strip()))
            except ValueError as exc:
                raise StudioError(f'scene {scene["id"]}: bad @visual JSON ({exc})') from exc
        elif line.startswith("@hold") and scene is not None:
            try:
                scene["hold_s"] = float(line[len("@hold"):].strip())
            except ValueError as exc:
                raise StudioError(f'scene {scene["id"]}: bad @hold value') from exc
        elif line.startswith("=>") and last_line is not None:
            last_line["caption"], last_line["highlight"] = split_marks(line[2:].strip())
        else:
            match = _LINE_RE.match(line)
            if match and scene is not None:
                attrs = dict(a.split("=", 1) for a in match.group(2).split())
                last_line = make_line(match.group(1).upper(), match.group(3).strip(),
                                      voice_fx=attrs.get("fx"),
                                      pause_after=float(attrs["pause"]) if "pause" in attrs
                                      else None)
                scene["lines"].append(last_line)
            elif scene is not None:
                raise StudioError(f'scene {scene["id"]}: cannot read line: {raw!r}')
    story["scenes"] = scenes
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
