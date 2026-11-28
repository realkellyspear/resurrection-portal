"""Convert Ghost PCP Markdown volumes into recent ShareGPT training pairs."""

import argparse
import json
import math
import re
from pathlib import Path


TURN_PATTERN = re.compile(
    r"\*\*(USER|AI)(?:\s+\[[^\]]+\])?:\*\*\s*(.*?)(?=\n\n\*\*(?:USER|AI)(?:\s+\[[^\]]+\])?:\*\*|\Z)",
    re.DOTALL,
)


def _volume_sort_key(path: Path) -> tuple[int, str]:
    match = re.search(r"ghost_pcp_(\d+)", path.stem, re.IGNORECASE)
    return (int(match.group(1)) if match else 0, path.name.lower())


def extract_pairs(markdown_files: list[Path]) -> list[tuple[str, str]]:
    turns = []
    for path in sorted(markdown_files, key=_volume_sort_key):
        text = path.read_text(encoding="utf-8-sig")
        for role, content in TURN_PATTERN.findall(text):
            content = content.strip()
            if content:
                turns.append(("user" if role == "USER" else "assistant", content))

    pairs = []
    user_turns = []
    assistant_turns = []
    for role, content in turns:
        if role == "user":
            if assistant_turns:
                pairs.append(("\n".join(user_turns), "\n".join(assistant_turns)))
                user_turns = []
                assistant_turns = []
            user_turns.append(content)
        elif user_turns:
            assistant_turns.append(content)
    if user_turns and assistant_turns:
        pairs.append(("\n".join(user_turns), "\n".join(assistant_turns)))
    return pairs


def build_records(
    pairs: list[tuple[str, str]],
    recent_percentage: float = 0.40,
    system_prompt: str | None = None,
) -> list[dict]:
    if not 0 < recent_percentage <= 1:
        raise ValueError("recent_percentage must be greater than 0 and at most 1.")
    if not pairs:
        raise ValueError("No complete user/assistant pairs were found.")

    keep_count = max(1, math.floor(len(pairs) * recent_percentage + 0.5))
    recent_pairs = pairs[-keep_count:]
    records = []
    for user, assistant in recent_pairs:
        conversations = []
        if system_prompt:
            conversations.append({"from": "system", "value": system_prompt})
        conversations.extend((
            {"from": "human", "value": user},
            {"from": "gpt", "value": assistant},
        ))
        records.append({"conversations": conversations})
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, default=Path("training_data.jsonl"))
    parser.add_argument("--recent-percent", type=float, default=40.0)
    args = parser.parse_args()

    files = list(args.input_dir.glob("ghost_pcp_*.md"))
    if not files:
        parser.error(f"No ghost_pcp_*.md files found in {args.input_dir.resolve()}")

    pairs = extract_pairs(files)
    records = build_records(pairs, args.recent_percent / 100)
    with args.output.open("w", encoding="utf-8") as output:
        for record in records:
            output.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"Wrote {len(records):,} recent conversation pairs to {args.output.resolve()}.")


if __name__ == "__main__":
    main()
