#!/usr/bin/env python3
"""pre-commit 的機密掃描：依 gitleaks 版本選掃描方式，沒裝 gitleaks 時走 regex。"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOKS = REPO_ROOT / "hooks"

# 假的 gitleaks：`version` 印出 FAKE_VERSION；其他呼叫把參數記進 calls，
# 結束碼是 FAKE_EXIT（99＝找到東西，其他非 0＝gitleaks 自己壞掉）。
FAKE_GITLEAKS = (
    "#!/bin/sh\n"
    "[ \"$1\" = version ] && { printf '%s\\n' 'FAKE_VERSION'; exit 0; }\n"
    'echo "$*" >> "$(dirname "$0")/calls"\n'
    "exit FAKE_EXIT\n"
)
FLAGS = "--staged --no-banner --redact -v --log-level warn --exit-code 99"
GIT_SCAN = f"git --pre-commit {FLAGS}"
PROTECT_SCAN = f"protect {FLAGS}"
FOUND = 99
# 拆開寫，免得這個檔本身被 secret scan 擋下。
FAKE_SECRETS = {
    "private key": "-----BEGIN " + "RSA PRIVATE KEY-----",
    "GitHub token": "ghp_" + "a1" * 18,
    "GitHub fine-grained token": "github_pat_" + "a1_" * 8,
    "OpenAI-style key": "sk-" + "a1-" * 8,
    "Slack token": "xoxb-" + "1234567890",
    "AWS key": "AKIA" + "QWERTYUIOPASDFGH",
    "Google API key": "AIza" + "a1_-" * 9,
}


def path_without_gitleaks(tmpdir: Path) -> str:
    """回傳拿掉 gitleaks 的 PATH。

    遇到放了 gitleaks 的目錄，就另建一個目錄，把裡面除了 gitleaks 以外的工具都 symlink 過去。
    """
    dirs = []
    for index, entry in enumerate(os.environ["PATH"].split(os.pathsep)):
        directory = Path(entry)
        if not (directory / "gitleaks").exists():
            dirs.append(entry)
            continue
        shim = tmpdir / f"shim{index}"
        shim.mkdir()
        for tool in directory.iterdir():
            if tool.name != "gitleaks":
                (shim / tool.name).symlink_to(tool)
        dirs.append(str(shim))
    return os.pathsep.join(dirs)


def commit_with_gitleaks(
    version: str | None,
    scan_exit: int = 0,
    content: str = "hello\n",
    existing: str | None = None,
    zshenv: str = "",
    extra_env: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """在暫存 repo commit notes.txt，回傳 commit 結果和 gitleaks 掃描時收到的參數。

    version 是假 gitleaks 印出的版本；None 代表這台機器沒裝 gitleaks。
    existing 是裝 hook 之前就已經 commit 的 notes.txt 內容。
    zshenv 會寫進 hook 的 zsh 讀的 .zshenv，模擬使用者自己的 zsh 設定。
    """
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        repo = tmpdir / "repo"
        fakebin = tmpdir / "bin"
        repo.mkdir()
        fakebin.mkdir()
        if version is None:
            path = path_without_gitleaks(tmpdir)
        else:
            gitleaks = fakebin / "gitleaks"
            script = FAKE_GITLEAKS.replace("FAKE_VERSION", version)
            gitleaks.write_text(script.replace("FAKE_EXIT", str(scan_exit)))
            gitleaks.chmod(0o755)
            path = f"{fakebin}{os.pathsep}{os.environ['PATH']}"
        # ZDOTDIR 和 git 的全域設定也換掉，才不會讀到開發者自己的 .zshenv 和 git config。
        env = {**os.environ, "HOME": tmp, "ZDOTDIR": tmp, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "PATH": path, **(extra_env or {})}
        (tmpdir / ".zshenv").write_text(zshenv)

        def run(*cmd: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(cmd, cwd=repo, capture_output=True, text=True, env=env, timeout=30)

        run("git", "init", "-b", "main")
        run("git", "config", "user.email", "test@test.invalid")
        run("git", "config", "user.name", "Test")
        notes = repo / "notes.txt"
        if existing is not None:
            notes.write_text(existing)
            run("git", "add", "notes.txt")
            run("git", "commit", "-m", "existing")
        (repo / "hooks").mkdir()
        (repo / "hooks/jargon-allowlist.yml").write_text((HOOKS / "jargon-allowlist.yml").read_text(encoding="utf-8"), encoding="utf-8")
        for name in ("pre-commit", "check-wording"):
            hook = repo / ".git/hooks" / name
            hook.write_text((HOOKS / name).read_text(encoding="utf-8"), encoding="utf-8")
            hook.chmod(0o755)
        notes.write_text(content)
        run("git", "add", "notes.txt")
        result = run("git", "commit", "-m", "test")
        calls = fakebin / "calls"
        return result, calls.read_text().splitlines() if calls.exists() else []


class GitleaksVersionTests(unittest.TestCase):
    def test_scan_follows_gitleaks_version(self) -> None:
        cases = {
            "8.30.1": GIT_SCAN,
            "8.20.0": GIT_SCAN,
            "9.0.0": GIT_SCAN,
            # 版號前面多一個 v 也要認得。
            "v8.24.3": GIT_SCAN,
            # 8.19.1–8.19.3 的 `git --pre-commit` 會漏掉 staged 的機密，要用 protect。
            "8.19.3": PROTECT_SCAN,
            "8.17.0": PROTECT_SCAN,
            # 8.13.0–8.16.1 掃得到機密，只是不讀 .gitleaksignore，照樣用 protect 掃。
            "8.16.0": PROTECT_SCAN,
            "8.13.0": PROTECT_SCAN,
            # Debian／Ubuntu 套件（8.16）和 `go install` 編的版本沒有版號。
            "version is set by build process": PROTECT_SCAN,
            "": PROTECT_SCAN,
        }
        for version, scan in cases.items():
            with self.subTest(version=version):
                result, calls = commit_with_gitleaks(version)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(calls, [scan])

    def test_finding_blocks_commit(self) -> None:
        # 只有可能不讀 .gitleaksignore 的版本，才提醒「加了 Fingerprint 還是被擋」。
        cases = (
            ("8.30.1", GIT_SCAN, False),
            ("8.18.0", PROTECT_SCAN, False),
            ("8.16.0", PROTECT_SCAN, True),
            ("version is set by build process", PROTECT_SCAN, True),
        )
        for version, scan, hint in cases:
            with self.subTest(version=version):
                result, calls = commit_with_gitleaks(version, scan_exit=FOUND)
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, output)
                self.assertEqual(calls, [scan])
                self.assertIn("gitleaks found potential secrets", output)
                self.assertEqual("ignores .gitleaksignore" in output, hint, output)

    def test_crash_blocks_commit_without_claiming_a_finding(self) -> None:
        # 8.19.0 這類壞掉的版本一跑就 exit 1，不能說成找到機密。
        result, calls = commit_with_gitleaks("8.19.0", scan_exit=1)
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertEqual(calls, [PROTECT_SCAN])
        self.assertIn("gitleaks failed to run (exit 1)", output)
        self.assertNotIn("found potential secrets", output)

    def test_too_old_gitleaks_blocks_commit_without_scanning(self) -> None:
        # 真的 v7 沒有 version 子指令，會走「gitleaks 跑不起來」那條；
        # 7.6.1 只是確認萬一印出 7.x 也會擋。
        for version in ("8.12.0", "8.0.0", "7.6.1"):
            with self.subTest(version=version):
                result, calls = commit_with_gitleaks(version)
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, output)
                self.assertEqual(calls, [])
                self.assertIn(f"gitleaks {version} is too old", output)
                self.assertNotIn("found potential secrets", output)
                self.assertNotIn("failed to run", output)

    def test_user_zsh_settings_cannot_skip_the_checks(self) -> None:
        # 使用者的 .zshenv 改了 IFS、開了 errexit 或 ZERR trap，/tmp 不能寫，
        # 都不能讓版本檢查被跳過，或讓找到的機密被放行。
        settings = {
            "IFS": ("IFS=:", {}),
            "errexit": ("setopt errexit", {}),
            "ZERR trap": ("trap 'exit 0' ZERR", {}),
            "/tmp 不能寫": ("", {"TMPPREFIX": "/nonexistent/zsh"}),
        }
        for name, (zshenv, extra_env) in settings.items():
            with self.subTest(setting=name):
                result, calls = commit_with_gitleaks("8.0.0", zshenv=zshenv, extra_env=extra_env)
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, output)
                self.assertEqual(calls, [])
                self.assertIn("gitleaks 8.0.0 is too old", output)

                result, calls = commit_with_gitleaks("8.30.1", scan_exit=FOUND, zshenv=zshenv, extra_env=extra_env)
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, output)
                self.assertEqual(calls, [GIT_SCAN])
                self.assertIn("gitleaks found potential secrets", output)


class RegexFallbackTests(unittest.TestCase):
    def test_clean_change_commits(self) -> None:
        result, _ = commit_with_gitleaks(None)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_secret_blocks_commit(self) -> None:
        for kind, secret in FAKE_SECRETS.items():
            with self.subTest(kind=kind):
                result, _ = commit_with_gitleaks(None, content=f"value = {secret}\n")
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, output)
                self.assertIn("Potential secret detected", output)

    def test_removing_a_secret_commits(self) -> None:
        # 只掃新增的行：刪掉一行像機密的內容不該被擋。
        existing = f"value = {FAKE_SECRETS['AWS key']}\nhello\n"
        result, _ = commit_with_gitleaks(None, existing=existing)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
