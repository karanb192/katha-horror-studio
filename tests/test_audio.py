import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from katha_studio import audio
from katha_studio.audio import SR
from katha_studio.util import StudioError, read_json

from helpers import band_energy, short_story, silence, tone


class SilenceDetectionTests(unittest.TestCase):
    def setUp(self):
        self.track = np.concatenate([silence(0.5), tone(1.0), silence(0.4), tone(0.8),
                                     silence(0.25), tone(1.2), silence(0.7)])

    def test_exact_duration(self):
        self.assertAlmostEqual(audio.duration_of(self.track), 4.85, places=3)

    def test_finds_every_pause_with_its_length(self):
        silences = audio.detect_silences(self.track)
        expected = [(0.0, 0.5), (1.5, 1.9), (2.7, 2.95), (4.15, 4.85)]
        self.assertEqual(len(silences), len(expected))
        for (a, b), (ea, eb) in zip(silences, expected):
            self.assertAlmostEqual(a, ea, delta=0.04)
            self.assertAlmostEqual(b, eb, delta=0.04)

    def test_short_gaps_are_not_pauses(self):
        track = np.concatenate([tone(0.5), silence(0.06), tone(0.5)])
        self.assertEqual(audio.detect_silences(track, min_silence=0.16), [])

    def test_survives_a_noise_floor(self):
        rs = np.random.default_rng(0)
        noisy = self.track + rs.standard_normal(len(self.track)).astype(np.float32) * 0.002
        self.assertEqual(len(audio.detect_silences(noisy)), 4)

    def test_speech_bounds_and_trim(self):
        silences = audio.detect_silences(self.track)
        start, end = audio.speech_bounds(silences, audio.duration_of(self.track))
        self.assertAlmostEqual(start, 0.5, delta=0.04)
        self.assertAlmostEqual(end, 4.15, delta=0.04)
        trimmed = audio.trim_silence(self.track)
        self.assertAlmostEqual(audio.duration_of(trimmed), 3.65 + 0.06, delta=0.08)

    def test_rms_envelope_tracks_level(self):
        env, hop = audio.rms_envelope(tone(1.0, amp=0.5))
        self.assertAlmostEqual(hop, 0.01, places=3)
        self.assertAlmostEqual(float(np.median(env)), 0.5 / np.sqrt(2), delta=0.02)


class FileIoTests(unittest.TestCase):
    def test_wav_and_mp3_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "a.wav"
            audio.save_wav(wav, tone(1.5))
            back = audio.load_audio(wav)
            self.assertAlmostEqual(audio.duration_of(back), 1.5, delta=0.005)
            self.assertAlmostEqual(float(np.max(np.abs(back))), 0.4, delta=0.01)
            mp3 = Path(tmp) / "a.mp3"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), str(mp3)],
                           check=True)
            self.assertAlmostEqual(audio.duration_of(audio.load_audio(mp3)), 1.5, delta=0.1)

    def test_missing_file_is_a_clear_error(self):
        with self.assertRaises(StudioError):
            audio.load_audio("/nonexistent/voice.wav")


class AlignmentTests(unittest.TestCase):
    def test_boundaries_snap_to_real_pauses(self):
        # Five lines; each has a short inner pause that must not be taken for a boundary.
        lengths = [2.0, 1.0, 3.0, 1.5, 2.5]
        pieces, truth, t = [silence(0.3)], [], 0.3
        for length in lengths:
            half = length / 2
            pieces += [tone(half), silence(0.17), tone(half), silence(0.5)]
            truth.append((t, t + length + 0.17))
            t += length + 0.17 + 0.5
        track = np.concatenate(pieces)
        silences = audio.detect_silences(track)
        timed = audio.align_lines(lengths, silences, audio.duration_of(track))
        self.assertEqual(len(timed), 5)
        for got, (start, end) in zip(timed, truth):
            self.assertAlmostEqual(got["start"], start, delta=0.06)
            self.assertAlmostEqual(got["end"], end, delta=0.06)
            self.assertEqual(got["aligned"], "pause")

    def test_interpolates_when_there_are_too_few_pauses(self):
        track = np.concatenate([silence(0.2), tone(6.0), silence(0.3)])
        timed = audio.align_lines([1, 1, 1], audio.detect_silences(track),
                                  audio.duration_of(track))
        self.assertEqual([t["aligned"] for t in timed[:2]], ["interpolated", "interpolated"])
        self.assertAlmostEqual(timed[0]["end"], 2.2, delta=0.1)
        self.assertAlmostEqual(timed[1]["end"], 4.2, delta=0.1)
        for a, b in zip(timed, timed[1:]):
            self.assertLessEqual(a["end"], b["start"] + 1e-6)

    def test_syllable_counts(self):
        self.assertGreaterEqual(audio.syllables("Chintu ne kapda uthaya"), 7)
        self.assertGreaterEqual(audio.syllables("आईने में दादी थी"), 6)
        self.assertEqual(audio.syllables("..."), 1)
        self.assertGreater(audio.line_weight("ek, do, teen"), audio.line_weight("ek do teen"))


