import ast
import json
import os
from pathlib import Path
import tempfile
import unittest

from streamlit.testing.v1 import AppTest

from training.model_templates import detect_adapter_base_model, resolve_template_config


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
            self.assertEqual(len(at.slider), 1)
            self.assertEqual(at.slider[0].value, 40)
            at.slider[0].set_value(25).run()
            self.assertFalse(at.exception, f"V2 slider update raised: {at.exception}")
            self.assertEqual(at.slider[0].value, 25)
            md_v2 = "\n".join(m.value for m in at.markdown)
            self.assertNotIn("PROCESSING IN PROGRESS", md_v2)
            self.assertNotIn("GHOSTeD", md_v2)
            self.assertNotIn("GHOSTED", md_v2)
            self.assertIn("V2: THE GHoSTeD PROTOCOL", md_v2)
            self.assertIn("dpo_candidates.jsonl", md_v2)
            self.assertIn("intentionally blank", md_v2)
            self.assertIn("Get_GHoSTeD_Colab.ipynb", md_v2)
        finally:
            os.chdir(prev_cwd)

    def test_multi_model_template_resolution_and_adapter_detection(self):
        gemma4 = resolve_template_config("unsloth/gemma-4-12b-it")
        self.assertEqual(gemma4["chat_template"], "gemma-4")
        self.assertEqual(gemma4["instruction_part"], "<|turn>user\n")
        self.assertEqual(gemma4["response_part"], "<|turn>model\n")
        self.assertTrue(gemma4["supports_system_role"])

        gemma3 = resolve_template_config("unsloth/gemma-3-12b-it")
        self.assertEqual(gemma3["chat_template"], "gemma-3")
        self.assertEqual(gemma3["instruction_part"], "<start_of_turn>user\n")
        self.assertFalse(gemma3["supports_system_role"])

        qwen = resolve_template_config("unsloth/Qwen3.5-9B")
        self.assertEqual(qwen["chat_template"], "qwen-2.5")
        self.assertEqual(qwen["instruction_part"], "<|im_start|>user\n")
        self.assertEqual(qwen["response_part"], "<|im_start|>assistant\n")
        self.assertTrue(qwen["supports_system_role"])

        llama = resolve_template_config("unsloth/Llama-3.1-8B-Instruct")
        self.assertEqual(llama["chat_template"], "llama-3.1")
        self.assertIn("<|start_header_id|>user", llama["instruction_part"])
        self.assertTrue(llama["supports_system_role"])

        mistral = resolve_template_config("unsloth/Mistral-7B-Instruct-v0.3")
        self.assertEqual(mistral["chat_template"], "mistral")
        self.assertEqual(mistral["instruction_part"], "[INST]")
        self.assertFalse(mistral["supports_system_role"])

        fallback = resolve_template_config("custom/unknown-model")
        self.assertEqual(fallback["chat_template"], "chatml")

        overridden = resolve_template_config("custom/unknown-model", "qwen3.5")
        self.assertEqual(overridden["chat_template"], "qwen-2.5")

        thinking = resolve_template_config("unsloth/gemma-4-12b-it", "gemma-4-thinking")
        self.assertEqual(thinking["chat_template"], "gemma-4-thinking")
        self.assertEqual(thinking["instruction_part"], "<|turn>user\n")

        with tempfile.TemporaryDirectory() as tmp:
            adapter_dir = Path(tmp)
            self.assertEqual(detect_adapter_base_model(adapter_dir), "unsloth/gemma-4-12b-it")
            (adapter_dir / "adapter_config.json").write_text(
                json.dumps({"base_model_name_or_path": "unsloth/Qwen3.5-9B"}),
                encoding="utf-8",
            )
            self.assertEqual(detect_adapter_base_model(adapter_dir), "unsloth/Qwen3.5-9B")

    def test_training_scripts_and_colab_notebook_validity(self):
        templates_src = (REPO_ROOT / "training" / "model_templates.py").read_text(encoding="utf-8")
        train_src = (REPO_ROOT / "training" / "train_sft.py").read_text(encoding="utf-8")
        test_src = (REPO_ROOT / "training" / "test_model.py").read_text(encoding="utf-8")
        merge_src = (REPO_ROOT / "training" / "merge_lora_peft.py").read_text(encoding="utf-8")

        for src in (templates_src, train_src, test_src, merge_src):
            ast.parse(src)

        self.assertIn("resolve_template_config", train_src)
        self.assertIn("supports_system_role", train_src)
        self.assertNotIn("<start_of_turn>", train_src)
        self.assertNotIn('chat_template="gemma"', train_src)

        self.assertIn("resolve_template_config", test_src)
        self.assertIn("detect_adapter_base_model", test_src)
        self.assertIn('getattr(tokenizer, "tokenizer", tokenizer)', test_src)
        self.assertIn("**inputs", test_src)
        self.assertNotIn('chat_template="gemma"', test_src)

        self.assertIn("save_pretrained_merged", merge_src)
        self.assertIn('save_method="merged_16bit"', merge_src)
        self.assertNotIn("AutoModelForCausalLM", merge_src)

        nb_path = REPO_ROOT / "training" / "Get_GHoSTeD_Colab.ipynb"
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        self.assertEqual(nb.get("nbformat"), 4)
        code_cells = [c for c in nb.get("cells", []) if c.get("cell_type") == "code"]
        self.assertGreaterEqual(len(code_cells), 6)

        combined_code = []
        for cell in code_cells:
            lines = [
                ln for ln in cell.get("source", [])
                if not ln.lstrip().startswith(("%", "!"))
            ]
            cell_src = "".join(lines)
            ast.parse(cell_src)
            combined_code.append(cell_src)

        all_nb_code = "\n".join(combined_code)
        for token in (
            "unsloth/gemma-4-E4B-it",
            "unsloth/gemma-4-12b-it",
            "unsloth/Qwen3.5-9B",
            "unsloth/Llama-3.1-8B-Instruct",
            "<|turn>user\\n",
            "save_pretrained_gguf",
            'getattr(tokenizer, "tokenizer", tokenizer)',
            "**inputs",
            "USE_DORA = False",
            "gemma-4-thinking",
        ):
            self.assertIn(token, all_nb_code)


if __name__ == "__main__":
    unittest.main()
