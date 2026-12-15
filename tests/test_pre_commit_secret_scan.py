#!/usr/bin/env python3
"""pre-commit 的機密掃描：新版 gitleaks 用 `git` 子指令，舊版用 `protect`。"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOKS = REPO_ROOT / "hooks"

# 假的 gitleaks 把收到的參數記進 calls；FAKE_EXIT 是掃描的結束碼（1＝找到東西）。
# 舊版沒有 `git` 子指令，`gitleaks git ...` 一律失敗。
OLD_GITLEAKS = '#!/bin/sh\n[ "$1" = git ] && exit 1\necho "$*" >> "$(dirname "$0")/calls"\nexit FAKE_EXIT\n'
# 新版：`gitleaks git --help` 能跑。
NEW_GITLEAKS = '#!/bin/sh\necho "$*" >> "$(dirname "$0")/calls"\n[ "$2" = --help ] && exit 0\nexit FAKE_EXIT\n'


def commit_with_fake_gitleaks(script: str, found: bool) -> tuple[subprocess.CompletedProcess[str], str]:
    """在暫存 repo 用假的 gitleaks commit 一個檔，回傳 commit 結果和 gitleaks 收到的參數。"""
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        repo = tmpdir / "repo"
        fakebin = tmpdir / "bin"
        repo.mkdir()
        fakebin.mkdir()
        gitleaks = fakebin / "gitleaks"
        gitleaks.write_text(script.replace("FAKE_EXIT", "1" if found else "0"))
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
        (repo / "notes.txt").write_text("hello\n")
        run("git", "add", "notes.txt")
        result = run("git", "commit", "-m", "test")
        calls = fakebin / "calls"
        return result, calls.read_text() if calls.exists() else ""


class GitleaksVersionTests(unittest.TestCase):
    def test_current_gitleaks_scans_with_git_subcommand(self) -> None:
        result, calls = commit_with_fake_gitleaks(NEW_GITLEAKS, found=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("git --pre-commit --staged", calls)

    def test_old_gitleaks_scans_with_protect(self) -> None:
        result, calls = commit_with_fake_gitleaks(OLD_GITLEAKS, found=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("protect --staged", calls)

    def test_old_gitleaks_finding_blocks_commit(self) -> None:
        result, calls = commit_with_fake_gitleaks(OLD_GITLEAKS, found=True)
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("protect --staged", calls)
        self.assertIn("gitleaks found potential secrets", output)


if __name__ == "__main__":
    unittest.main()