class BehindGlassTests(unittest.TestCase):
    def setUp(self):
        self.noise = np.random.default_rng(1).standard_normal(SR * 2).astype(np.float32) * 0.2

    def test_bandpass_350_to_2400(self):
        out = audio.behind_glass(self.noise)
        passband = band_energy(out, 600, 1800) / band_energy(self.noise, 600, 1800)
        low = band_energy(out, 20, 120) / band_energy(self.noise, 20, 120)
        high = band_energy(out, 6000, 12000) / band_energy(self.noise, 6000, 12000)
        self.assertGreater(10 * np.log10(passband / low), 30)
        self.assertGreater(10 * np.log10(passband / high), 30)

    def test_short_slapback_echo(self):
        click = np.zeros(SR // 2, np.float32)
        click[1000:1040] = np.random.default_rng(2).standard_normal(40)
        out = np.abs(audio.behind_glass(click))
        direct = out[900:1300].max()
        for delay in (0.055, 0.097):
            i = 1000 + int(delay * SR)
            echo = out[i - 100:i + 400].max()
            self.assertGreater(echo, direct * 0.08, delay)
            self.assertLess(echo, direct * 0.7, delay)
        self.assertLess(out[1000 + int(0.3 * SR):].max(), direct * 0.02)

    def test_keeps_length_and_level(self):
        out = audio.behind_glass(self.noise)
        self.assertEqual(len(out), len(self.noise))
        ratio = np.sqrt(np.mean(out ** 2)) / np.sqrt(np.mean(self.noise ** 2))
        self.assertTrue(0.5 < ratio < 1.2)
        self.assertLessEqual(float(np.max(np.abs(out))), 1.0)

    def test_only_tagged_lines_are_filtered(self):
        story = short_story()
        rs = np.random.default_rng(3)
        clips = [rs.standard_normal(SR).astype(np.float32) * 0.2 for _ in range(3)]
        voice, timed = audio.assemble_clips(story, clips)

        def high_share(t):
            seg = voice[int(t["start"] * SR):int(t["end"] * SR)]
            return band_energy(seg, 5000, 15000) / band_energy(seg, 20, 20000)
        self.assertGreater(high_share(timed[0]), 0.3)
        self.assertLess(high_share(timed[1]), 0.01)
        self.assertGreater(high_share(timed[2]), 0.3)

    def test_span_effect_on_a_single_take(self):
        track = np.concatenate([self.noise, self.noise]).copy()
        audio.apply_voice_fx_span(track, 2.2, 3.8, "behind_glass")
        before = track[:SR * 2]
        after = track[int(2.4 * SR):int(3.6 * SR)]
        self.assertTrue(np.allclose(before[:SR], self.noise[:SR]))
        share = band_energy(after, 5000, 15000) / band_energy(after, 20, 20000)
        self.assertLess(share, 0.01)


class TimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="katha_test_audio_")
        cls.story = short_story()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def check_timeline(self, timeline):
        scenes = timeline["scenes"]
        self.assertEqual([s["id"] for s in scenes], [s["id"] for s in self.story["scenes"]])
        self.assertEqual(scenes[0]["start"], 0.0)
        for a, b in zip(scenes, scenes[1:]):
            self.assertAlmostEqual(a["end"], b["start"], places=3)
            self.assertGreater(a["end"], a["start"])
        self.assertAlmostEqual(scenes[-1]["end"], timeline["duration"], places=3)
        spans = {s["id"]: s for s in scenes}
        for line in timeline["lines"]:
            span = spans[line["scene"]]
            self.assertGreaterEqual(line["start"], span["start"] - 1e-6)
            self.assertLessEqual(line["end"], span["end"] + 1e-6)
            self.assertGreater(line["end"], line["start"])

    def test_fallback_narration_runs_offline(self):
        project = Path(self.tmp) / "fallback"
        timeline = audio.analyze(self.story, project, tts="formant")
        self.check_timeline(timeline)
        self.assertEqual(timeline["source"]["mode"], "fallback")
        self.assertEqual(timeline["source"]["engine"], "formant")
        self.assertEqual(read_json(project / "timeline.json")["duration"],
                         timeline["duration"])
        voice = audio.load_audio(project / "audio" / "voice.wav")
        self.assertAlmostEqual(audio.duration_of(voice), timeline["duration"], delta=0.01)
        self.assertGreater(float(np.max(np.abs(voice))), 0.2)
        self.assertEqual(len(timeline["pauses"]), 2)
        self.assertAlmostEqual(timeline["scenes"][-1]["end"] - timeline["scenes"][-1]["start"],
                               1.0, delta=0.35)

    def test_numbered_clip_folder_gives_exact_timings(self):
        clips_dir = Path(self.tmp) / "clips"
        clips_dir.mkdir()
        lengths = [1.4, 0.9, 1.7]
        audio.save_wav(clips_dir / "01.wav", np.concatenate([silence(0.3), tone(lengths[0]),
                                                             silence(0.4)]))
        audio.save_wav(clips_dir / "2_maa.wav", tone(lengths[1], 330))
        audio.save_wav(clips_dir / "03.wav", tone(lengths[2], 180))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(clips_dir / "03.wav"),
                        str(clips_dir / "03.mp3")], check=True)
        (clips_dir / "03.wav").unlink()
        timeline = audio.analyze(self.story, Path(self.tmp) / "clips_project",
                                 audio=clips_dir)
        self.check_timeline(timeline)
        self.assertEqual(timeline["source"]["mode"], "clips")
        self.assertEqual(timeline["source"]["files"], ["01.wav", "2_maa.wav", "03.mp3"])
        for line, length in zip(timeline["lines"], lengths):
            self.assertAlmostEqual(line["end"] - line["start"], length, delta=0.13)
            self.assertEqual(line["aligned"], "exact")
        self.assertAlmostEqual(timeline["lines"][0]["start"], audio.LEAD_IN, delta=0.01)
        self.assertAlmostEqual(timeline["pauses"][1]["seconds"], audio.DEFAULT_GAP
                               + audio.SCENE_GAP, delta=0.15)
        knock = [c for c in timeline["sfx_cues"] if c["name"] == "knock"][0]
        self.assertAlmostEqual(knock["time"], timeline["lines"][2]["end"] + 0.12, delta=0.01)

    def test_missing_clip_names_the_line(self):
        clips_dir = Path(self.tmp) / "incomplete"
        clips_dir.mkdir()
        audio.save_wav(clips_dir / "01.wav", tone(1.0))
        with self.assertRaises(StudioError) as ctx:
            audio.analyze(self.story, Path(self.tmp) / "x", audio=clips_dir)
        self.assertIn("02", str(ctx.exception))

    def test_single_voiceover_file_is_aligned_to_measured_pauses(self):
        clips, _ = audio.fallback_clips(self.story, tts="formant")
        take, truth, t = [silence(0.6)], [], 0.6
        for clip in clips:
            take += [clip, silence(0.7)]
            truth.append((t, t + len(clip) / SR))
            t += len(clip) / SR + 0.7
        path = Path(self.tmp) / "one_take.wav"
        audio.save_wav(path, np.concatenate(take))
        timeline = audio.analyze(self.story, Path(self.tmp) / "single", audio=path)
        self.check_timeline(timeline)
        self.assertEqual(timeline["source"]["mode"], "single")
        self.assertEqual(timeline["source"]["interpolated_lines"], [])
        for line, (start, end) in zip(timeline["lines"], truth):
            self.assertAlmostEqual(line["start"], start, delta=0.12)
            self.assertAlmostEqual(line["end"], end, delta=0.12)
        self.assertTrue(any(abs(a - 0.0) < 0.05 and abs(b - 0.6) < 0.08
                            for a, b in timeline["silences"]))

    def test_formant_voice_is_paced_like_speech(self):
        short = audio.synth_line("Maa!", "child")
        long = audio.synth_line("Aaj bhi us aaine par laal kapda hai, bas ab do log hain.",
                                "narrator")
        self.assertGreater(len(long), len(short) * 4)
        self.assertLessEqual(float(np.max(np.abs(long))), 0.71)
        with_pause = audio.synth_line("Par us raat... kuch hua.", "narrator", seed=1)
        self.assertTrue(any(b - a > 0.3 for a, b in audio.detect_silences(with_pause)))
        self.assertTrue(np.array_equal(audio.synth_line("Kaun hai?", "female", seed=4),
                                       audio.synth_line("Kaun hai?", "female", seed=4)))
        hindi = audio.synth_line("आईने में दादी थी।", "elder_female")
        self.assertGreater(audio.duration_of(hindi), 0.8)


if __name__ == "__main__":
    unittest.main()
