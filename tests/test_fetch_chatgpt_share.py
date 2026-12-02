"""Parse a small synthetic ChatGPT share page without fetching external content."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/shared/fetch-known-url/scripts/fetch_chatgpt_share.py"
SPEC = importlib.util.spec_from_file_location("fetch_chatgpt_share", SCRIPT)
helper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(helper)

NULL = -5  # turbo-stream's constant for null


def build_values():
    """Return a turbo-stream value list shaped like a real share page.

    It holds the two things that crashed the old parser: an image part whose
    width is the literal number 6, and index 6 being a promise placeholder
    that points at itself. Following the 6 as an index walked into the
    placeholder and recursed until RecursionError.
    """
    return [
        {"_1": 2, "_3": 4},  # 0: route data
        "root",
        {"_5": 6},  # 2: root loader data
        "routes/share.$shareId.($action)",
        {"_7": 8, "_9": 10},  # 4: share loader data
        "promise",
        ["P", 6],  # 6: unresolved promise placeholder, points at itself
        "mapping",
        {"_11": 12, "_13": 14},  # 8
        "current_node",
        "node-b",  # 10
        "node-a",
        {"_15": 17, "_16": NULL},  # 12: root node, no parent
        "node-b",
        {"_15": 18, "_16": 11},  # 14: child of node-a
        "message",
        "parent",
        {"_19": 11, "_20": 21, "_22": 23, "_24": 25},  # 17: user message
        {"_19": 13, "_20": 26, "_22": 27, "_24": 28},  # 18: assistant message
        "id",
        "author",
        {"_29": 30},  # 21
        "content",
        {"_31": 32, "_33": 34},  # 23
        "create_time",
        1700000000.5,  # 25
        {"_29": 35},  # 26
        {"_31": 36, "_33": 37},  # 27
        1700000010.25,  # 28
        "role",
        "user",  # 30
        "content_type",
        "multimodal_text",  # 32
        "parts",
        [38, 39],  # 34
        "assistant",
        "text",  # 36
        [40],  # 37
        {"_41": 42, "_43": 44},  # 38: image part
        "What is this gym like?",  # 39
        "Open every day, beginner friendly.",  # 40
        "width",
        6,  # 42: a literal number, not an index
        "asset_pointer",
        "file-service://file-example",  # 44
    ]


def build_html(values):
    chunk = json.dumps(json.dumps(values))
    return (
        "<html><head><title>ChatGPT - Example share</title></head><body><script>"
        f"window.__reactRouterContext.streamController.enqueue({chunk});"
        "</script></body></html>"
    )


class ChatGPTSharePayloadTests(unittest.TestCase):
    def setUp(self):
        self.payload = helper.extract_payload(build_html(build_values()))

    def test_literal_numbers_are_not_followed_as_indices(self):
        self.assertEqual(self.payload.resolve_ref(42), 6)
        image_part = self.payload.resolve_ref(38)
        self.assertEqual(image_part, {"width": 6, "asset_pointer": "file-service://file-example"})

    def test_self_referencing_entry_stops_instead_of_recursing(self):
        self.assertEqual(self.payload.resolve_ref(6), ["P", None])
        self.assertEqual(self.payload.resolve_ref(2), {"promise": ["P", None]})

    def test_messages_follow_the_current_branch_in_order(self):
        messages = helper.extract_messages(self.payload)
        self.assertEqual(
            [(m["id"], m["role"], m["content_type"], m["text"]) for m in messages],
            [
                ("node-a", "user", "multimodal_text", "What is this gym like?"),
                ("node-b", "assistant", "text", "Open every day, beginner friendly."),
            ],
        )
        self.assertEqual(messages[0]["create_time"], 1700000000.5)


class ChatGPTShareCliTests(unittest.TestCase):
    def test_html_file_export_writes_markdown_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            html_file = tmp_path / "page.html"
            html_file.write_text(build_html(build_values()), encoding="utf-8")
            out_dir = tmp_path / "out"
            subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "https://chatgpt.com/share/example-share-id",
                    "--html-file",
                    str(html_file),
                    "--out-dir",
                    str(out_dir),
                ],
                check=True,
                capture_output=True,
                text=True,
            )

            data = json.loads((out_dir / "chatgpt-share-example-share-id.json").read_text(encoding="utf-8"))
            self.assertEqual(data["title"], "ChatGPT - Example share")
            self.assertEqual(data["message_count"], 2)
            markdown = (out_dir / "chatgpt-share-example-share-id.md").read_text(encoding="utf-8")
            self.assertIn("## 1. USER", markdown)
            self.assertIn("What is this gym like?", markdown)
            self.assertIn("## 2. ASSISTANT", markdown)


if __name__ == "__main__":
    unittest.main()
