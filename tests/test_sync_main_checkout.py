#!/usr/bin/env python3
"""scripts/sync-main-checkout.sh against real temporary repos: it catches the main checkout up with origin/main,
and stops without touching anything it would lose."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/sync-main-checkout.sh"


class SyncMainCheckoutTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        gitconfig = self.tmp / "gitconfig"
        # the user's ~/.gitconfig has pull.rebase=true; the script must work under it
        gitconfig.write_text("[user]\n\tname = Fixture\n\temail = fixture@example.invalid\n"
                             "[pull]\n\trebase = true\n[init]\n\tdefaultBranch = main\n")
        self.env = dict(os.environ, HOME=str(self.tmp), GIT_CONFIG_GLOBAL=str(gitconfig), GIT_CONFIG_NOSYSTEM="1")
        self.origin = self.tmp / "origin.git"
        self.git(self.tmp, "init", "-q", "--bare", str(self.origin))
        self.other = self.tmp / "other"           # where merged PRs land on main
        self.git(self.tmp, "clone", "-q", str(self.origin), str(self.other))
        self.commit(self.other, "zed.json", "v1\n")
        self.commit(self.other, "README", "hello\n")
        self.git(self.other, "push", "-q", "origin", "main")
        self.home = self.tmp / "dotfiles"         # the user's main checkout
        self.git(self.tmp, "clone", "-q", str(self.origin), str(self.home))
        (self.home / "scripts").mkdir()
        shutil.copy(SCRIPT, self.home / "scripts" / SCRIPT.name)

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, capture_output=True, text=True,
                              check=True).stdout.strip()

    def commit(self, repo, name, text):
        (repo / name).write_text(text)
        self.git(repo, "add", name)
        self.git(repo, "commit", "-qm", f"change {name}")

    def land_on_main(self, name, text):
        self.git(self.other, "pull", "-q", "--no-rebase", "origin", "main")
        self.commit(self.other, name, text)
        self.git(self.other, "push", "-q", "origin", "main")

    def sync(self, script=None):
        return subprocess.run(["bash", str(script or self.home / "scripts" / SCRIPT.name)], env=self.env,
                              capture_output=True, text=True)

    def head(self, repo=None):
        return self.git(repo or self.home, "rev-parse", "HEAD")

    def origin_main(self):
        return self.git(self.other, "rev-parse", "origin/main")

    def branch(self):
        return self.git(self.home, "branch", "--show-current")

    def test_behind_on_main_fast_forwards(self):
        self.land_on_main("README", "new\n")
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.head(), self.origin_main())

    def test_pushed_branch_switches_back_to_main(self):
        self.git(self.home, "switch", "-qc", "feature")
        self.commit(self.home, "README", "feature\n")
        self.git(self.home, "push", "-q", "origin", "feature")
        self.land_on_main("zed.json", "v2\n")
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.branch(), "main")
        self.assertEqual(self.head(), self.origin_main())
        self.assertIn("feature", result.stdout)

    def test_unpushed_branch_stops_and_stays(self):
        self.git(self.home, "switch", "-qc", "local-only")
        self.commit(self.home, "README", "not pushed\n")
        before = self.head()
        result = self.sync()
        self.assertEqual(result.returncode, 1)
        self.assertIn("還沒 push", result.stderr)
        self.assertEqual((self.branch(), self.head()), ("local-only", before))

    def test_app_edit_already_merged_is_restored_then_pulled(self):
        (self.home / "zed.json").write_text("v2\n")   # the user changed it in the app
        self.land_on_main("zed.json", "v2\n")         # and the PR that collected it merged
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.head(), self.origin_main())
        self.assertEqual(self.git(self.home, "status", "--porcelain", "--untracked-files=no"), "")

    def test_app_edit_not_on_main_is_kept(self):
        (self.home / "zed.json").write_text("mine\n")
        self.land_on_main("README", "new\n")
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.head(), self.origin_main())
        self.assertEqual((self.home / "zed.json").read_text(), "mine\n")

    def test_app_edit_conflicting_with_main_stops_and_is_kept(self):
        (self.home / "zed.json").write_text("mine\n")
        self.land_on_main("zed.json", "theirs\n")
        before = self.head()
        result = self.sync()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.head(), before)
        self.assertEqual((self.home / "zed.json").read_text(), "mine\n")

    def test_blocked_pull_leaves_merged_app_edits_as_they_were(self):
        (self.home / "zed.json").write_text("v2\n")   # already on main below
        (self.home / "README").write_text("mine\n")   # conflicts with main below
        self.land_on_main("zed.json", "v2\n")
        self.land_on_main("README", "theirs\n")
        result = self.sync()
        self.assertEqual(result.returncode, 1)
        self.assertEqual((self.home / "zed.json").read_text(), "v2\n")
        self.assertEqual((self.home / "README").read_text(), "mine\n")

    def test_blocked_merge_keeps_the_executable_bit(self):
        self.commit(self.other, "run.sh", "echo hi\n")
        self.git(self.other, "push", "-q", "origin", "main")
        self.git(self.home, "pull", "-q", "--no-rebase", "origin", "main")
        (self.home / "run.sh").chmod(0o755)            # made executable locally
        (self.home / "README").write_text("mine\n")    # conflicts with main below
        (self.other / "run.sh").chmod(0o755)
        self.git(self.other, "pull", "-q", "--no-rebase", "origin", "main")
        self.git(self.other, "commit", "-qam", "chmod run.sh")
        self.git(self.other, "push", "-q", "origin", "main")
        self.land_on_main("README", "theirs\n")
        result = self.sync()
        self.assertEqual(result.returncode, 1)
        self.assertTrue(os.access(self.home / "run.sh", os.X_OK))
        self.assertEqual((self.home / "README").read_text(), "mine\n")

    def test_staged_content_is_never_thrown_away(self):
        (self.home / "zed.json").write_text("staged-only-value\n")
        self.git(self.home, "add", "zed.json")
        (self.home / "zed.json").write_text("v2\n")
        self.land_on_main("zed.json", "v2\n")
        result = self.sync()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.git(self.home, "show", ":zed.json"), "staged-only-value")
        self.assertEqual((self.home / "zed.json").read_text(), "v2\n")

    def test_unpushed_commit_on_main_stops_before_touching_files(self):
        self.commit(self.home, "zed.json", "local-unpushed\n")
        (self.home / "zed.json").write_text("v1\n")   # back to what origin/main has
        before = self.head()
        result = self.sync()
        self.assertEqual(result.returncode, 1)
        self.assertIn("還沒 push", result.stderr)
        self.assertEqual(self.head(), before)
        self.assertEqual((self.home / "zed.json").read_text(), "v1\n")

    def test_non_ascii_file_name_is_restored(self):
        self.commit(self.other, "設定.json", "v1\n")
        self.git(self.other, "push", "-q", "origin", "main")
        self.git(self.home, "pull", "-q", "--no-rebase", "origin", "main")
        (self.home / "設定.json").write_text("v2\n")
        self.land_on_main("設定.json", "v2\n")
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.head(), self.origin_main())

    def test_run_from_a_worktree_syncs_the_main_checkout(self):
        linked = self.tmp / "linked"
        self.git(self.home, "worktree", "add", "-q", "-b", "work", str(linked), "origin/main")
        (linked / "scripts").mkdir(exist_ok=True)
        shutil.copy(SCRIPT, linked / "scripts" / SCRIPT.name)
        self.land_on_main("README", "new\n")
        result = self.sync(linked / "scripts" / SCRIPT.name)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.head(), self.origin_main())
        self.assertEqual(self.git(linked, "branch", "--show-current"), "work")


if __name__ == "__main__":
    unittest.main()
