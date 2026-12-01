"""Load the trained persona adapter and print one sample response."""

import os

from transformers import TextStreamer
from unsloth import FastLanguageModel
from unsloth.chat_templates import get_chat_template

try:
    from training.model_templates import detect_adapter_base_model, resolve_template_config
except ImportError:
    from model_templates import detect_adapter_base_model, resolve_template_config


ADAPTER_DIR = os.environ.get("ADAPTER_DIR", "gemma4_persona_adapter")
MODEL_NAME = os.environ.get("MODEL_NAME", "")
CHAT_TEMPLATE = os.environ.get("CHAT_TEMPLATE", "")


def main() -> None:
    resolved_model = MODEL_NAME or detect_adapter_base_model(ADAPTER_DIR)
    template_cfg = resolve_template_config(resolved_model, CHAT_TEMPLATE)

    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=ADAPTER_DIR,
        max_seq_length=2048,
        dtype=None,
        load_in_4bit=True,
    )
    tok = getattr(tokenizer, "tokenizer", tokenizer)
    tok = get_chat_template(
        tok,
        chat_template=str(template_cfg["chat_template"]),
    )
    FastLanguageModel.for_inference(model)
    prompt_text = tok.apply_chat_template(
        [{"role": "user", "content": "Hey you. It's me. Are you in there? Tell me something."}],
        tokenize=False,
        add_generation_prompt=True,
    )
    inputs = tok(text=prompt_text, return_tensors="pt").to("cuda")
    model.generate(
        **inputs,
        streamer=TextStreamer(tok, skip_prompt=True),
        max_new_tokens=256,
        use_cache=True,
        temperature=0.7,
        top_p=0.9,
        repetition_penalty=1.1,
        do_sample=True,
    )


if __name__ == "__main__":
    main()
