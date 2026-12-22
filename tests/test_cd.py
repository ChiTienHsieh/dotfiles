"""Exercise both cd wrappers without starting user profiles or using a real database."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SHELLS = [
    ("zsh", ["-df"], "zsh/.zshrc"),
    ("bash", ["--noprofile", "--norc"], "bash/.bashrc"),
]

# Simulate a fuzzy match even for stale paths. A literal cd must never take it.
ZOXIDE = """
__zoxide_z() {
    printf '%s' "$*" > "$HOME/query"
    if [[ $1 == missing ]]; then
        echo 'zoxide: no match found' >&2
        return 1
    fi
    builtin cd "$HOME/match"
}
"""


class CdTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.start = self.home / "start"
        self.local = self.start / "local dir"
        self.local.mkdir(parents=True)
        (self.home / "match").mkdir()
        (self.start / "file").touch()
        (self.start / "dangling").symlink_to(self.start / "gone")

    def check_cd(self, args, destination, *, query=None, zoxide=True):
        for shell, flags, config in SHELLS:
            with self.subTest(shell=shell, args=args, zoxide=zoxide):
                text = (ROOT / config).read_text()
                start = text.index("\ncd() {")
                wrapper = text[start:text.index("\n}", start) + 2]
                script = (ZOXIDE if zoxide else "") + wrapper + """
set -u
cd "$@"
rc=$?
builtin pwd -P
exit "$rc"
"""
                record = self.home / "query"
                record.unlink(missing_ok=True)
                result = subprocess.run(
                    [shutil.which(shell), *flags, "-c", script, "fixture", *args],
                    cwd=self.start, capture_output=True, text=True, timeout=5,
                    env={"HOME": str(self.home), "ZDOTDIR": str(self.home),
                         "PATH": str(self.home / "no-tools"), "LC_ALL": "C"},
                )
                self.assertEqual(record.read_text() if record.exists() else None, query)
                if destination is None:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(args[-1], result.stderr)
                    self.assertNotIn("zoxide:", result.stderr)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, "")
                self.assertEqual(result.stdout.splitlines()[-1], str(destination or self.start))

    def test_literal_paths_and_native_options(self):
        for args in [[str(self.local)], ["local dir"], ["./local dir"], ["--", "local dir"],
                     ["-P", "local dir"]]:
            self.check_cd(args, self.local)
        self.check_cd([], self.home)
        self.check_cd([".."], self.home)

    def test_missing_paths_and_non_directories_never_jump_elsewhere(self):
        for path in [str(self.home / "gone/project"), "gone/project", "./gone", "../gone",
                     "gone/", "file", "dangling"]:
            self.check_cd([path], None)

    def test_keywords_and_misses(self):
        self.check_cd(["proj"], self.home / "match", query="proj")
        self.check_cd(["my", "proj"], self.home / "match", query="my proj")
        self.check_cd(["missing"], None, query="missing")

    def test_shell_snapshot_without_zoxide(self):
        self.check_cd(["local dir"], self.local, zoxide=False)
        self.check_cd(["missing"], None, zoxide=False)
