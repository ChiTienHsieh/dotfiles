"""Check tidy-workspace decisions against real, isolated Git repositories."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/shared/tidy-workspace/scripts/inspect-workspace.sh"


class InspectWorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.env = {
            "HOME": str(self.home),
            "PATH": os.environ["PATH"],
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
        }
        self.source = self.home / "source"
        self.repo = self.home / "project"
        self.git(self.home, "init", "-b", "main", self.source)
        self.commit(self.source, "base")
        self.git(self.home, "clone", self.source, self.repo)

    def git(self, cwd, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=cwd, env=self.env, text=True, stderr=subprocess.STDOUT,
        ).strip()

    def commit(self, repo, message):
        self.git(repo, "commit", "--allow-empty", "-m", message)

    def inspect(self, *paths):
        output = subprocess.check_output(
            ["bash", SCRIPT, *paths], cwd=self.repo, env=self.env, text=True,
        )
        return [line for line in output.splitlines() if line.startswith("NEXT=")]

    def test_fetch_detects_behind_without_moving_head(self):
        before = self.git(self.repo, "rev-parse", "HEAD")
        self.commit(self.source, "remote")
        self.assertEqual(self.inspect(), ["NEXT=pull-ff-only"])
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), before)

    def test_divergence_takes_priority_over_dirty_files(self):
        self.commit(self.source, "remote")
        self.commit(self.repo, "local")
        (self.repo / "local.txt").touch()
        self.assertEqual(self.inspect(), ["NEXT=stop:diverged"])

    def test_dirty_home_checkout_is_not_task_work(self):
        live = self.home / "dotfiles"
        self.repo.rename(live)
        self.repo = self.home / "task" / "dotfiles"
        self.repo.parent.mkdir()
        self.git(live, "worktree", "add", "-b", "task", self.repo)
        (self.repo / "task.txt").touch()
        (live / "personal.txt").write_text("keep me")
        self.commit(self.source, "remote")
        self.assertEqual(self.inspect(), ["NEXT=review-dirty", "NEXT=review-dotfiles-main"])
        self.assertEqual((live / "personal.txt").read_text(), "keep me")
        self.assertEqual(self.git(live, "status", "--porcelain"), "?? personal.txt")
