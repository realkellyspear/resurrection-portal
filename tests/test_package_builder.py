import io
import json
import unittest
import zipfile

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
        self.assertEqual(rows[0]["conversations"][1]["value"], "question 3")
        self.assertEqual(rows[0]["conversations"][2]["value"], "answer 3")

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
