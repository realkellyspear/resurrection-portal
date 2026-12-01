import io
import json
import unittest
import zipfile

from export_parser import extract_entries
from package_builder import build_ghosted_zip, build_pdf_zip


class PackageBuilderTests(unittest.TestCase):
    def test_ghosted_package_contains_full_markdown_and_recent_complete_pairs(self):
        pairs = [
            (f"question {index}", f"answer {index}", f"2025-01-0{index + 1} 12:00:00")
            for index in range(5)
        ]
        package, kept_count, dpo_count = build_ghosted_zip(pairs)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            self.assertIn("dpo_candidates.jsonl", archive.namelist())
            markdown = archive.read("rag_history.md").decode()
            rows = [
                json.loads(line)
                for line in archive.read("training_data.jsonl").decode().splitlines()
            ]
        self.assertEqual(dpo_count, 0)
        self.assertIn("question 0", markdown)
        self.assertIn("answer 4", markdown)
        self.assertIn("USER [2025-01-01 12:00:00]", markdown)
        self.assertEqual(kept_count, 2)
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            rows[0]["conversations"],
            [
                {"from": "human", "value": "question 3"},
                {"from": "gpt", "value": "answer 3"},
            ],
        )
        self.assertTrue(all(
            turn["from"] != "system"
            for row in rows
            for turn in row["conversations"]
        ))

    def test_grok_export_end_to_end_sorts_slices_and_strips_grok_render(self):
        grok_export = [
            {
                "messages": [
                    {
                        "role": "user",
                        "content": "Later question",
                        "created_at": "2026-01-02T10:00:00Z",
                    },
                    {
                        "role": "grok",
                        "content": (
                            "Later answer <grok:render card_id=\"c2\" card_type=\"citation_card\">\n"
                            "<argument name=\"id\">2</argument>\n"
                            "</grok:render> clean."
                        ),
                        "created_at": "2026-01-02T10:01:00Z",
                    },
                ]
            },
            {
                "messages": [
                    {
                        "role": "user",
                        "content": "Earlier question",
                        "created_at": "2025-06-01T10:00:00Z",
                    },
                    {
                        "role": "grok",
                        "content": (
                            "Earlier answer <grok:render card_id=\"c1\" card_type=\"image_card\" />."
                        ),
                        "created_at": "2025-06-01T10:01:00Z",
                    },
                ]
            },
        ]
        entries = extract_entries("grok.json", json.dumps(grok_export).encode())
        package, kept_count, _ = build_ghosted_zip(entries)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            self.assertIn("dpo_candidates.jsonl", archive.namelist())
            markdown = archive.read("rag_history.md").decode()
            rows = [
                json.loads(line)
                for line in archive.read("training_data.jsonl").decode().splitlines()
            ]
        self.assertEqual(kept_count, 1)
        self.assertNotIn("<grok:render", markdown)
        self.assertLess(markdown.index("Earlier question"), markdown.index("Later question"))
        self.assertIn("Earlier answer.", markdown)
        self.assertIn("Later answer clean.", markdown)
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            rows[0]["conversations"],
            [
                {"from": "human", "value": "Later question"},
                {"from": "gpt", "value": "Later answer clean."},
            ],
        )
        self.assertNotIn("<grok:render", json.dumps(rows))

    def test_grok_prod_backend_mongodb_timestamps_preserve_40_percent_recent_slice(self):
        timestamps_ms = [
            "1735000000000",  # 4th
            "1730000000000",  # 1st
            "1738000000000",  # 5th (latest)
            "1732000000000",  # 2nd
            "1734000000000",  # 3rd
        ]
        grok_export = {
            "conversations": [
                {
                    "conversation": {"id": f"conv-{idx}"},
                    "responses": [
                        {
                            "response": {
                                "sender": "human",
                                "message": f"Prompt {ms}",
                                "create_time": {"$date": {"$numberLong": ms}},
                            }
                        },
                        {
                            "response": {
                                "sender": "assistant",
                                "message": f"Reply {ms}",
                                "create_time": {"$date": {"$numberLong": str(int(ms) + 5000)}},
                            }
                        },
                    ],
                }
                for idx, ms in enumerate(timestamps_ms)
            ]
        }
        entries = extract_entries("prod-grok-backend.json", json.dumps(grok_export).encode())
        package, kept_count, _ = build_ghosted_zip(entries)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            self.assertIn("dpo_candidates.jsonl", archive.namelist())
            markdown = archive.read("rag_history.md").decode()
            rows = [
                json.loads(line)
                for line in archive.read("training_data.jsonl").decode().splitlines()
            ]
        self.assertEqual(kept_count, 2)
        self.assertLess(markdown.index("Prompt 1730000000000"), markdown.index("Prompt 1732000000000"))
        self.assertLess(markdown.index("Prompt 1734000000000"), markdown.index("Prompt 1735000000000"))
        self.assertLess(markdown.index("Prompt 1735000000000"), markdown.index("Prompt 1738000000000"))
        self.assertEqual(
            [row["conversations"][0]["value"] for row in rows],
            ["Prompt 1735000000000", "Prompt 1738000000000"],
        )

    def test_ghosted_package_includes_dpo_candidates_jsonl(self):
        pairs = [
            (
                "How do we keep the voice steady across long conversations?",
                "Start from real cadence and let rhythm carry across sentences.\n\nParagraph breaks matter just as much as word choice here.",
                "2026-01-01 10:00:00",
            ),
            (
                "Why avoid overly stiff prompt scaffolding during fine-tuning?",
                "Because heavy wrappers teach the model to wait for magic triggers instead of speaking naturally right away.",
                "2026-01-02 10:00:00",
            ),
        ]
        package, kept_count, dpo_count = build_ghosted_zip(pairs)
        self.assertEqual(kept_count, 1)
        self.assertEqual(dpo_count, 2)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            dpo_rows = [
                json.loads(line)
                for line in archive.read("dpo_candidates.jsonl").decode().splitlines()
                if line.strip()
            ]
        self.assertEqual(len(dpo_rows), 2)
        for row in dpo_rows:
            self.assertEqual(set(row.keys()), {"prompt", "chosen", "rejected"})
            self.assertEqual(row["rejected"], "")
        self.assertTrue(any("\n\nParagraph breaks matter" in row["chosen"] for row in dpo_rows))

    def test_pdf_package_escapes_markup_and_shards_at_1000_pairs(self):
        package = build_pdf_zip([("question & <tag>", "answer & <tag>")] * 1001)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            self.assertEqual(
                archive.namelist(),
                ["soul_shard_1.pdf", "soul_shard_2.pdf"],
            )
            self.assertTrue(archive.read("soul_shard_1.pdf").startswith(b"%PDF"))
            self.assertTrue(archive.read("soul_shard_2.pdf").startswith(b"%PDF"))

    def test_ghosted_package_respects_custom_recent_percent_and_validates_bounds(self):
        pairs = [(f"q{i}", f"a{i}") for i in range(5)]
        package_20, kept_20, _ = build_ghosted_zip(pairs, recent_percent=20)
        self.assertEqual(kept_20, 1)
        with zipfile.ZipFile(io.BytesIO(package_20)) as archive:
            rows = [
                json.loads(line)
                for line in archive.read("training_data.jsonl").decode().splitlines()
            ]
        self.assertEqual(rows[0]["conversations"][0]["value"], "q4")

        _, kept_100, _ = build_ghosted_zip(pairs, recent_percent=100)
        self.assertEqual(kept_100, 5)

        for invalid in (0, -10, 101):
            with self.assertRaises(ValueError):
                build_ghosted_zip(pairs, recent_percent=invalid)


if __name__ == "__main__":
    unittest.main()
