#!/usr/bin/env python3
"""pre-commit 的機密掃描：gitleaks 太舊時改走基本掃描，不誤報。"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOKS = REPO_ROOT / "hooks"

# 舊版 gitleaks 沒有 `git` 子指令，`gitleaks git ...` 一律失敗。
OLD_GITLEAKS = '#!/bin/sh\n[ "$1" = git ] && { echo "unknown command" >&2; exit 1; }\nexit 0\n'
# 新版：`gitleaks git --help` 成功，掃描也沒找到東西。
NEW_GITLEAKS = '#!/bin/sh\necho "$*" >> "$(dirname "$0")/calls"\nexit 0\n'


def commit_with_fake_gitleaks(script: str, staged: str) -> tuple[subprocess.CompletedProcess[str], str]:
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        repo = tmpdir / "repo"
        fakebin = tmpdir / "bin"
        repo.mkdir()
        fakebin.mkdir()
        gitleaks = fakebin / "gitleaks"
        gitleaks.write_text(script)
        gitleaks.chmod(0o755)
        env = {
            **os.environ,
            "HOME": tmp,
            "GIT_CONFIG_NOSYSTEM": "1",
            "PATH": f"{fakebin}{os.pathsep}{os.environ['PATH']}",
        }

        def run(*cmd: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(cmd, cwd=repo, capture_output=True, text=True, env=env, timeout=30)

        run("git", "init", "-b", "main")
        run("git", "config", "user.email", "test@test.invalid")
        run("git", "config", "user.name", "Test")
        (repo / "hooks").mkdir()
        (repo / "hooks/jargon-allowlist.yml").write_text((HOOKS / "jargon-allowlist.yml").read_text(encoding="utf-8"), encoding="utf-8")
        for name in ("pre-commit", "check-wording"):
            hook = repo / ".git/hooks" / name
            hook.write_text((HOOKS / name).read_text(encoding="utf-8"), encoding="utf-8")
            hook.chmod(0o755)
        (repo / "notes.txt").write_text(staged)
        run("git", "add", "notes.txt")
        result = run("git", "commit", "-m", "test")
        calls = fakebin / "calls"
        return result, calls.read_text() if calls.exists() else ""


class OldGitleaksTests(unittest.TestCase):
    def test_clean_commit_passes_with_upgrade_hint(self) -> None:
        result, _ = commit_with_fake_gitleaks(OLD_GITLEAKS, "hello\n")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertIn("older than 8.19", output)
        self.assertNotIn("gitleaks found potential secrets", output)

    def test_fallback_still_blocks_a_token(self) -> None:
        token = "ghp_" + "A" * 24  # 拆開寫，這個測試檔本身才不會被掃到
        result, _ = commit_with_fake_gitleaks(OLD_GITLEAKS, f"token = {token}\n")
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("Potential secret detected", output)


class CurrentGitleaksTests(unittest.TestCase):
    def test_uses_git_subcommand_without_hint(self) -> None:
        result, calls = commit_with_fake_gitleaks(NEW_GITLEAKS, "hello\n")
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertNotIn("older than 8.19", output)
        self.assertIn("git --pre-commit --staged", calls)


if __name__ == "__main__":
    unittest.main()
