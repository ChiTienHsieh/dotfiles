"""Exercise mask checks with synthetic frames only."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "skills/shared/boulder-replay/scripts/check_masks.py"
spec = importlib.util.spec_from_file_location("check_masks", SCRIPT)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


class AreaSequenceTests(unittest.TestCase):
    def test_short_changes_and_blanks_do_not_flag_the_recovery(self):
        areas = [100] * 60
        areas[5:8] = [70] * 3
        areas[22] = 120
        areas[40:54] = [0] * 14
        self.assertEqual(list(checker.find_mask_issues(areas)), [
            *[(i, "shrink", -0.3) for i in range(5, 8)],
            (22, "growth", 0.2),
            *[(i, "blank", -1.0) for i in range(40, 54)],
        ])

    def test_smooth_scaling_and_adjustable_threshold(self):
        self.assertFalse(list(checker.find_mask_issues(range(100, 160))))
        self.assertFalse(list(checker.find_mask_issues([100, 79, 100], threshold=0.25)))

    def test_invalid_input(self):
        for areas, fps in [([1, -1], 60), ([], 60), ([1], 0), ([1], float("nan"))]:
            with self.assertRaises(ValueError):
                list(checker.find_mask_issues(areas, fps))


@unittest.skipUnless(importlib.util.find_spec("numpy"), "reading .npy requires NumPy")
class MaskFileTests(unittest.TestCase):
    def test_cli(self):
        import numpy as np

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "masks.npy"

            def run():
                return subprocess.run([sys.executable, SCRIPT, path, "--fps", "25"],
                                      capture_output=True, text=True)

            frames = np.full((15, 2, 2), 128, dtype=np.uint8)
            np.save(path, frames)
            self.assertEqual(run().returncode, 0)
            frames[4] = [[1, 0], [127, 1]]
            np.save(path, frames)
            before = path.read_bytes()
            result = run()
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout.strip(), "frame=4 time=0.160s reason=blank change=-100.0%")
            self.assertEqual(path.read_bytes(), before)

            for bad in [frames[0], frames.astype(float), frames[:0], np.array([{}])]:
                np.save(path, bad)
                self.assertEqual(run().returncode, 2)
            path.write_bytes(b"")
            self.assertEqual(run().returncode, 2)
