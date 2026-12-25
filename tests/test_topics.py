import json
import unittest

from katha_studio import script, topics


class TopicCatalogTests(unittest.TestCase):
    def test_catalog_covers_both_styles(self):
        indian = topics.catalog("indian_village")
        western = topics.catalog("western_documentary")
        self.assertGreaterEqual(len(indian), 6)
        self.assertGreaterEqual(len(western), 3)
        self.assertEqual(len(topics.catalog()), len(indian) + len(western))

    def test_required_fields_present(self):
        for row in topics.catalog():
            for key in ("id", "title", "style", "thumbnail_text", "twist",
                        "recommended_duration_s"):
                self.assertTrue(row.get(key), f"{row.get('id')} is missing {key}")
            self.assertIn(row["style"], topics.STYLES)
            self.assertTrue(30 <= row["recommended_duration_s"] <= 90)
            self.assertNotIn("*", row["thumbnail_text"])

    def test_ids_unique_and_named_concepts_exist(self):
        ids = [t.id for t in topics.TOPICS]
        self.assertEqual(len(ids), len(set(ids)))
        for wanted in ("dadi-aaina", "teesri-chappal", "raat-ki-roti", "kuen-ki-awaaz",
                       "dadi-ki-choti", "teesra-kamra", "lookout-radio", "ghost-carriage",
                       "night-intercom"):
            self.assertIn(wanted, ids)

    def test_every_topic_promises_two_twists(self):
        for topic in topics.TOPICS:
            self.assertIn("Twist 1", topic.twist, topic.id)
            self.assertIn("Twist 2", topic.twist, topic.id)

    def test_no_topic_is_badged_as_a_true_story(self):
        for topic in topics.TOPICS:
            blob = json.dumps(topics.as_dict(topic), ensure_ascii=False)
            self.assertIsNone(script.TRUE_STORY_RE.search(blob), topic.id)

    def test_table_lists_every_topic(self):
        table = topics.format_table()
        for topic in topics.TOPICS:
            self.assertIn(topic.id, table)
        self.assertIn("original fiction", table.lower())
        only_western = topics.format_table("western_documentary")
        self.assertNotIn("dadi-aaina", only_western)

    def test_unknown_topic_raises(self):
        with self.assertRaises(KeyError):
            topics.get_topic("no-such-topic")

    def test_every_topic_scaffolds_to_a_valid_story(self):
        for topic in topics.TOPICS:
            story = script.scaffold(topic.id)
            errors, _ = script.validate_story(story)
            self.assertEqual(errors, [], topic.id)
            self.assertEqual(story["language"], topic.language)
            beats = [s["beat"] for s in story["scenes"]]
            self.assertEqual(beats[0], "hook")
            self.assertLess(beats.index("twist_1"), beats.index("twist_2"))

    def test_scaffold_in_another_language_is_flagged_for_translation(self):
        story = script.scaffold("lookout-radio", "hinglish")
        self.assertEqual(story["language"], "hinglish")
        self.assertIn("needs_translation", story)
        self.assertEqual(script.validate_story(story)[0], [])


if __name__ == "__main__":
    unittest.main()
