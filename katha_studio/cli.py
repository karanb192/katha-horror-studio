"""Command line interface: `python3 -m katha_studio <subcommand>`."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__, script as script_mod, studio, topics
from .util import StudioError, fmt_time
from .visuals.scenes import PAINTED_MODES, PRESETS


def _add_render_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--fps", type=int, default=30, help="frames per second (default 30)")
    parser.add_argument("--scale", type=float, default=1.0,
                        help="output scale; 1.0 is 1080x1920, 0.5 is a fast 540x960 draft")
    parser.add_argument("--workers", type=int, default=None,
                        help="parallel render processes (default: up to 6, fewer when "
                             "memory is short)")
    parser.add_argument("--assets-dir", default=None,
                        help="folder of painted backgrounds named <scene id>.png or "
                             "<preset>.png; `topics --presets` says what each preset keeps")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="katha_studio",
        description="Zero-cost animated horror shorts studio (original fiction only).")
    parser.add_argument("--version", action="version", version=f"katha_studio {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("topics", help="list the built-in story concepts")
    p.add_argument("--style", choices=list(topics.STYLES) + ["all"], default="all")
    p.add_argument("--json", action="store_true", help="print the catalog as JSON")
    p.add_argument("--presets", action="store_true", help="list visual presets instead")

    p = sub.add_parser("init-story", help="create a project: story.json, script.md, "
                                          "voiceover.txt")
    p.add_argument("--topic", required=True, help="topic id from `topics`")
    p.add_argument("--lang", choices=script_mod.LANGUAGES, default=None,
                   help="script language (default: the topic's own)")
    p.add_argument("--out", required=True, help="project folder to create")
    p.add_argument("--from-script", default=None,
                   help="an edited script.md (or story.json) to validate and adopt")
    p.add_argument("--force", action="store_true", help="replace an existing story.json")

    p = sub.add_parser("analyze-audio", help="ingest the voiceover, measure pauses, write "
                                             "timeline.json")
    p.add_argument("project")
    source = p.add_mutually_exclusive_group()
    source.add_argument("--audio", default=None,
                        help="one WAV/MP3 voiceover, or a folder of numbered clips "
                             "(01.wav ...)")
    source.add_argument("--fallback", action="store_true",
                        help="use the offline placeholder narration (the default with no "
                             "--audio)")
    p.add_argument("--tts", choices=("auto", "formant", "system"), default="auto",
                   help="fallback voice: local TTS if present, else the formant synth")

    p = sub.add_parser("render-stills", help="render scene art and the contact sheet")
    p.add_argument("project")
    p.add_argument("--scale", type=float, default=1.0,
                   help="output scale, 0.2 to 1.5; use the same value for render-video")
    p.add_argument("--assets-dir", default=None,
                   help="folder of painted backgrounds named <scene id>.png or <preset>.png")
    p.add_argument("--force", action="store_true", help="ignore cached scene art")

    p = sub.add_parser("render-video", help="render sample.mp4 or the full video")
    p.add_argument("project")
    p.add_argument("--sample", action="store_true", help="render a 14 to 20 second preview")
    _add_render_options(p)

    p = sub.add_parser("package", help="thumbnail, upload kit and ZIP package")
    p.add_argument("project")

    p = sub.add_parser("run-all", help="run every stage end to end")
    p.add_argument("--topic", default=None, help="topic id (not needed with --resume)")
    p.add_argument("--lang", choices=script_mod.LANGUAGES, default=None)
    p.add_argument("--out", required=True)
    p.add_argument("--audio", default=None)
    p.add_argument("--from-script", default=None)
    existing = p.add_mutually_exclusive_group()
    existing.add_argument("--resume", action="store_true",
                          help="carry on with the story.json already in --out")
    existing.add_argument("--force", action="store_true",
                          help="replace an existing project with a fresh scaffold")
    p.add_argument("--tts", choices=("auto", "formant", "system"), default="auto")
    p.add_argument("--skip-sample", action="store_true")
    _add_render_options(p)
    return parser


def _progress(label: str):
    state = {"last": -1}

    def report(done: int, total: int, *_):
        pct = int(100 * done / max(1, total))
        if pct // 10 != state["last"] // 10 or done == total:
            state["last"] = pct
            print(f"  {label}: {pct}%", file=sys.stderr, flush=True)
    return report


def _cmd_topics(args) -> int:
    if args.presets:
        for name in sorted(PRESETS):
            info = PRESETS[name]
            print(f"{name:<20} {info.summary}")
            if info.params:
                print(f'{"":<20} params: {info.params}')
            print(f'{"":<20} painted background: {info.painted}')
        print()
        for mode, meaning in PAINTED_MODES.items():
            print(f"painted background `{mode}`: {meaning}")
        return 0
    style = None if args.style == "all" else args.style
    if args.json:
        print(json.dumps(topics.catalog(style), ensure_ascii=False, indent=2))
    else:
        print(topics.format_table(style))
    return 0


def _cmd_init(args) -> int:
    result = studio.init_story(args.topic, args.lang, args.out, args.from_script, args.force)
    story = result["story"]
    print(f'Project: {result["project"]}')
    print(f'Story:   {story["title"]} ({story["language"]}), {len(story["scenes"])} scenes, '
          f'{result["lines"]} lines, about {result["estimated_duration_s"]:.0f}s')
    if story.get("draft"):
        print("Status:  DRAFT scaffold. Rewrite the lines, then run init-story again with "
              "--from-script script.md")
    if story.get("needs_translation"):
        print(f'Note:    {story["needs_translation"]}')
    for warning in result["warnings"]:
        print(f"Warning: {warning}")
    print("Files:   story.json, script.md, voiceover.txt")
    return 0


def _cmd_analyze(args) -> int:
    timeline = studio.analyze_audio(args.project, None if args.fallback else args.audio,
                                    args.tts)
    source = timeline["source"]
    detail = ""
    if source["mode"] == "fallback":
        detail = f' ({source["engine"]} placeholder voice)'
    elif source["mode"] == "single":
        detail = (" (line breaks taken from the clearest pauses)"
                  if source.get("alignment") == "pause_count"
                  else " (line breaks placed by pause and expected line length)")
    print(f'Audio:   {source["mode"]}{detail}')
    print(f'Length:  {fmt_time(timeline["duration"])} total, speech '
          f'{fmt_time(timeline["speech"]["start"])} to {fmt_time(timeline["speech"]["end"])}, '
          f'{len(timeline["silences"])} pauses measured')
    for line in timeline["lines"]:
        flag = ("  (estimated: no clear pause)" if line["aligned"] == "interpolated"
                else "  (check: the pauses can be read two ways)" if line.get("check") else "")
        print(f'  {line["index"]:02d} {fmt_time(line["start"])}-{fmt_time(line["end"])} '
              f'[{line["speaker"]}] {line["text"][:52]}{flag}')
    for warning in timeline.get("warnings", []):
        print(f"Warning: {warning}")
    print("Wrote:   timeline.json, audio/voice.wav")
    return 0


def _cmd_stills(args) -> int:
    result = studio.render_stills(args.project, args.scale, args.assets_dir, args.force,
                                  _progress("scenes"))
    print(f'Sheet:   {result["sheet"]} ({result["scenes"]} scenes'
          + ("" if result["timed"] else ", no current timings: run analyze-audio") + ")")
    for note in result["painted"]:
        print(f"Painted: {note}")
    return 0


def _print_video(summary: dict) -> None:
    kind = "Sample" if summary["sample"] else "Video"
    print(f'{kind}:  {summary["path"]}')
    print(f'         {summary["width"]}x{summary["height"]}, {summary["duration"]:.1f}s, '
          f'{summary["fps"]:.0f} fps, {summary["video_codec"]} + {summary["audio_codec"]}')
    mix = summary["mix"]
    print(f'Mix:     {mix["loudness_lufs"]} LUFS, peak {mix["peak_dbfs"]} dBFS, voice '
          f'{mix["voice_over_effects_db"]} dB over effects, {mix["clipped_samples"]} clipped')
    if mix.get("worst_line") is not None:
        print(f'         quietest line against effects: {mix["worst_line"]:02d} at '
              f'{mix["worst_line_voice_over_effects_db"]} dB')
    if mix.get("quiet_lines"):
        print("Warning: line(s) " + ", ".join(f"{i:02d}" for i in mix["quiet_lines"])
              + " are far quieter than the rest even after level matching")
    if mix.get("source_clipped_samples"):
        print(f'Warning: the voice recording is clipped ({mix["source_clipped_samples"]} '
              f"samples); the mix cannot repair that")
    for warning in summary.get("warnings", []):
        print(f"Warning: {warning}")
    for note in summary.get("painted", []):
        print(f"Painted: {note}")


def _cmd_video(args) -> int:
    summary = studio.render_video(args.project, args.sample, args.fps, args.scale,
                                  args.workers, args.assets_dir, _progress("frames"))
    _print_video(summary)
    return 0


def _cmd_package(args) -> int:
    result = studio.package(args.project)
    for key in ("thumbnail", "cover", "upload_kit", "zip"):
        print(f"{key + ':':<12} {result[key]}")
    return 0


def _cmd_run_all(args) -> int:
    result = studio.run_all(
        args.topic, args.lang, args.out, audio=args.audio, fps=args.fps, scale=args.scale,
        workers=args.workers, assets_dir=args.assets_dir, skip_sample=args.skip_sample,
        from_script=args.from_script, tts=args.tts, force=args.force, resume=args.resume,
        log=lambda message: print(f"- {message}", flush=True))
    _print_video(result["video"])
    print(f'Package: {result["package"]["zip"]}')
    return 0


COMMANDS = {"topics": _cmd_topics, "init-story": _cmd_init, "analyze-audio": _cmd_analyze,
            "render-stills": _cmd_stills, "render-video": _cmd_video, "package": _cmd_package,
            "run-all": _cmd_run_all}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args)
    except (StudioError, KeyError) as exc:
        message = exc.args[0] if isinstance(exc, KeyError) and exc.args else str(exc)
        print(f"error: {message}", file=sys.stderr)
        return 2
    except OSError as exc:
        # Unreadable or unwritable paths are the caller's to fix, not a crash.
        print(f"error: {exc.strerror or exc}: {exc.filename or ''}".rstrip(": "),
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
