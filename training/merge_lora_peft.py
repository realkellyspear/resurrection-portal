"""Merge a trained Gemma 4 LoRA adapter into a standalone 16-bit checkpoint."""

import os

from unsloth import FastLanguageModel


ADAPTER_DIR = os.environ.get("ADAPTER_DIR", "gemma4_persona_adapter")
MERGED_DIR = os.environ.get("MERGED_DIR", "gemma_4_persona_merged")
MAX_SEQ_LENGTH = int(os.environ.get("MAX_SEQ_LENGTH", "2048"))


def main() -> None:
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=ADAPTER_DIR,
        max_seq_length=MAX_SEQ_LENGTH,
        dtype=None,
        load_in_4bit=True,
    )
    model.save_pretrained_merged(
        MERGED_DIR,
        tokenizer,
        save_method="merged_16bit",
    )
    print(f"Merged 16-bit model saved to {MERGED_DIR}")


if __name__ == "__main__":
    main()
