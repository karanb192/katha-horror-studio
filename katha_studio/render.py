"""Sample preview and full 9:16 video renderer.

Frames are composed in Python and streamed as raw RGB straight into ffmpeg's
stdin, so nothing large ever touches disk. The timeline is split into a few
contiguous segments rendered in parallel worker processes; the H.264 segments
are then joined without re-encoding and muxed with the AAC soundtrack.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from . import mix as mix_mod
from . import script as script_mod
from .audio import SR, load_audio, save_wav
from .util import StudioError, clamp, media_summary, require_tool, run
from .visuals import captions as cap
from .visuals import stills
from .visuals.compose import Compositor, load_scene

SAMPLE_MIN = 14.0
SAMPLE_MAX = 20.0
SAMPLE_TARGET = 16.0
KNOCK_GAP = 0.34
MAX_KBPS_1080 = 5000


def plan_sample(timeline: dict) -> tuple[float, float]:
    """Pick a 14 to 20 second preview window that ends on a scene cut when it can."""
    total = float(timeline["duration"])
    if total <= SAMPLE_MIN:
        return 0.0, total
    ends = [s["end"] for s in timeline["scenes"] if SAMPLE_MIN <= s["end"] <= SAMPLE_MAX]
    if ends:
        return 0.0, min(ends, key=lambda e: abs(e - SAMPLE_TARGET))
    return 0.0, min(total, SAMPLE_TARGET)


def _scene_hits(timeline: dict) -> dict[str, tuple]:
    """Camera-shake impulses per scene, in seconds from the scene start."""
    hits: dict[str, list] = {}
    for cue in timeline.get("sfx_cues", []):
        rel = cue["time"] - cue["scene_start"]
        if cue["name"] == "heavy_hit":
            hits.setdefault(cue["scene"], []).append((rel, 30.0))
        elif cue["name"] == "knock":
            for k in range(int(cue.get("count", 3))):
                hits.setdefault(cue["scene"], []).append((rel + k * KNOCK_GAP, 13.0))
    return {k: tuple(v) for k, v in hits.items()}


def _encode_cmd(out_path: str, size: tuple[int, int], fps: int, crf: int, preset: str,
                threads: int) -> list[str]:
    # Film grain is expensive to encode, so quality is capped at an upload-friendly
    # bitrate (about 5 Mbit/s at 1080x1920, scaled by pixel count).
    kbps = max(900, int(MAX_KBPS_1080 * size[0] * size[1] / (1080 * 1920)))
    return ["ffmpeg", "-y", "-v", "error", "-nostdin", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-", "-an",
            "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
            "-maxrate", f"{kbps}k", "-bufsize", f"{kbps * 2}k", "-pix_fmt", "yuv420p",
            "-g", str(fps * 2), "-threads", str(threads), "-movflags", "+faststart",
            out_path]


def _render_segment(job: dict) -> dict:
    """Worker: render frames [f0, f1) and pipe them to one ffmpeg encoder."""
    story, timeline = job["story"], job["timeline"]
    fps, size = job["fps"], tuple(job["size"])
    comp = Compositor(size)
    scenes = {s["id"]: s for s in story["scenes"]}
    spans = timeline["scenes"]
    cues = cap.caption_cues(script_mod.story_lines(story), timeline["lines"])
    hits = _scene_hits(timeline)
    clip_start, clip_end = job["clip"]
    proc = subprocess.Popen(
        _encode_cmd(job["out"], size, fps, job["crf"], job["preset"], job["threads"]),
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    span_i, loaded_id, assets = 0, None, None
    try:
        for f in range(job["f0"], job["f1"]):
            t = f / fps
            while span_i + 1 < len(spans) and t >= spans[span_i]["end"]:
                span_i += 1
            span = spans[span_i]
            if span["id"] != loaded_id:
                assets = load_scene(Path(job["stills"]) / span["id"])
                loaded_id = span["id"]
            scene = scenes[span["id"]]
            length = max(1e-3, span["end"] - span["start"])
            ts = t - span["start"]
            cue = cap.cue_at(cues, t)
            caption, age = None, 1.0
            if cue is not None:
                caption = cap.caption_image(cue.text, cue.highlights, *size)
                age = t - cue.start
            fade = min(clamp((t - clip_start) / 0.25, 0.0, 1.0),
                       clamp((clip_end - t) / 0.45, 0.0, 1.0))
            frame = comp.frame(
                assets, clamp(ts / length, 0.0, 1.0), ts, camera=scene.get("camera", "static"),
                overlays=tuple(scene.get("overlays", [])), hits=hits.get(span["id"], ()),
                caption=caption, caption_age=age, t_global=t, frame_index=f, fade=fade)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        err = proc.stderr.read().decode("utf-8", "replace")
        if proc.wait() != 0:
            raise StudioError(f"ffmpeg failed while encoding: {err.strip()[-400:]}")
    except BrokenPipeError as exc:
        err = proc.stderr.read().decode("utf-8", "replace")
        proc.wait()
        raise StudioError(f"ffmpeg stopped reading frames: {err.strip()[-400:]}") from exc
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        proc.stderr.close()
    return {"out": job["out"], "frames": job["f1"] - job["f0"]}


def _segments(f0: int, f1: int, workers: int, fps: int) -> list[tuple[int, int]]:
    count = max(1, min(workers, (f1 - f0) // max(1, fps * 2) or 1))
    edges = np.linspace(f0, f1, count + 1).round().astype(int)
    return [(int(a), int(b)) for a, b in zip(edges, edges[1:]) if b > a]


def _clip_audio(mix_path: Path, start: float, end: float, out_path: Path) -> Path:
    audio = load_audio(mix_path, SR)
    a, b = int(start * SR), min(len(audio), int(end * SR))
    part = audio[a:b].copy()
    fade = min(len(part) // 2, int(0.45 * SR))
    if fade > 0:
        part[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32) ** 2
    return save_wav(out_path, part, SR)


def render_video(story: dict, timeline: dict, project_dir, out_path, *, sample: bool = False,
                 fps: int = 30, scale: float = 1.0, workers: int | None = None,
                 assets_dir=None, crf: int = 20, preset: str = "veryfast",
                 progress=None) -> dict:
    """Render `out_path` (H.264 + AAC MP4). Returns an ffprobe summary of the result."""
    require_tool("ffmpeg")
    project_dir, out_path = Path(project_dir), Path(out_path)
    if not 0.2 <= scale <= 1.5:
        raise StudioError("scale must be between 0.2 and 1.5")
    if not 2 <= fps <= 60:
        raise StudioError("fps must be between 2 and 60")
    script_mod.ensure_valid(story)
    stills_dir = project_dir / "stills"
    stills.render_all(story, stills_dir, scale, assets_dir)
    voice_path = project_dir / "audio" / "voice.wav"
    if not voice_path.is_file():
        raise StudioError("audio/voice.wav is missing; run analyze-audio first")
    report = mix_mod.render_mix(project_dir, load_audio(voice_path, SR), timeline, SR)

    start, end = plan_sample(timeline) if sample else (0.0, float(timeline["duration"]))
    f0, f1 = int(round(start * fps)), int(round(end * fps))
    if f1 - f0 < 1:
        raise StudioError("nothing to render: the timeline is empty")
    size = stills.output_size(scale)
    cpu = os.cpu_count() or 2
    workers = max(1, min(workers or min(6, cpu), cpu))
    threads = max(1, cpu // workers)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="katha_render_", dir=str(project_dir)) as tmp:
        tmp_dir = Path(tmp)
        jobs = []
        for i, (a, b) in enumerate(_segments(f0, f1, workers, fps)):
            jobs.append({"story": story, "timeline": timeline, "stills": str(stills_dir),
                         "out": str(tmp_dir / f"seg_{i:03d}.mp4"), "f0": a, "f1": b,
                         "fps": fps, "size": size, "crf": crf, "preset": preset,
                         "threads": threads, "clip": (start, end)})
        done = 0
        if len(jobs) == 1:
            done += _render_segment(jobs[0])["frames"]
            if progress:
                progress(done, f1 - f0)
        else:
            with ProcessPoolExecutor(max_workers=len(jobs)) as pool:
                futures = [pool.submit(_render_segment, job) for job in jobs]
                for future in as_completed(futures):
                    done += future.result()["frames"]
                    if progress:
                        progress(done, f1 - f0)
        listing = tmp_dir / "segments.txt"
        listing.write_text("".join(f"file '{Path(j['out']).name}'\n" for j in jobs),
                           encoding="utf-8")
        audio_path = _clip_audio(project_dir / "audio" / "mix.wav", start, end,
                                 tmp_dir / "audio.wav")
        duration = (f1 - f0) / fps
        run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-f", "concat", "-safe", "0",
             "-i", str(listing), "-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
             "-t", f"{duration:.3f}", "-movflags", "+faststart", str(out_path)])
    summary = media_summary(out_path)
    summary.update(path=str(out_path), sample=sample, start=start, end=end,
                   expected_frames=f1 - f0, mix=report)
    return summary
