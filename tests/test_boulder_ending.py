"""Exercise the ending check with synthetic pictures only."""
from importlib.util import find_spec
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/shared/boulder-replay/scripts"
OPENCV = find_spec("cv2") and find_spec("numpy")
if OPENCV:
    with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
        import check_ending


@unittest.skipUnless(OPENCV, "needs NumPy and OpenCV")
class Ending(unittest.TestCase):
    BOX = (120, 260, 220, 460)

    def setUp(self):
        import cv2
        import numpy as np
        self.cv, self.np = cv2, np
        noise = np.random.default_rng(7)
        blocks = noise.integers(40, 216, (40, 23), dtype=np.uint8)
        self.wall = cv2.resize(blocks, (360, 640), interpolation=cv2.INTER_NEAREST)
        self.body = cv2.resize(noise.integers(0, 256, (20, 10), dtype=np.uint8), (100, 200),
                               interpolation=cv2.INTER_NEAREST)

    def shot(self, i, live=True):
        """A wall with someone on it who moves 3 pixels in every picture."""
        picture = self.wall.copy()
        x, y = 120, 260 - 3*i*live
        picture[y:y+200, x:x+100] = self.body
        return picture

    def climb(self, still=20, change=lambda picture, i: picture):
        """Two seconds of climbing, then the last picture held and edited."""
        pictures = [self.shot(i-20) for i in range(20)]
        return self.np.stack(pictures + [change(self.shot(0), i) for i in range(still)])

    def held(self, pictures, people=()):
        with patch.object(check_ending, "find_people", return_value=list(people)):
            seconds, _, _ = check_ending.held(pictures)
        return seconds

    def push(self, picture, i, step=.003):
        move = self.cv.getRotationMatrix2D((180, 320), 0, 1 + step*i)
        return self.cv.warpAffine(picture, move, (360, 640), borderMode=self.cv.BORDER_REFLECT)

    def test_someone_still_moving_passes(self):
        self.assertLess(self.held(self.climb(still=0)), .2)
        self.assertLess(self.held(self.climb(still=0), [self.BOX]), .2)

    def test_freeze_is_measured_through_push_title_and_fade(self):
        def title(picture, i):
            picture = self.push(picture, i)
            self.cv.putText(picture, "BYE", (60, 560), 0, 3, 255, 9)
            return picture

        def fade(picture, i):  # Black from the sixteenth picture on.
            return (picture*(1 - min(1, max(0, i-10)/6))).astype(self.np.uint8)

        for name, change, seconds in (("plain", lambda picture, i: picture, 1.9),
                                      ("push in", self.push, 1.9),
                                      ("pull out", lambda p, i: self.push(p, 20-i), 1.9),
                                      ("title", title, 1), ("fade to black", fade, 1.2)):
            with self.subTest(name):
                self.assertGreaterEqual(self.held(self.climb(change=change)), seconds)

    def test_lights_cannot_hide_someone_who_stopped(self):
        def lights(picture, i):
            for x in (40, 180, 300):
                self.cv.circle(picture, (x, 90), 10, 255*(i % 2), -1)
            return picture

        pictures = self.climb(change=lights)
        self.assertLess(self.held(pictures), check_ending.HOLD)
        self.assertGreaterEqual(self.held(pictures, [self.BOX]), 1.9)

    def test_a_wrong_box_does_not_block_someone_moving_elsewhere(self):
        self.assertLess(self.held(self.climb(still=0), [(250, 20, 340, 200)]), .2)

    def test_a_small_move_inside_the_box_is_enough(self):
        def wave(picture, i):  # The hand is 2% of the box, but far less than 1% of the picture.
            x = 130 + 40*(i % 2)
            picture[300:320, x:x+20] = 255
            return picture

        self.assertLess(self.held(self.climb(change=wave), [self.BOX]), .2)

    def test_an_ending_too_plain_to_follow_still_counts_as_held(self):
        black = self.np.zeros((40, 640, 360), self.np.uint8)
        text = black.copy()
        for picture in text:
            self.cv.putText(picture, "fin", (150, 320), 0, .6, 255, 1)
        for name, pictures in (("black", black), ("one small word", text)):
            with self.subTest(name):
                self.assertGreaterEqual(self.held(pictures), 3.9)

    def test_card_may_hold_still_but_the_person_before_it_may_not(self):
        still, live = self.climb(), self.climb(still=0)
        for name, before, people, blocked in (("moving until the card", live, [], False),
                                              ("frozen before the card", still, [], True),
                                              ("someone on the card", live, [self.BOX], True)):
            with (self.subTest(name),
                  patch.object(check_ending, "tail", lambda path, end=None: before if end else still),
                  patch.object(check_ending, "find_people", return_value=people)):
                self.assertTrue(check_ending.problem("film.mp4"))
                self.assertEqual(bool(check_ending.problem("film.mp4", card=9)), blocked)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs FFmpeg")
    def test_cli_reads_the_end_of_a_file(self):
        with TemporaryDirectory() as tmp:
            def run(name, *options):
                return sp.run([sys.executable, SCRIPTS/"check_ending.py", Path(tmp)/name, *options],
                              capture_output=True, text=True)

            ff = ["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i"]
            sp.run([*ff, "testsrc2=s=180x320:r=30:d=1", Path(tmp)/"live.mp4"], check=True)
            sp.run([*ff, "testsrc2=s=180x320:r=30:d=1", "-vf", "tpad=stop_mode=clone:stop_duration=2",
                    Path(tmp)/"frozen.mp4"], check=True)
            self.assertEqual(run("live.mp4").returncode, 0)
            frozen = run("frozen.mp4")
            self.assertEqual(frozen.returncode, 1)
            self.assertRegex(frozen.stdout, r"停住 (1\.[89]|2\.[01]) 秒")
            self.assertEqual(run("frozen.mp4", "--card", "1").returncode, 0)
            self.assertEqual(run("frozen.mp4", "--card", "2.5").returncode, 1)
            for second in ("0", "nan", "4.5"):  # The film is three seconds long.
                self.assertEqual(run("frozen.mp4", "--card", second).returncode, 2)
            self.assertEqual(run("missing.mp4").returncode, 2)


if __name__ == "__main__":
    unittest.main()
