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
from .sfx import KNOCK_GAP
from .util import (StudioError, clamp, file_sha256, media_summary, read_json, require_tool,
                   run, write_json)
from .visuals import captions as cap
from .visuals import stills
from .visuals.compose import Compositor, load_scene

SAMPLE_MIN = 14.0
SAMPLE_MAX = 20.0
SAMPLE_TARGET = 16.0
MAX_KBPS_1080 = 5000
SCALE_RANGE = (0.2, 1.5)
FPS_RANGE = (2, 60)
MANIFEST_NAME = "render_manifest.json"
MANIFEST_SCHEMA = "katha.render/1"


def check_render_options(scale: float = 1.0, fps: int = 30, workers: int | None = None
                         ) -> None:
    """Reject render settings before any stage allocates images for them."""
    if not isinstance(scale, (int, float)) or not SCALE_RANGE[0] <= scale <= SCALE_RANGE[1]:
        raise StudioError(f"scale must be between {SCALE_RANGE[0]} and {SCALE_RANGE[1]}")
    if not isinstance(fps, int) or not FPS_RANGE[0] <= fps <= FPS_RANGE[1]:
        raise StudioError(f"fps must be a whole number between {FPS_RANGE[0]} and "
                          f"{FPS_RANGE[1]}")
    if workers is not None and not 1 <= workers <= 64:
        raise StudioError("workers must be between 1 and 64")


