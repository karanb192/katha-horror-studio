"""The eight-stage workflow as plain functions over a project folder.

A project folder holds everything for one story:

    story.json  script.md  voiceover.txt        (stage 2)
    audio/voice.wav  timeline.json              (stage 3)
    audio/mix.wav  mix_report.json              (stage 4)
    stills/  sheet.jpg                          (stage 5)
    sample.mp4  <slug>.mp4                      (stage 6)
    thumbnail.jpg  cover.jpg  upload_kit.txt  <slug>_package.zip   (stage 7)
"""

from __future__ import annotations

from pathlib import Path

from . import audio as audio_mod
from . import package as package_mod
from . import render as render_mod
from . import script as script_mod
from .util import StudioError, media_summary, read_json, write_json
from .visuals import stills


def story_path(project_dir) -> Path:
    return Path(project_dir) / "story.json"


def load_story(project_dir) -> dict:
    path = story_path(project_dir)
    if not path.is_file():
        raise StudioError(f"{path} not found; run init-story first")
    story = script_mod.finalize(read_json(path))
    script_mod.ensure_valid(story)
    return story


def load_timeline(project_dir, story: dict | None = None) -> dict:
    path = Path(project_dir) / "timeline.json"
    if not path.is_file():
        raise StudioError(f"{path} not found; run analyze-audio first")
    timeline = read_json(path)
    if story is not None:
        expected = [(line["scene"], line["text"]) for line in script_mod.story_lines(story)]
        got = [(line["scene"], line["text"]) for line in timeline.get("lines", [])]
        scene_ids = [s["id"] for s in story["scenes"]]
        if expected != got or scene_ids != [s["id"] for s in timeline.get("scenes", [])]:
            raise StudioError("timeline.json does not match story.json (the script changed); "
                              "run analyze-audio again")
    return timeline


def video_path(project_dir, story: dict) -> Path:
    return Path(project_dir) / f'{story["slug"]}.mp4'


def init_story(topic: str, language: str | None, out_dir, from_script=None,
               force: bool = False) -> dict:
    """Stage 2: write story.json, script.md and voiceover.txt for a topic."""
    out_dir = Path(out_dir)
    if story_path(out_dir).exists() and not force and not from_script:
        raise StudioError(f"{story_path(out_dir)} already exists; pass --force to replace it")
    base = script_mod.scaffold(topic, language)
    if from_script:
        text = Path(from_script).read_text(encoding="utf-8")
        story = (script_mod.finalize(read_json(from_script))
                 if str(from_script).lower().endswith(".json")
                 else script_mod.parse_markdown(text, base=base))
        story.pop("draft", None)
    else:
        story = base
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
    story = load_story(project_dir)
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
            "scenes": len(frames), "timed": timeline is not None}


def render_video(project_dir, sample: bool = False, fps: int = 30, scale: float = 1.0,
                 workers: int | None = None, assets_dir=None, progress=None) -> dict:
    """Stage 6: render sample.mp4 (14 to 20 s) or the full video."""
    project_dir = Path(project_dir)
    story = load_story(project_dir)
    timeline = load_timeline(project_dir, story)
    out = project_dir / "sample.mp4" if sample else video_path(project_dir, story)
    return render_mod.render_video(story, timeline, project_dir, out, sample=sample, fps=fps,
                                   scale=scale, workers=workers, assets_dir=assets_dir,
                                   progress=progress)


def package(project_dir) -> dict:
    """Stage 7: thumbnail, cover, upload kit and the ZIP."""
    project_dir = Path(project_dir)
    story = load_story(project_dir)
    video = video_path(project_dir, story)
    if not video.is_file():
        raise StudioError(f"{video.name} not found; run render-video (without --sample) first")
    timeline = load_timeline(project_dir, story)
    report_path = project_dir / "mix_report.json"
    report = read_json(report_path) if report_path.is_file() else None
    thumb, cover = package_mod.render_thumbnail(story, project_dir)
    kit = package_mod.write_upload_kit(story, project_dir, timeline, media_summary(video),
                                       report)
    zip_path = package_mod.build_package(story, project_dir, video, thumb, kit, extra=(cover,))
    return {"thumbnail": str(thumb), "cover": str(cover), "upload_kit": str(kit),
            "zip": str(zip_path), "video": str(video)}


def run_all(topic: str, language: str | None, out_dir, audio=None, fps: int = 30,
            scale: float = 1.0, workers: int | None = None, assets_dir=None,
            skip_sample: bool = False, from_script=None, tts: str = "auto",
            log=lambda message: None) -> dict:
    """Every stage in order, with no approval stops. Use the single stages to iterate."""
    result: dict = {}
    result["init"] = init_story(topic, language, out_dir, from_script=from_script, force=True)
    log(f'script ready: {result["init"]["lines"]} lines')
    timeline = analyze_audio(out_dir, audio=audio, tts=tts)
    result["timeline"] = {"duration": timeline["duration"], "source": timeline["source"]}
    log(f'audio aligned: {timeline["duration"]:.1f}s ({timeline["source"]["mode"]})')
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
