"""In-memory conversation export parsing for the Resurrection Portal."""

from __future__ import annotations

from datetime import datetime, timezone
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
from typing import Any, Iterable
import zipfile


class ExportParseError(ValueError):
    """Raised when an uploaded file is unsupported or contains no conversations."""


_MESSAGE_KEYS = (
    "mapping",
    "chat_messages",
    "responses",
    "msgs",
    "messages",
    "history",
    "threads",
    "items",
    "chunks",
)

_IGNORED_JSON_NAMES = {
    "message_feedback.json",
    "model_comparisons.json",
    "shared_conversations.json",
    "settings.json",
    "user.json",
    "package.json",
    "package-lock.json",
    "personas.json",
    "persona.json",
}

_ENCRYPTED_ZIP_ERROR = (
    "This ZIP archive is password-protected (common for official Character.AI exports). "
    "Please extract message.json locally first using your lowercase account email as the "
    "password, then upload message.json instead."
)

_ASSISTANT_ROLES = {
    "assistant",
    "bot",
    "char",
    "character",
    "claude",
    "gpt",
    "grok",
    "model",
}
_USER_ROLES = {"human", "user"}
_TIMESTAMP_KEYS = (
    "create_time",
    "created_at",
    "timestamp",
    "time",
    "date",
    "sent_at",
    "update_time",
    "updated_at",
)

_GROK_RENDER_RE = re.compile(
    r"[ \t]*(?:<grok:render\b[^>]*/>|<grok:render\b[^>]*(?<!/)>.*?</grok:render>)",
    re.IGNORECASE | re.DOTALL,
)


def _strip_grok_render(text: str) -> str:
    if "<grok:render" not in text.lower():
        return text
    cleaned = _GROK_RENDER_RE.sub("", text)
    cleaned = re.sub(r"\n[ \t]*\n[ \t]*\n+", "\n\n", cleaned)
    return cleaned.strip()


def _format_timestamp(raw: object) -> str:
    if raw is None or isinstance(raw, bool):
        return ""
    if isinstance(raw, dict):
        for key in ("$date", "$numberLong", "iso", "value", "seconds"):
            if key in raw:
                return _format_timestamp(raw[key])
        return ""
    if isinstance(raw, (int, float)):
        value = float(raw)
        if value <= 0 or value != value:
            return ""
        if value > 1e14:
            value /= 1e6
        elif value > 1e11:
            value /= 1000
        if not 946684800 <= value <= 4102444800:
            return ""
        try:
            return datetime.fromtimestamp(value, tz=timezone.utc).astimezone().strftime(
                "%Y-%m-%d %H:%M:%S"
            )
        except (OSError, OverflowError, ValueError):
            return ""

    text = str(raw).strip()
    if not text:
        return ""
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        try:
            return _format_timestamp(float(text))
        except ValueError:
            return ""
    iso_text = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(iso_text)
        if not 2000 <= parsed.year <= 2100:
            return ""
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone()
        return parsed.strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        pass

    cleaned = text.replace("\u202f", " ").replace("\xa0", " ")
    cleaned = re.sub(
        r"\s+(?!(?:AM|PM)$)[A-Z]{2,5}(?:[+-]\d{1,2}(?::?\d{2})?)?$",
        "",
        cleaned,
    ).strip()
    for date_format in (
        "%b %d, %Y, %I:%M:%S %p",
        "%b %d, %Y, %I:%M %p",
        "%b %d, %Y %I:%M:%S %p",
        "%b %d, %Y %I:%M %p",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
    ):
        try:
            parsed = datetime.strptime(cleaned, date_format)
            if 2000 <= parsed.year <= 2100:
                return parsed.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return ""


def _timestamp_from_object(value: object) -> str:
    if not isinstance(value, dict):
        return ""
    for key in _TIMESTAMP_KEYS:
        if key in value and value[key] not in (None, "", 0, 0.0):
            timestamp = _format_timestamp(value[key])
            if timestamp:
                return timestamp
    return ""


