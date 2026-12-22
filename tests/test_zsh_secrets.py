"""Exercise only the tracked zsh startup block, in an empty home with fixtures."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ZSHRC = Path(__file__).resolve().parents[1] / "zsh/.zshrc"
TOKEN = "CLAUDE_CODE_OAUTH_TOKEN"


class ZshSecretsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "fixture home"
        self.directory = self.home / ".secrets"
        self.directory.mkdir(parents=True, mode=0o700)
        self.provider = self.directory / "claude-code-oauth-token.sh"
        self.index = self.directory / "index.sh"

        # Reproduce install.sh's symlink, without starting unrelated integrations.
        checkout = Path(temp.name) / "fixture checkout" / "zsh"
        checkout.mkdir(parents=True)
        source = ZSHRC.read_text()
        startup = checkout / ".zshrc"
        startup.write_text(source[source.index("# Secrets"):source.index("# Aliases")])
        (checkout / "secrets").symlink_to(ZSHRC.parent / "secrets")
        (self.home / ".zshrc").symlink_to(startup)

    def write_provider(self, text):
        self.provider.touch(mode=0o600)
        self.provider.write_text(text)

    def check_startup(self, expected=None, *, inherited=None, trace=False):
        block = 'source "$HOME/.zshrc"\n'
        env = {"HOME": str(self.home), "ZDOTDIR": str(self.home), "PATH": os.defpath}
        if inherited:
            env[TOKEN] = inherited
        # Only a child process can verify that the variable was exported.
        probe = """sh -c '
            test "${CLAUDE_CODE_OAUTH_TOKEN-unset}" = "$1" &&
            test "${ANTHROPIC_API_KEY-unset}" = unset
        ' sh "$1" """
        if trace:
            block = "set -x\n" + block + "\nset +x\n"
        result = subprocess.run(
            ["zsh", "-df", "-c", block + probe, "fixture", expected or "unset"],
            env=env, cwd=self.home, capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        if trace:
            self.assertNotIn(expected, result.stderr)
        else:
            self.assertEqual(result.stderr, "")
        self.assertFalse((self.home / "executed").exists())

    def test_provider_without_index(self):
        for quote in ("", "'", '"'):
            with self.subTest(quote=quote):
                self.write_provider(
                    f"# fixture\r\n\r\n  export {TOKEN}={quote}fixture-A_b.1~+/=={quote}"
                    "  # no final newline"
                )
                self.check_startup("fixture-A_b.1~+/==")

    def test_index_and_inherited_values_have_priority(self):
        self.write_provider(f'export {TOKEN}="provider"\n')
        self.index.write_text("# already configured elsewhere\n")
        self.check_startup("provider")
        self.check_startup("inherited", inherited="inherited")
        self.index.write_text(f"export {TOKEN}=index\n")
        self.check_startup("index")

    def test_private_index_selects_only_known_providers(self):
        self.write_provider(f"export {TOKEN}=provider\n")
        (self.directory / "other.sh").write_text("touch executed\n")
        for names, expected in [
            ("", None),
            ("other claude-code-backup", None),
            ("other claude-code", "provider"),
        ]:
            with self.subTest(names=names):
                self.index.write_text(f'DOTFILES_ZSH_PROVIDERS="{names}"\n')
                self.check_startup(expected)

    def test_template_enables_claude_code(self):
        self.write_provider(f"export {TOKEN}=provider\n")
        template = ZSHRC.parents[1] / "templates/.secrets.template"
        self.index.write_text(template.read_text())
        self.check_startup("provider")

    def test_provider_is_not_printed_in_shell_trace(self):
        self.write_provider(f"export {TOKEN}=trace-fixture\n")
        self.check_startup("trace-fixture", trace=True)

    def test_missing_provider_and_unrelated_scripts(self):
        (self.directory / "other.sh").write_text("touch executed\nexport ANTHROPIC_API_KEY=other\n")
        (self.directory / "backup.sh").write_text(f"export {TOKEN}=wrong-file\n")
        self.check_startup()

    def test_reject_whole_file_without_executing_it(self):
        for content in (
            "", "# comment", "export ANTHROPIC_API_KEY=other",
            f'export {TOKEN}=""', f'export {TOKEN}="unclosed',
            f'export {TOKEN}="$(touch executed)"', f"export {TOKEN}=`touch executed`",
            f"export {TOKEN}=one; touch executed", f"export {TOKEN}=one\ntouch executed",
            f"export {TOKEN}=one\nexport ANTHROPIC_API_KEY=other",
            f"export {TOKEN}=one\nexport {TOKEN}=two",
        ):
            with self.subTest(content=content):
                self.write_provider(content)
                self.check_startup()

    def test_skip_linked_or_writable_by_others(self):
        outside = self.home / "fixture.sh"
        outside.write_text(f"export {TOKEN}=outside\n")
        self.provider.symlink_to(outside)
        self.check_startup()
        self.provider.unlink()
        outside.rename(self.provider)
        self.provider.chmod(0o666)
        self.check_startup()
        self.provider.chmod(0o600)
        self.directory.chmod(0o770)
        self.check_startup()
        self.directory.chmod(0o700)
        moved = self.directory.rename(self.home / "elsewhere")
        self.directory.symlink_to(moved)
        self.check_startup()
