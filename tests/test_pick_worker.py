"""Exercise the quota helper without reading real settings or calling providers."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "skills/shared/delegate/scripts/pick-worker"


def usage(provider, remaining, reset=None):
    window = {"usedPercent": 100 - remaining, "resetsAt": reset}
    return {"provider": provider, "usage": {"primary": window}}


class PickWorkerTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.enterContext(patch.dict(os.environ, HOME=home.name))
        self.setting = Path(home.name) / ".config/delegate/grok-threshold-percent"
        self.setting.parent.mkdir(parents=True)
        self.fetch = self.enterContext(patch("subprocess.run"))
        self.low = [usage("claude", 12), usage("codex", 16)]

    def pick(self, entries, *args):
        self.fetch.return_value = subprocess.CompletedProcess([], 0, json.dumps(entries), "")
        out, err = StringIO(), StringIO()
        with patch.object(sys, "argv", [str(SCRIPT), *args]), redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(runpy.run_path(str(SCRIPT))["main"](), 0)
        self.warnings = err.getvalue()
        self.assertNotIn("private-value", out.getvalue() + self.warnings)
        return out.getvalue()

    def test_absent_or_invalid_setting_does_not_enable_grok(self):
        self.assertTrue(self.pick(self.low, "--quiet").startswith("codex:"))
        self.assertFalse(self.warnings)
        for value in ("", "private-value", "17.5", "-1", "0", "101", "17\n18", "17" + " " * 80):
            with self.subTest(value=value):
                self.setting.write_text(value)
                self.assertTrue(self.pick(self.low, "--quiet").startswith("codex:"))
                self.assertTrue(self.warnings)

    def test_link_to_another_file_is_not_a_setting(self):
        target = self.setting.with_name("other")
        target.write_text("17")
        self.setting.symlink_to(target)
        self.assertTrue(self.pick(self.low, "--quiet").startswith("codex:"))
        self.assertTrue(self.warnings)

    def test_both_must_report_strictly_below_local_threshold(self):
        self.setting.write_text("17\n")
        self.assertTrue(self.pick(self.low, "--quiet").startswith("grok:"))
        self.assertTrue(self.pick(self.low[:1], "--quiet").startswith("claude:"))
        self.assertTrue(self.pick([self.low[0], usage("codex", 17)], "--quiet").startswith("codex:"))
        self.setting.write_text("16")
        self.assertTrue(self.pick(self.low, "--quiet").startswith("codex:"))

    def test_least_remaining_window_and_earliest_reset_break_tie(self):
        claude = usage("claude", 80)
        claude["usage"]["secondary"] = {"usedPercent": 60, "resetsAt": "2030-03-02T00:00:00Z"}
        codex = usage("codex", 40, "2030-03-01T00:00:00Z")
        self.assertTrue(self.pick([claude, codex], "--quiet").startswith("codex:"))

    def test_same_quota_and_reset_have_no_time_advantage(self):
        for reset in (None, "2030-03-02T00:00:00Z"):
            with self.subTest(reset=reset):
                entries = [usage(provider, 40, reset) for provider in ("codex", "claude")]
                self.assertEqual(self.pick(entries, "--quiet"),
                                 "codex: tied at 40% remaining; no reset time advantage\n")

    def test_no_data_does_not_select_a_service_or_print_a_runbook(self):
        self.setting.write_text("100")
        self.assertTrue(self.pick([], "--quiet").startswith("none:"))
        output = self.pick([{"provider": "codex", "usage": None}])
        self.assertIn("recommendation: none", output)
        self.assertNotIn("# ", output)

    def test_explicit_provider_skips_lookup(self):
        self.assertTrue(self.pick([], "--provider", "grok", "--quiet").startswith("grok:"))
        self.fetch.assert_not_called()
