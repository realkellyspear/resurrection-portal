"""Filter and rank conversation pairs into DPO candidate seeds."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
import json
import math
from pathlib import Path
import re
from typing import Iterable


ATTACHMENT_RE = re.compile(
    r"!\[[^\]]*\]\([^)]+\)"
    r"|\[(?:attached\s*:[^\]]*|attachment[^\]]*|image|file|audio|video)\]"
    r"|\b[\w-]+\.(?:pdf|png|jpe?g|webp|gif|docx?|xlsx?|csv)\b",
    re.IGNORECASE,
)
URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
STANDALONE_ACTION_RE = re.compile(
    r"(?m)^[ \t]*(?<!\*)\*(?![\s*])[^*\n]+(?<![\s*])\*(?!\*)[ \t]*$"
)
INLINE_ACTION_RE = re.compile(r"(?<!\*)\*(?![\s*])[^*\n]+(?<![\s*])\*(?!\*)")
TRACEBACK_RE = re.compile(r"Traceback \(most recent call last\):", re.IGNORECASE)
TRUNCATED_END_RE = re.compile(r"[,;:\\(\[{\-]$")
WORD_RE = re.compile(r"[a-z0-9']+")

SYNTAX_GARBAGE = set("{}[]|\\/<>=+^~#@$%&`")


def _normalize_entry(entry: object) -> tuple[str, str, str, bool]:
    if isinstance(entry, dict):
        prompt = str(entry.get("prompt", "") or "")
        chosen = str(entry.get("chosen", "") or "")
        timestamp = str(entry.get("timestamp", "") or "")
        has_attachment = bool(entry.get("has_attachment"))
        return prompt, chosen, timestamp, has_attachment
    if isinstance(entry, tuple):
        prompt = str(entry[0]) if len(entry) > 0 else ""
        chosen = str(entry[1]) if len(entry) > 1 else ""
        timestamp = str(entry[2]) if len(entry) > 2 else ""
        return prompt, chosen, timestamp, False
    raise TypeError(f"Unsupported turn entry type: {type(entry).__name__}")


def _parse_timestamp(raw: str) -> datetime | None:
    text = raw.strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def has_attachment_signal(
    prompt: str,
    chosen: str,
    has_attachment: bool = False,
) -> bool:
    """Return True if a turn references or contains an uploaded attachment."""
    if has_attachment:
        return True
    combined = f"{prompt} {chosen}"
    return bool(ATTACHMENT_RE.search(combined))


def sanitize_text(text: str, strip_roleplay: bool = False) -> str:
    """Strip URLs and roleplay action markers while preserving paragraph breaks."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = URL_RE.sub("", cleaned)
    cleaned = STANDALONE_ACTION_RE.sub("", cleaned)
    if strip_roleplay:
        cleaned = INLINE_ACTION_RE.sub("", cleaned)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in cleaned.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def passes_gate_1_syntax(text: str, max_symbol_ratio: float = 0.15) -> bool:
    """Reject code blocks, Python tracebacks, and syntax-heavy replies."""
    if "```" in text or TRACEBACK_RE.search(text):
        return False
    letter_count = sum(1 for ch in text if ch.isalpha())
    if letter_count == 0:
        return False
    garbage_count = sum(1 for ch in text if ch in SYNTAX_GARBAGE)
    return (garbage_count / letter_count) <= max_symbol_ratio


def passes_gate_2_structure(
    text: str,
    min_words: int = 10,
    max_words: int = 300,
) -> bool:
    """Ensure the reply falls in the target word band and is not obviously truncated."""
    if not text or TRUNCATED_END_RE.search(text):
        return False
    word_count = len(text.split())
    return min_words <= word_count <= max_words


def normalized_shannon_entropy(text: str) -> float:
    """Return Shannon word entropy normalized by log2(unique_words) in [0.0, 1.0]."""
    tokens = WORD_RE.findall(text.lower())
    total = len(tokens)
    if total == 0:
        return 0.0
    counts = Counter(tokens)
    unique = len(counts)
    if unique <= 1:
        return 0.0
    entropy = -sum((count / total) * math.log2(count / total) for count in counts.values())
    return entropy / math.log2(unique)


