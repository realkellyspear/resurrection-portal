"""Fine-tune a persona adapter on the portal's ShareGPT JSONL output."""

import os
from pathlib import Path

import torch
from datasets import load_dataset
from transformers import TrainingArguments
from trl import SFTTrainer
from unsloth import FastLanguageModel
from unsloth.chat_templates import get_chat_template, train_on_responses_only

try:
    from training.model_templates import resolve_template_config
except ImportError:
    from model_templates import resolve_template_config


MODEL_NAME = os.environ.get("MODEL_NAME", "unsloth/gemma-4-12b-it")
CHAT_TEMPLATE = os.environ.get("CHAT_TEMPLATE", "")
DATA_FILE = Path(os.environ.get("TRAINING_DATA", "training_data.jsonl"))
OUTPUT_DIR = os.environ.get("OUTPUT_DIR", "gemma4_persona_adapter")
MAX_SEQ_LENGTH = int(os.environ.get("MAX_SEQ_LENGTH", "2048"))


def _format_conversations(examples, tokenizer, supports_system_role: bool = True):
    texts = []
    for conversation in examples["conversations"]:
        if not isinstance(conversation, list):
            raise ValueError("Each JSONL row must have a conversations list.")
        messages = []
        for turn in conversation:
            if not isinstance(turn, dict) or not isinstance(turn.get("value"), str):
                raise ValueError("Each conversation turn must contain a string value.")
            role = turn.get("from")
            role_map = {"human": "user", "gpt": "assistant", "system": "system"}
            if role not in role_map:
                raise ValueError(f"Unsupported ShareGPT role: {role!r}")
            messages.append({"role": role_map[role], "content": turn["value"]})

        if not supports_system_role and messages and messages[0]["role"] == "system":
            system_content = messages.pop(0)["content"]
            if messages and messages[0]["role"] == "user":
                messages[0]["content"] = system_content + "\n\n" + messages[0]["content"]

        if not messages:
            raise ValueError("A conversation must include at least one user or assistant turn.")
        texts.append(tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=False,
        ))
    return {"text": texts}


def main() -> None:
    if not DATA_FILE.is_file():
        raise FileNotFoundError(f"Training data not found: {DATA_FILE.resolve()}")

    template_cfg = resolve_template_config(MODEL_NAME, CHAT_TEMPLATE)

    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=MODEL_NAME,
        max_seq_length=MAX_SEQ_LENGTH,
        dtype=None,
        load_in_4bit=True,
    )
    tok = getattr(tokenizer, "tokenizer", tokenizer)
    model = FastLanguageModel.get_peft_model(
        model,
        r=16,
        target_modules=[
            "q_proj", "k_proj", "v_proj", "o_proj",
            "gate_proj", "up_proj", "down_proj",
        ],
        lora_alpha=32,
        lora_dropout=0,
        bias="none",
        use_gradient_checkpointing="unsloth",
        use_dora=True,
    )
    tok = get_chat_template(
        tok,
        chat_template=str(template_cfg["chat_template"]),
    )

    supports_system = bool(template_cfg["supports_system_role"])
    dataset = load_dataset("json", data_files=str(DATA_FILE), split="train")
    dataset = dataset.map(
        lambda examples: _format_conversations(
            examples,
            tok,
            supports_system_role=supports_system,
        ),
        batched=True,
    )
    training_args = TrainingArguments(
        per_device_train_batch_size=2,
        gradient_accumulation_steps=4,
        warmup_steps=10,
        num_train_epochs=1,
        learning_rate=2e-4,
        fp16=not torch.cuda.is_bf16_supported(),
        bf16=torch.cuda.is_bf16_supported(),
        logging_steps=20,
        optim="adamw_8bit",
        weight_decay=0.01,
        lr_scheduler_type="linear",
        seed=3407,
        output_dir=OUTPUT_DIR,
        report_to="none",
        save_strategy="epoch",
    )
    trainer = SFTTrainer(
        model=model,
        tokenizer=tok,
        train_dataset=dataset,
        dataset_text_field="text",
        max_seq_length=MAX_SEQ_LENGTH,
        dataset_num_proc=2,
        packing=False,
        args=training_args,
    )
    trainer = train_on_responses_only(
        trainer,
        instruction_part=str(template_cfg["instruction_part"]),
        response_part=str(template_cfg["response_part"]),
    )
    trainer.train()
    model.save_pretrained(OUTPUT_DIR)
    tok.save_pretrained(OUTPUT_DIR)
    print(f"Training complete ({template_cfg['chat_template']}). Adapter saved to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
