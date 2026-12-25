import unittest

import numpy as np
from scipy import ndimage

from katha_studio import audio, mix, sfx
from katha_studio.audio import SR

from helpers import band_energy, short_story, silence, tone


def rms(x) -> float:
    return float(np.sqrt(np.mean(np.asarray(x, np.float64) ** 2)))


class SfxGeneratorTests(unittest.TestCase):
    def test_every_generator_is_clean_and_deterministic(self):
        for name in sfx.SFX_NAMES:
            a = sfx.generate(name, duration=3.0 if name in sfx.BEDS else None, seed=5)
            b = sfx.generate(name, duration=3.0 if name in sfx.BEDS else None, seed=5)
            self.assertEqual(a.dtype, np.float32, name)
            self.assertTrue(np.all(np.isfinite(a)), name)
            self.assertLessEqual(float(np.max(np.abs(a))), 0.95, name)
            self.assertGreater(rms(a), 0.02, name)
            self.assertTrue(np.array_equal(a, b), name)
            self.assertIn(name, sfx.DESCRIPTIONS)

    def test_required_cues_exist(self):
        for name in ("drone", "heartbeat", "creak", "breath_fog", "heavy_hit"):
            self.assertIn(name, sfx.SFX_NAMES)
        with self.assertRaises(KeyError):
            sfx.generate("laser")

    def test_beds_follow_the_requested_duration(self):
        for name in sfx.BEDS:
            self.assertAlmostEqual(len(sfx.generate(name, duration=4.5)) / SR, 4.5, delta=0.01)

    def test_drone_is_a_dark_sub_bed(self):
        d = sfx.drone(6.0)
        low = band_energy(d, 20, 200)
        self.assertGreater(low / band_energy(d, 20, 20000), 0.85)
        self.assertLess(rms(d[:SR // 10]), rms(d[SR * 2:SR * 4]) * 0.5)

    def test_heartbeat_is_low_and_speeds_up(self):
        h = sfx.heartbeat(12.0, bpm_start=60, bpm_end=110)
        self.assertGreater(band_energy(h, 20, 200) / band_energy(h, 20, 20000), 0.9)
        env = ndimage.uniform_filter1d(np.abs(h), int(0.03 * SR))
        peaks = np.flatnonzero((env[1:-1] > env[:-2]) & (env[1:-1] >= env[2:])
                               & (env[1:-1] > env.max() * 0.45)) / SR
        beats = peaks[np.insert(np.diff(peaks) > 0.4, 0, True)]
        self.assertGreaterEqual(len(beats), 10)
        gaps = np.diff(beats)
        self.assertLess(gaps[-3:].mean(), gaps[:3].mean() * 0.85)

    def test_heavy_hit_lands_early_and_decays(self):
        hit = sfx.heavy_hit()
        self.assertLess(int(np.argmax(np.abs(hit))) / SR, 0.5)
        self.assertLess(rms(hit[-SR // 2:]), rms(hit[:SR // 2]) * 0.2)
        self.assertGreater(band_energy(hit, 20, 150) / band_energy(hit, 20, 20000), 0.5)

    def test_breath_is_airy_and_creak_is_woody(self):
        breath = sfx.breath_fog()
        self.assertGreater(band_energy(breath, 500, 8000) / band_energy(breath, 20, 20000), 0.9)
        creak = sfx.creak()
        self.assertGreater(band_energy(creak, 250, 3500) / band_energy(creak, 20, 20000), 0.8)
        self.assertAlmostEqual(len(creak) / SR, 1.6, delta=0.01)

    def test_knock_count_is_audible(self):
        for count in (2, 3):
            k = sfx.knock(count)
            env = ndimage.uniform_filter1d(np.abs(k), int(0.02 * SR))
            loud = np.flatnonzero(env > env.max() * 0.4) / SR
            hits = 1 + int(np.sum(np.diff(loud) > 0.15))
            self.assertEqual(hits, count)


class LoudnessTests(unittest.TestCase):
    def test_bs1770_reference_tone(self):
        t = np.arange(SR * 4) / SR
        sine = np.sin(2 * np.pi * 997 * t).astype(np.float32)
        self.assertAlmostEqual(mix.loudness(sine), -3.01, delta=0.3)
        self.assertAlmostEqual(mix.loudness(sine * 0.1), -23.01, delta=0.3)
        self.assertLess(mix.loudness(np.zeros(SR)), -100)

    def test_normalize_hits_the_target(self):
        voice = np.concatenate([tone(2.0, 300, 0.05), silence(0.5), tone(2.0, 400, 0.05)])
        out, gain_db = mix.normalize_loudness(voice, -16.0)
        self.assertAlmostEqual(mix.loudness(out), -16.0, delta=0.3)
        self.assertGreater(gain_db, 5)

    def test_limiter_never_exceeds_the_ceiling(self):
        rs = np.random.default_rng(0)
        hot = (rs.standard_normal(SR * 2) * 0.9).astype(np.float32)
        hot[SR] = 7.5
        out = mix.limit(hot, 0.89)
        self.assertLessEqual(float(np.max(np.abs(out))), 0.89 + 1e-6)
        quiet = tone(1.0, amp=0.3)
        self.assertTrue(np.allclose(mix.limit(quiet, 0.89), quiet, atol=1e-6))

    def test_ducking_lowers_the_bed_only_under_speech(self):
        voice = np.concatenate([silence(2.0), tone(2.0, 300, 0.4), silence(2.0)])
        envelope = mix.speech_envelope(voice)
        bed = np.full(len(voice), 0.5, np.float32)
        ducked = mix.duck(bed, envelope, -9.0)
        self.assertAlmostEqual(float(ducked[SR // 2]), 0.5, delta=0.01)
        self.assertAlmostEqual(float(ducked[SR * 3]), 0.5 * 10 ** (-9 / 20), delta=0.02)
        self.assertAlmostEqual(float(ducked[int(SR * 5.5)]), 0.5, delta=0.01)
        steps = np.abs(np.diff(ducked))
        self.assertLess(float(steps.max()), 0.001)


class StoryMixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.story = short_story()
        clips, _ = audio.fallback_clips(cls.story, tts="formant")
        cls.voice, timed = audio.assemble_clips(cls.story, clips)
        cls.timeline, cls.track = audio.build_timeline(cls.story, cls.voice, timed,
                                                       {"mode": "fallback"})

    def test_mix_has_headroom_and_the_voice_on_top(self):
        final, report = mix.mix_story(self.track, self.timeline)
        self.assertAlmostEqual(len(final) / SR, self.timeline["duration"], delta=0.01)
        self.assertLessEqual(float(np.max(np.abs(final))), mix.CEILING + 1e-6)
        self.assertEqual(report["clipped_samples"], 0)
        self.assertLessEqual(report["peak_dbfs"], -0.9)
        self.assertTrue(-18.5 <= report["loudness_lufs"] <= -11.5, report)
        self.assertGreaterEqual(report["voice_over_effects_db"], 6.0)
        self.assertEqual(report["sfx_cues"], len(self.timeline["sfx_cues"]))

    def test_effects_are_ducked_beneath_speech(self):
        beds, shots = mix.build_effects(self.timeline)
        envelope = mix.speech_envelope(self.track)
        speaking = envelope > 0.9
        quiet = envelope < 0.05
        ducked = mix.duck(beds, envelope, mix.BED_DUCK_DB)
        self.assertGreater(rms(beds[quiet]), 0)
        ratio = rms(ducked[speaking]) / rms(beds[speaking])
        self.assertAlmostEqual(20 * np.log10(ratio), mix.BED_DUCK_DB, delta=0.8)
        self.assertGreater(rms(shots), 0)

    def test_hot_input_still_cannot_clip(self):
        hot = np.clip(self.track * 40.0, -1.0, 1.0)
        final, report = mix.mix_story(hot, self.timeline)
        self.assertLessEqual(float(np.max(np.abs(final))), mix.CEILING + 1e-6)
        self.assertEqual(report["clipped_samples"], 0)

    def test_quiet_input_is_brought_up(self):
        final, report = mix.mix_story(self.track * 0.02, self.timeline)
        self.assertGreater(report["dialogue_gain_db"], 20)
        self.assertTrue(-18.5 <= report["loudness_lufs"] <= -11.5, report)

    def mix_with_middle_line_at(self, db: float):
        clips, _ = audio.fallback_clips(self.story, tts="formant")
        clips[1] = clips[1] * 10 ** (db / 20)
        voice, timed = audio.assemble_clips(self.story, clips)
        timeline, track = audio.build_timeline(self.story, voice, timed, {"mode": "clips"})
        final, report = mix.mix_story(track, timeline)
        return timeline, track, final, report

    def test_a_quiet_character_is_lifted_back_over_the_effects(self):
        _, _, _, even = self.mix_with_middle_line_at(0)
        self.assertEqual([row["gain_db"] for row in even["line_balance"]], [0.0, 0.0, 0.0])
        self.assertEqual(even["quiet_lines"], [])
        _, _, final, quiet = self.mix_with_middle_line_at(-20)
        middle = quiet["line_balance"][1]
        self.assertAlmostEqual(middle["gain_db"], 20 - mix.LINE_WINDOW_DB, delta=1.5)
        self.assertEqual(quiet["line_balance"][0]["gain_db"], 0.0)
        # Before level matching this line sat about 15 dB under the effects.
        self.assertGreater(middle["voice_over_effects_db"], -1.0)
        self.assertGreater(middle["voice_over_effects_db"],
                           even["line_balance"][1]["voice_over_effects_db"]
                           - mix.LINE_WINDOW_DB - 1.5)
        self.assertEqual(quiet["worst_line"], 2)
        self.assertEqual(quiet["worst_line_voice_over_effects_db"],
                         middle["voice_over_effects_db"])
        self.assertEqual(quiet["quiet_lines"], [])
        self.assertLessEqual(float(np.max(np.abs(final))), mix.CEILING + 1e-6)

    def test_a_line_beyond_the_boost_limit_is_flagged_and_still_ducks_the_bed(self):
        timeline, track, _, report = self.mix_with_middle_line_at(-40)
        self.assertEqual(report["line_balance"][1]["gain_db"], mix.LINE_MAX_BOOST_DB)
        self.assertEqual(report["quiet_lines"], [2])
        self.assertEqual(report["worst_line"], 2)
        line = timeline["lines"][1]
        mid = slice(int((line["start"] + 0.2) * SR), int((line["end"] - 0.2) * SR))
        level_only = mix.speech_envelope(track)
        with_lines = mix.speech_envelope(track, lines=timeline["lines"])
        self.assertLess(float(level_only[mid].mean()), 0.1, "the detector misses the line")
        self.assertGreater(float(with_lines[mid].min()), 0.95)
        outside = slice(int((timeline["lines"][-1]["end"] + 0.8) * SR), len(track))
        self.assertLess(float(with_lines[outside].max()), 0.05)

    def test_a_loud_character_is_pulled_down(self):
        _, _, _, report = self.mix_with_middle_line_at(20)
        self.assertAlmostEqual(report["line_balance"][1]["gain_db"],
                               -min(mix.LINE_MAX_CUT_DB, 20 - mix.LINE_WINDOW_DB), delta=1.5)
        self.assertEqual(report["quiet_lines"], [])

    def test_line_levels_are_measured_per_line(self):
        voice = np.concatenate([tone(1.0, 300, 0.5), silence(0.5), tone(1.0, 300, 0.05)])
        lines = [{"index": 1, "start": 0.0, "end": 1.0}, {"index": 2, "start": 1.5, "end": 2.5},
                 {"index": 3, "start": 1.2, "end": 1.4}]
        levels = mix.line_levels(voice, lines)
        self.assertAlmostEqual(levels[0] - levels[1], 20.0, delta=0.5)
        self.assertIsNone(levels[2])
        # Two lines 20 dB apart end up one window either side of their midpoint.
        matched, gains, quiet = mix.match_line_levels(voice, lines[:2])
        self.assertAlmostEqual(gains[0], -4.0, delta=0.3)
        self.assertAlmostEqual(gains[1], 4.0, delta=0.3)
        self.assertEqual(quiet, [])
        after = mix.line_levels(matched, lines[:2])
        self.assertAlmostEqual(after[0] - after[1], 2 * mix.LINE_WINDOW_DB, delta=0.5)
        close = np.concatenate([tone(1.0, 300, 0.5), silence(0.5), tone(1.0, 300, 0.3)])
        same, gains, _ = mix.match_line_levels(close, lines[:2])
        self.assertEqual(gains, [0.0, 0.0])
        self.assertTrue(np.array_equal(same, close))

    def test_report_carries_upstream_clipping_separately(self):
        timeline = dict(self.timeline, voice={"source_clipped_samples": 321})
        _, report = mix.mix_story(self.track, timeline)
        self.assertEqual(report["source_clipped_samples"], 321)
        self.assertEqual(report["clipped_samples"], 0)
        _, clean = mix.mix_story(self.track, self.timeline)
        self.assertEqual(clean["source_clipped_samples"], 0)

    def test_stinger_is_placed_on_its_cue(self):
        _, shots = mix.build_effects(self.timeline)
        hit = [c for c in self.timeline["sfx_cues"] if c["name"] == "heavy_hit"][0]
        i = int(hit["time"] * SR)
        self.assertGreater(rms(shots[i:i + SR // 2]), rms(shots[max(0, i - SR):max(1, i - SR // 2)])
                           * 3)


if __name__ == "__main__":
    unittest.main()
