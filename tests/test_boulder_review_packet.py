"""Exercise the offline pre-publication check in a synthetic Git repository."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "skills/shared/boulder-replay/scripts/review_packet.py"


class ReviewPacket(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.results = self.root / "results"
        self.results.mkdir()
        self.pr = self.root / "pr.json"
        self.pr.write_text(json.dumps({"title": "字幕", "body": "示範"}))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=tmp.name, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("commit", "-qm", "base", "--allow-empty")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("switch", "-qc", "topic")
        self.edit(b"temporary text\n")
        self.edit(b"public text\n")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True)

    def edit(self, data):
        (self.repo / "example").write_bytes(data)
        self.git("add", "example")
        self.git("commit", "-qm", "edit example")

    def check(self, action="verify", ok=True):
        args = [sys.executable, str(SCRIPT), action, self.pr]
        if action == "verify":
            args.append(self.results)
        p = subprocess.run(args, cwd=self.repo, env=self.env, text=True, capture_output=True)
        self.assertEqual(p.returncode, 0 if ok else 1, p.stderr)
        return p.stdout

    def approve(self):
        packet = self.check("prepare")
        digest = packet.splitlines()[0].split()[1]
        self.vote = {"packet": digest, "privacy": "clear", "verdict": "pass", "review": "OK"}
        for index in range(3):
            self.record(index)
        return packet

    def record(self, index, **changes):
        response = {"session_id": str(index), "is_error": False,
                    "result": json.dumps(self.vote)} | changes
        (self.results / str(index)).write_text(json.dumps(response))

    def test_includes_intermediate_commit_and_pr(self):
        packet = self.approve()
        for value in ("temporary text", "public text", "edit example", "Fixture", "topic", "字幕", "示範"):
            self.assertIn(value, packet)
        self.check()

    def test_missing_repeated_or_failed_result_blocks(self):
        self.approve()
        (self.results / "2").unlink()
        self.check(ok=False)
        for change in ({"session_id": "0"}, {"is_error": True}, {"result": "not JSON"}):
            self.record(2, **change)
            self.check(ok=False)

    def test_one_dissent_even_after_three_approvals_blocks(self):
        self.approve()
        for change in ({"privacy": "block"}, {"verdict": "block"}, {"privacy": ""}):
            self.record(3, result=json.dumps(self.vote | change))
            self.check(ok=False)

    def test_linked_pr_results_or_reply_are_rejected(self):
        self.approve()
        for path in (self.pr, self.results, self.results / "0"):
            original = path.rename(path.with_suffix(".original"))
            path.symlink_to(original)
            self.check(ok=False)
            path.unlink()
            original.rename(path)
        self.check()

    def test_changed_pr_or_commit_invalidates_every_vote(self):
        self.approve()
        original = self.pr.read_bytes()
        for field in ("title", "body"):
            self.pr.write_text(json.dumps(json.loads(original) | {field: "changed"}))
            self.check(ok=False)
        self.pr.write_bytes(original)
        self.git("commit", "-qm", "message only", "--allow-empty")
        self.check(ok=False)

    def test_dirty_or_binary_history_cannot_be_prepared(self):
        (self.repo / "example").write_bytes(b"unsaved\n")
        self.check("prepare", ok=False)
        self.edit(b"\x00\x01")
        self.edit(b"regular text\n")
        self.check("prepare", ok=False)

    def test_intermediate_submodule_is_not_a_text_change(self):
        self.git("update-index", "--add", "--cacheinfo", "160000",
                 subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo,
                                         env=self.env, text=True).strip(), "linked")
        self.git("commit", "-qm", "add gitlink")
        self.git("update-index", "--force-remove", "linked")
        self.git("commit", "-qm", "remove gitlink")
        self.check("prepare", ok=False)

    def test_symlink_in_history_is_not_its_target(self):
        (self.repo / "linked").symlink_to("example")
        self.git("add", "linked")
        self.git("commit", "-qm", "add symlink")
        self.check("prepare", ok=False)

    def test_branch_change_or_ambiguous_pr_is_not_the_same_packet(self):
        self.approve()
        self.git("branch", "-m", "different")
        self.check(ok=False)
        self.pr.write_text('{"title":"title","body":"before","body":"after"}')
        self.check("prepare", ok=False)
