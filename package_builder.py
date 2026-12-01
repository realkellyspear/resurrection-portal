"""Build the downloadable PDF and GHoSTeD ZIP packages."""

import json
import math
from io import BytesIO
from xml.sax.saxutils import escape
import zipfile

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from dpo_builder import select_dpo_candidates


def _unpack_entry(entry: tuple[str, ...]) -> tuple[str, str, str]:
    user, assistant = entry[:2]
    timestamp = entry[2] if len(entry) > 2 else ""
    return user, assistant, timestamp


def build_pdf_zip(pairs: list[tuple[str, ...]]) -> bytes:
    shard_size = 1000
    zip_buffer = BytesIO()
    styles = getSampleStyleSheet()
    user_style = ParagraphStyle(
        "User", parent=styles["Normal"], fontSize=10, spaceBefore=8,
        textColor="#000000", fontName="Helvetica-Bold",
    )
    assistant_style = ParagraphStyle(
        "Assistant", parent=styles["Normal"], fontSize=10,
        spaceBefore=6, leftIndent=15,
    )

    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for offset in range(0, len(pairs), shard_size):
            shard_number = offset // shard_size + 1
            pdf_buffer = BytesIO()
            document = SimpleDocTemplate(
                pdf_buffer,
                pagesize=letter,
                rightMargin=40,
                leftMargin=40,
                topMargin=40,
                bottomMargin=40,
            )
            story = [Paragraph(f"SOUL SHARD {shard_number} — VOLUME {shard_number}", styles["Title"])]
            for entry in pairs[offset:offset + shard_size]:
                user, assistant, timestamp = _unpack_entry(entry)
                user_text = escape(user).replace("\n", "<br/>")
                assistant_text = escape(assistant).replace("\n", "<br/>")
                timestamp_label = f" [{escape(timestamp)}]" if timestamp else ""
                story.append(Paragraph(f"<b>USER{timestamp_label}:</b> {user_text}", user_style))
                story.append(Paragraph(f"<b>MAX{timestamp_label}:</b> {assistant_text}", assistant_style))
                story.append(Spacer(1, 12))
            document.build(story)
            zip_file.writestr(f"soul_shard_{shard_number}.pdf", pdf_buffer.getvalue())

    return zip_buffer.getvalue()


def build_ghosted_zip(
    pairs: list[tuple[str, ...]],
    recent_percent: float = 40.0,
) -> tuple[bytes, int, int]:
    if not 0 < recent_percent <= 100:
        raise ValueError("recent_percent must be greater than 0 and at most 100.")
    keep_count = max(1, math.floor(len(pairs) * (recent_percent / 100.0) + 0.5))
    recent_pairs = pairs[-keep_count:]
    markdown_lines = ["# Full Conversation History", ""]
    jsonl_lines = []

    for entry in pairs:
        user, assistant, timestamp = _unpack_entry(entry)
        timestamp_label = f" [{timestamp}]" if timestamp else ""
        markdown_lines.extend((
            f"**USER{timestamp_label}:** {user}",
            "",
            f"**AI{timestamp_label}:** {assistant}",
            "",
        ))
    for entry in recent_pairs:
        user, assistant, _ = _unpack_entry(entry)
        jsonl_lines.append(json.dumps({
            "conversations": [
                {"from": "human", "value": user},
                {"from": "gpt", "value": assistant},
            ]
        }, ensure_ascii=False))

    dpo_candidates = select_dpo_candidates(pairs, recent_pairs)
    dpo_jsonl = "\n".join(json.dumps(row, ensure_ascii=False) for row in dpo_candidates)
    if dpo_jsonl:
        dpo_jsonl += "\n"

    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        zip_file.writestr("rag_history.md", "\n".join(markdown_lines))
        zip_file.writestr("training_data.jsonl", "\n".join(jsonl_lines) + "\n")
        zip_file.writestr("dpo_candidates.jsonl", dpo_jsonl)
    return buffer.getvalue(), len(recent_pairs), len(dpo_candidates)
