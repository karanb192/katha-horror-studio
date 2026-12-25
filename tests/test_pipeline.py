"""End-to-end tests: render real MP4s, verify them with ffprobe, package them."""

import contextlib
import copy
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

from katha_studio import audio, cli, mix, package, render, script, studio
from katha_studio.audio import SR
from katha_studio.util import (StudioError, file_sha256, media_summary, open_image, read_json,
                               write_json)

from helpers import short_story, tone

ROOT = Path(__file__).resolve().parents[1]


def pixels(path) -> np.ndarray:
    return np.asarray(open_image(path, "RGB"), np.int32)


def count_colour(a: np.ndarray, rgb, tol: int = 40) -> int:
    return int((np.abs(a - np.asarray(rgb)).max(axis=2) < tol).sum())


class PipelineTests(unittest.TestCase):
    """One short story rendered once, then checked from several angles."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="katha_test_e2e_"))
        cls.project = cls.tmp / "project"
        cls.project.mkdir()
        cls.story = short_story()
        write_json(studio.story_path(cls.project), cls.story)
        cls.timeline = studio.analyze_audio(cls.project, tts="formant")
        cls.stills = studio.render_stills(cls.project, scale=0.25)
        cls.video = studio.render_video(cls.project, fps=12, scale=0.25, workers=2)
        cls.packaged = studio.package(cls.project)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_video_is_h264_aac_vertical_and_matches_the_timeline(self):
        info = media_summary(self.video["path"])
        self.assertEqual(info["video_codec"], "h264")
        self.assertEqual(info["audio_codec"], "aac")
        self.assertEqual(info["pix_fmt"], "yuv420p")
        self.assertEqual((info["width"], info["height"]), (270, 480))
        self.assertAlmostEqual(info["width"] / info["height"], 9 / 16, places=3)
        self.assertAlmostEqual(info["fps"], 12.0, places=2)
        self.assertEqual(info["sample_rate"], 44100)
        self.assertAlmostEqual(info["duration"], self.timeline["duration"], delta=0.2)
        self.assertEqual(info["frames"], round(self.timeline["duration"] * 12))
        self.assertEqual(self.video["expected_frames"], info["frames"])
        self.assertEqual(Path(self.video["path"]).name, "test-kahani-hinglish.mp4")

    def test_frames_show_the_scenes_with_burned_in_captions(self):
        line = self.timeline["lines"][0]
        at = (line["start"] + line["end"]) / 2 + 0.2
        frame = self.tmp / "frame.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.2f}", "-i",
                        self.video["path"], "-frames:v", "1", str(frame)], check=True)
        a = pixels(frame)
        self.assertEqual(a.shape[:2], (480, 270))
        zone = a[int(480 * 0.58):int(480 * 0.80)]
        self.assertGreater(count_colour(zone, (255, 255, 255), 45), 150)
        self.assertGreater(count_colour(zone, (255, 214, 10), 70), 60)
        self.assertEqual(count_colour(a[:int(480 * 0.5)], (255, 214, 10), 30), 0)
        self.assertGreater(a.std(), 20)

    def test_mix_report_shows_safe_levels(self):
        report = read_json(self.project / "mix_report.json")
        self.assertEqual(report["clipped_samples"], 0)
        self.assertLessEqual(report["peak"], 0.8901)
        self.assertGreaterEqual(report["voice_over_effects_db"], 6.0)
        self.assertEqual(self.video["mix"]["peak"], report["peak"])

    def test_rendering_leaves_no_large_temp_files(self):
        self.assertEqual(list(self.project.glob("katha_render_*")), [])
        files = [p for p in self.project.rglob("*") if p.is_file()]
        self.assertLess(max(p.stat().st_size for p in files), 30_000_000)

    def test_contact_sheet_is_timed(self):
        self.assertTrue(self.stills["timed"])
        self.assertEqual(self.stills["scenes"], 4)
        sheet = open_image(self.stills["sheet"])
        self.assertEqual(sheet.format, "JPEG")
        self.assertEqual(Path(self.stills["sheet"]).name, "sheet.jpg")

    def test_thumbnail_and_cover(self):
        thumb = open_image(self.packaged["thumbnail"])
        cover = open_image(self.packaged["cover"])
        self.assertEqual(thumb.size, (1280, 720))
        self.assertEqual(cover.size, (1080, 1920))
        self.assertEqual(thumb.format, "JPEG")
        self.assertEqual(Path(self.packaged["thumbnail"]).name, "thumbnail.jpg")
        for image in (thumb, cover):
            a = np.asarray(image.convert("RGB"), np.int32)
            self.assertGreater(count_colour(a, package.BADGE_RED, 36), 3000, "red badge")
            self.assertGreater(count_colour(a, (255, 214, 10), 40), 2500, "yellow hook text")
            self.assertGreater(count_colour(a, (255, 255, 255), 14), 2500, "white hook text")
        a = np.asarray(thumb.convert("RGB"), np.int32)
        self.assertGreater(a[:, 640:].std(), 30)
        self.assertGreater(np.abs(a[:, 700:900].mean(axis=(0, 1))
                                  - a[:, 1080:1280].mean(axis=(0, 1))).max(), 12)

    def test_upload_kit_contents(self):
        text = Path(self.packaged["upload_kit"]).read_text(encoding="utf-8")
        self.assertEqual(Path(self.packaged["upload_kit"]).name, "upload_kit.txt")
        for heading in ("TITLE OPTIONS", "DESCRIPTION", "HASHTAGS", "PINNED COMMENT",
                        "PRE-UPLOAD CHECKLIST"):
            self.assertIn(heading, text)
        titles = text.split("TITLE OPTIONS")[1].split("DESCRIPTION")[0].strip().splitlines()[1:]
        self.assertEqual(len([t for t in titles if t.strip()]), 3)
        self.assertEqual(len(set(titles)), 3)
        checklist = text.split("PRE-UPLOAD CHECKLIST")[1]
        self.assertIn("WITH SOUND", checklist)
        self.assertIn("sync", checklist)
        self.assertIn("mix balance", checklist)
        self.assertIn("ElevenLabs", checklist)
        self.assertIn("commercial licence", checklist)
        self.assertIn("PLACEHOLDER NARRATION", checklist)
        self.assertIn("#", text.split("HASHTAGS")[1].split("PINNED COMMENT")[0])
        self.assertIn("Original fiction", text)
        body = text.split("PRE-UPLOAD CHECKLIST")[0]
        self.assertIsNone(script.TRUE_STORY_RE.search(body))

    def test_zip_package(self):
        zip_path = Path(self.packaged["zip"])
        self.assertEqual(zip_path.name, "test-kahani-hinglish_package.zip")
        with zipfile.ZipFile(zip_path) as zf:
            self.assertIsNone(zf.testzip())
            names = set(zf.namelist())
            self.assertTrue({"test-kahani-hinglish.mp4", "thumbnail.jpg", "upload_kit.txt",
                             "cover.jpg"} <= names)
            self.assertEqual(zf.getinfo("test-kahani-hinglish.mp4").file_size,
                             Path(self.video["path"]).stat().st_size)

    def test_upload_kit_refuses_true_story_claims(self):
        story = copy.deepcopy(self.story)
        story["upload"] = {"titles": ["Based on a True Story | Horror"]}
        with self.assertRaises(StudioError):
            package.write_upload_kit(story, self.tmp, out_path=self.tmp / "kit.txt")

    def test_default_upload_copy_has_three_distinct_titles(self):
        copy_ = package.upload_copy(script.scaffold("lookout-radio"))
        self.assertEqual(len(copy_["titles"]), 3)
        self.assertEqual(len(set(copy_["titles"])), 3)
        self.assertIn("fiction", copy_["description"].lower())
        self.assertTrue(copy_["hashtags"])

    def test_packaging_needs_the_full_video(self):
        with self.assertRaises(StudioError):
            package.build_package(self.story, self.tmp, self.tmp / "missing.mp4",
                                  self.packaged["thumbnail"], self.packaged["upload_kit"])

    def test_changed_script_invalidates_the_timeline(self):
        story = copy.deepcopy(self.story)
        story["scenes"][0]["lines"][0]["text"] = "Yeh line badal gayi."
        with self.assertRaises(StudioError) as ctx:
            studio.load_timeline(self.project, story)
        self.assertIn("analyze-audio", str(ctx.exception))

    def test_every_audio_relevant_edit_invalidates_the_timeline(self):
        edits = {
            "speaker": ("s01", lambda s: s["scenes"][0]["lines"][0].update(speaker="MAA")),
            "voice_fx": ("s02", lambda s: s["scenes"][1]["lines"][0].pop("voice_fx")),
            "pause_after": ("s03", lambda s: s["scenes"][2]["lines"][0].update(
                pause_after=0.2)),
            "hold_s": ("s04", lambda s: s["scenes"][3].update(hold_s=3.0)),
            "sfx removed": ("s02", lambda s: s["scenes"][1].update(sfx=["drone"])),
            "knock count": ("s03", lambda s: s["scenes"][2].update(
                sfx=["drone", "knock@after_line x2"])),
        }
        for name, (scene_id, mutate) in edits.items():
            story = copy.deepcopy(self.story)
            mutate(story)
            self.assertEqual(script.validate_story(story)[0], [], name)
            with self.assertRaises(StudioError, msg=name) as ctx:
                studio.load_timeline(self.project, story)
            message = str(ctx.exception)
            self.assertIn(scene_id, message, name)
            self.assertIn("analyze-audio", message, name)
        cast = copy.deepcopy(self.story)
        cast["characters"]["MAA"]["voice"] = "child"
        with self.assertRaises(StudioError) as ctx:
            studio.load_timeline(self.project, cast)
        self.assertIn("cast voices", str(ctx.exception))
        # Captions and pictures need no new audio pass.
        looks = copy.deepcopy(self.story)
        looks["scenes"][0]["lines"][0].update(caption="EK HI AAINA", highlight=[])
        looks["scenes"][0]["camera"] = "zoom_in"
        self.assertEqual(studio.load_timeline(self.project, looks)["duration"],
                         self.timeline["duration"])

    def test_a_timeline_without_a_fingerprint_is_not_trusted(self):
        old = read_json(self.project / "timeline.json")
        old.pop("inputs")
        self.assertIn("older version", studio.timeline_problem(old, self.story))
        self.assertIsNone(studio.timeline_problem(read_json(self.project / "timeline.json"),
                                                  self.story))

    def test_render_manifest_records_what_made_the_video(self):
        entry = read_json(self.project / render.MANIFEST_NAME)["outputs"]["full"]
        video = Path(self.video["path"])
        self.assertEqual(entry["file"], video.name)
        self.assertEqual(entry["sha256"], file_sha256(video))
        self.assertEqual(entry["story"], script.render_fingerprint(self.story))
        self.assertEqual(entry["timeline"], file_sha256(self.project / "timeline.json"))
        self.assertEqual(entry["voice"], file_sha256(self.project / "audio" / "voice.wav"))
        self.assertEqual(set(entry["art"]), {"s01", "s02", "s03", "s04"})
        self.assertEqual((entry["fps"], entry["scale"], entry["size"]), (12, 0.25, [270, 480]))
        self.assertEqual(entry["source"]["mode"], "fallback")
        self.assertEqual(render.stale_reasons(self.project, self.story, video), [])

    def test_draft_renders_are_called_out_in_the_upload_kit(self):
        text = Path(self.packaged["upload_kit"]).read_text(encoding="utf-8")
        self.assertIn("DRAFT RENDER (270x480, 12 fps)", text)
        self.assertIn("upload the MP4 as it is (270x480", text)
        final = {"width": 1080, "height": 1920, "fps": 30.0, "duration": 9.0,
                 "video_codec": "h264", "audio_codec": "aac"}
        kit = package.write_upload_kit(self.story, self.tmp, video=final,
                                       out_path=self.tmp / "final_kit.txt")
        text = kit.read_text(encoding="utf-8")
        self.assertNotIn("DRAFT RENDER", text)
        self.assertIn("(1080x1920, H.264 + AAC)", text)
        flagged = package.write_upload_kit(
            self.story, self.tmp, timeline={"source": {"mode": "single"}, "warnings": [
                "the knocks after line 03 need 1.1s"]},
            mix_report={"quiet_lines": [2]}, out_path=self.tmp / "flagged_kit.txt")
        text = flagged.read_text(encoding="utf-8")
        self.assertIn("Line(s) 02 are far quieter", text)
        self.assertIn("Audio note: the knocks after line 03", text)

    def test_delivered_audio_matches_the_mix(self):
        decoded = audio.load_audio(self.video["path"])
        mixed = audio.load_audio(self.project / "audio" / "mix.wav")
        report = read_json(self.project / "mix_report.json")
        self.assertAlmostEqual(len(decoded) / SR, len(mixed) / SR, delta=0.1)
        # AAC is lossy: peaks may overshoot the limiter a little, never into clipping.
        self.assertLess(float(np.max(np.abs(decoded))), 0.999)
        self.assertAlmostEqual(mix.loudness(decoded), report["loudness_lufs"], delta=1.0)
        n = min(len(decoded), len(mixed), SR * 6)
        a, b = decoded[:n].astype(np.float64), mixed[:n].astype(np.float64)
        lags = range(-2000, 2001, 50)
        best = max(lags, key=lambda lag: float(np.dot(a[max(0, lag):n + min(0, lag)],
                                                      b[max(0, -lag):n - max(0, lag)])))
        self.assertLessEqual(abs(best), 100, "audio is in sync with the mix")

    def test_frame_timestamps_are_even_across_segment_joins(self):
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "frame=pts_time", "-of", "csv=p=0", self.video["path"]],
            check=True, capture_output=True, text=True).stdout.split()
        times = np.asarray([float(t.strip(",")) for t in out if t.strip(",")])
        self.assertEqual(len(times), self.video["expected_frames"])
        self.assertAlmostEqual(float(times[0]), 0.0, delta=1e-3)
        steps = np.diff(times)
        self.assertGreater(len(render._segments(0, len(times), 2, 12)), 1)
        self.assertTrue(np.allclose(steps, 1 / 12, atol=1e-3), (steps.min(), steps.max()))

    def test_thumbnail_specs_fall_back_to_story_scenes(self):
        left, right = package.thumbnail_specs(self.story)
        self.assertEqual(left["visual"]["preset"], "closeup")
        self.assertNotEqual(right["visual"], left["visual"])
        flagship = script.scaffold("dadi-aaina", "english")
        left, right = package.thumbnail_specs(flagship)
        self.assertEqual(left["visual"]["who"], "chintu")
        self.assertEqual(right["visual"]["preset"], "mirror_reflection")


class StaleArtifactTests(unittest.TestCase):
    """Packaging must only ever ship a video made from the project as it is now."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="katha_test_stale_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def new_project(self, name: str) -> Path:
        project = self.tmp / name
        project.mkdir()
        write_json(studio.story_path(project), short_story())
        studio.analyze_audio(project, tts="formant")
        studio.render_video(project, fps=4, scale=0.2, workers=2)
        return project

    def assert_stale(self, project: Path, word: str) -> None:
        def outputs() -> dict:
            return {path.name: path.read_bytes() for path in
                    [project / "upload_kit.txt", *project.glob("*_package.zip")]
                    if path.is_file()}
        before = outputs()
        with self.assertRaises(StudioError) as ctx:
            studio.package(project)
        self.assertIn("out of date", str(ctx.exception))
        self.assertIn(word, str(ctx.exception))
        self.assertIn("render-video", str(ctx.exception))
        self.assertEqual(outputs(), before, "a refused package writes nothing")

    def test_placeholder_video_cannot_be_packaged_after_real_audio_arrives(self):
        project = self.new_project("voice")
        clips = project / "input"
        clips.mkdir()
        for i, freq in enumerate((220, 330, 180), start=1):
            audio.save_wav(clips / f"{i:02d}.wav", tone(1.0 + 0.2 * i, freq))
        studio.analyze_audio(project, audio=clips)
        self.assert_stale(project, "timeline")
        # A new sample is not a new full video.
        studio.render_video(project, sample=True, fps=4, scale=0.2, workers=2)
        self.assert_stale(project, "timeline")
        studio.render_video(project, fps=4, scale=0.2, workers=2)
        kit = Path(studio.package(project)["upload_kit"]).read_text(encoding="utf-8")
        self.assertNotIn("PLACEHOLDER NARRATION", kit)

    def test_caption_and_visual_edits_need_a_new_render(self):
        project = self.new_project("edits")
        story = read_json(studio.story_path(project))
        story["scenes"][0]["lines"][0].update(caption="EK HI AAINA", highlight=[])
        write_json(studio.story_path(project), story)
        self.assert_stale(project, "script or scene visuals")
        studio.render_video(project, fps=4, scale=0.2, workers=2)
        studio.package(project)
        # Upload copy and the thumbnail hook belong to the package stage alone.
        story["upload"] = {"titles": ["Naya Title | Horror Story"]}
        story["thumbnail_text"] = "NAYA *HOOK*"
        write_json(studio.story_path(project), story)
        kit = Path(studio.package(project)["upload_kit"]).read_text(encoding="utf-8")
        self.assertIn("Naya Title", kit)

    def test_a_swapped_or_unrecorded_video_is_refused(self):
        project = self.new_project("swapped")
        video = studio.video_path(project, studio.load_story(project))
        with open(video, "ab") as fh:
            fh.write(b"tampered")
        self.assert_stale(project, "not the file")
        (project / render.MANIFEST_NAME).unlink()
        self.assert_stale(project, "no record")

    def test_repainted_scene_art_needs_a_new_render(self):
        project = self.new_project("art")
        painted = project / "painted"
        painted.mkdir()
        Image.new("RGB", (216, 384), (200, 30, 200)).save(painted / "s02.png")
        notes = studio.render_stills(project, scale=0.2, assets_dir=painted)["painted"]
        self.assertEqual(len(notes), 1)
        self.assert_stale(project, "s02")
        summary = studio.render_video(project, fps=4, scale=0.2, workers=2,
                                      assets_dir=painted)
        self.assertEqual(len(summary["painted"]), 1)
        self.assertEqual(summary["warnings"], [])
        studio.package(project)

    def test_audio_replaced_during_a_render_cannot_be_recorded_as_its_input(self):
        project = self.new_project("race")
        video = studio.video_path(project, studio.load_story(project))
        before = file_sha256(video)
        manifest = (project / render.MANIFEST_NAME).read_bytes()
        clips = project / "input"
        clips.mkdir()
        for i, freq in enumerate((220, 330, 180), start=1):
            audio.save_wav(clips / f"{i:02d}.wav", tone(1.0 + 0.2 * i, freq))
        calls = []

        def reanalyse(done, total, *_):
            if not calls:
                calls.append(done)
                studio.analyze_audio(project, audio=clips)
        with self.assertRaises(StudioError) as ctx:
            studio.render_video(project, fps=4, scale=0.2, workers=2, progress=reanalyse)
        self.assertIn("render-video again", str(ctx.exception))
        self.assertEqual(calls, [calls[0]])
        self.assertEqual(file_sha256(video), before, "the stale result was discarded")
        self.assertEqual((project / render.MANIFEST_NAME).read_bytes(), manifest)
        self.assert_stale(project, "timeline")
        studio.render_video(project, fps=4, scale=0.2, workers=2)
        kit = Path(studio.package(project)["upload_kit"]).read_text(encoding="utf-8")
        self.assertNotIn("PLACEHOLDER NARRATION", kit)

    def test_a_painting_edited_after_the_render_needs_a_new_render(self):
        project = self.new_project("repaint")
        painted = project / "input"
        painted.mkdir()
        Image.new("RGB", (216, 384), (200, 30, 200)).save(painted / "s02.png")
        studio.render_video(project, fps=4, scale=0.2, workers=2, assets_dir=painted)
        studio.package(project)
        entry = read_json(project / render.MANIFEST_NAME)["outputs"]["full"]
        self.assertEqual(entry["assets_dir"], str(painted.resolve()))
        # The painter saves a new version and goes straight to package.
        Image.new("RGB", (300, 500), (30, 200, 30)).save(painted / "s02.png")
        self.assert_stale(project, "s02")
        studio.render_video(project, fps=4, scale=0.2, workers=2, assets_dir=painted)
        studio.package(project)
        (painted / "s02.png").unlink()
        self.assert_stale(project, "s02")

    def test_a_failed_render_leaves_the_old_video_and_no_half_file(self):
        project = self.new_project("atomic")
        video = studio.video_path(project, studio.load_story(project))
        before = file_sha256(video)
        real = render.run
        try:
            def boom(cmd, **kwargs):
                raise StudioError("ffmpeg failed while muxing")
            render.run = boom
            with self.assertRaises(StudioError):
                studio.render_video(project, fps=4, scale=0.2, workers=2)
        finally:
            render.run = real
        self.assertEqual(file_sha256(video), before)
        self.assertEqual(list(project.glob("katha_render_*")), [])
        studio.package(project)


class SampleAndFullSizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="katha_test_sample_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_sample_window_rules(self):
        def timeline(ends):
            return {"duration": ends[-1], "scenes": [
                {"id": f"s{i}", "start": a, "end": b}
                for i, (a, b) in enumerate(zip([0.0] + ends, ends))]}
        self.assertEqual(render.plan_sample(timeline([5.0, 11.0, 15.5, 22.0, 60.0])),
                         (0.0, 15.5))
        self.assertEqual(render.plan_sample(timeline([6.0, 14.2, 19.0, 60.0])), (0.0, 14.2))
        self.assertEqual(render.plan_sample(timeline([4.0, 30.0, 60.0])), (0.0, 16.0))
        self.assertEqual(render.plan_sample(timeline([4.0, 9.0])), (0.0, 9.0))
        for ends in ([5.0, 11.0, 15.5, 22.0, 60.0], [4.0, 30.0, 60.0], [13.0, 20.0, 45.0]):
            start, end = render.plan_sample(timeline(ends))
            self.assertTrue(14.0 <= end - start <= 20.0)

    def test_flagship_sample_is_14_to_20_seconds(self):
        project = self.tmp / "flagship"
        studio.init_story("dadi-aaina", "hinglish", project)
        timeline = studio.analyze_audio(project, tts="formant")
        self.assertTrue(52 <= timeline["duration"] <= 72, timeline["duration"])
        summary = studio.render_video(project, sample=True, fps=8, scale=0.2, workers=2)
        self.assertTrue(summary["sample"])
        self.assertEqual(Path(summary["path"]).name, "sample.mp4")
        self.assertTrue(14.0 <= summary["duration"] <= 20.1, summary["duration"])
        self.assertEqual(summary["video_codec"], "h264")
        self.assertEqual(summary["audio_codec"], "aac")
        self.assertFalse((project / "dadi-aaina-hinglish.mp4").exists())
        with self.assertRaises(StudioError):
            studio.package(project)

    def test_full_resolution_output_is_1080x1920(self):
        project = self.tmp / "fullres"
        project.mkdir()
        story = short_story()
        story["scenes"] = story["scenes"][:3]
        write_json(studio.story_path(project), story)
        studio.analyze_audio(project, tts="formant")
        summary = studio.render_video(project, sample=True, fps=4, scale=1.0, workers=2)
        self.assertEqual((summary["width"], summary["height"]), (1080, 1920))
        self.assertEqual(summary["video_codec"], "h264")
        self.assertEqual(summary["audio_codec"], "aac")
        with Image.open(project / "stills" / "s01" / "bg.png") as bg:
            self.assertEqual(bg.size, (1296, 2304))

    def test_default_worker_count_respects_memory(self):
        real = render._available_memory
        cpu_bound = min(6, __import__("os").cpu_count() or 2)
        try:
            render._available_memory = lambda: 2 ** 30
            self.assertEqual(render.default_workers(1.0), 1)
            render._available_memory = lambda: 3 * 2 ** 30
            self.assertEqual(render.default_workers(1.0), min(cpu_bound, 4))
            self.assertEqual(render.default_workers(0.5), min(cpu_bound, 9))
            render._available_memory = lambda: 0
            self.assertEqual(render.default_workers(1.0), cpu_bound)
            render._available_memory = lambda: None
            self.assertEqual(render.default_workers(1.0), cpu_bound)
            render._available_memory = lambda: 256 * 2 ** 30
            self.assertEqual(render.default_workers(1.5), cpu_bound)
        finally:
            render._available_memory = real
        self.assertGreaterEqual(render.default_workers(1.0), 1)
        self.assertTrue(real() is None or real() > 0)

    def test_render_needs_audio_first(self):
        project = self.tmp / "noaudio"
        project.mkdir()
        write_json(studio.story_path(project), short_story())
        with self.assertRaises(StudioError) as ctx:
            studio.render_video(project, scale=0.2, fps=8)
        self.assertIn("analyze-audio", str(ctx.exception))


class CliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="katha_test_cli_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_cli(self, *args) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(list(args))
        return code, out.getvalue()

    def test_module_entry_point_lists_topics(self):
        proc = subprocess.run([sys.executable, "-m", "katha_studio", "topics"], cwd=ROOT,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for word in ("dadi-aaina", "lookout-radio", "Indian village horror",
                     "Western documentary horror", "twist:"):
            self.assertIn(word, proc.stdout)

    def test_all_subcommands_exist(self):
        parser = cli.build_parser()
        choices = next(a for a in parser._actions if a.dest == "command").choices
        self.assertEqual(set(choices), {"topics", "init-story", "analyze-audio",
                                        "render-stills", "render-video", "package", "run-all"})

    def test_topics_json_and_presets(self):
        code, out = self.run_cli("topics", "--json", "--style", "western_documentary")
        self.assertEqual(code, 0)
        rows = __import__("json").loads(out)
        self.assertTrue(rows)
        self.assertTrue(all(r["style"] == "western_documentary" for r in rows))
        code, out = self.run_cli("topics", "--presets")
        self.assertIn("mirror_reflection", out)

    def test_init_story_writes_project_and_adopts_an_edited_script(self):
        project = self.tmp / "edit"
        code, out = self.run_cli("init-story", "--topic", "dadi-aaina", "--lang", "english",
                                 "--out", str(project))
        self.assertEqual(code, 0)
        for name in ("story.json", "script.md", "voiceover.txt"):
            self.assertTrue((project / name).is_file(), name)
        code, _ = self.run_cli("init-story", "--topic", "dadi-aaina", "--out", str(project))
        self.assertEqual(code, 2)
        md = (project / "script.md").read_text(encoding="utf-8")
        edited = md.replace("With shaking hands, Chintu lifted it.",
                            "Chintu lifted it with both hands.")
        (project / "script.md").write_text(edited, encoding="utf-8")
        code, _ = self.run_cli("init-story", "--topic", "dadi-aaina", "--lang", "english",
                               "--out", str(project), "--from-script",
                               str(project / "script.md"))
        self.assertEqual(code, 0)
        story = read_json(project / "story.json")
        texts = [line["text"] for line in script.story_lines(story)]
        self.assertIn("Chintu lifted it with both hands.", texts)
        self.assertIn("upload", story)
        broken = edited.replace("| slow_push |", "| dolly_zoom |", 1)
        (project / "broken.md").write_text(broken, encoding="utf-8")
        code, _ = self.run_cli("init-story", "--topic", "dadi-aaina", "--lang", "english",
                               "--out", str(project), "--from-script",
                               str(project / "broken.md"))
        self.assertEqual(code, 2)

    def test_errors_return_exit_code_2(self):
        code, _ = self.run_cli("init-story", "--topic", "nope", "--out", str(self.tmp / "x"))
        self.assertEqual(code, 2)
        code, _ = self.run_cli("analyze-audio", str(self.tmp / "missing"))
        self.assertEqual(code, 2)

    def run_cli_err(self, *args) -> tuple[int, str]:
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            try:
                code = cli.main(list(args))
            except SystemExit as exc:  # argparse rejects bad arguments itself
                code = exc.code
        return code, err.getvalue()

    def test_bad_files_and_arguments_give_one_actionable_line(self):
        out = self.tmp / "bad"
        code, err = self.run_cli_err("init-story", "--topic", "dadi-aaina", "--out", str(out),
                                     "--from-script", str(self.tmp / "nope.md"))
        self.assertEqual(code, 2)
        self.assertIn("nope.md", err)
        broken = self.tmp / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        code, err = self.run_cli_err("init-story", "--topic", "dadi-aaina", "--out", str(out),
                                     "--from-script", str(broken))
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", err)
        listy = self.tmp / "list.json"
        listy.write_text("[1, 2]", encoding="utf-8")
        code, err = self.run_cli_err("init-story", "--topic", "dadi-aaina", "--out", str(out),
                                     "--from-script", str(listy))
        self.assertEqual(code, 2)
        self.assertIn("JSON object", err)
        binary = self.tmp / "binary.md"
        binary.write_bytes(b"\xff\xfe\x00bad")
        code, err = self.run_cli_err("init-story", "--topic", "dadi-aaina", "--out", str(out),
                                     "--from-script", str(binary))
        self.assertEqual(code, 2)
        self.assertFalse(out.exists(), "nothing is written for a script that cannot be read")
        project = self.tmp / "corrupt"
        project.mkdir()
        (project / "story.json").write_text("{oops", encoding="utf-8")
        for command in ("analyze-audio", "render-stills", "render-video", "package"):
            code, err = self.run_cli_err(command, str(project))
            self.assertEqual(code, 2, command)
            self.assertIn("story.json", err)
            self.assertEqual(len(err.strip().splitlines()), 1, err)
        traversal = self.tmp / "traversal.json"
        story = short_story()
        story["slug"] = "../escaped"
        traversal.write_text(json.dumps(story), encoding="utf-8")
        code, err = self.run_cli_err("init-story", "--topic", "dadi-aaina", "--out", str(out),
                                     "--from-script", str(traversal))
        self.assertEqual(code, 2)
        self.assertIn("slug", err)
        code, err = self.run_cli_err("analyze-audio", str(project), "--audio", "a.wav",
                                     "--fallback")
        self.assertEqual(code, 2)
        self.assertIn("not allowed with", err)
        code, err = self.run_cli_err("render-stills", str(project), "--fps", "15")
        self.assertEqual(code, 2)

    def test_render_options_are_checked_before_anything_is_built(self):
        project = self.tmp / "options"
        project.mkdir()
        write_json(studio.story_path(project), short_story())
        for args in (("render-stills", str(project), "--scale", "40"),
                     ("render-stills", str(project), "--scale", "0.01"),
                     ("render-video", str(project), "--scale", "3"),
                     ("render-video", str(project), "--fps", "500")):
            code, err = self.run_cli_err(*args)
            self.assertEqual(code, 2, args)
            self.assertRegex(err, "scale must be|fps must be")
        self.assertFalse((project / "stills").exists())
        fresh = self.tmp / "never_made"
        for extra in (("--scale", "40"), ("--fps", "0"), ("--workers", "0")):
            code, err = self.run_cli_err("run-all", "--topic", "teesri-chappal", "--out",
                                         str(fresh), *extra)
            self.assertEqual(code, 2, extra)
        self.assertFalse(fresh.exists(), "run-all must not create a project it cannot render")

    def test_run_all_never_overwrites_an_edited_project(self):
        project = self.tmp / "edited"
        self.assertEqual(self.run_cli("init-story", "--topic", "dadi-aaina", "--lang",
                                      "english", "--out", str(project))[0], 0)
        md = (project / "script.md").read_text(encoding="utf-8")
        edited = md.replace("With shaking hands, Chintu lifted it.",
                            "Chintu lifted it with both hands.")
        (project / "script.md").write_text(edited, encoding="utf-8")
        self.assertEqual(self.run_cli("init-story", "--topic", "dadi-aaina", "--lang",
                                      "english", "--out", str(project), "--from-script",
                                      str(project / "script.md"))[0], 0)
        names = ("story.json", "script.md", "voiceover.txt")
        before = {name: (project / name).read_bytes() for name in names}
        self.assertIn(b"both hands", before["story.json"])
        code, err = self.run_cli_err("run-all", "--topic", "dadi-aaina", "--lang", "english",
                                     "--out", str(project), "--scale", "0.2", "--fps", "4")
        self.assertEqual(code, 2)
        for word in ("--resume", "--force", "--from-script"):
            self.assertIn(word, err)
        self.assertEqual({name: (project / name).read_bytes() for name in names}, before)
        self.assertEqual(sorted(p.name for p in project.iterdir()), sorted(names))
        code, err = self.run_cli_err("run-all", "--out", str(self.tmp / "no_topic"))
        self.assertEqual(code, 2)
        self.assertIn("--topic", err)
        code, err = self.run_cli_err("run-all", "--out", str(project), "--resume", "--force")
        self.assertEqual(code, 2)
        code, err = self.run_cli_err("run-all", "--out", str(project), "--resume", "--topic",
                                     "dadi-aaina")
        self.assertEqual(code, 2)
        self.assertIn("--topic", err)
        code, err = self.run_cli_err("run-all", "--out", str(self.tmp / "nothing_here"),
                                     "--resume")
        self.assertEqual(code, 2)
        self.assertIn("init-story", err)

    def test_run_all_resume_and_force(self):
        project = self.tmp / "resume"
        project.mkdir()
        story = short_story()
        story["scenes"][0]["lines"][0]["text"] = "Yeh meri apni line hai."
        write_json(studio.story_path(project), story)
        clips = self.tmp / "resume_clips"
        clips.mkdir()
        for i, freq in enumerate((220, 330, 180), start=1):
            audio.save_wav(clips / f"{i:02d}.wav", tone(1.0, freq))
        studio.analyze_audio(project, audio=clips)
        before = (project / "timeline.json").read_bytes()
        code, out = self.run_cli("run-all", "--out", str(project), "--resume", "--scale",
                                 "0.2", "--fps", "4", "--workers", "2", "--skip-sample")
        self.assertEqual(code, 0, out)
        self.assertIn("resumed", out)
        self.assertIn("audio kept", out)
        self.assertIn("meri apni line", (project / "story.json").read_text(encoding="utf-8"))
        self.assertEqual((project / "timeline.json").read_bytes(), before,
                         "the imported voiceover is kept, not replaced by the placeholder")
        self.assertTrue((project / "test-kahani-hinglish_package.zip").is_file())
        # An edit that changes the soundtrack cannot silently fall back to the placeholder.
        story["scenes"][2]["lines"][0]["pause_after"] = 0.3
        write_json(studio.story_path(project), story)
        code, err = self.run_cli_err("run-all", "--out", str(project), "--resume", "--scale",
                                     "0.2", "--fps", "4")
        self.assertEqual(code, 2)
        self.assertIn("--audio", err)
        code, out = self.run_cli("run-all", "--topic", "teesri-chappal", "--out",
                                 str(project), "--force", "--scale", "0.2", "--fps", "4",
                                 "--workers", "2", "--skip-sample", "--tts", "formant")
        self.assertEqual(code, 0, out)
        self.assertEqual(read_json(project / "story.json")["id"], "teesri-chappal")
        self.assertEqual(read_json(project / "timeline.json")["source"]["mode"], "fallback")
        # --force starts over even when the old audio would still fit the new script.
        before = (project / "timeline.json").read_bytes()
        Path(project / "timeline.json").write_bytes(before.replace(
            b'"engine": "formant"', b'"engine": "formant", "kept": true'))
        code, out = self.run_cli("run-all", "--topic", "teesri-chappal", "--out",
                                 str(project), "--force", "--scale", "0.2", "--fps", "4",
                                 "--workers", "2", "--skip-sample", "--tts", "formant")
        self.assertEqual(code, 0, out)
        self.assertIn("audio aligned", out)
        self.assertNotIn("kept", read_json(project / "timeline.json")["source"])

    def test_documented_commands_parse(self):
        parser = cli.build_parser()
        fills = {"<id>": "dadi-aaina", "<lang>": "hinglish", "<file>": "voice.mp3",
                 "<folder>": "clips", "<hinglish|hindi|english>": "hinglish"}
        seen = set()
        for name in ("README.md", "SKILL.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            for match in re.finditer(r"python3 -m katha_studio ([^`\n#]+)", text):
                command = match.group(1).strip()
                if command.startswith("<command>"):
                    continue
                for key, value in fills.items():
                    command = command.replace(key, value)
                with contextlib.redirect_stderr(io.StringIO()):
                    try:
                        args = parser.parse_args(command.split())
                    except SystemExit:
                        self.fail(f"{name}: `{match.group(0)}` is not a valid command")
                seen.add(args.command)
        self.assertEqual(seen, {"topics", "init-story", "analyze-audio", "render-stills",
                                "render-video", "package", "run-all"})
        # Prose such as "add `--scale 0.5` to `render-stills`" must name real options.
        subparsers = next(a for a in parser._actions if a.dest == "command").choices
        checked = 0
        for name in ("README.md", "SKILL.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            for match in re.finditer(r"`(--[^`]+)`\s+(?:to|on)\s+`([a-z-]+)`", text):
                options = {flag for action in subparsers[match.group(2)]._actions
                           for flag in action.option_strings}
                for flag in re.findall(r"--[a-z-]+", match.group(1)):
                    self.assertIn(flag, options, f"{name}: {match.group(0)}")
                    checked += 1
        self.assertGreaterEqual(checked, 4)


if __name__ == "__main__":
    unittest.main()
