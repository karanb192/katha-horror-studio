"""End-to-end tests: render real MP4s, verify them with ffprobe, package them."""

import contextlib
import copy
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

from katha_studio import cli, package, render, script, studio
from katha_studio.util import StudioError, media_summary, open_image, read_json, write_json

from helpers import short_story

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

    def test_thumbnail_specs_fall_back_to_story_scenes(self):
        left, right = package.thumbnail_specs(self.story)
        self.assertEqual(left["visual"]["preset"], "closeup")
        self.assertNotEqual(right["visual"], left["visual"])
        flagship = script.scaffold("dadi-aaina", "english")
        left, right = package.thumbnail_specs(flagship)
        self.assertEqual(left["visual"]["who"], "chintu")
        self.assertEqual(right["visual"]["preset"], "mirror_reflection")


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

    def test_run_all_builds_a_scaffolded_topic_end_to_end(self):
        project = self.tmp / "runall"
        code, out = self.run_cli("run-all", "--topic", "teesri-chappal", "--out",
                                 str(project), "--scale", "0.2", "--fps", "6", "--workers",
                                 "2", "--tts", "formant")
        self.assertEqual(code, 0, out)
        for name in ("story.json", "timeline.json", "sheet.jpg", "sample.mp4",
                     "teesri-chappal-hinglish.mp4", "thumbnail.jpg", "cover.jpg",
                     "upload_kit.txt", "teesri-chappal-hinglish_package.zip",
                     "audio/voice.wav", "audio/mix.wav", "mix_report.json"):
            self.assertTrue((project / name).is_file(), name)
        info = media_summary(project / "teesri-chappal-hinglish.mp4")
        self.assertEqual((info["width"], info["height"]), (216, 384))
        self.assertEqual(info["video_codec"], "h264")
        self.assertEqual(info["audio_codec"], "aac")
        sample = media_summary(project / "sample.mp4")
        self.assertTrue(14.0 <= sample["duration"] <= 20.1)
        self.assertIn("Package:", out)


if __name__ == "__main__":
    unittest.main()
