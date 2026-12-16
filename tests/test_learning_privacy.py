"""Exercise real Git filtering, forced staging, and the tracked tree."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ("skills/shared/level-up/learning/INDEX.md",
           "skills/shared/level-up/learning/user-profile.md",
           "skills/shared/level-up/learning/topics/example.md",
           "skills/shared/learn-my-voice/learning/voice-profile.md",
           "skills/shared/learn-my-voice/learning/topics/example.md",
           "skills/claude/example/learning/private/raw.json",
           "mindfiles/profile/about-me.md")
PUBLIC = "skills/shared/level-up/references/learning-records.md"


class LearningPrivacyTests(unittest.TestCase):
    def test_public_index_has_no_memory(self):
        paths = subprocess.check_output(["git", "ls-files", "-z", "--",
                                         ":(glob)skills/*/*/learning/**", "mindfiles/"],
                                        cwd=ROOT)
        self.assertEqual(paths, b"", "Private memory must not be tracked")

    def test_default_ignore_and_forced_add(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
            for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
                env.pop(key, None)

            def git(*args, check=True):
                return subprocess.run(["git", *args], cwd=repo, env=env, text=True,
                                      capture_output=True, check=check)

            git("init", "-q")
            git("config", "user.name", "Fixture")
            git("config", "user.email", "fixture@example.invalid")
            git("config", "core.hooksPath", str(ROOT / "hooks"))
            (repo / ".gitignore").write_bytes((ROOT / ".gitignore").read_bytes())
            for path in (*PRIVATE, PUBLIC):
                f = repo / path
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("sample\n")
            git("add", ".")
            self.assertEqual(set(git("diff", "--cached", "--name-only").stdout.splitlines()),
                             {".gitignore", PUBLIC})
            git("commit", "-qm", "sample")
            for path in PRIVATE:
                with self.subTest(path=path):
                    git("add", "-f", "--", path)
                    self.assertNotEqual(git("commit", "-qm", "must fail", check=False).returncode, 0)
                    git("restore", "--staged", "--", path)
            target = repo / "another-clone"
            git("clone", "-q", str(repo), str(target))
            self.assertTrue((target / PUBLIC).exists())
            self.assertFalse(any((target / path).exists() for path in PRIVATE))
            # CI must reject the same change even if the local hook never ran.
            git("add", "-f", PRIVATE[0])
            git("-c", "core.hooksPath=/dev/null", "commit", "-qm", "synthetic imported commit")
            def check_commit():
                return subprocess.run([ROOT / "hooks/check-wording", "HEAD^", "HEAD"],
                                      cwd=repo, env=env, capture_output=True).returncode
            self.assertNotEqual(check_commit(), 0)
            git("rm", "-q", PRIVATE[0])
            git("commit", "-qm", "remove imported record")
            self.assertEqual(check_commit(), 0)


if __name__ == "__main__":
    unittest.main()
