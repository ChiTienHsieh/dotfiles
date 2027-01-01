"""Exercise the shared skill without storing any personal media."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/shared/boulder-replay"
SCRIPT = SKILL / "scripts/render.py"


class CaptionTerms(unittest.TestCase):
    def lint(self, plan):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cues.json"
            original = json.dumps(plan)
            path.write_text(original)
            result = subprocess.run([sys.executable, SCRIPT.with_name("check_terms.py"), path],
                                    cwd=tmp, text=True, capture_output=True)
            self.assertEqual(path.read_text(), original)
            return result

    def test_suggest_by_language_and_field(self):
        result = self.lint({"moves": [
            [0, 1, "tr", "左腳外伸", "Flag"],
            [1, 2, "bl", "Heel Hook", "HEEL HOOK", "（右腳跟勾）", "左腳跟勾"],
            [2, 3, "tr", "右腳外伸", None, "Flag"],
        ]})
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(result.stderr.splitlines()), 4)
        self.assertIn("TW 主標：「左腳外伸」→ 建議改用「Flag」", result.stderr)
        self.assertIn("TW 小字：「右腳跟勾」→ 只保留「Heel Hook」", result.stderr)
        self.assertIn("EN 小字：「左腳跟勾」→ 只保留「Heel Hook」", result.stderr)
        self.assertIn("第 3 列（2s）TW 主標：「右腳外伸」→ 只保留「Flag」", result.stderr)

    def test_ignore_speech_and_accepted_moves(self):
        result = self.lint({"moves": [[0, 1, "tr", "Flag"], [1, 2, "tr", "Heel Hook"]],
                            "speech": [[0, 1, "bl", "左腳外伸", None, "左腳跟勾"]]})
        self.assertEqual((result.returncode, result.stderr), (0, ""))


class DolbyVision(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("dolby", SCRIPT.with_name("dolby.py"))
        self.dv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.dv)
        self.config = {"side_data_type": "DOVI configuration record", "dv_profile": 8,
                       "dv_bl_signal_compatibility_id": 4, "rpu_present_flag": 1}
        self.video = {"codec_tag_string": "hvc1", "color_transfer": "arib-std-b67",
                      "color_primaries": "bt2020", "color_space": "bt2020nc",
                      "pix_fmt": "yuv420p10le", "side_data_list": [self.config]}

    def test_require_hlg_base_and_dynamic_metadata(self):
        self.assertTrue(self.dv.profile84(self.video))
        for change in ({"color_transfer": "smpte2084"}, {"pix_fmt": "yuv420p"},
                       {"side_data_list": []},
                       {"side_data_list": [dict(self.config, dv_bl_signal_compatibility_id=1)]},
                       {"side_data_list": [dict(self.config, rpu_present_flag=0)]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.dv.check_output(self.video, self.video | change)
        ambient = {"side_data_type": "Ambient viewing environment", "ambient_illuminance": "314/1"}
        source = dict(self.video, side_data_list=[self.config, ambient])
        with self.assertRaisesRegex(ValueError, "Ambient"):
            self.dv.check_output(source, self.video)

    def test_container_tag_alone_is_insufficient(self):
        frame = "0,Dolby Vision RPU Data,Dolby Vision Metadata"
        with patch.object(self.dv.sp, "Popen") as run:
            probe = run.return_value.__enter__.return_value
            probe.wait.return_value = 0
            probe.stdout = [frame, frame]
            self.dv.check_frames(Path("output.mp4"), 0, 2)
            with self.assertRaisesRegex(ValueError, "count"):
                self.dv.check_frames(Path("output.mp4"), 0, 3)
            probe.stdout = [frame, "1,Dolby Vision RPU Data"]
            with self.assertRaisesRegex(ValueError, "frame 1"):
                self.dv.check_frames(Path("output.mp4"), 0, 2)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_key_frames_are_closed_and_stop_at_the_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            for card in (None, 2.2):
                options = self.dv.encoder(card)
                at = options.index("-dolbyvision")
                del options[at:at+2]  # A synthetic picture has no Dolby Vision data to carry.
                film = f"{tmp}/{card}.mp4"
                # The cut to plain red at frame 270 would normally earn a key frame.
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                                "testsrc2=s=128x128:r=60:d=6,"
                                "drawbox=c=red:t=fill:enable='gte(t,4.5)'",
                                *options, film], check=True)
                packets = subprocess.check_output([
                    "ffprobe", "-v", "error", "-show_entries", "packet=pts_time,flags",
                    "-of", "csv=p=0", film], text=True).splitlines()
                keys = [round(float(p.split(",")[0])*60) for p in packets if "K" in p]
                self.assertEqual(keys, [0, 120, 240, 270] if card is None else [0, 120, 132])
                # HEVC marks the key frame of an open GOP as unit type 21.
                self.assertEqual(subprocess.check_output([
                    "ffmpeg", "-v", "error", "-i", film, "-c", "copy", "-bsf:v",
                    "hevc_mp4toannexb,filter_units=pass_types=21", "-f", "hevc", "-"]), b"")


@unittest.skipUnless(all(shutil.which(x) for x in ("ffmpeg", "ffprobe", "fc-match"))
                     and importlib.util.find_spec("PIL"),
                     "requires FFmpeg, fontconfig and Pillow")
class Replay(unittest.TestCase):
    # Runs the export with a stand-in for the ending check, which needs OpenCV and has its own tests.
    # Its first argument is what that check finds wrong, if anything.
    EXPORT = """
