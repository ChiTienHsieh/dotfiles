"""explorable 的 check_layout.py：範例頁要全過，壞掉的頁面要被抓出來。

要開瀏覽器，裝了 Playwright 和 Chromium 才跑，沒裝就略過，例如：
    uv run --with playwright python -m unittest tests.test_explorable_check -v
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/shared/explorable"
EXAMPLES = [SKILL / "assets/example-a11y-lab.html", SKILL / "assets/example-web-lab.html"]
sys.path.insert(0, str(SKILL / "scripts"))
PANE = [(685, 570, "artifact-pane")]


def launch_chromium():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise unittest.SkipTest("需要 Playwright")
    pw = sync_playwright().start()
    try:
        return pw, pw.chromium.launch()
    except Exception as err:  # 沒裝 Chromium
        pw.stop()
        raise unittest.SkipTest(f"需要 Chromium：{str(err).splitlines()[0]}")


class CheckLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw, cls.browser = launch_chromium()
        import check_layout
        cls.check_page = staticmethod(check_layout.check_page)
        cls.tmp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.tmp.cleanup()

    def problems(self, body, sizes=PANE):
        path = Path(self.tmp.name) / f"{self.id().rsplit('.', 1)[-1]}.html"
        path.write_text(f"<!doctype html><meta charset=utf-8><body style=margin:0>{body}", encoding="utf-8")
        return "\n".join(self.check_page(self.browser, path, self.tmp.name, sizes))

    def test_examples_pass_at_every_size(self):
        import check_layout
        for example in EXAMPLES:
            with self.subTest(example.name):
                self.assertEqual(self.check_page(self.browser, example, self.tmp.name, check_layout.SIZES), [])

    def test_clean_page_passes(self):
        self.assertEqual(self.problems("<p data-nocut>字幕</p><button aria-pressed=false>開關</button>"), "")

    def test_page_that_scrolls(self):
        self.assertIn("page scrolls down", self.problems("<div style=height:2000px></div>"))

    def test_caption_text_cut(self):
        found = self.problems("<p data-nocut style='width:80px;height:20px;overflow:hidden'>" + "很長的字幕" * 20 + "</p>")
        self.assertIn("cut by", found)

    def test_caption_pushed_past_the_window(self):
        found = self.problems("<p data-nocut style='position:fixed;top:-40px;height:60px;margin:0'>字幕</p>")
        self.assertIn("goes past the window", found)

    def test_caption_clipped_by_a_parent(self):
        found = self.problems("<div style='height:50px;overflow:hidden'><p data-nocut style='margin:80px 0 0'>字幕</p></div>")
        self.assertIn("clipped by", found)

    def test_fixed_caption_ignores_parent_overflow(self):
        body = "<div style='height:50px;overflow:hidden'><p data-nocut style='position:fixed;bottom:0;margin:0'>字幕</p></div>"
        self.assertEqual(self.problems(body), "")

    def test_mock_sticking_out_of_its_box(self):
        body = "<div style='width:100px;height:100px'><div data-fit style='width:200px;height:50px'></div></div>"
        self.assertIn("sticks out of its box", self.problems(body))

    def test_next_step_reaches_a_cut_caption(self):
        body = ("<p id=c data-nocut style='width:80px;height:20px;overflow:hidden;margin:0'>短</p>"
                "<button data-step onclick=\"c.textContent='很長的字幕'.repeat(20);this.disabled=true\">下一步</button>")
        self.assertIn("step 1: #c cut by", self.problems(body))

    def test_next_step_that_never_ends(self):
        self.assertIn("still enabled after", self.problems("<button data-step>下一步</button>"))

    def test_mock_covering_the_caption(self):
        body = "<div data-fit style='height:80px'></div><p data-nocut style='margin:-40px 0 0'>字幕</p>"
        self.assertIn("overlaps", self.problems(body))

    def test_js_error(self):
        self.assertIn("JS error", self.problems("<script>throw new Error('boom')</script>"))

    def test_both_sides_of_a_shared_id_are_clicked(self):
        body = ("<button data-id=a>左</button>"
                "<span style='position:relative;display:inline-block'><button data-id=a>右</button>"
                "<span style='position:absolute;inset:0'></span></span>")
        self.assertIn("could not click it", self.problems(body))

    def test_covered_control(self):
        body = "<button role=tab>分頁</button><div style='position:fixed;inset:0'></div>"
        self.assertIn("could not click it", self.problems(body))


if __name__ == "__main__":
    unittest.main()
