"""Merge a trained adapter into its original Gemma base model."""

import os

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer


MODEL_NAME = os.environ.get("MODEL_NAME", "unsloth/gemma-4-12b-it")
ADAPTER_DIR = os.environ.get("ADAPTER_DIR", "gemma4_persona_adapter")
MERGED_DIR = os.environ.get("MERGED_DIR", "gemma_4_persona_merged")


def main() -> None:
    base_model = AutoModelForCausalLM.from_pretrained(
        MODEL_NAME,
        torch_dtype=torch.float16,
        device_map="cpu",
        trust_remote_code=True,
    )
    tokenizer = AutoTokenizer.from_pretrained(ADAPTER_DIR)
    model = PeftModel.from_pretrained(base_model, ADAPTER_DIR)
    merged_model = model.merge_and_unload()
    merged_model.save_pretrained(MERGED_DIR, safe_serialization=True)
    tokenizer.save_pretrained(MERGED_DIR)
    print(f"Merged model saved to {MERGED_DIR}")


if __name__ == "__main__":
    main()
