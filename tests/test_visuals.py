import os
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from katha_studio import fonts, script, studio
from katha_studio.util import StudioError, open_image, read_json, write_json
from katha_studio.visuals import captions, characters, compose, lighting, scenes, stills
from katha_studio.visuals.svg import document, rasterize

from helpers import short_story

SCALE = 0.25


def arr(img) -> np.ndarray:
    return np.asarray(img.convert("RGB"), np.float32)


class PresetTests(unittest.TestCase):
    def test_flagship_and_catalog_presets_are_registered(self):
        for name in ("mirror_covered", "room_characters", "closeup", "hands_lift_cloth",
                     "mirror_reflection", "fog_glass", "sleeping_cot", "doorway", "end_card",
                     "village_night", "well_night", "door_slippers", "kitchen_rotis",
                     "braid_back", "locked_door", "lookout_tower", "radio_desk", "foggy_road",
                     "corridor_intercom"):
            self.assertIn(name, scenes.PRESETS)

    def test_every_preset_builds_layered_art(self):
        ctx = {"seed": "t", "style": "indian_village", "title": "Test", "language": "english"}
        size = stills.canvas_size(0.125)
        for name in scenes.PRESETS:
            art = scenes.build({"preset": name}, ctx)
            self.assertEqual(art.layers[0].name, "bg", name)
            self.assertTrue({layer.name for layer in art.layers} <= {"bg", "fg", "fx"}, name)
            bg = rasterize(document(art.layers[0].svg), *size)
            self.assertEqual(bg.size, size)
            self.assertEqual(bg.getchannel("A").getextrema()[0], 255, f"{name} bg not opaque")
            self.assertGreater(arr(bg).std(), 4.0, f"{name} bg is blank")
            self.assertEqual(len(art.focus), 2)
            self.assertEqual(len(art.roi), 4)
            for light in art.lights:
                self.assertIn(light["kind"], lighting.LIGHT_COLORS)

    def test_painted_mode_matches_what_each_preset_keeps(self):
        ctx = {"seed": "t", "style": "indian_village", "title": "Test", "language": "english"}
        for name, info in scenes.PRESETS.items():
            self.assertIn(info.painted, scenes.PAINTED_MODES, name)
            art = scenes.build({"preset": name}, ctx)
            keep = art.layers[0].keep
            self.assertEqual(bool(keep), info.painted == "room", name)
            if keep:
                self.assertIn(keep, art.layers[0].svg, name)
        for name in ("hands_lift_cloth", "mirror_reflection", "sleeping_cot", "braid_back"):
            self.assertEqual(scenes.PRESETS[name].painted, "room")
        self.assertEqual(scenes.PRESETS["fog_glass"].painted, "none")
        self.assertEqual(scenes.PRESETS["closeup"].painted, "all")

    def test_unknown_preset_raises(self):
        with self.assertRaises(KeyError):
            scenes.build({"preset": "spaceship"}, {})

    def test_every_look_and_expression_draws(self):
        for who in characters.LOOKS:
            svg, anchors = characters.character(who, "neutral", 540, 800, 2.0, hold_diya=True)
            self.assertIn("flame", anchors)
            img = rasterize(document(svg), 162, 288)
            self.assertGreater(img.getchannel("A").getextrema()[1], 200, who)
        faces = {}
        for expression in characters.EXPRESSIONS:
            svg, _ = characters.character("dadi", expression, 540, 800, 2.6)
            faces[expression] = arr(rasterize(document(svg), 162, 288))
        self.assertGreater(np.abs(faces["grin"] - faces["neutral"]).mean(), 0.5)
        self.assertGreater(np.abs(faces["crying"] - faces["asleep"]).mean(), 0.5)


class SceneRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="katha_test_vis_"))
        cls.story = short_story()
        cls.dirs = stills.render_all(cls.story, cls.tmp / "stills", SCALE)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_scene_folders_hold_layers_and_meta(self):
        for scene in self.story["scenes"]:
            scene_dir = self.dirs[scene["id"]]
            meta = read_json(scene_dir / "meta.json")
            self.assertEqual(meta["scene_id"], scene["id"])
            self.assertEqual(meta["mood"], scene["mood"])
            self.assertEqual(meta["layers"][0]["name"], "bg")
            self.assertTrue(meta["layers"][0]["opaque"])
            for layer in meta["layers"]:
                img = open_image(scene_dir / layer["file"])
                self.assertEqual(img.size, stills.canvas_size(SCALE))
        self.assertEqual(stills.output_size(1.0), (1080, 1920))
        self.assertEqual(stills.output_size(SCALE), (270, 480))
        for scale in (0.3, 0.33, 0.77):
            w, h = stills.output_size(scale)
            self.assertEqual((w % 2, h % 2), (0, 0))

    def test_cache_skips_unchanged_scenes_and_force_rerenders(self):
        target = self.dirs["s01"] / "bg.png"
        before = target.stat().st_mtime_ns
        stills.render_scene(self.story, self.story["scenes"][0], self.tmp / "stills", SCALE)
        self.assertEqual(target.stat().st_mtime_ns, before)
        stills.render_scene(self.story, self.story["scenes"][0], self.tmp / "stills", SCALE,
                            force=True)
        self.assertGreater(target.stat().st_mtime_ns, before)

    def test_mood_changes_the_picture(self):
        scene = dict(self.story["scenes"][0], id="moodtest")
        means = {}
        for mood in ("diya_warm", "dark_dread", "mirror_cold"):
            folder = stills.render_scene(self.story, dict(scene, mood=mood),
                                         self.tmp / f"mood_{mood}", SCALE)
            means[mood] = arr(open_image(folder / "bg.png")).mean(axis=(0, 1))
        self.assertLess(means["dark_dread"].sum(), means["diya_warm"].sum() * 0.8)
        warm = means["diya_warm"][0] / means["diya_warm"][2]
        cold = means["mirror_cold"][0] / means["mirror_cold"][2]
        self.assertGreater(warm, cold * 1.2)

    def test_frames_have_camera_motion_flicker_and_overlays(self):
        comp = compose.Compositor(stills.output_size(SCALE), grain=False)
        s1 = compose.load_scene(self.dirs["s01"])
        self.assertTrue(s1.flames)
        self.assertIsNotNone(s1.glow)
        start = comp.frame(s1, 0.0, 0.0, camera="zoom_in", t_global=0.0)
        end = comp.frame(s1, 1.0, 3.0, camera="zoom_in", t_global=0.0)
        self.assertEqual(start.size, (270, 480))
        self.assertEqual(start.mode, "RGB")
        self.assertGreater(np.abs(arr(start) - arr(end)).mean(), 2.0)
        ticks = [compose.flicker(t / 30) for t in range(120)]
        self.assertGreater(max(ticks) - min(ticks), 0.15)
        self.assertTrue(0.6 < min(ticks) and max(ticks) < 1.3)
        times = sorted(range(120), key=lambda i: ticks[i])
        dim = comp.frame(s1, 0.5, 1.5, camera="static", t_global=times[0] / 30)
        bright = comp.frame(s1, 0.5, 1.5, camera="static", t_global=times[-1] / 30)
        self.assertGreater(arr(bright).mean(), arr(dim).mean())
        still = comp.frame(s1, 0.5, 1.5, camera="static", t_global=1.0)
        shaken = comp.frame(s1, 0.5, 1.5, camera="shake", t_global=1.0)
        self.assertGreater(np.abs(arr(still) - arr(shaken)).mean(), 1.0)
        foggy = comp.frame(s1, 0.5, 1.5, camera="static", overlays=("fog",), t_global=1.0)
        self.assertGreater(arr(foggy).mean(), arr(still).mean() + 1.0)
        hit = comp.frame(s1, 0.5, 1.5, camera="static", hits=((1.48, 30.0),), t_global=1.0)
        self.assertGreater(np.abs(arr(still) - arr(hit)).mean(), 1.0)

    def test_camera_paths(self):
        focus = (540, 800)
        _, _, z0 = compose.camera_state("zoom_in", 0.0, 0.0, focus)
        _, _, z1 = compose.camera_state("zoom_in", 1.0, 3.0, focus)
        self.assertGreater(z1, z0 + 0.1)
        _, y0, _ = compose.camera_state("pan_up", 0.0, 0.0, focus)
        _, y1, _ = compose.camera_state("pan_up", 1.0, 3.0, focus)
        self.assertLess(y1, y0 - 50)
        x0, _, _ = compose.camera_state("pan_left", 0.0, 0.0, focus)
        x1, _, _ = compose.camera_state("pan_left", 1.0, 3.0, focus)
        self.assertLess(x1, x0 - 30)
        _, _, p0 = compose.camera_state("slow_push", 0.0, 0.0, focus)
        _, _, p1 = compose.camera_state("slow_push", 1.0, 3.0, focus)
        self.assertTrue(0.03 < p1 - p0 < 0.12)
        for kind in compose.CAMERAS:
            for u in (0.0, 0.5, 1.0):
                cx, cy, zoom = compose.camera_state(kind, u, u * 3, focus)
                x, y, w, h = compose._layer_view(cx, cy, zoom, 1.5)
                self.assertGreaterEqual(x, -108.01)
                self.assertLessEqual(x + w, 1188.01)
                self.assertGreaterEqual(y, -192.01)
                self.assertLessEqual(y + h, 2112.01)

    def test_reveal_flash_and_fade(self):
        comp = compose.Compositor(stills.output_size(SCALE), grain=False)
        s3 = compose.load_scene(self.dirs["s03"])
        flash = comp.frame(s3, 0.0, 0.0, camera="static", t_global=1.0)
        later = comp.frame(s3, 0.5, 1.5, camera="static", t_global=1.0)
        self.assertGreater(arr(flash).mean(), arr(later).mean() + 40)
        black = comp.frame(s3, 0.5, 1.5, camera="static", t_global=1.0, fade=0.0)
        self.assertLess(arr(black).max(), 2)

    def test_cloth_layer_slides_up(self):
        story = script.scaffold("dadi-aaina", "hinglish")
        scene = next(s for s in story["scenes"] if s["visual"]["preset"] == "hands_lift_cloth")
        folder = stills.render_scene(story, scene, self.tmp / "lift", SCALE)
        assets = compose.load_scene(folder)
        moving = [layer for layer in assets.layers if layer.move != (0.0, 0.0)]
        self.assertEqual(len(moving), 1)
        comp = compose.Compositor(stills.output_size(SCALE), grain=False)
        down = arr(comp.frame(assets, 0.0, 0.0, camera="none", t_global=1.0))
        up = arr(comp.frame(assets, 1.0, 3.0, camera="none", t_global=1.0))
        glass = (slice(250, 330), slice(60, 210))

        def redness(frame) -> float:
            return float((frame[glass][..., 0] - frame[glass][..., 2]).mean())
        self.assertGreater(redness(down), redness(up) + 40)

    def test_fog_text_fades_in(self):
        story = script.scaffold("dadi-aaina", "hinglish")
        scene = next(s for s in story["scenes"] if s["visual"]["preset"] == "fog_glass")
        self.assertEqual(scene["visual"]["text"], "BHAAG")
        folder = stills.render_scene(story, scene, self.tmp / "fog", SCALE)
        assets = compose.load_scene(folder)
        comp = compose.Compositor(stills.output_size(SCALE), grain=False)
        clear = arr(comp.frame(assets, 0.0, 0.0, camera="none", t_global=1.0))
        fogged = arr(comp.frame(assets, 1.0, 3.0, camera="none", t_global=1.0))
        self.assertGreater(fogged[150:300].mean(), clear[150:300].mean() + 15)

    def test_assets_dir_replaces_the_background_but_keeps_characters(self):
        assets = self.tmp / "painted"
        assets.mkdir()
        Image.new("RGB", (540, 960), (230, 40, 230)).save(assets / "s02.png")
        scene = self.story["scenes"][1]
        self.assertEqual(stills.find_asset(assets, scene), assets / "s02.png")
        self.assertIsNone(stills.find_asset(assets, self.story["scenes"][0]))
        folder = stills.render_scene(self.story, scene, self.tmp / "with_assets", SCALE,
                                     assets_dir=assets)
        meta = read_json(folder / "meta.json")
        self.assertTrue(meta["asset"].endswith("s02.png"))
        bg = arr(open_image(folder / "bg.png")).mean(axis=(0, 1))
        self.assertGreater(bg[0], bg[1] * 1.8)
        self.assertGreater(bg[2], bg[1] * 1.8)
        self.assertIn("fg", [layer["name"] for layer in meta["layers"]])
        fg = open_image(folder / "fg.png")
        self.assertGreater(fg.getchannel("A").getextrema()[1], 200)
        plain = stills.render_scene(self.story, scene, self.tmp / "stills", SCALE)
        self.assertIsNone(read_json(plain / "meta.json")["asset"])
        Image.new("RGB", (64, 64), (10, 200, 10)).save(assets / "mirror_covered.jpg")
        self.assertEqual(stills.find_asset(assets, self.story["scenes"][0]),
                         assets / "mirror_covered.jpg")

    def test_painted_room_keeps_the_subject_that_lives_in_the_backdrop(self):
        painted = self.tmp / "painted_rooms"
        painted.mkdir()
        magenta = (230, 40, 230)
        flagship = script.scaffold("dadi-aaina", "hinglish")
        wanted = ("mirror_reflection", "sleeping_cot", "hands_lift_cloth")
        for preset in wanted:
            Image.new("RGB", (540, 960), magenta).save(painted / f"{preset}.png")
        Image.new("RGB", (540, 960), magenta).save(painted / "fog_glass.png")

        def is_magenta(a) -> np.ndarray:
            return (a[..., 0] > a[..., 1] * 1.6) & (a[..., 2] > a[..., 1] * 1.6)
        for preset in wanted:
            scene = next(s for s in flagship["scenes"] if s["visual"]["preset"] == preset)
            plain = arr(open_image(stills.render_scene(
                flagship, scene, self.tmp / "rooms_plain", SCALE) / "bg.png"))
            folder = stills.render_scene(flagship, scene, self.tmp / "rooms_painted", SCALE,
                                         assets_dir=painted)
            self.assertTrue(read_json(folder / "meta.json")["asset"].endswith(f"{preset}.png"))
            mixed = arr(open_image(folder / "bg.png"))
            room = is_magenta(mixed)
            self.assertGreater(room.mean(), 0.08, f"{preset}: the painted room shows")
            self.assertGreater((~room).mean(), 0.1, f"{preset}: the subject is still there")
            # Where the subject sits, the picture is the generated one, pixel for pixel.
            diff = np.abs(mixed - plain).max(axis=2)
            self.assertLess(np.median(diff[~room]), 2.0, preset)
            self.assertGreater(plain[~room].std(), 12.0, f"{preset}: the subject has detail")
        fog = next(s for s in flagship["scenes"] if s["visual"]["preset"] == "fog_glass")
        self.assertIsNone(stills.used_asset(painted, fog))
        folder = stills.render_scene(flagship, fog, self.tmp / "rooms_painted", SCALE,
                                     assets_dir=painted)
        self.assertIsNone(read_json(folder / "meta.json")["asset"])
        self.assertFalse(is_magenta(arr(open_image(folder / "bg.png"))).mean() > 0.01)
        notes = stills.painted_notes(flagship, painted)
        by_scene = {note.split(":")[0]: note for note in notes}
        self.assertIn("ignored", by_scene[fog["id"]])
        for preset in wanted:
            scene = next(s for s in flagship["scenes"] if s["visual"]["preset"] == preset)
            self.assertIn("subject stays", by_scene[scene["id"]])
        self.assertEqual(stills.painted_notes(flagship, None), [])
        Image.new("RGB", (64, 64), magenta).save(painted / "closeup.png")
        self.assertTrue(any("whole generated" in n for n in
                            stills.painted_notes(flagship, painted)))

    def test_stills_cache_follows_the_fonts(self):
        scene = self.story["scenes"][3]
        before = stills._scene_key(self.story, scene, SCALE, None)
        real = fonts.identity
        try:
            fonts.identity = lambda: dict(real(), display="/somewhere/NewFont.ttf")
            self.assertNotEqual(stills._scene_key(self.story, scene, SCALE, None), before)
        finally:
            fonts.identity = real
        self.assertEqual(stills._scene_key(self.story, scene, SCALE, None), before)
        self.assertNotEqual(stills._scene_key(self.story, scene, 0.5, None), before)
        self.assertEqual(stills._art_key(self.story, scene, None),
                         read_json(self.dirs[scene["id"]] / "meta.json")["art"])

    def test_contact_sheet_labels_fit_their_cells(self):
        draw = ImageDraw.Draw(Image.new("RGB", (8, 8)))
        room = stills.SHEET_THUMB[0] - 2 * stills.SHEET_PAD
        longest_id = "s" + "0" * 23
        for preset in scenes.PRESETS:
            for camera in compose.CAMERAS:
                for mood in lighting.MOODS:
                    scene = {"id": longest_id, "visual": {"preset": preset}, "camera": camera,
                             "mood": mood}
                    rows = stills.sheet_label_rows(draw, scene, 60,
                                                   {"start": 599.9, "end": 600.0})
                    self.assertEqual([row[0] for row in rows[1:]],
                                     [preset, f"{camera} | {mood}"])
                    self.assertIn(longest_id, rows[0][0])
                    for text, font, y, _ in rows:
                        self.assertLessEqual(draw.textlength(text, font=font), room, text)
                        box = draw.textbbox((0, y), text, font=font)
                        self.assertLessEqual(box[3], stills.SHEET_LABEL_H, text)
        ys = [row[2] for row in rows]
        self.assertEqual(ys, sorted(set(ys)))
        text, font = stills._fit_text(draw, "x" * 200, room, "body", 18)
        self.assertLessEqual(draw.textlength(text, font=font), room)
        self.assertTrue(text.endswith(".."))

    def test_contact_sheet_shows_every_scene(self):
        timeline = {"duration": 9.0, "scenes": [
            {"id": s["id"], "start": i * 2.25, "end": (i + 1) * 2.25}
            for i, s in enumerate(self.story["scenes"])]}
        frames = stills.render_keyframes(self.story, self.tmp / "stills", SCALE, timeline)
        self.assertEqual([s["id"] for s, _ in frames], ["s01", "s02", "s03", "s04"])
        for _, path in frames:
            self.assertEqual(open_image(path).size, (270, 480))
        sheet = stills.contact_sheet(self.story, frames, self.tmp / "sheet.jpg", timeline,
                                     columns=4)
        img = open_image(sheet)
        self.assertEqual(img.format, "JPEG")
        cell_h = 480 + stills.SHEET_LABEL_H + 18
        self.assertEqual(img.size, (18 + 4 * 288, 96 + cell_h + 18))
        pixels = arr(img)
        for col in range(4):
            x = 18 + col * 288
            self.assertGreater(pixels[96:576, x:x + 270].std(), 10, f"thumb {col} is blank")
            label = pixels[96 + 480:96 + 480 + stills.SHEET_LABEL_H, x:x + 270]
            self.assertGreater((label.min(axis=2) > 200).sum(), 150, f"label {col} is empty")
            # Nothing is drawn in the gutter between this cell and the next one.
            gutter = pixels[96 + 480:96 + 480 + stills.SHEET_LABEL_H, x + 271:x + 287]
            self.assertLess(gutter.max(), 60, f"label {col} spills into the gutter")
        untimed = stills.contact_sheet(self.story, frames, self.tmp / "sheet2.jpg", None,
                                       columns=2)
        self.assertEqual(open_image(untimed).size, (18 + 2 * 288, 96 + 2 * cell_h + 18))


