#!/usr/bin/env python3
"""Verify every artifact of a rendered project with ffprobe and PIL.

Usage: python3 scripts/verify_demo.py <project dir> [--scale 1.0] [--fps 30]
Exits non-zero on the first failed check.
"""

from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from katha_studio import script  # noqa: E402
from katha_studio.util import media_summary, read_json  # noqa: E402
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

    mix = read_json(project / "mix_report.json")
    check(mix["clipped_samples"] == 0 and mix["peak"] <= 0.8901, "mix has headroom",
          f'peak {mix["peak_dbfs"]} dBFS')
    check(mix["voice_over_effects_db"] >= 6.0, "voice sits above effects",
          f'{mix["voice_over_effects_db"]} dB')
    check(-18.5 <= mix["loudness_lufs"] <= -11.5, "loudness is in range",
          f'{mix["loudness_lufs"]} LUFS')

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
    check(script.TRUE_STORY_RE.search(body) is None, "upload kit makes no true-story claim")

    zip_path = project / f"{slug}_package.zip"
    try:
        with zipfile.ZipFile(zip_path) as zf:
            names = set(zf.namelist())
            check(zf.testzip() is None, f"{zip_path.name} is intact")
            for member in (f"{slug}.mp4", "thumbnail.jpg", "upload_kit.txt"):
                check(member in names, f"zip contains {member}")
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
