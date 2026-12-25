import copy
import unittest

from katha_studio import script, stories
from katha_studio.util import StudioError
from katha_studio.visuals.captions import MAX_CHUNK_CHARS, MAX_CHUNK_WORDS, split_chunks

from helpers import short_story


class FlagshipStoryTests(unittest.TestCase):
    def test_all_three_languages_are_valid_and_cut_on_the_same_beats(self):
        variants = {lang: script.scaffold("dadi-aaina", lang) for lang in script.LANGUAGES}
        for lang, story in variants.items():
            errors, warnings = script.validate_story(story)
            self.assertEqual(errors, [], lang)
            self.assertEqual(warnings, [], lang)
            self.assertNotIn("draft", story)
        shapes = {lang: [(s["id"], s["beat"], s["visual"]["preset"], len(s["lines"]))
                         for s in story["scenes"]] for lang, story in variants.items()}
        self.assertEqual(shapes["hinglish"], shapes["english"])
        self.assertEqual(shapes["hinglish"], shapes["hindi"])
        self.assertEqual(set(stories.flagship_languages()), set(script.LANGUAGES))

    def test_structure_is_hook_escalation_double_twist(self):
        story = script.scaffold("dadi-aaina", "hinglish")
        beats = [s["beat"] for s in story["scenes"]]
        self.assertEqual(beats[0], "hook")
        self.assertIn("escalation", beats)
        self.assertLess(beats.index("escalation"), beats.index("twist_1"))
        self.assertLess(beats.index("twist_1"), beats.index("twist_2"))
        self.assertEqual(beats[-1], "sting")

    def test_speakers_effects_and_runtime(self):
        story = script.scaffold("dadi-aaina", "hinglish")
        lines = script.story_lines(story)
        speakers = {line["speaker"] for line in lines}
        self.assertEqual(speakers, {"NARRATOR", "MAA", "MIRROR_DADI", "CHINTU"})
        glass = [line for line in lines if line.get("voice_fx") == "behind_glass"]
        self.assertTrue(glass)
        self.assertTrue(all(line["speaker"] == "MIRROR_DADI" for line in glass))
        self.assertEqual(story["target_duration_s"], 60)
        self.assertTrue(50 <= script.estimate_duration(story) <= 72)
        self.assertEqual([line["index"] for line in lines], list(range(1, len(lines) + 1)))

    def test_languages_use_the_right_script(self):
        hindi = script.scaffold("dadi-aaina", "hindi")
        hinglish = script.scaffold("dadi-aaina", "hinglish")
        english = script.scaffold("dadi-aaina", "english")
        self.assertTrue(any("\u0900" <= ch <= "\u097f" for ch in hindi["scenes"][0]["lines"][0]
                            ["text"]))
        for line in script.story_lines(hinglish) + script.story_lines(english):
            self.assertTrue(line["text"].isascii(), line["text"])
        self.assertIn("mirror", english["scenes"][0]["lines"][0]["text"].lower())

    def test_captions_are_short_with_highlights_present(self):
        for lang in script.LANGUAGES:
            for line in script.story_lines(script.scaffold("dadi-aaina", lang)):
                self.assertTrue(line["highlight"], line["text"])
                for chunk in split_chunks(line["caption"]):
                    self.assertLessEqual(len(chunk.split()), MAX_CHUNK_WORDS)
                    self.assertLessEqual(len(chunk), MAX_CHUNK_CHARS)

    def test_uses_every_required_camera_mood_and_sfx(self):
        story = script.scaffold("dadi-aaina", "hinglish")
        cameras = {s["camera"] for s in story["scenes"]}
        moods = {s["mood"] for s in story["scenes"]}
        cues = {script.normalize_cue(c)["name"] for s in story["scenes"] for c in s["sfx"]}
        self.assertTrue({"zoom_in", "slow_push", "shake", "static", "pan_left"} <= cameras)
        self.assertEqual(moods, {"diya_warm", "mirror_cold", "reveal_flash", "dark_dread"})
        self.assertTrue({"drone", "heartbeat", "creak", "breath_fog", "heavy_hit"} <= cues)


