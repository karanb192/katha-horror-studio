"""Small shared helpers: JSON io, slugs, easing, ffmpeg/ffprobe wrappers."""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
from pathlib import Path


class StudioError(Exception):
    """A user-facing error (bad input, missing tool, invalid script)."""


def read_json(path) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def read_user_json(path) -> dict:
    """Read a JSON file a person may have edited; problems become a StudioError."""
    try:
        return read_json(path)
    except OSError as exc:
        raise StudioError(f"cannot read {path}: {exc.strerror or exc}") from exc
    except ValueError as exc:
        raise StudioError(f"{path} is not valid JSON ({exc})") from exc


def file_sha256(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path, data) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    tmp.replace(path)
    return path


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "story"


def open_image(path, mode: str | None = None):
    """Load an image fully and close the file, optionally converting its mode."""
    from PIL import Image
    with Image.open(path) as handle:
        image = handle.convert(mode) if mode else handle.copy()
        image.format = handle.format
    return image


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else hi if x > hi else x


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ease_out(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return 1.0 - (1.0 - t) ** 3


def ease_in_out(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return 0.5 - 0.5 * math.cos(math.pi * t)


def fmt_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def require_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise StudioError(f"`{name}` was not found on PATH; install ffmpeg to continue")
    return path


def run(cmd: list[str], *, input_bytes: bytes | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        tail = proc.stderr.decode("utf-8", "replace").strip().splitlines()[-12:]
        raise StudioError(f"command failed ({cmd[0]}):\n" + "\n".join(tail))
    return proc


def ffprobe(path) -> dict:
    """Return ffprobe's format and stream info for a media file."""
    require_tool("ffprobe")
    proc = run([
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ])
    return json.loads(proc.stdout.decode("utf-8"))


def media_summary(path) -> dict:
    """Flatten ffprobe output to the fields the studio checks."""
    info = ffprobe(path)
    out: dict = {"duration": float(info.get("format", {}).get("duration", 0.0))}
    for stream in info.get("streams", []):
        if stream.get("codec_type") == "video" and "video_codec" not in out:
            num, _, den = stream.get("avg_frame_rate", "0/1").partition("/")
            fps = float(num) / float(den or 1) if float(den or 1) else 0.0
            out.update(
                video_codec=stream.get("codec_name"),
                width=int(stream.get("width", 0)),
                height=int(stream.get("height", 0)),
                fps=fps,
                pix_fmt=stream.get("pix_fmt"),
                frames=int(stream.get("nb_frames", 0) or 0),
            )
        elif stream.get("codec_type") == "audio" and "audio_codec" not in out:
            out.update(
                audio_codec=stream.get("codec_name"),
                sample_rate=int(stream.get("sample_rate", 0)),
                channels=int(stream.get("channels", 0)),
            )
    return out
