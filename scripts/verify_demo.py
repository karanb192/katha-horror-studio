#!/usr/bin/env python3
"""Verify every artifact of a rendered project with ffprobe, ffmpeg and PIL.

Audio levels are measured on the AAC stream decoded from the delivered MP4, not
read back from the studio's own report.

Usage: python3 scripts/verify_demo.py <project dir> [--scale 1.0] [--fps 30]
Runs every check, then exits non-zero if any failed.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from katha_studio import audio, mix, render, script, studio  # noqa: E402
from katha_studio.util import StudioError, file_sha256, media_summary, read_json  # noqa: E402
from katha_studio.visuals.stills import output_size  # noqa: E402

failures: list[str] = []


def check(ok: bool, label: str, detail: str = "") -> None:
    print(f'  [{"ok" if ok else "FAIL"}] {label}{(": " + detail) if detail else ""}')
    if not ok:
        failures.append(label)


def check_video(path: Path, size: tuple[int, int], fps: int, lo: float, hi: float) -> dict:
    info = media_summary(path)
    check(info.get("video_codec") == "h264", f"{path.name} video codec",
          str(info.get("video_codec")))
    check(info.get("audio_codec") == "aac", f"{path.name} audio codec",
          str(info.get("audio_codec")))
    check((info.get("width"), info.get("height")) == size, f"{path.name} frame size",
          f'{info.get("width")}x{info.get("height")}')
    check(abs(info["width"] / info["height"] - 9 / 16) < 0.002, f"{path.name} is 9:16")
    check(abs(info.get("fps", 0) - fps) < 0.01, f"{path.name} frame rate",
          f'{info.get("fps"):.2f} fps')
    check(lo <= info["duration"] <= hi, f"{path.name} duration", f'{info["duration"]:.2f}s')
    check(info.get("pix_fmt") == "yuv420p", f"{path.name} pixel format",
          str(info.get("pix_fmt")))
    return info


def check_delivered_audio(path: Path, report: dict) -> None:
    """Decode the AAC a viewer gets and measure it independently of the mix report."""
    decoded = audio.load_audio(path)
    peak = float(np.max(np.abs(decoded)))
    check(peak < 0.999, f"{path.name} decoded audio does not clip",
          f"peak {20 * np.log10(peak + 1e-9):.2f} dBFS")
    lufs = mix.loudness(decoded)
    check(-18.5 <= lufs <= -11.5, f"{path.name} decoded loudness is in range",
          f"{lufs:.2f} LUFS")
    if path.name != "sample.mp4":
        check(abs(lufs - report["loudness_lufs"]) <= 1.0,
              f"{path.name} decoded loudness matches the mix report",
              f'{lufs:.2f} vs {report["loudness_lufs"]} LUFS')


def check_image(path: Path, size: tuple[int, int] | None, fmt: str = "JPEG") -> None:
    try:
        with Image.open(path) as img:
            img.load()
            ok = img.format == fmt and (size is None or img.size == size)
            lo, hi = img.convert("L").getextrema()
            check(ok, f"{path.name} is {fmt}", f"{img.size[0]}x{img.size[1]}")
            check(hi - lo > 60, f"{path.name} has real picture content")
    except OSError as exc:
        check(False, f"{path.name} opens", str(exc))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args()
    project = Path(args.project)
    story = read_json(project / "story.json")
    timeline = read_json(project / "timeline.json")
    slug = story["slug"]
    size = output_size(args.scale)

    errors, _ = script.validate_story(story)
    check(not errors, "story.json passes validation", "; ".join(errors))
    problem = studio.timeline_problem(timeline, story)
    check(problem is None, "timeline.json matches the script", problem or "")
    try:
        audio.check_timeline(timeline)
        check(True, "lines and scenes are ordered and contiguous")
    except StudioError as exc:
        check(False, "lines and scenes are ordered and contiguous", str(exc))
    check(not timeline.get("warnings"), "audio analysis raised no warnings",
          "; ".join(timeline.get("warnings", [])))
    for name in ("script.md", "voiceover.txt", "timeline.json", "mix_report.json",
                 "audio/voice.wav", "audio/mix.wav"):
        check((project / name).is_file(), f"{name} exists")
    check(len(timeline["lines"]) == len(script.story_lines(story)),
          "timeline has every script line")
    check(len(timeline["silences"]) > 0, "pauses were measured",
          f'{len(timeline["silences"])} silences')

    total = timeline["duration"]
    full = check_video(project / f"{slug}.mp4", size, args.fps, total - 0.3, total + 0.3)
    check_video(project / "sample.mp4", size, args.fps, 14.0, 20.1)
    expected = round(total * args.fps)
    check(abs(full.get("frames", 0) - expected) <= 1, "full video frame count",
          f'{full.get("frames")} of {expected}')

    stale = render.stale_reasons(project, story, project / f"{slug}.mp4")
    check(not stale, "full video was rendered from the current script and audio",
          "; ".join(stale))

    report = read_json(project / "mix_report.json")
    check(report["clipped_samples"] == 0 and report["peak"] <= 0.8901, "mix has headroom",
          f'peak {report["peak_dbfs"]} dBFS')
    check(report["source_clipped_samples"] == 0, "voice track was not clipped upstream")
    check(report["voice_over_effects_db"] >= 6.0, "voice sits above effects",
          f'{report["voice_over_effects_db"]} dB')
    check(report["worst_line_voice_over_effects_db"] >= 3.0 and not report["quiet_lines"],
          "every line sits above the effects",
          f'line {report["worst_line"]:02d} at {report["worst_line_voice_over_effects_db"]} dB')
    check(-18.5 <= report["loudness_lufs"] <= -11.5, "loudness is in range",
          f'{report["loudness_lufs"]} LUFS')
    check_delivered_audio(project / f"{slug}.mp4", report)
    check_delivered_audio(project / "sample.mp4", report)

    check_image(project / "sheet.jpg", None)
    keyframes = sorted((project / "stills" / "keyframes").glob("*.jpg"))
    check(len(keyframes) == len(story["scenes"]), "one keyframe per scene",
          f"{len(keyframes)} keyframes")
    check_image(project / "thumbnail.jpg", (1280, 720))
    check_image(project / "cover.jpg", (1080, 1920))

    kit = (project / "upload_kit.txt").read_text(encoding="utf-8")
    for heading in ("TITLE OPTIONS", "DESCRIPTION", "HASHTAGS", "PINNED COMMENT",
                    "PRE-UPLOAD CHECKLIST"):
        check(heading in kit, f"upload kit has {heading.lower()}")
    body = kit.split("PRE-UPLOAD CHECKLIST")[0]
    check(not any(script.claims_true(line) for line in body.splitlines()),
          "upload kit makes no true-story claim")
    check("Label: Original fiction" in kit, "upload kit carries the fiction label")
    draft = size != (1080, 1920) or args.fps < 24
    check(("DRAFT RENDER" in kit) == draft, "upload kit marks a draft render as a draft"
          if draft else "upload kit does not call the final render a draft")
    placeholder = timeline["source"]["mode"] == "fallback"
    check(("PLACEHOLDER NARRATION" in kit) == placeholder,
          "upload kit warns about the placeholder voice" if placeholder
          else "upload kit has no placeholder warning")

    zip_path = project / f"{slug}_package.zip"
    try:
        with zipfile.ZipFile(zip_path) as zf:
            names = set(zf.namelist())
            check(zf.testzip() is None, f"{zip_path.name} is intact")
            for member in (f"{slug}.mp4", "thumbnail.jpg", "upload_kit.txt"):
                check(member in names, f"zip contains {member}")
                if member in names:
                    packed = hashlib.sha256(zf.read(member)).hexdigest()
                    check(packed == file_sha256(project / member),
                          f"zip copy of {member} is identical to the file")
    except (OSError, zipfile.BadZipFile) as exc:
        check(False, f"{zip_path.name} opens", str(exc))

    print()
    if failures:
        print(f"{len(failures)} check(s) failed: " + "; ".join(failures))
        return 1
    print(f"All checks passed. Package: {zip_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