class SchemaTests(unittest.TestCase):
    def test_enumerations_match_the_documented_vocabulary(self):
        from katha_studio.visuals.compose import CAMERAS
        from katha_studio.visuals.lighting import MOODS
        for name in ("zoom_in", "pan_up", "pan_left", "slow_push", "shake", "static"):
            self.assertIn(name, CAMERAS)
        for name in ("diya_warm", "mirror_cold", "reveal_flash", "dark_dread"):
            self.assertIn(name, MOODS)
        for name in ("drone", "heartbeat", "creak", "breath_fog", "heavy_hit"):
            self.assertIn(name, script.SFX_NAMES)
        self.assertIn("behind_glass", script.VOICE_FX)
        self.assertEqual(script.LANGUAGES, ("hinglish", "hindi", "english"))

    def test_split_and_add_marks_round_trip(self):
        plain, marks = script.split_marks("EK HI *AAINA* THA | *RO RAHI THI!*")
        self.assertEqual(plain, "EK HI AAINA THA | RO RAHI THI!")
        self.assertEqual(marks, ["AAINA", "RO RAHI THI!"])
        self.assertEqual(script.add_marks(plain, marks), "EK HI *AAINA* THA | *RO RAHI THI!*")

    def test_make_line_generates_a_caption_when_missing(self):
        line = script.make_line("NARRATOR", "Darwaze ke bahar teen jodi chappal thi.")
        self.assertTrue(line["caption"].isupper())
        for chunk in split_chunks(line["caption"]):
            self.assertLessEqual(len(chunk.split()), MAX_CHUNK_WORDS)

    def test_normalize_cue_forms(self):
        self.assertEqual(script.normalize_cue("drone"),
                         {"name": "drone", "at": 0.0, "gain_db": 0.0})
        self.assertEqual(script.normalize_cue("knock@1.5")["at"], 1.5)
        self.assertEqual(script.normalize_cue("knock@after_line")["at"], "after_line")
        cue = script.normalize_cue({"name": "knock", "at": 0.4, "gain_db": -3, "count": 2})
        self.assertEqual((cue["at"], cue["gain_db"], cue["count"]), (0.4, -3.0, 2))


