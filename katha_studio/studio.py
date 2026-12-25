"""The eight-stage workflow as plain functions over a project folder.

A project folder holds everything for one story:

    story.json  script.md  voiceover.txt        (stage 2)
    audio/voice.wav  timeline.json              (stage 3)
    audio/mix.wav  mix_report.json              (stage 4)
    stills/  sheet.jpg                          (stage 5)
    sample.mp4  <slug>.mp4  render_manifest.json    (stage 6)
    thumbnail.jpg  cover.jpg  upload_kit.txt  <slug>_package.zip   (stage 7)

Each stage checks that what it reads still matches the script: `timeline.json`
carries a fingerprint of the story's audio-relevant fields, and
`render_manifest.json` records which script, timeline, voice track and scene
art produced each MP4. Packaging refuses a video that is out of date.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import audio as audio_mod
from . import fonts
from . import package as package_mod
from . import render as render_mod
from . import script as script_mod
from .util import StudioError, media_summary, read_json, read_user_json, write_json
from .visuals import stills


def story_path(project_dir) -> Path:
    return Path(project_dir) / "story.json"


def load_story(project_dir) -> dict:
    path = story_path(project_dir)
    if not path.is_file():
        raise StudioError(f"{path} not found; run init-story first")
    story = script_mod.finalize(read_user_json(path))
    script_mod.ensure_valid(story)
    return story


def timeline_problem(timeline: dict, story: dict) -> str | None:
    """Why a timeline cannot be used with this story, or None when it is current."""
    got = timeline.get("inputs") if isinstance(timeline, dict) else None
    if not isinstance(got, dict) or timeline.get("schema") != audio_mod.TIMELINE_SCHEMA:
        return "it was written by an older version of the studio"
    want = script_mod.audio_fingerprint(story)
    if got == want:
        return None
    before = got.get("scenes") if isinstance(got.get("scenes"), dict) else {}
    changed = [sid for sid, digest in want["scenes"].items() if before.get(sid) != digest]
    changed += [sid for sid in before if sid not in want["scenes"]]
    if changed:
        return (f"scene(s) {', '.join(changed)} changed since the audio was analysed (text, "
                f"speaker, voice effect, pause, hold or sound cues)")
    return "the scene order, language or cast voices changed since the audio was analysed"


def load_timeline(project_dir, story: dict | None = None) -> dict:
    path = Path(project_dir) / "timeline.json"
    if not path.is_file():
        raise StudioError(f"{path} not found; run analyze-audio first")
    timeline = read_user_json(path)
    if story is not None:
        problem = timeline_problem(timeline, story)
        if problem:
            raise StudioError(f"timeline.json does not match story.json: {problem}. Run "
                              f"analyze-audio again (with the same --audio if you used one).")
    return timeline


def video_path(project_dir, story: dict) -> Path:
    project_dir = Path(project_dir)
    path = project_dir / f"{script_mod.safe_slug(story)}.mp4"
    if path.resolve().parent != project_dir.resolve():
        raise StudioError(f"{path.name} would be written outside the project folder")
    return path


def _require_fonts(story: dict) -> None:
    """Stop before drawing Devanagari text that this machine would render as boxes."""
    if any(fonts.has_devanagari(text) for text in script_mod.rendered_text(story)):
        problem = fonts.devanagari_problem()
        if problem:
            raise StudioError(problem)


def _edit_base(topic: str, language: str | None, out_dir: Path, header: dict) -> dict:
    """The story an edited script.md is layered on: this project's own, else the catalog's."""
    current = story_path(out_dir)
    if current.is_file():
        try:
            existing = read_json(current)
        except (OSError, ValueError):
            existing = None
        if (isinstance(existing, dict)
                and header.get("id", existing.get("id")) == existing.get("id")
                and (language or existing.get("language")) == existing.get("language")):
            return existing
    return script_mod.scaffold(topic, language)


def _adopt_script(topic: str, language: str | None, out_dir: Path, from_script) -> dict:
    path = Path(from_script)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise StudioError(f"cannot read script {path}: {exc.strerror or exc}") from exc
    except UnicodeDecodeError as exc:
        raise StudioError(f"{path} is not UTF-8 text") from exc
    if path.suffix.lower() == ".json":
        try:
            story = script_mod.finalize(json.loads(text))
        except ValueError as exc:
            raise StudioError(f"{path} is not valid JSON ({exc})") from exc
    else:
        header = script_mod.markdown_header(text)
        declared = header.get("language") or None
        if language and declared and declared != language:
            raise StudioError(f"{path.name} says `language: {declared}` but --lang is "
                              f"{language}; make them agree")
        base = _edit_base(topic, declared or language, out_dir, header)
        story = script_mod.parse_markdown(text, base=base)
    if isinstance(story, dict):
        story.pop("draft", None)
    return story


def init_story(topic: str, language: str | None, out_dir, from_script=None,
               force: bool = False) -> dict:
    """Stage 2: write story.json, script.md and voiceover.txt for a topic."""
    out_dir = Path(out_dir)
    if story_path(out_dir).exists() and not force and not from_script:
        raise StudioError(f"{story_path(out_dir)} already exists; pass --force to replace it")
    story = (_adopt_script(topic, language, out_dir, from_script) if from_script
             else script_mod.scaffold(topic, language))
    warnings = script_mod.ensure_valid(story)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(story_path(out_dir), story)
    (out_dir / "script.md").write_text(script_mod.to_markdown(story), encoding="utf-8")
    (out_dir / "voiceover.txt").write_text(script_mod.voiceover_text(story), encoding="utf-8")
    return {"story": story, "warnings": warnings, "project": str(out_dir),
            "lines": len(script_mod.story_lines(story)),
            "estimated_duration_s": script_mod.estimate_duration(story)}


def analyze_audio(project_dir, audio=None, tts: str = "auto") -> dict:
    """Stage 3: ingest audio (or synthesize the fallback) and write timeline.json."""
    story = load_story(project_dir)
    return audio_mod.analyze(story, project_dir, audio=audio, tts=tts)


def render_stills(project_dir, scale: float = 1.0, assets_dir=None,
                  force: bool = False, progress=None) -> dict:
    """Stage 5: render scene art, keyframes and the QA contact sheet."""
    project_dir = Path(project_dir)
    render_mod.check_render_options(scale)
    story = load_story(project_dir)
    _require_fonts(story)
    timeline = None
    if (project_dir / "timeline.json").is_file():
        try:
            timeline = load_timeline(project_dir, story)
        except StudioError:
            timeline = None
    stills_dir = project_dir / "stills"
    stills.render_all(story, stills_dir, scale, assets_dir, force, progress)
    frames = stills.render_keyframes(story, stills_dir, scale, timeline)
    sheet = stills.contact_sheet(story, frames, project_dir / "sheet.jpg", timeline)
    return {"sheet": str(sheet), "keyframes": [str(p) for _, p in frames],
            "scenes": len(frames), "timed": timeline is not None,
            "painted": stills.painted_notes(story, assets_dir)}


def render_video(project_dir, sample: bool = False, fps: int = 30, scale: float = 1.0,
                 workers: int | None = None, assets_dir=None, progress=None) -> dict:
    """Stage 6: render sample.mp4 (14 to 20 s) or the full video."""
    project_dir = Path(project_dir)
    render_mod.check_render_options(scale, fps, workers)
    story = load_story(project_dir)
    _require_fonts(story)
    timeline = load_timeline(project_dir, story)
    out = project_dir / "sample.mp4" if sample else video_path(project_dir, story)
    summary = render_mod.render_video(story, timeline, project_dir, out, sample=sample,
                                      fps=fps, scale=scale, workers=workers,
                                      assets_dir=assets_dir, progress=progress)
    summary["warnings"] = list(timeline.get("warnings", []))
    summary["painted"] = stills.painted_notes(story, assets_dir)
    return summary


def package(project_dir) -> dict:
    """Stage 7: thumbnail, cover, upload kit and the ZIP, for the current full render only."""
    project_dir = Path(project_dir)
    story = load_story(project_dir)
    video = video_path(project_dir, story)
    if not video.is_file():
        raise StudioError(f"{video.name} not found; run render-video (without --sample) first")
    timeline = load_timeline(project_dir, story)
    reasons = render_mod.stale_reasons(project_dir, story, video)
    if reasons:
        raise StudioError(f"{video.name} is out of date: {'; '.join(reasons)}. Run "
                          f"render-video (without --sample) again, then package.")
    _require_fonts(story)
    rendered = render_mod.read_manifest(project_dir)["outputs"]["full"]
    thumb, cover = package_mod.render_thumbnail(story, project_dir)
    kit = package_mod.write_upload_kit(story, project_dir, timeline, media_summary(video),
                                       rendered.get("mix"))
    zip_path = package_mod.build_package(story, project_dir, video, thumb, kit, extra=(cover,))
    return {"thumbnail": str(thumb), "cover": str(cover), "upload_kit": str(kit),
            "zip": str(zip_path), "video": str(video)}


def _run_all_audio(out_dir, audio, tts: str, replacing: bool) -> tuple[dict, bool]:
    """Stage 3 inside run-all. Returns (timeline, reused).

    A timeline that still fits the script is kept, so a real voiceover is never
    swapped for the placeholder behind the creator's back. `replacing` is the
    `--force` case: the old project was given up on purpose, audio included.
    """
    if audio is None and not replacing and (Path(out_dir) / "timeline.json").is_file():
        timeline = load_timeline(out_dir)
        problem = timeline_problem(timeline, load_story(out_dir))
        if problem is None:
            return timeline, True
        if (timeline.get("source") or {}).get("mode") in ("single", "clips"):
            raise StudioError(f"the voiceover in this project no longer fits the script: "
                              f"{problem}. Pass --audio again so it can be re-aligned.")
    return analyze_audio(out_dir, audio=audio, tts=tts), False


def run_all(topic: str | None, language: str | None, out_dir, audio=None, fps: int = 30,
            scale: float = 1.0, workers: int | None = None, assets_dir=None,
            skip_sample: bool = False, from_script=None, tts: str = "auto",
            force: bool = False, resume: bool = False,
            log=lambda message: None) -> dict:
    """Every stage in order, with no approval stops. Use the single stages to iterate.

    An existing project is never overwritten by accident: `resume` carries on
    with its story.json, `from_script` adopts an edited script, and only
    `force` replaces it with a fresh scaffold.
    """
    render_mod.check_render_options(scale, fps, workers)
    result: dict = {}
    if resume:
        if from_script or force or topic or language:
            raise StudioError("--resume uses the project's own story.json; drop --topic, "
                              "--lang, --from-script and --force")
        story = load_story(out_dir)
        result["init"] = {"story": story, "warnings": [], "project": str(out_dir),
                          "lines": len(script_mod.story_lines(story)), "resumed": True}
        log(f'resumed: {result["init"]["lines"]} lines from the existing story.json')
    else:
        if not topic:
            raise StudioError("run-all needs --topic, or --resume for an existing project")
        if story_path(out_dir).exists() and not force and not from_script:
            raise StudioError(
                f"{story_path(out_dir)} already exists. Pass --resume to carry on with that "
                f"script, --from-script FILE to adopt an edited one, or --force to replace "
                f"it with a fresh scaffold.")
        result["init"] = init_story(topic, language, out_dir, from_script=from_script,
                                    force=force)
        log(f'script ready: {result["init"]["lines"]} lines')
    timeline, reused = _run_all_audio(out_dir, audio, tts, replacing=force)
    result["timeline"] = {"duration": timeline["duration"], "source": timeline["source"],
                          "reused": reused}
    log(f'audio {"kept" if reused else "aligned"}: {timeline["duration"]:.1f}s '
        f'({timeline["source"]["mode"]})')
    result["stills"] = render_stills(out_dir, scale=scale, assets_dir=assets_dir)
    log(f'contact sheet: {result["stills"]["sheet"]}')
    if not skip_sample:
        result["sample"] = render_video(out_dir, sample=True, fps=fps, scale=scale,
                                        workers=workers, assets_dir=assets_dir)
        log(f'sample: {result["sample"]["path"]} ({result["sample"]["duration"]:.1f}s)')
    result["video"] = render_video(out_dir, sample=False, fps=fps, scale=scale,
                                   workers=workers, assets_dir=assets_dir)
    log(f'video: {result["video"]["path"]} ({result["video"]["duration"]:.1f}s)')
    result["package"] = package(out_dir)
    log(f'package: {result["package"]["zip"]}')
    return result
