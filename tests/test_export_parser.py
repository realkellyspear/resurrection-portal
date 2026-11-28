import io
import json
import unittest
import zipfile

from export_parser import ExportParseError, extract_entries, extract_pairs


class ExtractPairsTests(unittest.TestCase):
    def test_chatgpt_mapping_preserves_branch_order_and_combines_chunks(self):
        data = {
            "mapping": {
                "root": {"id": "root", "children": ["u1"]},
                "u1": {
                    "id": "u1",
                    "parent": "root",
                    "children": ["a1"],
                    "message": {"author": {"role": "user"}, "content": {"parts": ["Hi"]}},
                },
                "a1": {
                    "id": "a1",
                    "parent": "u1",
                    "children": ["a2"],
                    "message": {"author": {"role": "assistant"}, "content": {"parts": ["Hello"]}},
                },
                "a2": {
                    "id": "a2",
                    "parent": "a1",
                    "children": [],
                    "message": {"author": {"role": "assistant"}, "content": {"parts": [" there"]}},
                },
            }
        }
        pairs = extract_pairs("conversations.json", json.dumps(data).encode())
        self.assertEqual(pairs, [("Hi", "Hello\nthere")])

    def test_claude_content_blocks_ignore_thinking(self):
        data = [{
            "chat_messages": [
                {"sender": "human", "content": [{"type": "text", "text": "Question"}]},
                {"sender": "assistant", "content": [
                    {"type": "thinking", "thinking": "private"},
                    {"type": "text", "text": "Answer"},
                ]},
            ]
        }]
        self.assertEqual(
            extract_pairs("export.json", json.dumps(data).encode()),
            [("Question", "Answer")],
        )

    def test_extract_entries_preserves_timestamps_and_orders_them(self):
        data = [
            {"messages": [
                {"role": "user", "content": "later question", "create_time": "2024-01-02T00:00:00"},
                {"role": "assistant", "content": "later answer", "create_time": "2024-01-02T00:10:00"},
            ]},
            {"messages": [
                {"role": "user", "content": "earlier question", "create_time": "2024-01-01T00:00:00"},
                {"role": "assistant", "content": "earlier answer", "create_time": "2024-01-01T00:10:00"},
            ]},
        ]
        entries = extract_entries("export.json", json.dumps(data).encode())
        self.assertEqual(
            entries,
            [
                ("earlier question", "earlier answer", "2024-01-01 00:00:00"),
                ("later question", "later answer", "2024-01-02 00:00:00"),
            ],
        )

    def test_gemini_takeout_json_extracts_html_answer(self):
        data = [{
            "title": "Prompted What is 2 + 2?",
            "safeHtmlItem": [{"html": "<p>It is <strong>4</strong>.</p>"}],
        }]
        self.assertEqual(
            extract_pairs("MyActivity.json", json.dumps(data).encode()),
            [("What is 2 + 2?", "It is 4.")],
        )

    def test_gemini_takeout_html_extracts_prompt_and_response(self):
        raw_html = """
        <div class="outer-cell">
          <div class="header-cell">Gemini Apps</div>
          <div class="content-cell">Prompted: Explain gravity</div>
          <div class="content-cell"><p>It pulls objects together.</p></div>
        </div>
        """
        self.assertEqual(
            extract_pairs("MyActivity.html", raw_html.encode()),
            [("Explain gravity", "It pulls objects together.")],
        )

    def test_gemini_takeout_html_preserves_timestamp(self):
        raw_html = """
        <div class="outer-cell">
          <div class="header-cell">Gemini Apps</div>
          <div class="content-cell">Prompted: Explain gravity</div>
          <div class="content-cell">Jan 2, 2025, 1:00 PM</div>
          <div class="content-cell"><p>It pulls objects together.</p></div>
        </div>
        """
        self.assertEqual(
            extract_entries("MyActivity.html", raw_html.encode()),
            [("Explain gravity", "It pulls objects together.", "2025-01-02 13:00:00")],
        )

    def test_zip_is_parsed_without_extracting_members_to_disk(self):
        data = [{"messages": [
            {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "Hello"},
        ]}]
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("export/conversations.json", json.dumps(data))
        self.assertEqual(
            extract_pairs("export.zip", buffer.getvalue()),
            [("Hi", "Hello")],
        )

    def test_sharegpt_jsonl_input_is_read_as_pairs(self):
        row = {"conversations": [
            {"from": "system", "value": "System"},
            {"from": "human", "value": "Question"},
            {"from": "gpt", "value": "Answer"},
        ]}
        self.assertEqual(
            extract_pairs("training.jsonl", (json.dumps(row) + "\n").encode()),
            [("Question", "Answer")],
        )

    def test_reports_invalid_jsonl_line(self):
        with self.assertRaisesRegex(ExportParseError, "line 2"):
            extract_pairs("bad.jsonl", b'{"ok": true}\nnot-json\n')

    def test_strips_multiline_and_inline_grok_render_xml_blocks(self):
        data = [{
            "messages": [
                {
                    "role": "user",
                    "content": (
                        "Check this <grok:render card_id=\"u1\" card_type=\"image_card\">\n"
                        "<argument name=\"image_id\">img1</argument>\n"
                        "</grok:render> please"
                    ),
                },
                {
                    "role": "assistant",
                    "content": (
                        "First paragraph.\n\n"
                        "<grok:render card_id=\"c1\" card_type=\"citation_card\">\n"
                        "<argument name=\"citation_id\">1</argument>\n"
                        "</grok:render>\n\n"
                        "Second sentence <grok:render card_id=\"c2\" card_type=\"citation_card\">\n"
                        "<argument name=\"citation_id\">2</argument>\n"
                        "</grok:render>."
                    ),
                },
            ]
        }]
        self.assertEqual(
            extract_pairs("grok.json", json.dumps(data).encode()),
            [("Check this please", "First paragraph.\n\nSecond sentence.")],
        )

    def test_strips_self_closing_and_multiple_grok_render_tags_keeping_middle_text(self):
        data = [{
            "messages": [
                {"role": "user", "content": "Show sources"},
                {
                    "role": "assistant",
                    "content": (
                        "Alpha <grok:render card_id=\"a\" /> beta "
                        "<grok:render card_id=\"b\"><argument name=\"x\">1</argument></grok:render> gamma"
                    ),
                },
            ]
        }]
        self.assertEqual(
            extract_pairs("grok.json", json.dumps(data).encode()),
            [("Show sources", "Alpha beta gamma")],
        )

    def test_ignores_grok_render_only_message_nodes(self):
        data = [{
            "messages": [
                {"role": "user", "content": "Question"},
                {
                    "role": "assistant",
                    "content": (
                        "<grok:render card_id=\"only\" card_type=\"image_card\">\n"
                        "<argument name=\"id\">1</argument>\n"
                        "</grok:render>"
                    ),
                },
                {"role": "assistant", "content": "Real answer"},
            ]
        }]
        self.assertEqual(
            extract_pairs("grok.json", json.dumps(data).encode()),
            [("Question", "Real answer")],
        )


if __name__ == "__main__":
    unittest.main()