class MarkdownTests(unittest.TestCase):
    def test_round_trip_preserves_every_scene(self):
        for lang in script.LANGUAGES:
            story = script.scaffold("dadi-aaina", lang)
            again = script.parse_markdown(script.to_markdown(story), base=story)
            self.assertEqual(again["scenes"], story["scenes"], lang)
            self.assertEqual(again["title"], story["title"])
            self.assertEqual(again["characters"], story["characters"])
            self.assertEqual(again["thumbnail_text"], story["thumbnail_text"])

    def test_parses_a_hand_written_script(self):
        text = """
# Kuen Ki Awaaz

- id: kuen-test
- language: hinglish
- style: indian_village
- duration: 20
- thumbnail: KUEN MEIN | *KAUN* BOLA?
- cast: DADI=dadi/elder_female

## s01 | hook | well_night | slow_push | moon_blue | sfx: drone, wind | overlays: fog
[NARRATOR] Hamara kuan jawab deta hai.
=> KUAN *JAWAB* DETA HAI

## s02 | twist_1 | closeup | zoom_in | mirror_cold | sfx: heartbeat, heavy_hit@0.2
@visual {"who": "dadi", "expression": "scared"}
[DADI fx=behind_glass pause=0.8] Rassi mat chhodna.
=> *RASSI* MAT CHHODNA

## s03 | twist_2 | well_night | shake | dark_dread | sfx: creak
@visual {"hand": true}
[NARRATOR] Neeche se kisi ne rassi kheenchi.

## s04 | sting | end_card | static | dark_dread
@hold 1.5
"""
        story = script.parse_markdown(text)
        self.assertEqual(script.validate_story(story)[0], [])
        self.assertEqual(story["title"], "Kuen Ki Awaaz")
        self.assertEqual(story["target_duration_s"], 20)
        self.assertEqual(story["characters"]["DADI"], {"look": "dadi",
                                                       "voice": "elder_female"})
        s1, s2, s3, s4 = story["scenes"]
        self.assertEqual((s1["camera"], s1["mood"], s1["sfx"], s1["overlays"]),
                         ("slow_push", "moon_blue", ["drone", "wind"], ["fog"]))
        self.assertEqual(s1["lines"][0]["highlight"], ["JAWAB"])
        self.assertEqual(s2["visual"], {"preset": "closeup", "who": "dadi",
                                        "expression": "scared"})
        self.assertEqual(s2["lines"][0]["voice_fx"], "behind_glass")
        self.assertEqual(s2["lines"][0]["pause_after"], 0.8)
        self.assertEqual(s2["sfx"], ["heartbeat", "heavy_hit@0.2"])
        self.assertTrue(s3["lines"][0]["caption"])
        self.assertEqual(s4["hold_s"], 1.5)
        self.assertEqual(s4["lines"], [])

    def test_bad_visual_json_is_reported(self):
        with self.assertRaises(StudioError):
            script.parse_markdown("# T\n## s01 | hook | closeup\n@visual {oops}\n")

    def test_voiceover_sheet_numbers_every_line(self):
        story = script.scaffold("dadi-aaina", "hinglish")
        sheet = script.voiceover_text(story)
        for line in script.story_lines(story):
            self.assertIn(f'{line["index"]:02d} [{line["speaker"]}] {line["text"]}', sheet)
        self.assertIn("behind-glass", sheet)


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.story = short_story()

    def errors(self, mutate) -> list[str]:
        story = copy.deepcopy(self.story)
        mutate(story)
        return script.validate_story(story)[0]

    def test_fixture_is_valid(self):
        self.assertEqual(script.validate_story(self.story), ([], []))

    def test_rejects_unknown_vocabulary(self):
        cases = {
            "camera": lambda s: s["scenes"][0].update(camera="dolly"),
            "mood": lambda s: s["scenes"][0].update(mood="sunny"),
            "sfx": lambda s: s["scenes"][0].update(sfx=["laser"]),
            "preset": lambda s: s["scenes"][0].update(visual={"preset": "spaceship"}),
            "overlay": lambda s: s["scenes"][0].update(overlays=["confetti"]),
            "beat": lambda s: s["scenes"][1].update(beat="middle"),
            "voice_fx": lambda s: s["scenes"][0]["lines"][0].update(voice_fx="robot"),
            "language": lambda s: s.update(language="klingon"),
            "style": lambda s: s.update(style="space_opera"),
        }
        for word, mutate in cases.items():
            errors = self.errors(mutate)
            self.assertTrue(errors, word)

    def test_rejects_bad_speaker_tags_and_empty_text(self):
        self.assertTrue(self.errors(lambda s: s["scenes"][0]["lines"][0].update(
            speaker="narrator")))
        self.assertTrue(self.errors(lambda s: s["scenes"][0]["lines"][0].update(text="  ")))

    def test_rejects_long_captions_and_missing_highlights(self):
        long_caption = "YEH CAPTION BAHUT HI ZYADA LAMBA HO GAYA HAI"
        self.assertTrue(any("too long" in e for e in self.errors(
            lambda s: s["scenes"][0]["lines"][0].update(caption=long_caption, highlight=[]))))
        self.assertTrue(any("highlight" in e for e in self.errors(
            lambda s: s["scenes"][0]["lines"][0].update(highlight=["BHOOT"]))))

    def test_requires_hook_first_and_both_twists(self):
        self.assertTrue(any("hook" in e for e in self.errors(
            lambda s: s["scenes"][0].update(beat="setup"))))
        self.assertTrue(any("twist" in e for e in self.errors(
            lambda s: s["scenes"][2].update(beat="outro"))))

        def swap(story):
            story["scenes"][1]["beat"], story["scenes"][2]["beat"] = "twist_2", "twist_1"
        self.assertTrue(any("before" in e for e in self.errors(swap)))

    def test_only_the_final_scene_may_be_silent(self):
        self.assertTrue(any("silent" in e for e in self.errors(
            lambda s: s["scenes"][1].update(lines=[]))))
        self.assertTrue(any("hold_s" in e for e in self.errors(
            lambda s: s["scenes"][3].pop("hold_s"))))

    def test_duplicate_scene_ids_are_rejected(self):
        self.assertTrue(any("duplicate" in e for e in self.errors(
            lambda s: s["scenes"][1].update(id="s01"))))

    def test_fiction_is_never_badged_as_true(self):
        claims = ["A True Story", "Based on a true incident", "Sacchi Ghatna",
                  "real story from my village", "सच्ची घटना"]
        for claim in claims:
            self.assertTrue(any("fiction" in e for e in self.errors(
                lambda s, c=claim: s.update(title=c))), claim)
        self.assertTrue(any("fiction" in e for e in self.errors(
            lambda s: s["scenes"][0]["lines"][0].update(text="Yeh ek sacchi kahani hai."))))
        self.assertTrue(any("fiction" in e for e in self.errors(
            lambda s: s.update(upload={"titles": ["Real Incident | Horror"]}))))

    def test_ensure_valid_raises_with_every_problem_listed(self):
        story = copy.deepcopy(self.story)
        story["scenes"][0]["camera"] = "dolly"
        story["scenes"][0]["mood"] = "sunny"
        with self.assertRaises(StudioError) as ctx:
            script.ensure_valid(story)
        self.assertIn("camera", str(ctx.exception))
        self.assertIn("mood", str(ctx.exception))

    def test_warns_about_unknown_speaker_and_long_hook(self):
        story = copy.deepcopy(self.story)
        story["scenes"][0]["lines"][0]["speaker"] = "STRANGER"
        story["scenes"][0]["lines"][0]["text"] = " ".join(["shabd"] * 30)
        errors, warnings = script.validate_story(story)
        self.assertEqual(errors, [])
        self.assertTrue(any("STRANGER" in w for w in warnings))
        self.assertTrue(any("hook" in w for w in warnings))


if __name__ == "__main__":
    unittest.main()
