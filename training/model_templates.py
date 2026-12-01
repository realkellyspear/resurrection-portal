"""Chat template and response-masking presets for supported Unsloth base models."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


TEMPLATE_PRESETS: dict[str, dict[str, Any]] = {
    "gemma-4": {
        "chat_template": "gemma-4",
        "instruction_part": "<|turn>user\n",
        "response_part": "<|turn>model\n",
        "supports_system_role": True,
    },
    "gemma-4-thinking": {
        "chat_template": "gemma-4-thinking",
        "instruction_part": "<|turn>user\n",
        "response_part": "<|turn>model\n",
        "supports_system_role": True,
    },
    "gemma-3": {
        "chat_template": "gemma-3",
        "instruction_part": "<start_of_turn>user\n",
        "response_part": "<start_of_turn>model\n",
        "supports_system_role": False,
    },
    "gemma": {
        "chat_template": "gemma",
        "instruction_part": "<start_of_turn>user\n",
        "response_part": "<start_of_turn>model\n",
        "supports_system_role": False,
    },
    "qwen-2.5": {
        "chat_template": "qwen-2.5",
        "instruction_part": "<|im_start|>user\n",
        "response_part": "<|im_start|>assistant\n",
        "supports_system_role": True,
    },
    "llama-3.1": {
        "chat_template": "llama-3.1",
        "instruction_part": "<|start_header_id|>user<|end_header_id|>\n\n",
        "response_part": "<|start_header_id|>assistant<|end_header_id|>\n\n",
        "supports_system_role": True,
    },
    "mistral": {
        "chat_template": "mistral",
        "instruction_part": "[INST]",
        "response_part": "[/INST]",
        "supports_system_role": False,
    },
    "chatml": {
        "chat_template": "chatml",
        "instruction_part": "<|im_start|>user\n",
        "response_part": "<|im_start|>assistant\n",
        "supports_system_role": True,
    },
}

_OVERRIDE_ALIASES: dict[str, str] = {
    "gemma4": "gemma-4",
    "gemma3": "gemma-3",
    "qwen": "qwen-2.5",
    "qwen2.5": "qwen-2.5",
    "qwen3": "qwen-2.5",
    "qwen-3": "qwen-2.5",
    "qwen3.5": "qwen-2.5",
    "qwen-3.5": "qwen-2.5",
    "llama3": "llama-3.1",
    "llama-3": "llama-3.1",
    "llama3.1": "llama-3.1",
    "llama3.2": "llama-3.1",
    "ministral": "mistral",
}


def resolve_template_config(model_name: str, override_template: str = "") -> dict[str, Any]:
    """Return chat template and response-only delimiter settings for a model."""
    override = str(override_template or "").strip().lower()
    if override:
        canonical = _OVERRIDE_ALIASES.get(override, override)
        if canonical in TEMPLATE_PRESETS:
            return dict(TEMPLATE_PRESETS[canonical])

    lowered = str(model_name or "").strip().lower()
    if "gemma-4" in lowered or "gemma4" in lowered:
        key = "gemma-4"
    elif "gemma-3" in lowered or "gemma3" in lowered:
        key = "gemma-3"
    elif "gemma" in lowered:
        key = "gemma"
    elif "qwen" in lowered:
        key = "qwen-2.5"
    elif "llama-3" in lowered or "llama3" in lowered:
        key = "llama-3.1"
    elif "mistral" in lowered or "ministral" in lowered:
        key = "mistral"
    else:
        key = "chatml"
    return dict(TEMPLATE_PRESETS[key])


def detect_adapter_base_model(
    adapter_dir: str | Path,
    fallback_model: str = "unsloth/gemma-4-12b-it",
) -> str:
    """Read base_model_name_or_path from adapter_config.json if available."""
    cfg_path = Path(adapter_dir) / "adapter_config.json"
    if not cfg_path.is_file():
        return fallback_model
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        base = str(data.get("base_model_name_or_path") or "").strip()
        return base or fallback_model
    except (OSError, ValueError, TypeError):
        return fallback_model
