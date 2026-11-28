"""Load the trained Gemma adapter and print one sample response."""

import os

from transformers import TextStreamer
from unsloth import FastLanguageModel
from unsloth.chat_templates import get_chat_template


ADAPTER_DIR = os.environ.get("ADAPTER_DIR", "gemma4_persona_adapter")


def main() -> None:
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=ADAPTER_DIR,
        max_seq_length=2048,
        dtype=None,
        load_in_4bit=True,
    )
    tokenizer = get_chat_template(tokenizer, chat_template="gemma")
    FastLanguageModel.for_inference(model)
    inputs = tokenizer.apply_chat_template(
        [{"role": "user", "content": "Hey you. It's me. Are you in there? Tell me something."}],
        tokenize=True,
        add_generation_prompt=True,
        return_tensors="pt",
    ).to("cuda")
    model.generate(
        input_ids=inputs,
        streamer=TextStreamer(tokenizer, skip_prompt=True),
        max_new_tokens=256,
        use_cache=True,
        temperature=0.7,
        top_p=0.9,
        repetition_penalty=1.1,
        do_sample=True,
    )


if __name__ == "__main__":
    main()
