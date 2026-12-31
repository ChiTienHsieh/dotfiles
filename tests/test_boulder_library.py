"""Synthetic projects only: never depend on a specific user's footage or transcript."""
from importlib.util import find_spec
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


SCRIPTS = Path(__file__).resolve().parents[1] / "skills/shared/boulder-replay/scripts"
with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
    from boulder_replay import Timeline, captions, media, source_indices


class Timing(unittest.TestCase):
    def test_cuts_and_replay(self):
        t = Timeline([("intro", "a", 30, 33), ("move", "b", 68, 70), ("again", "a", 30, 32)])
        self.assertEqual([t.locate(i) for i in range(len(t))], [
            ("intro", "a", 30), ("intro", "a", 31), ("intro", "a", 32),
            ("move", "b", 68), ("move", "b", 69), ("again", "a", 30), ("again", "a", 31)])
        self.assertAlmostEqual(t.seconds("again", .501), 5/60 + .001)
        self.assertAlmostEqual(t.seconds("move", 70/60), 5/60)
        for wrong in (-1, len(t), 1.5):
            with self.assertRaises(IndexError):
                t.locate(wrong)
        with self.assertRaises(ValueError):
            t.seconds("move", 0)
        for bad in ([], [("a", 1, 0, 0)], [("a", 1, 0, 1)]*2):
            with self.assertRaises(ValueError):
                Timeline(bad)

    def test_exact_ticks_rounded_once_and_no_drift(self):
        self.assertEqual(source_indices([100, 115, 119, 132], "1/600", 5), [0, 0, 2, 3, 3])
        self.assertEqual(source_indices([100, 115, 119, 132], "1/600", 5, rounding="down"),
                         [0, 2, 2, 3, 3])
        mapped = source_indices(range(60000), "1001/60000", 60060)
        self.assertEqual((mapped[-1], len(set(mapped))), (59999, 60000))
        with self.assertRaises(ValueError):
            source_indices([0, 0], "1/60", 3)

    def test_onsets_not_character_numbers(self):
        cue = {"chunks": [[.1, "快", "Almost"], [.5, "到了", " there"]], "end": 1}
        self.assertEqual(captions.stages(cue, "EN"), [
            (.1, .5, "Almost there", "Almost"), (.5, 1, "Almost there", "Almost there")])
        self.assertEqual(captions.stages(cue)[0][-1], "快")
        with self.assertRaises(ValueError):
            captions.stages(cue, after=.2)
        with self.assertRaises(ValueError):
            captions.stages(cue, until=.9)

    @unittest.skipUnless(find_spec("PIL") and shutil.which("fc-match"), "needs Pillow and fontconfig")
    def test_quote_reserves_the_second_row_without_showing_it(self):
        from PIL import ImageChops

        line = {"chunks": [[.1, "加油！"], [.3, "\n快到了！"]], "end": .8}
        a, b = captions.friend_tiles(line, width=432, hdr=True)
        self.assertEqual((a[:2], b[:2]), ((.1, .3), (.3, .8)))
        first, last = a[2], b[2]
        self.assertEqual(first.size, last.size)
        self.assertEqual(first.mode, "RGBA")
        self.assertEqual(last.getchannel("R").getextrema()[1], 241)
        changed = ImageChops.difference(first.convert("RGB"), last.convert("RGB")).getbbox()
        self.assertGreater(changed[1], first.height*.4)
        with self.assertRaises(ValueError):
            next(captions.friend_tiles({"chunks": [[0, "Long "*50]], "end": 2}, width=432))


@unittest.skipUnless(find_spec("numpy") and find_spec("cv2"), "needs NumPy and OpenCV")
class Pictures(unittest.TestCase):
    def test_partial_mask_never_overrides_person_or_volumes(self):
        import numpy as np
        from boulder_replay.effects import isolate

        image = np.full((2, 5, 3), [30, 50, 220], np.uint8)
        other = np.array([[255, 255, 255, 127, 0]]*2, np.uint8)
        person, keep = np.zeros_like(other), np.zeros_like(other)
        person[:, 1], keep[:, 2] = 255, 255
        result = isolate(image, other, person=person, keep=keep)
        self.assertEqual(np.ptp(result[0, 0]), 0)
        np.testing.assert_array_equal(result[:, [1, 2, 4]], image[:, [1, 2, 4]])
        self.assertTrue(0 < np.ptp(result[1, 3]) < np.ptp(image[1, 3]))
        with self.assertRaises(ValueError):
            isolate(image, other, person=person[1:])

    def test_fade_and_dimming_leave_unrelated_rows_alone(self):
        import numpy as np
        from boulder_replay.effects import dim, fade

        self.assertEqual([fade(t, 1, 3, .5) for t in (0, 1.25, 2, 2.75, 4)], [0, .5, 1, .5, 0])
        frame = np.full((200, 20, 3), 240, np.uint8)
        dim(frame, 100, 10, 1., color=(1, 2, 3))
        self.assertEqual(frame[100, 0].tolist(), [3, 2, 1])
        self.assertEqual(frame[0, 0].tolist(), [240]*3)

    def test_clipping_color_order_and_stable_texture(self):
        import numpy as np
        from boulder_replay.effects import over, ring, zoom

        frame = np.zeros((80, 90, 3), np.uint8)
        over(frame, np.full((4, 5, 4), [0, 128, 220, 255], np.uint8), -3, -2, .5)
        self.assertEqual(frame[0, 0].tolist(), [0, 64, 110])
        self.assertEqual(np.count_nonzero(frame), 8)
        self.assertEqual(zoom(frame, 1.1, (10, 20)).shape, frame.shape)
        same = frame.copy()
        ring(frame, 45, 40, 22, 10, (240, 0, 0), progress=0)
        np.testing.assert_array_equal(same, frame)
        for f in (same, frame):
            ring(f, 45, 40, 22, 10, (240, 0, 0), progress=.7)
        np.testing.assert_array_equal(same, frame)
        self.assertGreater(frame[:, :, 2].max(), 220)