def _available_memory() -> int | None:
    """Bytes of memory a render can count on, or None when the system will not say."""
    try:
        with open("/proc/meminfo", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        return int(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") * 0.5)
    except (AttributeError, OSError, ValueError):
        return None


def default_workers(scale: float = 1.0) -> int:
    """Parallel render processes when the caller did not choose: CPU and memory bound.

    One render process peaks at about 0.72 GB at 1080x1920 and 0.33 GB at half
    scale (measured), so a small machine gets fewer workers instead of swapping.
    """
    workers = min(6, os.cpu_count() or 2)
    memory = _available_memory()
    if memory:
        per_worker = (0.2 + 0.52 * scale * scale) * 2 ** 30
        workers = min(workers, int(memory // per_worker))
    return max(1, workers)


def plan_sample(timeline: dict) -> tuple[float, float]:
    """Pick a 14 to 20 second preview window.

    It ends on a scene cut when one falls inside that window, else at 16 seconds.
    """
    total = float(timeline["duration"])
    if total <= SAMPLE_MIN:
        return 0.0, total
    ends = [s["end"] for s in timeline["scenes"] if SAMPLE_MIN <= s["end"] <= SAMPLE_MAX]
    if ends:
        return 0.0, min(ends, key=lambda e: abs(e - SAMPLE_TARGET))
    return 0.0, min(total, SAMPLE_TARGET)


def _scene_hits(timeline: dict) -> dict[str, tuple]:
    """Camera-shake impulses per scene, in seconds from the scene start.

    Impulses are laid on the global timeline first, so a knock that lands after
    a cut still shakes the scene that is on screen when it sounds.
    """
    impulses: list[tuple[float, float]] = []
    for cue in timeline.get("sfx_cues", []):
        if cue["name"] == "heavy_hit":
            impulses.append((cue["time"], 30.0))
        elif cue["name"] == "knock":
            impulses += [(cue["time"] + k * KNOCK_GAP, 13.0)
                         for k in range(int(cue.get("count", 3)))]
    hits: dict[str, tuple] = {}
    for span in timeline.get("scenes", []):
        inside = tuple((round(t - span["start"], 3), strength) for t, strength in impulses
                       if span["start"] <= t < span["end"])
        if inside:
            hits[span["id"]] = inside
    return hits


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
    check_render_options(scale, fps, workers)
    script_mod.ensure_valid(story)
    voice_path = project_dir / "audio" / "voice.wav"
    timeline_path = project_dir / "timeline.json"
    if not voice_path.is_file():
        raise StudioError("audio/voice.wav is missing; run analyze-audio first")
    # The manifest must describe the inputs this render reads, so they are
    # fingerprinted now and checked again before the result is accepted.
    inputs = _audio_inputs(timeline_path, voice_path)
    if timeline_path.is_file() and read_json(timeline_path) != timeline:
        raise StudioError("timeline.json changed while the render was starting; run "
                          "render-video again")
    stills_dir = project_dir / "stills"
    scene_dirs = stills.render_all(story, stills_dir, scale, assets_dir)
    art = {scene_id: read_json(folder / "meta.json").get("art")
           for scene_id, folder in scene_dirs.items()}
    report = mix_mod.render_mix(project_dir, load_audio(voice_path, SR), timeline, SR)

    start, end = plan_sample(timeline) if sample else (0.0, float(timeline["duration"]))
    f0, f1 = int(round(start * fps)), int(round(end * fps))
    if f1 - f0 < 1:
        raise StudioError("nothing to render: the timeline is empty")
    size = stills.output_size(scale)
    cpu = os.cpu_count() or 2
    workers = max(1, min(workers or default_workers(scale), cpu))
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
        # Mux beside the segments, then move into place: a failed render never
        # leaves a half-written MP4 under the final name.
        muxed = tmp_dir / "muxed.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-f", "concat", "-safe", "0",
             "-i", str(listing), "-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
             "-t", f"{duration:.3f}", "-movflags", "+faststart", str(muxed)])
        if _audio_inputs(timeline_path, voice_path) != inputs:
            raise StudioError("the audio was analysed again while this video was rendering, "
                              "so the result was discarded; run render-video again")
        os.replace(muxed, out_path)
    summary = media_summary(out_path)
    summary.update(path=str(out_path), sample=sample, start=start, end=end,
                   expected_frames=f1 - f0, mix=report)
    record_render(project_dir, "sample" if sample else "full", {
        "file": out_path.name, "sha256": file_sha256(out_path),
        "story": script_mod.render_fingerprint(story), **inputs, "art": art,
        "assets_dir": str(Path(assets_dir).resolve()) if assets_dir else None,
        "fps": fps, "scale": scale, "size": [summary.get("width"), summary.get("height")],
        "duration": summary.get("duration"), "source": timeline.get("source", {}),
        "mix": report})
    return summary


def _audio_inputs(timeline_path: Path, voice_path: Path) -> dict:
    return {"timeline": file_sha256(timeline_path) if timeline_path.is_file() else None,
            "voice": file_sha256(voice_path) if voice_path.is_file() else None}


def read_manifest(project_dir) -> dict:
    path = Path(project_dir) / MANIFEST_NAME
    try:
        manifest = read_json(path)
    except (OSError, ValueError):
        return {}
    return manifest if isinstance(manifest, dict) else {}


def record_render(project_dir, kind: str, entry: dict) -> None:
    """Note which inputs produced an output, so later stages can tell if it is stale."""
    manifest = read_manifest(project_dir)
    outputs = manifest.get("outputs") if isinstance(manifest.get("outputs"), dict) else {}
    outputs[kind] = entry
    write_json(Path(project_dir) / MANIFEST_NAME,
               {"schema": MANIFEST_SCHEMA, "outputs": outputs})


def stale_reasons(project_dir, story: dict, video_path, kind: str = "full") -> list[str]:
    """Why the rendered video no longer matches the project; empty when it is current."""
    project_dir, video_path = Path(project_dir), Path(video_path)
    entry = (read_manifest(project_dir).get("outputs") or {}).get(kind)
    if not isinstance(entry, dict) or entry.get("file") != video_path.name:
        return [f"there is no record of a finished render for {video_path.name}"]
    reasons = []
    if entry.get("sha256") != file_sha256(video_path):
        reasons.append(f"{video_path.name} is not the file the last render wrote")
    if entry.get("story") != script_mod.render_fingerprint(story):
        reasons.append("the script or scene visuals changed after it was rendered")
    now = _audio_inputs(project_dir / "timeline.json", project_dir / "audio" / "voice.wav")
    if now["timeline"] is None or entry.get("timeline") != now["timeline"]:
        reasons.append("the audio timeline changed after it was rendered")
    if now["voice"] is None or entry.get("voice") != now["voice"]:
        reasons.append("the voice track changed after it was rendered")
    recorded = entry.get("art") or {}
    repainted, redrawn = [], []
    for scene in story["scenes"]:
        art = recorded.get(scene["id"])
        # A painted background edited, added or removed since the render.
        if art != stills.art_key(story, scene, entry.get("assets_dir")):
            repainted.append(scene["id"])
            continue
        try:
            shown = read_json(project_dir / "stills" / scene["id"] / "meta.json").get("art")
        except (OSError, ValueError):
            continue
        if shown != art:
            redrawn.append(scene["id"])
    if repainted:
        reasons.append(f"painted backgrounds or fonts changed after it was rendered "
                       f"({', '.join(repainted)})")
    if redrawn:
        reasons.append(f"scene art was re-rendered with different pictures "
                       f"({', '.join(redrawn)})")
    return reasons