def run_dpo_bouncer(
    turns: Iterable[object],
    max_pairs: int = 400,
    min_words: int = 10,
    max_words: int = 300,
    max_symbol_ratio: float = 0.15,
    jaccard_limit: float = 0.60,
    blast_before: int = 1,
    blast_after: int = 2,
    blast_window_seconds: int = 3600,
    strip_roleplay: bool = False,
) -> list[dict[str, str]]:
    """Filter, score, deduplicate, and cap conversation turns into DPO candidate rows."""
    if max_pairs <= 0:
        return []

    normalized = [_normalize_entry(entry) for entry in turns]
    timestamps = [_parse_timestamp(timestamp) for _, _, timestamp, _ in normalized]
    total_turns = len(normalized)

    # Gate 0: Quarantine attachment blast radius (scoped by timestamp window when available)
    quarantined: set[int] = set()
    for idx, (prompt, chosen, _, has_attachment) in enumerate(normalized):
        if not has_attachment_signal(prompt, chosen, has_attachment):
            continue
        start = max(0, idx - blast_before)
        end = min(total_turns, idx + blast_after + 1)
        anchor_ts = timestamps[idx]
        for neighbor_idx in range(start, end):
            neighbor_ts = timestamps[neighbor_idx]
            if (
                anchor_ts is None
                or neighbor_ts is None
                or abs((neighbor_ts - anchor_ts).total_seconds()) <= blast_window_seconds
            ):
                quarantined.add(neighbor_idx)

    scored_survivors: list[tuple[float, int, set[str], str, str]] = []
    for idx, (raw_prompt, raw_chosen, _, _) in enumerate(normalized):
        if idx in quarantined:
            continue

        prompt = sanitize_text(raw_prompt, strip_roleplay=strip_roleplay)
        chosen = sanitize_text(raw_chosen, strip_roleplay=strip_roleplay)
        if not prompt or not chosen:
            continue

        if not passes_gate_1_syntax(chosen, max_symbol_ratio=max_symbol_ratio):
            continue
        if not passes_gate_2_structure(chosen, min_words=min_words, max_words=max_words):
            continue

        word_set = set(WORD_RE.findall(chosen.lower()))
        if not word_set:
            continue

        score = normalized_shannon_entropy(chosen)
        scored_survivors.append((score, len(word_set), word_set, prompt, chosen))

    # Gate 3 + Gate 4: Rank highest entropy first, then greedily deduplicate up to max_pairs
    scored_survivors.sort(key=lambda item: (item[0], item[1]), reverse=True)

    accepted: list[dict[str, str]] = []
    accepted_word_sets: list[set[str]] = []

    for _, _, word_set, prompt, chosen in scored_survivors:
        is_duplicate = False
        for prev_set in accepted_word_sets:
            overlap = len(word_set & prev_set) / len(word_set | prev_set)
            if overlap >= jaccard_limit:
                is_duplicate = True
                break
        if is_duplicate:
            continue

        accepted_word_sets.append(word_set)
        accepted.append({
            "prompt": prompt,
            "chosen": chosen,
            "rejected": "",
        })
        if len(accepted) >= max_pairs:
            break

    return accepted


def select_dpo_candidates(
    all_entries: list[tuple[str, ...]],
    recent_entries: list[tuple[str, ...]],
    max_pairs: int = 400,
    fallback_threshold: int = 100,
    **kwargs: object,
) -> list[dict[str, str]]:
    """Select DPO seeds from the recent 40% slice, falling back to 100% on tiny exports."""
    candidates = run_dpo_bouncer(recent_entries, max_pairs=max_pairs, **kwargs)
    if len(candidates) < fallback_threshold and len(all_entries) > len(recent_entries):
        return run_dpo_bouncer(all_entries, max_pairs=max_pairs, **kwargs)
    return candidates


def export_dpo_jsonl(
    turns: Iterable[object],
    output_path: str | Path = "dpo_candidates.jsonl",
    max_pairs: int = 400,
    **kwargs: object,
) -> Path:
    """Write DPO candidate rows to a UTF-8 JSONL file."""
    candidates = run_dpo_bouncer(turns, max_pairs=max_pairs, **kwargs)
    out_file = Path(output_path)
    content = "\n".join(json.dumps(row, ensure_ascii=False) for row in candidates)
    if content:
        content += "\n"
    out_file.write_text(content, encoding="utf-8")
    return out_file