class CaptionTests(unittest.TestCase):
    SIZE = (1080, 1920)

    def colours(self, img):
        a = np.asarray(img)
        solid = a[..., 3] > 250
        yellow = solid & (a[..., 0] > 240) & (a[..., 1] > 190) & (a[..., 2] < 60)
        white = solid & (a[..., 0] > 245) & (a[..., 1] > 245) & (a[..., 2] > 245)
        dark = solid & (a[..., :3].max(axis=2) < 40)
        return int(yellow.sum()), int(white.sum()), int(dark.sum())

    def test_captions_stay_inside_the_safe_zone(self):
        left, top, right, bottom = captions.safe_zone(*self.SIZE)
        self.assertGreaterEqual(top, 1920 * 0.55)
        self.assertLessEqual(bottom, 1920 * 0.82)
        samples = ["BHAAG!", "KAPDA KABHI MAT HATANA", "DO LOG KHATKHATATE HAIN",
                   "WWWWWWWW MMMMMMMM WWWWWWWW MMMM", "आईने में दादी थी", "RUN"]
        for text in samples:
            img, (x, y) = captions.caption_image(text, (), *self.SIZE)
            self.assertGreaterEqual(x, left, text)
            self.assertGreaterEqual(y, top, text)
            self.assertLessEqual(x + img.width, right, text)
            self.assertLessEqual(y + img.height, bottom, text)
            self.assertAlmostEqual(x + img.width / 2, 540, delta=3)
        small, (sx, sy) = captions.caption_image("KAPDA MAT HATANA", (), 270, 480)
        self.assertLessEqual(sx + small.width, 270 * captions.SAFE_RIGHT + 1)

    def assert_in_safe_zone(self, text, highlights, size):
        left, top, right, bottom = captions.safe_zone(*size)
        img, (x, y) = captions.caption_image(text, tuple(highlights), *size)
        self.assertGreaterEqual(x, left, (text, size))
        self.assertGreaterEqual(y, top, (text, size))
        self.assertLessEqual(x + img.width, right, (text, size))
        self.assertLessEqual(y + img.height, bottom, (text, size))
        self.assertGreater(np.asarray(img)[..., 3].max(), 200, (text, size))
        return img

    def test_captions_fit_at_every_supported_render_scale(self):
        sizes = [stills.output_size(scale) for scale in (0.2, 0.25, 0.5, 1.0, 1.5)]
        self.assertEqual(sizes[0], (216, 384))
        longest = "THEWHISPERINGSHADOWSOFMIDNIGHT"
        self.assertEqual(len(longest), captions.MAX_CHUNK_CHARS)
        for size in sizes:
            for text in (longest, "W" * captions.MAX_CHUNK_CHARS, "WWWWWW MMMMMM WWWWWW MMMMMM",
                         "दरवाज़ेखटखटातेहैंआईनेमेंदादीथी", "BHAAG!"):
                self.assert_in_safe_zone(text, (), size)
        for lang in script.LANGUAGES:
            for line in script.story_lines(script.scaffold("dadi-aaina", lang)):
                for chunk in captions.split_chunks(line["caption"]):
                    for size in (sizes[0], sizes[3]):
                        self.assert_in_safe_zone(chunk, line["highlight"], size)
        # Normal captions are not shrunk by the new floor: full size at 1080 wide.
        big = self.assert_in_safe_zone("BHAAG!", (), (1080, 1920))
        self.assertGreater(big.height, 1080 * captions.CAPTION_SIZE)

    def test_white_text_yellow_keywords_dark_outline(self):
        img, _ = captions.caption_image("EK HI AAINA THA", ("AAINA",), *self.SIZE)
        yellow, white, dark = self.colours(img)
        self.assertGreater(yellow, 2000)
        self.assertGreater(white, 4000)
        self.assertGreater(dark, 4000)
        plain, _ = captions.caption_image("EK HI AAINA THA", (), *self.SIZE)
        self.assertEqual(self.colours(plain)[0], 0)
        marked = captions.draw_text_block("DADI *RO RAHI THI*", 900, 96)
        self.assertGreater(self.colours(marked)[0], 2000)

    def test_two_line_captions_are_balanced(self):
        words = captions.parse_words("MAINE MANA KIYA THA NA SACH MEIN")
        self.assertEqual(len(words), 7)
        four = captions.draw_text_block("MAINE MANA KIYA THA", 2000, 96)
        img = captions.draw_text_block("MAINE MANA KIYA THA NA", four.width, 96)
        self.assertGreater(img.height, four.height * 1.6)
        self.assertLess(img.width, four.width - 20)

    def test_cues_cover_each_line_in_order(self):
        story = short_story()
        lines = script.story_lines(story)
        lines[0]["caption"] = "EK HI | AAINA THA"
        timed = [{"start": 0.5, "end": 2.5}, {"start": 3.0, "end": 4.6},
                 {"start": 5.2, "end": 7.0}]
        cues = captions.caption_cues(lines, timed)
        self.assertEqual(len(cues), 4)
        self.assertEqual(cues[0].start, 0.5)
        self.assertEqual(cues[0].end, cues[1].start)
        self.assertEqual(cues[1].end, 2.75)
        self.assertEqual(cues[1].highlights, ("AAINA",))
        for a, b in zip(cues, cues[1:]):
            self.assertLessEqual(a.end, b.start + 1e-6)
        self.assertIs(captions.cue_at(cues, 1.0), cues[0])
        self.assertIsNone(captions.cue_at(cues, 2.9))
        self.assertEqual(captions.cue_at(cues, 6.0).text, "ANDAR KOI AUR THA")

    def test_fonts_resolve_with_fallbacks(self):
        for role in ("display", "devanagari", "hand", "body", "unknown-role"):
            font = fonts.load(role, 48)
            self.assertGreater(font.getbbox("Ag")[2], 10)
        self.assertEqual(fonts.role_for("आईना"), "devanagari")
        self.assertEqual(fonts.role_for("AAINA"), "display")
        if fonts.can_shape_devanagari():
            # Yellow pixels alone would also come from missing-glyph boxes, so the
            # font has to pass the glyph check and different words must draw differently.
            self.assertTrue(fonts.covers_devanagari(fonts.font_path("devanagari")))
            img = captions.draw_text_block("दादी *रो रही थी*", 900, 96)
            self.assertGreater(self.colours(img)[0], 1000)
            other = captions.draw_text_block("माँ ने *मना किया*", 900, 96)
            self.assertNotEqual(img.tobytes(), other.tobytes())

    def test_a_font_without_devanagari_is_not_accepted(self):
        latin_only = next((p for p in fonts._COMMON_FILES if os.path.exists(p)
                           and "dejavu" in p.lower()), None)
        if latin_only is None:
            self.skipTest("no Latin-only DejaVu font on this machine")
        self.assertFalse(fonts.covers_devanagari(latin_only))
        self.assertFalse(fonts.covers_devanagari("/nonexistent/font.ttf"))
        hindi = script.scaffold("dadi-aaina", "hindi")
        project = Path(tempfile.mkdtemp(prefix="katha_test_font_"))
        try:
            write_json(studio.story_path(project), hindi)
            os.environ["KATHA_FONT_DEVANAGARI"] = latin_only
            fonts.reset_cache()
            self.assertEqual(fonts.font_path("devanagari"), latin_only)
            self.assertFalse(fonts.can_shape_devanagari())
            self.assertIn("KATHA_FONT_DEVANAGARI", fonts.devanagari_problem())
            with self.assertRaises(StudioError) as ctx:
                studio.render_stills(project, scale=0.2)
            self.assertIn("Devanagari", str(ctx.exception))
            self.assertFalse((project / "stills").exists(), "failed before drawing anything")
            # Hinglish text needs no Devanagari font, so that story still renders.
            write_json(studio.story_path(project), short_story())
            self.assertEqual(studio.render_stills(project, scale=0.2)["scenes"], 4)
        finally:
            os.environ.pop("KATHA_FONT_DEVANAGARI", None)
            fonts.reset_cache()
            captions.caption_image.cache_clear()
            shutil.rmtree(project, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