class _PlainTextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in {"script", "style"}:
            self.skip_depth += 1
        elif not self.skip_depth and tag in {
            "br", "div", "p", "li", "tr", "h1", "h2", "h3", "pre",
        }:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style"}:
            self.skip_depth = max(0, self.skip_depth - 1)
        elif not self.skip_depth and tag in {
            "div", "p", "li", "tr", "h1", "h2", "h3", "pre",
        }:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip_depth:
            self.parts.append(data)


def _html_to_text(value: object) -> str:
    parser = _PlainTextHTMLParser()
    parser.feed(str(value or ""))
    parser.close()
    return re.sub(r"\n[ \t]*\n[ \t]*\n+", "\n\n", "".join(parser.parts)).strip()


class _TakeoutCardsParser(HTMLParser):
    """Collect Google Takeout activity cards without extracting archive files."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: list[str] = []
        self.depth = 0
        self.current: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = {
            value for key, raw in attrs if key.lower() == "class"
            for value in (raw or "").split()
        }
        if self.depth == 0 and "outer-cell" in classes:
            self.depth = 1
            self.current = []
            return
        if self.depth:
            if tag.lower() not in {"br", "hr", "img", "meta", "link", "input"}:
                self.depth += 1
            self.current.append(f"<{tag}>")

    def handle_endtag(self, tag: str) -> None:
        if not self.depth:
            return
        if tag.lower() not in {"br", "hr", "img", "meta", "link", "input"}:
            self.depth -= 1
        if self.depth == 0:
            self.cards.append("".join(self.current))
            self.current = []
        else:
            self.current.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self.depth:
            self.current.append(data)


def _role_text_timestamp(message: object) -> tuple[str, str, str]:
    if not isinstance(message, dict):
        return "", "", ""
    inner = message.get("message")
    if not isinstance(inner, dict):
        inner = message.get("response")
    if not isinstance(inner, dict):
        inner = message

    if inner.get("isThought") is True:
        return "", "", ""
    metadata = inner.get("metadata")
    if isinstance(metadata, dict) and metadata.get("is_visually_hidden_from_conversation"):
        return "", "", ""

    author = inner.get("author")
    if isinstance(author, dict):
        role = str(author.get("role") or "")
    elif isinstance(inner.get("src"), dict) and "is_human" in inner["src"]:
        role = "user" if inner["src"]["is_human"] else "assistant"
    elif "is_human" in inner:
        role = "user" if inner["is_human"] else "assistant"
    else:
        role = str(inner.get("sender") or inner.get("role") or inner.get("from") or "")

    role = role.lower().strip()
    if role in _USER_ROLES:
        role = "user"
    elif role in _ASSISTANT_ROLES:
        role = "assistant"

    content = inner.get("content")
    parts: list[str] = []
    if isinstance(content, dict):
        content_type = str(content.get("content_type") or "text")
        if content_type not in {"text", "multimodal_text"}:
            return role, "", ""
        content_parts = content.get("parts") or []
        if isinstance(content_parts, list):
            for part in content_parts:
                if isinstance(part, str):
                    parts.append(part)
                elif isinstance(part, dict) and isinstance(part.get("text"), str):
                    parts.append(part["text"])
    elif isinstance(content, list):
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                if str(block.get("type") or "").lower() in {
                    "thinking", "tool_use", "tool_result",
                }:
                    continue
                if isinstance(block.get("text"), str):
                    parts.append(block["text"])
    elif isinstance(content, str):
        parts.append(content)
    elif isinstance(inner.get("text"), str):
        parts.append(inner["text"])
    elif isinstance(inner.get("message"), str):
        parts.append(inner["message"])
    elif isinstance(inner.get("value"), str):
        parts.append(inner["value"])
    elif isinstance(inner.get("candidates"), list):
        for candidate in inner["candidates"]:
            if isinstance(candidate, dict) and isinstance(candidate.get("raw_content"), str):
                parts.append(candidate["raw_content"])
                break

    timestamp = _timestamp_from_object(inner) or _timestamp_from_object(message)
    return role, _strip_grok_render("\n".join(part for part in parts if part).strip()), timestamp


def _ordered_mapping_nodes(mapping: dict[str, Any]) -> list[object]:
    roots = [
        (key, node) for key, node in mapping.items()
        if isinstance(node, dict)
        and (not node.get("parent") or node.get("parent") not in mapping)
    ]
    ordered: list[object] = []
    seen: set[str] = set()
    stack = list(reversed(roots))
    while stack:
        key, node = stack.pop()
        if key in seen:
            continue
        seen.add(key)
        ordered.append(node)
        children = node.get("children") or []
        for child_id in reversed(children):
            child = mapping.get(child_id)
            if isinstance(child, dict):
                stack.append((child_id, child))

    # Keep disconnected mapping nodes rather than silently dropping messages.
    ordered.extend(
        node for key, node in mapping.items()
        if isinstance(node, dict) and key not in seen
    )
    return ordered


def _pair_nodes(
    nodes: Iterable[object],
    fallback_timestamp: str = "",
) -> list[tuple[str, str, str]]:
    pairs: list[tuple[str, str, str]] = []
    users: list[str] = []
    assistants: list[str] = []
    turn_timestamp = ""

    def flush() -> None:
        nonlocal turn_timestamp
        if users and assistants:
            pairs.append((
                "\n".join(users).strip(),
                "\n".join(assistants).strip(),
                turn_timestamp or fallback_timestamp,
            ))
        users.clear()
        assistants.clear()
        turn_timestamp = ""

    for node in nodes:
        role, text, timestamp = _role_text_timestamp(node)
        if not text:
            continue
        if role == "user":
            if assistants:
                flush()
            users.append(text)
            if timestamp and not turn_timestamp:
                turn_timestamp = timestamp
        elif role == "assistant" and users:
            assistants.append(text)
            if timestamp and not turn_timestamp:
                turn_timestamp = timestamp
    flush()
    return pairs


def _find_message_nodes(value: object) -> list[object] | None:
    if isinstance(value, dict):
        for key in _MESSAGE_KEYS:
            source = value.get(key)
            if isinstance(source, dict):
                if key == "mapping":
                    return _ordered_mapping_nodes(source)
                return list(source.values())
            if isinstance(source, list):
                return source
        for child in value.values():
            found = _find_message_nodes(child)
            if found is not None:
                return found
    return None


def _extract_gemini_json(data: object) -> list[tuple[str, str, str]]:
    items = data if isinstance(data, list) else [data]
    pairs: list[tuple[str, str, str]] = []
    for entry in items:
        if not isinstance(entry, dict):
            continue
        title = str(entry.get("title") or "")
        if title.startswith("Uploaded "):
            continue
        safe_items = entry.get("safeHtmlItem")
        if not isinstance(safe_items, list):
            continue
        user = title[len("Prompted "):].strip() if title.startswith("Prompted ") else ""
        answers = [
            _html_to_text(item.get("html"))
            for item in safe_items
            if isinstance(item, dict) and item.get("html")
        ]
        answer = "\n\n".join(text for text in answers if text).strip()
        if not user and answer:
            attachments = entry.get("attachedFiles")
            if isinstance(attachments, list) and attachments:
                names = [
                    str(item.get("name") if isinstance(item, dict) else item)
                    for item in attachments
                ]
                user = f"[Attached: {', '.join(names)}]"
            elif title.startswith("Prompted ") or title.strip().rstrip(":") == "Prompted":
                user = "[Attachment / non-text prompt]"
        if user and answer:
            pairs.append((user, answer, _timestamp_from_object(entry)))
    return pairs


def _extract_json_pairs(data: object) -> list[tuple[str, str, str]]:
    gemini_pairs = _extract_gemini_json(data)
    if gemini_pairs:
        return gemini_pairs

    if isinstance(data, dict):
        if isinstance(data.get("conversations"), list):
            items = data["conversations"]
        elif isinstance(data.get("histories"), list):
            items = data["histories"]
        else:
            items = [data]
    elif isinstance(data, list):
        items = data
    else:
        return []

    # A top-level list of role/content messages is one conversation, not many.
    if items and all(
        isinstance(item, dict)
        and any(key in item for key in ("role", "sender", "from", "is_human"))
        for item in items
    ):
        return _pair_nodes(items)

    pairs: list[tuple[str, str, str]] = []
    for entry in items:
        if not isinstance(entry, dict):
            continue
        if "instruction" in entry and "response" in entry:
            user = str(entry.get("instruction") or "").strip()
            answer = str(entry.get("response") or "").strip()
            if user and answer:
                pairs.append((user, answer, _timestamp_from_object(entry)))
            continue
        nodes = _find_message_nodes(entry)
        if nodes is not None:
            fallback = _timestamp_from_object(entry.get("conversation")) or _timestamp_from_object(entry)
            pairs.extend(_pair_nodes(nodes, fallback))
    return pairs


def _extract_gemini_html(raw_html: str) -> list[tuple[str, str, str]]:
    if not any(term in raw_html[:50000].lower() for term in ("outer-cell", "content-cell")):
        return []
    parser = _TakeoutCardsParser()
    parser.feed(raw_html)
    parser.close()
    pairs = []
    for card in parser.cards:
        text = _html_to_text(card)
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        prompt_index = next(
            (i for i, line in enumerate(lines) if line.startswith("Prompted")),
            None,
        )
        if prompt_index is None:
            continue
        prompt = lines[prompt_index][len("Prompted"):].lstrip(": ").strip()
        answer_lines = lines[prompt_index + 1:]
        timestamp = ""
        while answer_lines and (
            answer_lines[0].startswith(("Products:", "Why is this here?"))
            or re.match(r"^[A-Z][a-z]{2}\s+\d{1,2},\s+\d{4}", answer_lines[0])
        ):
            if not timestamp:
                timestamp = _format_timestamp(answer_lines[0])
            answer_lines.pop(0)
        answer = "\n".join(answer_lines).strip()
        if answer:
            pairs.append((prompt or "[Attachment / non-text prompt]", answer, timestamp))
    return pairs


def _read_json(raw: bytes) -> object:
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ExportParseError(f"Could not read JSON export: {exc}") from exc


def _read_jsonl(raw: bytes) -> list[tuple[str, str, str]]:
    rows = []
    try:
        text = raw.decode("utf-8-sig")
        for line_number, line in enumerate(text.splitlines(), start=1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ExportParseError(
                        f"Invalid JSONL at line {line_number}: {exc.msg}"
                    ) from exc
    except UnicodeDecodeError as exc:
        raise ExportParseError("JSONL export must be UTF-8 encoded.") from exc

    pairs: list[tuple[str, str, str]] = []
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("conversations"), list):
            pairs.extend(_pair_nodes(row["conversations"]))
        else:
            pairs.extend(_extract_json_pairs(row))
    return pairs


def _zip_candidates(names: list[str]) -> list[str]:
    files = [name for name in names if not name.endswith("/")]
    conversation_json = [
        name for name in files
        if Path(name).name.lower() == "conversations.json"
        or (
            Path(name).name.lower().startswith("conversations-")
            and Path(name).suffix.lower() == ".json"
        )
    ]
    activity_json = [
        name for name in files
        if Path(name).name.lower() in {"myactivity.json", "my activity.json"}
    ]
    activity_html = [
        name for name in files
        if Path(name).name.lower() in {"myactivity.html", "my activity.html"}
    ]
    jsonl_files = [name for name in files if Path(name).suffix.lower() == ".jsonl"]
    if conversation_json or activity_json:
        selected = conversation_json + activity_json + jsonl_files
        json_dirs = {str(Path(name).parent).lower() for name in activity_json}
        selected.extend(
            name for name in activity_html if str(Path(name).parent).lower() not in json_dirs
        )
        return selected
    if activity_html:
        return activity_html + jsonl_files

    candidates = [
        name for name in files
        if Path(name).suffix.lower() == ".json"
        and Path(name).name.lower() not in _IGNORED_JSON_NAMES
    ]
    return candidates + jsonl_files


def _extract_zip(raw: bytes) -> list[tuple[str, str, str]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except (zipfile.BadZipFile, OSError) as exc:
        raise ExportParseError("This ZIP file is invalid or could not be opened.") from exc

    with archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        info_by_name = {info.filename: info for info in infos}
        total_size = sum(info.file_size for info in infos)
        if total_size > 512 * 1024 * 1024:
            raise ExportParseError("The uncompressed ZIP contents exceed the 512 MB processing limit.")
        candidates = _zip_candidates([info.filename for info in infos])
        if not candidates:
            if any(info.flag_bits & 0x1 for info in infos):
                raise ExportParseError(_ENCRYPTED_ZIP_ERROR)
            raise ExportParseError(
                "No supported conversation JSON, JSONL, or Gemini Takeout HTML was found in the ZIP."
            )
        pairs: list[tuple[str, str, str]] = []
        for name in candidates:
            info = info_by_name.get(name)
            if info is not None and (info.flag_bits & 0x1):
                raise ExportParseError(_ENCRYPTED_ZIP_ERROR)
            try:
                raw_member = archive.read(name)
            except (KeyError, RuntimeError, NotImplementedError, zipfile.BadZipFile) as exc:
                err_msg = str(exc).lower()
                if "encrypted" in err_msg or "password" in err_msg:
                    raise ExportParseError(_ENCRYPTED_ZIP_ERROR) from exc
                raise ExportParseError(f"Could not read ZIP member {Path(name).name}: {exc}") from exc
            suffix = Path(name).suffix.lower()
            if suffix == ".json":
                pairs.extend(_extract_json_pairs(_read_json(raw_member)))
            elif suffix == ".jsonl":
                pairs.extend(_read_jsonl(raw_member))
            elif suffix in {".html", ".htm"}:
                pairs.extend(_extract_gemini_html(raw_member.decode("utf-8-sig", errors="replace")))
    return pairs


def extract_entries(filename: str, raw: bytes) -> list[tuple[str, str, str]]:
    """Extract ordered (user, assistant, timestamp) entries from supported exports."""
    suffix = Path(filename).suffix.lower()
    if suffix == ".zip":
        pairs = _extract_zip(raw)
    elif suffix == ".json":
        pairs = _extract_json_pairs(_read_json(raw))
    elif suffix == ".jsonl":
        pairs = _read_jsonl(raw)
    elif suffix in {".html", ".htm"}:
        pairs = _extract_gemini_html(raw.decode("utf-8-sig", errors="replace"))
    else:
        raise ExportParseError("Supported uploads are .json, .jsonl, .html, and .zip.")

    cleaned_pairs: list[tuple[str, str, str]] = []
    for user, assistant, timestamp in pairs:
        clean_user = _strip_grok_render(user).strip()
        clean_assistant = _strip_grok_render(assistant).strip()
        if clean_user and clean_assistant:
            cleaned_pairs.append((clean_user, clean_assistant, timestamp))
    pairs = cleaned_pairs
    if not pairs:
        raise ExportParseError(
            "No complete user/assistant interactions were found. Check that the export format is supported."
        )
    if all(timestamp for _, _, timestamp in pairs):
        pairs.sort(key=lambda entry: entry[2])
    return pairs


def extract_pairs(filename: str, raw: bytes) -> list[tuple[str, str]]:
    """Extract ordered user/assistant pairs from supported export files."""
    return [
        (user, assistant)
        for user, assistant, _ in extract_entries(filename, raw)
    ]
