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
        package, kept_count = build_ghosted_zip(pairs)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            markdown = archive.read("rag_history.md").decode()
            rows = [
                json.loads(line)
                for line in archive.read("training_data.jsonl").decode().splitlines()
            ]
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
        package, kept_count = build_ghosted_zip(entries)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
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
        package, kept_count = build_ghosted_zip(entries)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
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

    def test_pdf_package_escapes_markup_and_shards_at_1000_pairs(self):
        package = build_pdf_zip([("question & <tag>", "answer & <tag>")] * 1001)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            self.assertEqual(
                archive.namelist(),
                ["soul_shard_1.pdf", "soul_shard_2.pdf"],
            )
            self.assertTrue(archive.read("soul_shard_1.pdf").startswith(b"%PDF"))
            self.assertTrue(archive.read("soul_shard_2.pdf").startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