import runpy, sys, types
found, script, *rest = sys.argv[1:]
sys.modules["check_ending"] = types.SimpleNamespace(
    problem=lambda path, card: found and f"{found} {path} {card}")
sys.path.insert(0, script.rpartition("/")[0])
sys.argv = [script, *rest]
runpy.run_path(script, run_name="__main__")
"""

    def test_portrait(self):
        with tempfile.TemporaryDirectory() as tmp:
            def run(*args, check=True):
                return subprocess.run(args, cwd=tmp, check=check, capture_output=True, text=True)

            def export(*args, found="", check=True):
                return run(sys.executable, "-c", self.EXPORT, found, SCRIPT, *args, check=check)

            ff = ("ffmpeg", "-v", "error", "-f", "lavfi", "-i")
            run(*ff, "color=blue:s=180x320:r=60000/1001:d=1", "silent.mp4")
            run(*ff, "sine=440:d=1", "score.wav")
            run(*ff, "color=black:s=180x320:r=30:d=1", "low.mp4")
            plan = {"moves": [[.2, .6, "tr", "換腳", "SWAP"]], "finish": .6,
                    "seven": [{"position": "bottom", "end": .6,
                               "chunks": [[.2, "再", "One"], [.4, "來", " more"]]},
                              {"position": "bottom", "end": 1,
                               "chunks": [[.6, "耶！", "Yay!"]]}]}
            path = Path(tmp)/"cues.json"
            path.write_text(json.dumps(plan))
            options = ("--plan", path, "--score", "score.wav", "--out", "clip")
            rejected = export("low.mp4", *options, check=False)
            self.assertIn("Below 59 fps", rejected.stderr)
            held = export("silent.mp4", *options, "--card", ".5", found="It holds still:", check=False)
            self.assertEqual(held.returncode, 2)
            self.assertIn("It holds still: silent.mp4 0.5", held.stderr)
            self.assertEqual(list(Path(tmp).glob("clip*")), [])
            export("silent.mp4", *options, "--bilingual")
            for lang in ("TW", "EN"):
                info = run("ffprobe", "-v", "error", "-show_streams", "-of", "json",
                           f"clip-{lang}.mp4")
                vid, sound = json.loads(info.stdout)["streams"]
                self.assertEqual((vid["width"], vid["height"]), (1080, 1920))
                self.assertEqual(vid["avg_frame_rate"], "60/1")
                self.assertEqual(sound["codec_name"], "aac")

            tw = {"moves": [[.2, .6, "tr", "左腳外伸", None, "Flag"]],
                  "speech": [[.3, .8, "bl", "加油！"]]}
            path.write_text(json.dumps(tw))
            options = (*options[:-1], "preview")
            rejected = export("silent.mp4", *options, "--bilingual", check=False)
            self.assertIn("Provide both translations", rejected.stderr)
            preview = export("silent.mp4", *options)
            self.assertIn("只保留「Flag」", preview.stderr)
            self.assertTrue(Path(tmp, "preview-TW.mp4").is_file())
            self.assertFalse(Path(tmp, "preview-EN.mp4").exists())

    def test_seven_words_keep_their_places(self):
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            import render
            import seven
            from PIL import ImageChops

            line = {"position": "top", "end": .45,
                    "chunks": [[0, "再", "One"], [.2, "試一次", " more"]]}
            plan = {"moves": [[.5, .9, "tr", "換腳", "SWAP"]], "seven": [line],
                    "speech": [[0, .3, "bl", "加油！", "Go!"]]}
            render.check(plan, 1, bilingual=True)
            for language in ("TW", "EN"):
                for width in (360, 432, render.W):
                    first, second = seven.tiles(line, language, width=width)
                    self.assertEqual((first[:2], second[:2]), ((0, .2), (.2, .45)))
                    a, b = first[2], second[2]
                    self.assertEqual(a.size, b.size)
                    self.assertLessEqual(a.width, width*.8)
                    self.assertLessEqual(a.height, round(width*render.BAND/render.W))
                    self.assertEqual(a.getchannel("A").tobytes(), b.getchannel("A").tobytes())
                    # Only the newly spoken trailing words change, never the first word.
                    diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox()
                    self.assertIsNotNone(diff)
                    self.assertGreater(diff[0], width*.07)
                    self.assertLess(diff[2], a.width-width*.05)
            frame = next(render.overlays(plan, "TW", 1, render.HDR))
            self.assertTrue(any(frame[:len(frame)//2]))
            self.assertTrue(any(frame[len(frame)//2:]))

    def test_seven_rejects_bad_timings_and_missing_words(self):
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            import seven
            line = {"position": "bottom", "end": 1, "chunks": [[.1, "再來"]]}
            for bad in ({"chunks": []}, {"chunks": [[]]}, {"end": 1.1}, {"end": True},
                        {"chunks": [[False, "再來"]]},
                        {"chunks": [[-.2, "再來"]]}, {"chunks": [[.5, "再"], [.4, "來"]]},
                        {"chunks": [[.2, "再"], [1, "來"]]}, {"position": "left"}):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    seven.check([line | bad], 1)
            with self.assertRaises(ValueError):
                seven.check([line], 1, bilingual=True)
            with self.assertRaisesRegex(ValueError, "translation"):
                next(seven.tiles(line, "EN", width=360))
            with self.assertRaises(ValueError):
                seven.check([line, line], 1)
            with self.assertRaises(ValueError):
                seven.bubble("再來", "來")
            with self.assertRaisesRegex(ValueError, "Split"):
                seven.bubble("再來" * 20)

    def test_caption_white(self):
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            import render
            plan = {"moves": [[.5, .9, "tr", "換腳", "SWAP"]],
                    "speech": [[0, .3, "bl", "加油！", "Go!"]]}
            for palette, white in ((render.HDR, 241), (render.SDR, 255)):
                # The opening frame contains both the nameplate and spoken caption.
                rgba = next(render.overlays(plan, "EN", 1, palette))
                panel = len(rgba) // 2
                for band in (rgba[:panel], rgba[panel:]):
                    self.assertGreater(band.count(bytes([white, white, white, 255])), 20)

    def test_speech_hint_appears_below_dialogue_for_the_same_frames(self):
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            import render
            from PIL import ImageColor
            plan = {"moves": [[.5, .9, "tr", "換腳", "SWAP"]],
                    "speech": [[0, .05, "bl", "又是它！", "Not again!",
                                "（那顆小腳點）", "(that tiny foothold)"]]}
            render.check(plan, 1)
            white = bytes(ImageColor.getcolor(render.HDR.white, "RGBA"))
            lime = bytes(ImageColor.getcolor(render.HDR.lime, "RGBA"))
            for lang in ("TW", "EN"):
                frames = render.overlays(plan, lang, 4, render.HDR)
                for i, rgba in enumerate(frames):
                    with self.subTest(lang=lang, frame=i):
                        bottom = rgba[len(rgba)//2:]
                        if i < 3:
                            self.assertGreater(bottom[:len(bottom)//2].count(white), 20)
                            self.assertGreater(bottom[len(bottom)//2:].count(lime), 20)
                        else:
                            self.assertFalse(any(bottom))

    @unittest.skipUnless(os.getenv("BOULDER_DV_CLIP"), "needs a local 60 fps Dolby Vision clip")
    def test_dolby_render(self):
        # Optional local fixture. Keep it outside the repository.
        source = Path(os.environ["BOULDER_DV_CLIP"]).resolve()
        with tempfile.TemporaryDirectory() as tmp:
            def run(*args):
                return subprocess.check_output(args, cwd=tmp, text=True)

            def video(path):
                return json.loads(run("ffprobe", "-v", "error", "-select_streams", "v:0",
                                      "-show_streams", "-of", "json", path))["streams"][0]

            seconds = float(video(source)["duration"])
            run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=d={seconds}", "score.wav")
            plan = {"moves": [[0, seconds, "tr", "換腳", "SWAP"]], "mute": [[0, seconds]],
                    "seven": [{"position": "bottom", "end": seconds,
                               "chunks": [[0, "哪顆？", "Which one?"]]}]}
            Path(tmp, "plan.json").write_text(json.dumps(plan))
            for name, flags, codec in (("hdr", [], "hevc"), ("sdr", ["--sdr"], "h264")):
                run(sys.executable, SCRIPT, source, "--plan", "plan.json", "--score",
                    "score.wav", "--out", name, "--bilingual", *flags)
                for lang in ("TW", "EN"):
                    stream = video(f"{name}-{lang}.mp4")
                    self.assertEqual(stream["codec_name"], codec)
                    self.assertEqual(stream["avg_frame_rate"], "60/1")
                    self.assertEqual(stream["color_transfer"],
                                     "arib-std-b67" if name == "hdr" else "bt709")

    def test_music_ducks_once_for_overlapping_speakers(self):
        from array import array
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules), \
                patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            import mix
            score, result = Path(tmp, "tone.wav"), Path(tmp, "mix.m4a")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=440:d=1", score],
                           check=True)
            plan = {"moves": [], "speech": [[.4, .8, "bl", "加油！"]],
                    "seven": [{"position": "top", "end": .6,
                               "chunks": [[.2, "再"], [.3, "試一次"]]}]}
            mix.mix_audio(score, score, result, plan, 1, None)
            raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", result,
                                           "-ar", "10000", "-ac", "1", "-f", "s16le", "-"])
            samples = array("h", raw)
            levels = [sum(map(abs, samples[i:i+800])) for i in range(600, 9000, 2000)]
            for level in levels[1:4]:
                self.assertAlmostEqual(level / levels[0], .34, delta=.04)
            self.assertAlmostEqual(levels[-1] / levels[0], 1, delta=.04)

    def test_late_audio_redaction(self):
        import array
        import importlib.util
        spec = importlib.util.spec_from_file_location("mix", SCRIPT.with_name("mix.py"))
        mixer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mixer)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            source, score, result = (path / f for f in ("voice.mkv", "silence.wav", "mix.m4a"))
            ff = ("ffmpeg", "-v", "error", "-f", "lavfi", "-i")
            subprocess.run([*ff, "color=s=64x64:r=60:d=1", "-itsoffset", "0.25",
                            "-f", "lavfi", "-i", "sine=440:d=0.75", "-c:a", "pcm_s16le",
                            source], check=True)
            subprocess.run([*ff, "anullsrc=d=1", score], check=True)
            plan = {"moves": [], "mute": [[.45, .65]]}
            mixer.mix_audio(source, score, result, plan, 1, .25)
            raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", result,
                                           "-ar", "10000", "-ac", "1", "-f", "s16le", "-"])
            samples = array.array("h", raw)
            for i in (1000, 5000):
                self.assertLess(max(map(abs, samples[i:i+900])), 50)
            for i in (3000, 8000):
                self.assertGreater(max(map(abs, samples[i:i+900])), 500)
