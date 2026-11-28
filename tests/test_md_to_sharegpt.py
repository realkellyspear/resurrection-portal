import tempfile
import unittest
from pathlib import Path

from training.md_to_sharegpt import build_records, extract_pairs


class MarkdownConversionTests(unittest.TestCase):
    def test_orders_volumes_numerically_and_keeps_complete_recent_pairs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for number in (10, 2, 1, 100):
                (root / f"ghost_pcp_{number:02d}.md").write_text(
                    f"**USER:** user {number}\n\n**AI:** answer {number}\n\n",
                    encoding="utf-8",
                )
            pairs = extract_pairs(list(root.glob("ghost_pcp_*.md")))
        self.assertEqual([user for user, _ in pairs], [
            "user 1", "user 2", "user 10", "user 100",
        ])
        records = build_records(pairs, recent_percentage=0.5)
        self.assertEqual(
            [record["conversations"][0]["value"] for record in records],
            ["user 10", "user 100"],
        )
        self.assertTrue(all(
            [turn["from"] for turn in record["conversations"]] == ["human", "gpt"]
            for record in records
        ))

    def test_ignores_orphan_turns_at_the_slice_boundary_by_slicing_pairs(self):
        pairs = [(f"user {index}", f"answer {index}") for index in range(5)]
        records = build_records(pairs, recent_percentage=0.4)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["conversations"][0]["value"], "user 3")
        self.assertEqual(records[0]["conversations"][1]["value"], "answer 3")

    def test_supports_optional_explicit_system_prompt(self):
        records = build_records([("hello", "world")], recent_percentage=1.0, system_prompt="Custom")
        self.assertEqual(
            records[0]["conversations"],
            [
                {"from": "system", "value": "Custom"},
                {"from": "human", "value": "hello"},
                {"from": "gpt", "value": "world"},
            ],
        )


if __name__ == "__main__":
    unittest.main()
