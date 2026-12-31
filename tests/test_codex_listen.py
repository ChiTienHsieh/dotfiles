"""Exercise codex-listen against a stand-in Codex: no network, no real settings, no real audio."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills/shared/delegate/scripts/codex-listen"
PROFILE = REPO_ROOT / "codex/cc-worker-ro.config.toml"

FAKE_CODEX = """#!/usr/bin/env python3
import json, os, sys

fake = json.loads(os.environ["FAKE"])
if sys.argv[1:] == ["debug", "models"]:
    print(json.dumps({"models": [{"slug": "ears", "input_modalities": fake["modalities"]}]}))
    sys.exit()

def say(**message):
    print(json.dumps(message), flush=True)

for line in sys.stdin:
    with open(os.environ["FAKE_LOG"], "a") as log:
        log.write(line)
    request = json.loads(line)
    if request.get("method") == "initialize":
        say(id=request["id"], result={})
    elif request.get("method") == "thread/start":
        environments = fake["thread"].pop("environments")
        say(id=request["id"], result={"thread": {"id": "t", "environments": environments}, **fake["thread"]})
    elif request.get("method") == "turn/start":
        say(id=request["id"], result={})
        say(id="approval", method="item/commandExecution/requestApproval", params={})
    elif request.get("id") == "approval" and fake["status"] != "hang":
        say(method="item/completed", params={"item": {"type": "agentMessage", "text": fake["answer"]}})
        say(method="turn/completed", params={"turn": {"status": fake["status"]}})
"""


class CodexListenTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.out, self.log = self.dir / "answer.md", self.dir / "log.jsonl"
        self.profile = self.dir / ".codex/cc-worker-ro.config.toml"
        self.profile.parent.mkdir()
        self.profile.write_text(PROFILE.read_text(encoding="utf-8"), encoding="utf-8")
        codex = self.dir / "codex"
        codex.write_text(FAKE_CODEX)
        codex.chmod(0o755)
        for name in ("spec.md", "clip.wav", "face.jpg", "film.mov"):
            (self.dir / name).write_text(name)
        self.fake = {
            "modalities": ["text", "audio"],
            "status": "completed",
            "answer": "heard it",
            "thread": {
                "model": "ears",
                "activePermissionProfile": {"id": "cc-worker-ro"},
                "instructionSources": [],
                "isolatedDynamicTools": True,
                "environments": [],
            },
        }

    def listen(self, *media):
        env = {
            **os.environ,
            "HOME": str(self.dir),
            "CODEX_BIN": str(self.dir / "codex"),
            "FAKE": json.dumps(self.fake),
            "FAKE_LOG": str(self.log),
        }
        command = [sys.executable, SCRIPT, "--model", "ears", "--timeout", "2", "--out", self.out]
        command += [self.dir / name for name in ("spec.md", *(media or ("clip.wav",)))]
        return subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)

    def sent(self, method):
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [message for message in map(json.loads, lines) if message.get("method") == method]

    def test_attaches_media_without_tools_and_saves_the_answer(self):
        done = self.listen("clip.wav", "face.jpg")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.out.read_text(), "heard it\n")

        thread = self.sent("thread/start")[0]["params"]
        self.assertEqual(thread["config"], tomllib.loads(PROFILE.read_text(encoding="utf-8")))
        self.assertIs(thread["isolatedDynamicTools"], True)
        self.assertEqual(thread["environments"], [])
        self.assertEqual(
            [(item["type"], item.get("path") or item["text"]) for item in self.sent("turn/start")[0]["params"]["input"]],
            [
                ("text", "spec.md"),
                ("localAudio", str((self.dir / "clip.wav").resolve())),
                ("localImage", str((self.dir / "face.jpg").resolve())),
            ],
        )
        approval = json.loads(self.log.read_text().splitlines()[-1])
        self.assertEqual(approval["id"], "approval")
        self.assertIn("error", approval)

    def assert_nothing_sent(self, *media):
        self.assertNotEqual(self.listen(*media).returncode, 0)
        self.assertFalse(self.sent("turn/start"))
        self.assertFalse(self.out.exists())

    def test_sends_nothing_when_the_input_or_model_cannot_work(self):
        self.assert_nothing_sent("film.mov")
        self.assert_nothing_sent("missing.wav")
        self.fake["modalities"] = ["text", "image"]
        self.assert_nothing_sent()

    def test_sends_nothing_without_the_worker_profile(self):
        self.profile.unlink()
        self.assert_nothing_sent()

    def test_sends_nothing_when_codex_reports_a_different_setup(self):
        for field, value in (
            ("model", "other"),
            ("activePermissionProfile", None),
            ("instructionSources", ["~/.codex/AGENTS.md"]),
            ("isolatedDynamicTools", None),
            ("environments", [{"cwd": "/work"}]),
        ):
            with self.subTest(field=field):
                original = self.fake["thread"][field]
                self.fake["thread"][field] = value
                self.assert_nothing_sent()
                self.fake["thread"][field] = original

    def test_failed_empty_or_stuck_turns_are_errors(self):
        for status, answer in (("failed", "partial"), ("completed", " "), ("hang", "")):
            with self.subTest(status=status):
                self.fake.update(status=status, answer=answer)
                self.assertNotEqual(self.listen().returncode, 0)
                self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
