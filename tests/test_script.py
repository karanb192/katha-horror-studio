import copy
import tempfile
import unittest
from pathlib import Path

from katha_studio import package, script, stories, studio, topics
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
        self.assertEqual(script.normalize_cue("knock@after_line x2 -9dB"),
                         {"name": "knock", "at": "after_line", "gain_db": -9.0, "count": 2})

    def test_cue_text_form_is_lossless(self):
        for cue in ("drone", "heavy_hit@0.2", "knock@after_line", "knock@0.4 x2 -9dB",
                    {"name": "knock", "at": 1.25, "count": 5, "gain_db": 3},
                    {"name": "creak", "gain_db": -4.5}):
            self.assertEqual(script.normalize_cue(script.format_cue(cue)),
                             script.normalize_cue(cue), cue)

    def test_malformed_cues_are_named_not_guessed(self):
        for cue in ("knock@later", "knock@-1", "knock@inf", "laser", "drone x2", "knock x0",
                    "knock x99", "knock loud", "knock +90dB", "", 5, None,
                    {"name": "knock", "count": "two"}, {"name": "knock", "at": "soon"},
                    {"name": "knock", "gain_db": float("nan")},
                    {"name": "knock", "volume": 3}):
            with self.assertRaises(StudioError, msg=repr(cue)):
                script.normalize_cue(cue)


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

    def test_malformed_markdown_names_the_line(self):
        head = "# T\n## s01 | hook | closeup\n"
        cases = {"[MAA pause=oops] Hello": "pause", "[MAA pause=inf] Hello": "pause",
                 "[MAA speed=2] Hello": "speed", "@visual 3": "@visual",
                 "@visual [1, 2]": "@visual", "@hold soon": "@hold"}
        for line, word in cases.items():
            with self.assertRaises(StudioError, msg=line) as ctx:
                script.parse_markdown(head + line + "\n")
            self.assertIn(word, str(ctx.exception))
            self.assertIn("line 3", str(ctx.exception))
        with self.assertRaises(StudioError) as ctx:
            script.parse_markdown("# T\n[NARRATOR] Lost before any scene.\n")
        self.assertIn("scene", str(ctx.exception))
        with self.assertRaises(StudioError):
            script.parse_markdown("# T\n- duration: long\n")

    def test_every_catalog_topic_round_trips_in_every_language(self):
        for topic in topics.TOPICS:
            for lang in script.LANGUAGES:
                story = script.scaffold(topic.id, lang)
                again = script.parse_markdown(script.to_markdown(story), base=story)
                self.assertEqual(again["scenes"], story["scenes"], (topic.id, lang))
                for key in ("id", "language", "slug", "characters", "thumbnail_text"):
                    self.assertEqual(again[key], story[key], (topic.id, lang, key))

    def test_structured_cues_survive_the_markdown_view(self):
        story = short_story()
        story["scenes"][0]["sfx"] = ["drone", {"name": "knock", "at": 0.4, "count": 2,
                                               "gain_db": -9}]
        md = script.to_markdown(story)
        self.assertIn("knock@0.4 x2 -9dB", md)
        again = script.parse_markdown(md, base=story)
        self.assertEqual([script.normalize_cue(c) for c in again["scenes"][0]["sfx"]],
                         [script.normalize_cue(c) for c in story["scenes"][0]["sfx"]])
        self.assertEqual(script.audio_fingerprint(again), script.audio_fingerprint(story))

    def test_repeated_highlight_words_round_trip(self):
        story = short_story()
        story["scenes"][0]["lines"][0].update(caption="DADI THI | DADI NAHI",
                                              highlight=["DADI"])
        again = script.parse_markdown(script.to_markdown(story), base=story)
        self.assertEqual(again["scenes"][0]["lines"][0]["highlight"], ["DADI"])
        self.assertEqual(script.split_marks("*DADI* THI | *DADI* NAHI")[1], ["DADI"])

    def test_translation_note_clears_when_its_line_is_removed(self):
        draft = script.scaffold("lookout-radio", "hinglish")
        self.assertIn("needs_translation", draft)
        md = script.to_markdown(draft)
        self.assertIn("> TODO:", md)
        kept = script.parse_markdown(md, base=draft)
        self.assertEqual(kept["needs_translation"], draft["needs_translation"])
        done = "\n".join(line for line in md.splitlines() if not line.startswith("> TODO"))
        self.assertNotIn("needs_translation", script.parse_markdown(done, base=draft))
        self.assertNotIn("draft", script.parse_markdown(done, base=draft))

    def test_another_language_does_not_inherit_slug_or_upload_copy(self):
        english = script.to_markdown(script.scaffold("dadi-aaina", "english"))
        hinglish_base = script.scaffold("dadi-aaina", "hinglish")
        story = script.parse_markdown(english, base=hinglish_base)
        self.assertEqual(story["language"], "english")
        self.assertEqual(story["slug"], "dadi-aaina-english")
        self.assertNotIn("upload", story)
        self.assertIn("thumbnail", story)
        other = script.parse_markdown(english.replace("- id: dadi-aaina", "- id: naya-aaina"),
                                      base=hinglish_base)
        self.assertEqual(other["slug"], "naya-aaina-english")
        self.assertNotIn("thumbnail", other)

    def test_init_story_picks_the_base_from_the_script_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "english.md"
            source.write_text(script.to_markdown(script.scaffold("dadi-aaina", "english")),
                              encoding="utf-8")
            project = Path(tmp) / "project"
            result = studio.init_story("dadi-aaina", None, project, from_script=source)
            story = result["story"]
            self.assertEqual((story["language"], story["slug"]),
                             ("english", "dadi-aaina-english"))
            self.assertIn("Animated Horror Story", story["upload"]["titles"][0])
            self.assertEqual(package.upload_copy(story)["titles"],
                             script.scaffold("dadi-aaina", "english")["upload"]["titles"])
            with self.assertRaises(StudioError) as ctx:
                studio.init_story("dadi-aaina", "hindi", project, from_script=source)
            self.assertIn("--lang", str(ctx.exception))

    def test_editing_a_project_keeps_its_own_upload_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            story = studio.init_story("dadi-aaina", "english", project)["story"]
            story["upload"]["titles"][0] = "My Own Title | Animated Horror Story"
            studio.write_json(studio.story_path(project), story)
            studio.init_story("dadi-aaina", "english", project,
                              from_script=project / "script.md")
            again = studio.load_story(project)
            self.assertEqual(again["upload"]["titles"][0],
                             "My Own Title | Animated Horror Story")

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

    def test_fiction_claims_are_caught_on_every_published_surface(self):
        cases = {
            "fiction label": lambda s: s.update(fiction_label="True Story"),
            "starred thumbnail": lambda s: s.update(thumbnail_text="*TRUE* STORY"),
            "hashtag": lambda s: s.update(upload={"hashtags": ["#TrueStory"]}),
            "lowercase hashtag": lambda s: s.update(upload={"hashtags": ["#truestory"]}),
            "hindi hashtag": lambda s: s.update(upload={"hashtags": ["#सच्चीघटना"]}),
            "end card title": lambda s: s["scenes"][3]["visual"].update(title="True Story"),
            "end card cta": lambda s: s["scenes"][3]["visual"].update(
                cta="BASED ON REAL EVENTS"),
            "fog text": lambda s: s["scenes"][0]["visual"].update(text="real_story"),
            "caption": lambda s: s["scenes"][0]["lines"][0].update(
                caption="SACCHI-GHATNA", highlight=[]),
            "pinned comment": lambda s: s.update(upload={"pinned_comment": "A true-story."}),
        }
        for surface, mutate in cases.items():
            self.assertTrue(any("fiction" in e for e in self.errors(mutate)), surface)

    def test_claim_detector_ignores_ordinary_words(self):
        for text in ("KAPDA MAT HATANA", "A real nightmare", "It was true. Story time.",
                     "Original fiction", "Asli darr toh ab shuru hua", "#horrorstory",
                     "surreal-events", "A night of surreal events", "#unrealstory",
                     "An untrue story", "#etherealstories"):
            self.assertFalse(script.claims_true(text), text)
        for text in ("*TRUE* STORY", "#TrueStory", "true_story", "Based On Real Events",
                     "Sacchi_Ghatna", "सच्ची घटना"):
            self.assertTrue(script.claims_true(text), text)

    def test_upload_kit_always_prints_the_fixed_fiction_label(self):
        story = copy.deepcopy(self.story)
        story["fiction_label"] = "True Story"
        with tempfile.TemporaryDirectory() as tmp:
            kit = package.write_upload_kit(story, tmp).read_text(encoding="utf-8")
        self.assertIn("Label: Original fiction", kit)
        self.assertNotIn("True Story", kit.split("PRE-UPLOAD CHECKLIST")[0])

    def test_output_slug_must_stay_a_plain_file_name(self):
        for slug in ("../other", "/tmp/abs", "a/b", "..", "sample", "My Story", "", ".hidden",
                     "x" * 80, 7):
            errors = self.errors(lambda s, v=slug: s.update(slug=v))
            self.assertTrue(any("slug" in e for e in errors), repr(slug))
            story = dict(self.story, slug=slug)
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(StudioError):
                    studio.video_path(tmp, story)
                kit = Path(tmp) / "kit.txt"
                kit.write_text("x")
                with self.assertRaises(StudioError):
                    package.build_package(story, tmp, kit, kit, kit)
                self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["kit.txt"])
        with tempfile.TemporaryDirectory() as tmp:
            path = studio.video_path(tmp, self.story)
            self.assertEqual(path.resolve().parent, Path(tmp).resolve())
            self.assertEqual(path.name, "test-kahani-hinglish.mp4")

    def test_malformed_structures_are_errors_not_crashes(self):
        cases = {
            "null scene": lambda s: s["scenes"].insert(1, None),
            "scene list": lambda s: s.update(scenes="s01"),
            "null line": lambda s: s["scenes"][0]["lines"].append(None),
            "lines not a list": lambda s: s["scenes"][0].update(lines="hello"),
            "reflection string": lambda s: s["scenes"][2]["visual"].update(reflection="dadi"),
            "knock word": lambda s: s["scenes"][0]["visual"].update(knock="two"),
            "knock huge": lambda s: s["scenes"][0]["visual"].update(knock=400),
            "unknown look": lambda s: s["scenes"][1]["visual"].update(who="alien"),
            "unknown expression": lambda s: s["scenes"][1]["visual"].update(
                expression="furious"),
            "unknown viewer": lambda s: s["scenes"][0]["visual"].update(viewer="nobody"),
            "characters string": lambda s: s["scenes"][1].update(
                visual={"preset": "room_characters", "characters": "maa"}),
            "character look": lambda s: s["scenes"][1].update(
                visual={"preset": "room_characters", "characters": [{"who": "alien"}]}),
            "gaze": lambda s: s["scenes"][1]["visual"].update(gaze="left"),
            "scale": lambda s: s["scenes"][1]["visual"].update(scale="big"),
            "visual list": lambda s: s["scenes"][0].update(visual=["closeup"]),
            "infinite hold": lambda s: s["scenes"][3].update(hold_s=float("inf")),
            "text hold": lambda s: s["scenes"][3].update(hold_s="2"),
            "nan pause": lambda s: s["scenes"][0]["lines"][0].update(
                pause_after=float("nan")),
            "text pause": lambda s: s["scenes"][0]["lines"][0].update(pause_after="1"),
            "cue timing": lambda s: s["scenes"][0].update(sfx=["knock@later"]),
            "cue count": lambda s: s["scenes"][0].update(
                sfx=[{"name": "knock", "count": "two"}]),
            "sfx not a list": lambda s: s["scenes"][0].update(sfx="drone"),
            "highlight not a list": lambda s: s["scenes"][0]["lines"][0].update(
                highlight="AAINA"),
            "characters list": lambda s: s.update(characters=["MAA"]),
            "upload text": lambda s: s.update(upload="titles"),
            "duration": lambda s: s.update(target_duration_s="sixty"),
            "title number": lambda s: s.update(title=7),
        }
        for name, mutate in cases.items():
            story = copy.deepcopy(self.story)
            mutate(story)
            errors, _ = script.validate_story(script.finalize(story))
            self.assertTrue(errors, name)
            with self.assertRaises(StudioError, msg=name):
                script.ensure_valid(story)
        self.assertEqual(script.validate_story([1, 2])[0], ["story must be a JSON object"])
        self.assertTrue(script.validate_story(script.finalize({"id": "x", "scenes": [None]}))[0])

    def test_wrong_json_types_never_crash_the_validator_or_the_upload_kit(self):
        # Every value in a story is swapped for each wrong type in turn. The story must
        # either be refused with a message or go on to write a clean upload kit.
        def paths(value, prefix=()):
            if isinstance(value, dict):
                for key, item in value.items():
                    yield prefix + (key,)
                    yield from paths(item, prefix + (key,))
            elif isinstance(value, list):
                for i, item in enumerate(value):
                    yield prefix + (i,)
                    yield from paths(item, prefix + (i,))

        def swap(story, path, replacement):
            node = story
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = replacement

        base = copy.deepcopy(self.story)
        base["upload"] = {"titles": ["Ek | Horror Story"], "description": "Ek kahani.",
                          "hashtags": ["#horrorstory"], "pinned_comment": "Batao."}
        base["thumbnail"] = {"left": {"visual": {"preset": "closeup", "who": "chintu"},
                                      "mood": "diya_warm"},
                             "right": {"visual": {"preset": "mirror_covered"}}}
        self.assertEqual(script.validate_story(base)[0], [])
        wrong = ([1, 2], {"a": 1}, 7, 2.5, None, True, "", "zzz")
        tried = accepted = 0
        with tempfile.TemporaryDirectory() as tmp:
            for path in list(paths(base)):
                for replacement in wrong:
                    story = copy.deepcopy(base)
                    swap(story, path, copy.deepcopy(replacement))
                    tried += 1
                    try:
                        errors, _ = script.validate_story(script.finalize(story))
                        if not errors:
                            accepted += 1
                            script.story_lines(story)
                            script.audio_fingerprint(story)
                            script.render_fingerprint(story)
                            script.to_markdown(story)
                            package.thumbnail_specs(story)
                            package.write_upload_kit(story, tmp)
                    except StudioError:
                        continue
                    except Exception as exc:  # noqa: BLE001
                        self.fail(f"{'.'.join(map(str, path))} = {replacement!r} crashed: "
                                  f"{type(exc).__name__}: {exc}")
        self.assertGreater(tried, 800)
        self.assertGreater(accepted, 50)
        for key, value in (("thumbnail_text", 7), ("upload", {"titles": 5}),
                           ("upload", {"hashtags": ["#ok", 3]}),
                           ("upload", {"description": ["x"]}),
                           ("thumbnail", {"left": {"visual": {"preset": "spaceship"}}}),
                           ("thumbnail", {"right": {"visual": {"preset": "closeup"},
                                                    "mood": ["dark"]}})):
            self.assertTrue(self.errors(lambda s, k=key, v=value: s.update({k: v})), (key, value))

    def test_story_size_limits(self):
        many = lambda s: s.update(scenes=[dict(s["scenes"][0], id=f"s{i:03d}")  # noqa: E731
                                          for i in range(script.MAX_SCENES + 1)])
        self.assertTrue(any("too many" in e for e in self.errors(many)))
        cues = lambda s: s["scenes"][0].update(sfx=["drone"] * 30)  # noqa: E731
        self.assertTrue(any("limit" in e for e in self.errors(cues)))

    def test_audio_fingerprint_tracks_everything_that_shapes_the_soundtrack(self):
        base = script.audio_fingerprint(self.story)
        changes = {
            "speaker": lambda s: s["scenes"][0]["lines"][0].update(speaker="MAA"),
            "text": lambda s: s["scenes"][0]["lines"][0].update(text="Kuch aur."),
            "voice_fx": lambda s: s["scenes"][1]["lines"][0].pop("voice_fx"),
            "pause_after": lambda s: s["scenes"][2]["lines"][0].update(pause_after=0.2),
            "hold_s": lambda s: s["scenes"][3].update(hold_s=3.0),
            "sfx": lambda s: s["scenes"][1].update(sfx=["drone"]),
            "cue gain": lambda s: s["scenes"][0].update(sfx=["drone -6dB"]),
            "knock count": lambda s: s["scenes"][2]["visual"].update(knock=2),
            "cast voice": lambda s: s["characters"]["MAA"].update(voice="child"),
            "scene order": lambda s: s["scenes"].insert(1, s["scenes"].pop(2)),
        }
        for name, mutate in changes.items():
            story = copy.deepcopy(self.story)
            mutate(story)
            self.assertNotEqual(script.audio_fingerprint(story), base, name)
        same = copy.deepcopy(self.story)
        same["scenes"][0]["lines"][0].update(caption="EK HI AAINA", highlight=[])
        same["scenes"][0].update(camera="zoom_in", mood="dark_dread")
        same["scenes"][2]["lines"][0]["pause_after"] = 0.90
        same["upload"] = {"titles": ["Naya Title"]}
        self.assertEqual(script.audio_fingerprint(same), base)
        self.assertNotEqual(script.render_fingerprint(same),
                            script.render_fingerprint(self.story))
        packaged = copy.deepcopy(self.story)
        packaged.update(upload={"titles": ["Naya Title"]}, thumbnail_text="NAYA *HOOK*")
        self.assertEqual(script.render_fingerprint(packaged),
                         script.render_fingerprint(self.story))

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
