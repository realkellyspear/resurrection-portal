import os
from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest


REPO_ROOT = Path(__file__).resolve().parent.parent


class AppUITests(unittest.TestCase):
    def test_processing_banner_hidden_when_idle_and_casing_is_standardized(self):
        app_path = REPO_ROOT / "app.py"
        app_source = app_path.read_text(encoding="utf-8")
        self.assertNotIn("GHOSTeD", app_source)
        self.assertNotIn("GHOSTED", app_source)

        prev_cwd = Path.cwd()
        try:
            os.chdir(REPO_ROOT)
            at = AppTest.from_file(str(app_path))
            at.run()
            self.assertFalse(at.exception, f"V1 run raised: {at.exception}")
            md_v1 = "\n".join(m.value for m in at.markdown)
            self.assertNotIn("PROCESSING IN PROGRESS", md_v1)
            self.assertNotIn("GHOSTeD", md_v1)
            self.assertNotIn("GHOSTED", md_v1)
            self.assertIn("Get GHoSTeD", md_v1)

            at.radio[0].set_value("V2: GHoSTeD (Markdown + 40% JSONL + DPO seeds)").run()
            self.assertFalse(at.exception, f"V2 run raised: {at.exception}")
            md_v2 = "\n".join(m.value for m in at.markdown)
            self.assertNotIn("PROCESSING IN PROGRESS", md_v2)
            self.assertNotIn("GHOSTeD", md_v2)
            self.assertNotIn("GHOSTED", md_v2)
            self.assertIn("V2: THE GHoSTeD PROTOCOL", md_v2)
            self.assertIn("dpo_candidates.jsonl", md_v2)
            self.assertIn("intentionally blank", md_v2)
        finally:
            os.chdir(prev_cwd)


if __name__ == "__main__":
    unittest.main()
