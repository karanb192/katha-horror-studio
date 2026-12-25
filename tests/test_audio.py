import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from katha_studio import audio, render, script, sfx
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

    def test_clear_pauses_win_over_expected_line_lengths(self):
        # Equal text weights, very unequal pace: 1 s, 2 s and 3 s of speech. The two
        # 600 ms pauses are the line breaks, not the points a syllable count predicts.
        track = np.concatenate([tone(1.0), silence(0.6), tone(2.0), silence(0.6), tone(3.0)])
        timed = audio.align_lines([1, 1, 1], audio.detect_silences(track),
                                  audio.duration_of(track))
        truth = [(0.0, 1.0), (1.6, 3.6), (4.2, 7.2)]
        for got, (start, end) in zip(timed, truth):
            self.assertAlmostEqual(got["start"], start, delta=0.04)
            self.assertAlmostEqual(got["end"], end, delta=0.04)
            self.assertEqual((got["aligned"], got["method"]), ("pause", "pause_count"))
            self.assertNotIn("check", got, "both readings agree, so nothing is flagged")
        # The weighted search alone now finds these pauses as well.
        start, end = audio.speech_bounds(audio.detect_silences(track), audio.duration_of(track))
        voiced, voiced_total = audio._voiced_map(audio.detect_silences(track), start, end)
        cuts = audio._weighted_cuts([1, 1, 1], voiced, voiced_total)
        self.assertEqual([how for _, _, how in cuts], ["pause", "pause"])
        self.assertAlmostEqual(cuts[0][0], 1.0, delta=0.04)
        self.assertAlmostEqual(cuts[1][0], 3.6, delta=0.04)

    def test_pauses_inside_lines_do_not_pull_the_boundaries(self):
        # Fourteen lines of very different lengths, each with one or two short pauses
        # inside and a pace that drifts from line to line. Every break must land on
        # the pause between lines.
        import random
        rs = random.Random(3)
        weights = [18, 16, 15, 6, 10, 9, 12, 17, 14, 3, 8, 11, 9, 19]
        wrong = takes = 0
        for _ in range(40):
            t, silences, truth = 0.4, [(0.0, 0.4)], []
            for weight in weights:
                begin = t
                length = weight * 0.17 * rs.uniform(0.85, 1.2)
                parts = rs.choice((1, 2, 2, 3))
                for k in range(parts):
                    t += length / parts
                    if k < parts - 1:
                        gap = rs.uniform(0.2, 0.4)
                        silences.append((round(t, 3), round(t + gap, 3)))
                        t += gap
                truth.append((begin, t))
                gap = rs.uniform(0.5, 0.9)
                silences.append((round(t, 3), round(t + gap, 3)))
                t += gap
            timed = audio.align_lines(weights, silences, t)
            takes += 1
            wrong += any(abs(got["start"] - a) > 0.05 or abs(got["end"] - b) > 0.05
                         for got, (a, b) in zip(timed, truth))
        self.assertLessEqual(wrong, 1, f"{wrong} of {takes} takes misaligned")

    def test_agreeing_readings_are_certain(self):
        track = np.concatenate([tone(2.0), silence(0.8), tone(2.2), silence(0.8), tone(1.9)])
        timed = audio.align_lines([1, 1, 1], audio.detect_silences(track),
                                  audio.duration_of(track))
        for got in timed:
            self.assertEqual((got["aligned"], got["method"]), ("pause", "pause_count"))
            self.assertNotIn("check", got)

    def test_a_dramatic_pause_inside_a_line_does_not_move_the_line_breaks(self):
        # Line 1 holds a 0.9 s pause, longer than the 0.4 s gap before line 3. Taking
        # the two longest pauses would split line 1 and merge lines 2 and 3.
        track = np.concatenate([tone(1.5), silence(0.9), tone(1.5), silence(0.8), tone(3.0),
                                silence(0.4), tone(3.0)])
        timed = audio.align_lines([1, 1, 1], audio.detect_silences(track),
                                  audio.duration_of(track))
        truth = [(0.0, 3.9), (4.7, 7.7), (8.1, 11.1)]
        for got, (start, end) in zip(timed, truth):
            self.assertAlmostEqual(got["start"], start, delta=0.04)
            self.assertAlmostEqual(got["end"], end, delta=0.04)
            self.assertEqual((got["aligned"], got["method"]), ("pause", "weighted"))
        self.assertTrue(any(got.get("check") for got in timed), "the disagreement is shown")

    def test_pause_count_ignores_shorter_pauses_inside_lines(self):
        lengths = [1.2, 2.6, 0.8, 2.0]
        pieces = []
        for length in lengths:
            pieces += [tone(length * 0.4), silence(0.3), tone(length * 0.6), silence(0.8)]
        track = np.concatenate(pieces[:-1])
        timed = audio.align_lines([1.2, 2.6, 0.8, 2.0], audio.detect_silences(track),
                                  audio.duration_of(track))
        self.assertTrue(all(t["method"] == "pause_count" for t in timed))
        self.assertFalse(any(t.get("check") for t in timed))
        t = 0.0
        for got, length in zip(timed, lengths):
            self.assertAlmostEqual(got["start"], t, delta=0.04)
            self.assertAlmostEqual(got["end"], t + length + 0.3, delta=0.04)
            t += length + 0.3 + 0.8

    def test_pause_count_needs_the_pauses_to_stand_out(self):
        # Two pauses for three lines, but one sits inside line 1 and the line lengths
        # would be absurd: fall back to the weighted search.
        track = np.concatenate([tone(0.3), silence(0.5), tone(0.3), silence(0.5), tone(9.0)])
        silences = audio.detect_silences(track)
        timed = audio.align_lines([10, 10, 10], silences, audio.duration_of(track))
        self.assertTrue(all(t["method"] == "weighted" for t in timed))
        # Pauses of similar length give no count signal either.
        even = np.concatenate([tone(1.0), silence(0.4), tone(1.0), silence(0.45), tone(1.0),
                               silence(0.42), tone(1.0)])
        timed = audio.align_lines([1, 1, 1], audio.detect_silences(even),
                                  audio.duration_of(even))
        self.assertTrue(all(t["method"] == "weighted" for t in timed))

    def test_alignment_refuses_a_take_with_no_speech(self):
        quiet = silence(3.0)
        with self.assertRaises(StudioError):
            audio.align_lines([1, 1, 1], audio.detect_silences(quiet), 3.0)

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

    def test_span_effect_leaves_the_neighbouring_speakers_alone(self):
        # Continuous 6 kHz tone: far outside the behind-glass band, so any filtering of
        # a neighbour shows up as a level drop.
        t = np.arange(SR * 2) / SR
        dry = (0.3 * np.sin(2 * np.pi * 6000 * t)).astype(np.float32)
        for fx in ("behind_glass", "radio"):
            wet = dry.copy()
            audio.apply_voice_fx_span(wet, 0.5, 1.0, fx)

            def level_change(a: float, b: float) -> float:
                i, j = int(a * SR), int(b * SR)
                return 20 * np.log10(np.sqrt(np.mean(wet[i:j] ** 2))
                                     / np.sqrt(np.mean(dry[i:j] ** 2)))
            self.assertTrue(np.array_equal(wet[:int(0.5 * SR)], dry[:int(0.5 * SR)]), fx)
            self.assertAlmostEqual(level_change(1.005, 1.105), 0.0, delta=0.5, msg=fx)
            self.assertAlmostEqual(level_change(1.2, 2.0), 0.0, delta=1e-6, msg=fx)
            self.assertLess(level_change(0.55, 0.95), -6.0, fx)
            after_tail = int((1.0 + audio.FX_TAIL) * SR) + 2
            self.assertTrue(np.array_equal(wet[after_tail:], dry[after_tail:]), fx)

    def test_span_effect_may_only_reach_into_silence(self):
        track = np.concatenate([tone(1.0, 6000), silence(0.2), tone(1.0, 900), silence(0.2),
                                tone(1.0, 6000)])
        dry = track.copy()
        audio.apply_voice_fx_span(track, 1.2, 2.2, "behind_glass", lead=0.06, trail=0.06)
        self.assertTrue(np.array_equal(track[:int(1.14 * SR) - 1], dry[:int(1.14 * SR) - 1]))
        third = slice(int(2.4 * SR), int(3.4 * SR))
        self.assertAlmostEqual(float(np.sqrt(np.mean(track[third] ** 2))),
                               float(np.sqrt(np.mean(dry[third] ** 2))), delta=1e-3)
        self.assertGreater(float(np.abs(track[int(2.21 * SR):int(2.3 * SR)]).max()), 1e-4)

    def test_hot_filtered_dialogue_is_scaled_not_clipped(self):
        # A loud 520 Hz line gains peak level through the filter and its echoes.
        story = short_story()
        with tempfile.TemporaryDirectory() as tmp:
            clips_dir = Path(tmp) / "clips"
            clips_dir.mkdir()
            for i, (freq, amp) in enumerate(((220, 0.4), (520, 0.95), (180, 0.4)), start=1):
                audio.save_wav(clips_dir / f"{i:02d}.wav", tone(1.0, freq, amp))
            clips = [audio.trim_silence(audio.load_audio(clips_dir / f"{i:02d}.wav"))
                     for i in (1, 2, 3)]
            floating, _ = audio.assemble_clips(story, clips)
            self.assertGreater(float(np.max(np.abs(floating))), 1.0)
            timeline = audio.analyze(story, Path(tmp) / "project", audio=clips_dir)
            saved = audio.load_audio(Path(tmp) / "project" / "audio" / "voice.wav")
        self.assertLess(timeline["voice"]["scaled_db"], -0.5)
        self.assertGreater(timeline["voice"]["peak"], 1.0)
        self.assertLessEqual(float(np.max(np.abs(saved))), audio.VOICE_PEAK + 1e-3)
        self.assertEqual(audio.clipped_samples(saved), 0)
        self.assertEqual(timeline["voice"]["source_clipped_samples"], 0)
        # Same waveform, only quieter: the stored track is the float track times one gain.
        n = min(len(saved), len(floating))
        gain = 10 ** (timeline["voice"]["scaled_db"] / 20)
        self.assertLess(float(np.max(np.abs(saved[:n] - floating[:n] * gain))), 2e-3)

    def test_a_clipped_recording_is_reported(self):
        flat = np.clip(tone(1.0, 220, 3.0), -1.0, 1.0)
        self.assertGreater(audio.clipped_samples(flat), 1000)
        self.assertEqual(audio.clipped_samples(tone(1.0, 220, 1.0)), 0)
        story = short_story()
        with tempfile.TemporaryDirectory() as tmp:
            take = Path(tmp) / "take.wav"
            audio.save_wav(take, np.concatenate([flat, silence(0.7), tone(1.0), silence(0.7),
                                                 tone(1.0)]))
            timeline = audio.analyze(story, Path(tmp) / "project", audio=take)
        self.assertGreater(timeline["voice"]["source_clipped_samples"], 1000)
        self.assertTrue(any("clipped" in w for w in timeline["warnings"]))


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
        # Clip 1 is trimmed to its speech plus the 30 ms kept on each side; clips 2 and 3
        # have no padding. The behind-glass echo on line 2 is not part of the line.
        for line, length in zip(timeline["lines"], [lengths[0] + 0.06, lengths[1], lengths[2]]):
            self.assertAlmostEqual(line["end"] - line["start"], length, delta=0.04)
            self.assertEqual(line["aligned"], "exact")
        voice = audio.load_audio(Path(self.tmp) / "clips_project" / "audio" / "voice.wav")
        end = timeline["lines"][1]["end"]
        tail = voice[int((end + 0.01) * SR):int((end + audio.FX_TAIL - 0.01) * SR)]
        self.assertGreater(float(np.abs(tail).max()), 0.003, "echo tail after the line")
        after = voice[int((end + audio.FX_TAIL + 0.02) * SR):int((end + 0.5) * SR)]
        self.assertLess(float(np.abs(after).max()), 1e-4, "silence once the echo is over")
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

    def test_silent_audio_is_refused_with_the_file_and_line(self):
        story = self.story
        quiet = Path(self.tmp) / "silent_take.wav"
        audio.save_wav(quiet, silence(3.0))
        with self.assertRaises(StudioError) as ctx:
            audio.analyze(story, Path(self.tmp) / "silent_project", audio=quiet)
        self.assertIn("silent_take.wav", str(ctx.exception))
        self.assertFalse((Path(self.tmp) / "silent_project" / "timeline.json").exists())
        hiss = Path(self.tmp) / "hiss.wav"
        noise = np.random.default_rng(5).standard_normal(SR * 3).astype(np.float32) * 0.0008
        audio.save_wav(hiss, noise)
        with self.assertRaises(StudioError):
            audio.analyze(story, Path(self.tmp) / "hiss_project", audio=hiss)
        clips_dir = Path(self.tmp) / "one_silent"
        clips_dir.mkdir()
        audio.save_wav(clips_dir / "01.wav", tone(1.0))
        audio.save_wav(clips_dir / "02.wav", silence(1.0))
        audio.save_wav(clips_dir / "03.wav", tone(1.0))
        with self.assertRaises(StudioError) as ctx:
            audio.analyze(story, Path(self.tmp) / "silent_clip_project", audio=clips_dir)
        self.assertIn("02.wav", str(ctx.exception))
        self.assertIn("line 02", str(ctx.exception))
        self.assertEqual(audio.voiced_seconds(silence(1.0)), 0.0)
        self.assertAlmostEqual(audio.voiced_seconds(np.concatenate(
            [silence(0.5), tone(1.0), silence(0.5)])), 1.0, delta=0.06)
        self.assertEqual(len(audio.trim_silence(silence(1.0))), SR)

    def test_a_take_too_short_for_the_script_is_refused(self):
        blip = Path(self.tmp) / "blip.wav"
        audio.save_wav(blip, np.concatenate([silence(0.2), tone(0.1), silence(0.2)]))
        with self.assertRaises(StudioError) as ctx:
            audio.analyze(self.story, Path(self.tmp) / "blip_project", audio=blip)
        self.assertIn("line", str(ctx.exception))
        self.assertFalse((Path(self.tmp) / "blip_project" / "timeline.json").exists())

    def test_timeline_invariants_are_enforced(self):
        timeline = audio.analyze(self.story, Path(self.tmp) / "invariants", tts="formant")
        audio.check_timeline(timeline)
        self.check_timeline(timeline)

        def broken(mutate) -> str:
            copy_ = read_json(Path(self.tmp) / "invariants" / "timeline.json")
            mutate(copy_)
            with self.assertRaises(StudioError) as ctx:
                audio.check_timeline(copy_)
            return str(ctx.exception)
        self.assertIn("line 02", broken(lambda t: t["lines"][1].update(end=t["lines"][1]["start"])))
        self.assertIn("starts before", broken(
            lambda t: t["lines"][1].update(start=t["lines"][0]["end"] - 0.5)))
        self.assertIn("s02", broken(lambda t: t["scenes"][1].update(start=t["scenes"][1][
            "start"] + 0.4)))
        self.assertIn("screen time", broken(
            lambda t: t["scenes"][2].update(end=t["scenes"][2]["start"])))
        self.assertIn("whole soundtrack", broken(lambda t: t.update(duration=t["duration"] + 2)))

    def test_over_long_audio_is_refused_before_decoding(self):
        long_take = Path(self.tmp) / "long.wav"
        audio.save_wav(long_take, tone(3.0))
        with self.assertRaises(StudioError) as ctx:
            audio.load_audio(long_take, max_seconds=2.0)
        self.assertIn("long.wav", str(ctx.exception))
        self.assertEqual(len(audio.load_audio(long_take, max_seconds=4.0)), SR * 3)
        self.assertAlmostEqual(audio.probe_duration(long_take), 3.0, delta=0.01)

    def test_duplicate_and_extra_clips(self):
        folder = Path(self.tmp) / "dupes"
        (folder / "05.wav").mkdir(parents=True)
        for name in ("1.wav", "01.mp3", "02.wav", "03.wav"):
            (folder / name).write_bytes(b"x")
        with self.assertRaises(StudioError) as ctx:
            audio.find_clips(folder, 3)
        self.assertIn("1.wav", str(ctx.exception))
        self.assertIn("01.mp3", str(ctx.exception))
        (folder / "01.mp3").unlink()
        (folder / "04_old.wav").write_bytes(b"x")
        notes: list[str] = []
        self.assertEqual([p.name for p in audio.find_clips(folder, 3, notes)],
                         ["1.wav", "02.wav", "03.wav"])
        self.assertEqual(len(notes), 1)
        self.assertIn("04_old.wav", notes[0])
        self.assertNotIn("05.wav", notes[0])

    def test_fallback_uses_one_engine_for_the_whole_story(self):
        real = audio.system_tts
        calls = []

        def flaky(text, language, voice, sr=SR):
            calls.append(text)
            return tone(0.5) if len(calls) == 1 else None
        try:
            audio.system_tts = flaky
            clips, engine = audio.fallback_clips(self.story, tts="auto")
            self.assertEqual(engine, "formant")
            formant, _ = audio.fallback_clips(self.story, tts="formant")
            for a, b in zip(clips, formant):
                self.assertTrue(np.array_equal(a, b))
            calls.clear()
            with self.assertRaises(StudioError) as ctx:
                audio.fallback_clips(self.story, tts="system")
            self.assertIn("line 02", str(ctx.exception))
            audio.system_tts = lambda text, language, voice, sr=SR: tone(0.4)
            clips, engine = audio.fallback_clips(self.story, tts="system")
            self.assertEqual((engine, len(clips)), ("system", 3))
        finally:
            audio.system_tts = real

    def test_knocks_get_room_before_the_next_line_in_assembled_audio(self):
        story = short_story()
        story["scenes"][0]["sfx"] = ["drone", "knock@after_line"]
        story["scenes"][0]["visual"]["knock"] = 3
        voice, timed = audio.assemble_clips(story, [tone(1.0), tone(1.0), tone(1.0)])
        timeline, _ = audio.build_timeline(story, voice, timed, {"mode": "clips"})
        audio.check_timeline(timeline)
        knock = next(c for c in timeline["sfx_cues"] if c["scene"] == "s01"
                     and c["name"] == "knock")
        last = knock["time"] + sfx.knock_span(knock["count"])
        self.assertLessEqual(last, timeline["lines"][1]["start"])
        self.assertLessEqual(last, knock["scene_end"] + 1e-6, "the cut waits for the knocks")
        self.assertEqual(timeline["warnings"], [])
        hits = render._scene_hits(timeline)
        self.assertEqual(len([h for h in hits["s01"] if h[1] == 13.0]), 3)
        self.assertNotIn(13.0, [h[1] for h in hits.get("s02", ())])
        # An explicit pause that is too short is stretched as well.
        story["scenes"][0]["lines"][0]["pause_after"] = 0.2
        voice, timed = audio.assemble_clips(story, [tone(1.0), tone(1.0), tone(1.0)])
        self.assertGreaterEqual(timed[1]["start"] - timed[0]["end"], 1.2)

    def test_tight_single_take_warns_and_shakes_the_scene_on_screen(self):
        flagship = script.scaffold("dadi-aaina", "hinglish")
        clips, _ = audio.fallback_clips(flagship, tts="formant")
        take = [silence(0.5)]
        for clip in clips:
            take += [clip, silence(0.4)]
        path = Path(self.tmp) / "tight.wav"
        audio.save_wav(path, np.concatenate(take))
        timeline = audio.analyze(flagship, Path(self.tmp) / "tight", audio=path)
        self.assertTrue(any("line 03" in w and "line 04" in w for w in timeline["warnings"]))
        self.assertEqual(timeline["source"]["check_lines"], [])
        knock = next(c for c in timeline["sfx_cues"] if c["scene"] == "s03"
                     and c["name"] == "knock")
        times = [knock["time"] + k * sfx.KNOCK_GAP for k in range(knock["count"])]
        cut = knock["scene_end"]
        self.assertTrue(any(t > cut for t in times), "this take leaves no room for the knocks")
        hits = render._scene_hits(timeline)
        shown = [round(cut + rel, 2) for rel, strength in hits["s04"] if strength == 13.0]
        for t in times:
            if t > cut:
                self.assertIn(round(t, 2), shown)
        spans = {s["id"]: s for s in timeline["scenes"]}
        for scene_id, scene_hits in hits.items():
            for rel, _ in scene_hits:
                self.assertLess(spans[scene_id]["start"] + rel, spans[scene_id]["end"])

    def test_ambiguous_pauses_are_reported_to_the_creator(self):
        # A 0.9 s pause inside line 1 is longer than the 0.4 s gap before line 3, so the
        # longest pauses and the expected line lengths point at different breaks.
        path = Path(self.tmp) / "dramatic.wav"
        audio.save_wav(path, np.concatenate([tone(1.5), silence(0.9), tone(1.5), silence(0.8),
                                             tone(3.0), silence(0.4), tone(3.0)]))
        story = short_story()
        for scene in story["scenes"][:3]:
            scene["lines"][0]["text"] = "Ek do teen chaar."
            scene["lines"][0].pop("voice_fx", None)
        timeline = audio.analyze(story, Path(self.tmp) / "dramatic", audio=path)
        self.assertEqual(timeline["source"]["alignment"], "weighted")
        self.assertEqual(timeline["source"]["check_lines"], [1, 2, 3])
        self.assertTrue(all(line.get("check") for line in timeline["lines"]))
        self.assertTrue(any("read two ways" in w for w in timeline["warnings"]))
        for line, (start, end) in zip(timeline["lines"], [(0.0, 3.9), (4.7, 7.7), (8.1, 11.1)]):
            self.assertAlmostEqual(line["start"], start, delta=0.05)
            self.assertAlmostEqual(line["end"], end, delta=0.05)
        self.check_timeline(timeline)
        clean = Path(self.tmp) / "clean_take.wav"
        audio.save_wav(clean, np.concatenate([tone(2.0), silence(0.8), tone(2.2), silence(0.8),
                                              tone(1.9)]))
        sure = audio.analyze(story, Path(self.tmp) / "clean_take", audio=clean)
        self.assertEqual(sure["source"]["alignment"], "pause_count")
        self.assertEqual(sure["source"]["check_lines"], [])
        self.assertFalse(any("read two ways" in w for w in sure["warnings"]))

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