@unittest.skipUnless(find_spec("numpy"), "needs NumPy")
class Sound(unittest.TestCase):
    def test_curve_starts_at_trim_and_clips_at_end(self):
        import numpy as np
        from boulder_replay.audio import mix_into

        samples = np.zeros((5, 2), np.float32)
        audio = np.arange(16, dtype=np.float32).reshape(8, 2)
        count = mix_into(samples, audio, at=.1, start=.2, end=.7, rate=10,
                         gain=[(0, 0), (.2, -20)])
        self.assertEqual(count, 4)
        np.testing.assert_allclose(samples[1:], audio[2:6]*np.array([1, .1**.5, .1, .1])[:, None])
        self.assertFalse(samples[0].any())
        with self.assertRaises(ValueError):
            mix_into(samples, audio, gain=[(0, 1), (0, 2)])
        with self.assertRaises(ValueError):
            mix_into(samples, audio[:, 0])

    @unittest.skipUnless(find_spec("scipy"), "needs SciPy")
    def test_dynamics_link_channels_leave_quiet_audio_and_preserve_duration(self):
        import numpy as np
        from boulder_replay.audio import compress, limit, voice

        clip = np.zeros((9600, 2), np.float32)
        clip[3000:6000] = [2, -1]
        quieter = compress(clip, -16, 3)
        self.assertLess(quieter[4000, 0], 1.)
        result = limit(clip)
        np.testing.assert_allclose(result[:, 0], -2*result[:, 1])
        self.assertAlmostEqual(float(result.max()), 10**(-2/20), places=6)
        np.testing.assert_array_equal(limit(clip*.1), clip*.1)
        self.assertEqual(voice(clip).shape, clip.shape)
        self.assertEqual(voice(clip[:, 0]).shape, (9600,))
        self.assertLess(abs(voice(clip)[5500, 0]), .001)
        self.assertEqual(clip[4000, 0], 2.)

    @unittest.skipUnless(find_spec("scipy"), "needs SciPy")
    def test_alignment_sign_is_unambiguous(self):
        import numpy as np
        from boulder_replay.audio import alignment

        clip = np.zeros(256)
        clip[10:13] = [1, -1, 0]
        for lag in (-4, 0, 5):
            offset, match = alignment(clip, np.roll(clip, lag)*.2)
            self.assertEqual(offset, lag)
            self.assertAlmostEqual(match, 1)
        with self.assertRaises(ValueError):
            alignment(clip, np.zeros_like(clip))


class Delivery(unittest.TestCase):
    def test_hardware_is_not_a_software_fallback(self):
        self.assertEqual(media._encoder("hevc_videotoolbox"),
                         ["-c:v", "hevc_videotoolbox", "-allow_sw", "0", "-tag:v", "hvc1"])
        self.assertEqual(media._encoder("h264_videotoolbox"),
                         ["-c:v", "h264_videotoolbox", "-allow_sw", "0"])
        with self.assertRaises(ValueError):
            media._encoder("auto")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_checked_preview_and_failure_leave_no_partial_or_overwritten_file(self):
        ending = Mock()  # The real check needs OpenCV and has its own tests.
        ending.problem.return_value = None
        with TemporaryDirectory() as tmp, patch.dict(sys.modules, check_ending=ending):
            source, mix, target, short, failed = [Path(tmp)/s for s in (
                "silent.mp4", "mix.wav", "checked.mp4", "short.wav", "failed.mp4")]
            ff = ["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i"]
            sp.run([*ff, "color=blue:s=180x320:r=60:d=1", "-vf",
                    "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709",
                    source], check=True)
            for track, duration in [(mix, 1), (short, .3)]:
                sp.run([*ff, f"sine=440:d={duration}", track], check=True)
            with self.assertRaises(ValueError):
                media.preview(source, failed)
            with self.assertRaisesRegex(RuntimeError, "timing"):
                media.preview(source, failed, mix=short, width=90, encoder="libx264")
            ending.problem.return_value = "frozen"
            with self.assertRaisesRegex(ValueError, "frozen"):
                media.preview(source, failed, mix=mix, width=90, encoder="libx264")
            ending.problem.assert_called_with(source, None)
            ending.problem.return_value = None
            self.assertFalse(failed.exists())
            media.preview(source, target, mix=mix, width=90, encoder="libx264")
            vid, seconds, rate, sound = media.probe(target)
            self.assertEqual((vid["width"], vid["height"], seconds, rate), (90, 160, 1, 24))
            self.assertEqual((sound["codec_name"], sound["channels"]), ("aac", 2))
            self.assertFalse(media._sdr(vid | {"color_transfer": "arib-std-b67"}))
            self.assertFalse(media._sdr(vid | {"side_data_list": [{"rotation": -90}]}))
            with self.assertRaises(FileExistsError):
                media.preview(source, target, mix=mix)
            with self.assertRaises(RuntimeError):
                media.verify(target, 25, 24)
