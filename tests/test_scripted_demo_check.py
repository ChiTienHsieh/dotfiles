"""scripted-demo 的 check_demo.py：仿 Claude app 預覽的沙盒檢查，和深色模式的底色檢查。

不用瀏覽器的部分（沙盒的限制插在哪、錯誤怎麼寫成說明）每次都跑。
要開瀏覽器的部分，裝了 Playwright 和 Chromium 才跑，沒裝就略過，例如：
    uv run --with playwright python -m unittest tests.test_scripted_demo_check -v
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/shared/scripted-demo"
sys.path.insert(0, str(SKILL / "scripts"))
import check_demo  # noqa: E402
from inline_player import TAG, player_script  # noqa: E402

PHONE = SKILL / "assets/example-bubble-tea-phone.html"
DESKTOP = SKILL / "assets/example-bubble-tea.html"
SHIM = check_demo.PREVIEW_SHIM


class PreviewSrcdocTests(unittest.TestCase):
    def test_shim_goes_first_inside_head(self):
        out = check_demo.preview_srcdoc('<!doctype html><html><head lang="x"><title>t</title></head><body></body></html>')
        self.assertTrue(out.startswith('<!doctype html><html><head lang="x">' + SHIM))

    def test_header_is_not_taken_for_head(self):
        out = check_demo.preview_srcdoc("<!doctype html><body><header>h</header></body>")
        self.assertTrue(out.startswith("<!doctype html>" + SHIM))
        self.assertIn("<header>h</header>", out)

    def test_page_without_head_or_doctype_gets_shim_at_start(self):
        self.assertEqual(check_demo.preview_srcdoc("<p>hi</p>"), SHIM + "<p>hi</p>")

    def test_player_tag_is_inlined(self):
        out = check_demo.preview_srcdoc(PHONE.read_text(encoding="utf-8"))
        self.assertIsNone(TAG.search(out))
        self.assertIn(player_script(), out)


class PreviewMessageTests(unittest.TestCase):
    def test_history_error_gets_the_fix(self):
        msg = check_demo.preview_message({"kind": "js", "msg": "SecurityError: Failed to execute 'replaceState' on 'History'"})
        self.assertIn("try/catch", msg)

    def test_other_js_error_has_no_history_hint(self):
        msg = check_demo.preview_message({"kind": "js", "msg": "TypeError: x is undefined"})
        self.assertIn("TypeError", msg)
        self.assertNotIn("try/catch", msg)

    def test_blob_url(self):
        msg = check_demo.preview_message({"kind": "csp", "msg": "img-src", "uri": "blob-request"})
        self.assertIn("URL.createObjectURL", msg)

    def test_external_file(self):
        msg = check_demo.preview_message({"kind": "csp", "msg": "img-src", "uri": "https://example.com/a.png"})
        self.assertIn("https://example.com/a.png", msg)
        self.assertIn("內嵌", msg)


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


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw, cls.browser = launch_chromium()
        cls.tmp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.tmp.cleanup()

    def variant(self, name, edits):
        """手機範例改幾段字，存成暫存檔；播放器先塞進去，不用 player.js 在旁邊"""
        html = PHONE.read_text(encoding="utf-8")
        for old, new in edits:
            self.assertIn(old, html)
            html = html.replace(old, new)
        path = Path(self.tmp.name) / name
        path.write_text(TAG.sub(lambda _: player_script(), html), encoding="utf-8")
        return path

    def problems(self, path, dark=False):
        return check_demo.preview_problems(self.browser, path, (1280, 800), dark)

    def center_bg(self, path, theme):
        page = self.browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto(path.resolve().as_uri())
        page.evaluate("t => window.__scriptedDemo.setTheme(t)", theme)
        page.wait_for_timeout(300)
        bg = page.evaluate(check_demo.CENTER_BG)
        page.close()
        return bg

    def test_examples_pass_preview(self):
        for path in (PHONE, DESKTOP):
            for dark in (False, True):
                with self.subTest(path=path.name, dark=dark):
                    self.assertEqual(self.problems(path, dark), [])

    def test_preview_catches_history_blob_and_external_files(self):
        path = self.variant("bad.html", [
            ('<b id="bar-title">茶語時光</b>',
             '<b id="bar-title">茶語時光</b><img id="pic" alt=""><img alt="" src="https://example.com/logo.png">'),
            ("  function render(s, stage) {",
             "  var pic = URL.createObjectURL(new Blob(['<svg xmlns=\"http://www.w3.org/2000/svg\"/>'], { type: 'image/svg+xml' }));\n"
             "  function render(s, stage) {\n"
             "    stage.querySelector('#pic').src = pic;\n"
             "    history.replaceState(null, '', '#' + s.screen);"),
        ])
        found = "\n".join(self.problems(path))
        self.assertIn("replaceState", found)
        self.assertIn("try/catch", found)
        self.assertIn("URL.createObjectURL", found)
        self.assertIn("https://example.com/logo.png", found)

    def test_error_in_a_later_frame_is_reported_not_raised(self):
        path = self.variant("late.html", [
            ("  function render(s, stage) {",
             "  function render(s, stage) {\n    if (s.screen === 'cart') history.replaceState(null, '', '#cart');"),
        ])
        found = self.problems(path)
        self.assertEqual(len(found), 1, found)
        self.assertIn("格：", found[0])
        self.assertIn("try/catch", found[0])

    def test_guarded_history_call_passes(self):
        path = self.variant("guarded.html", [
            ("  function render(s, stage) {",
             "  function render(s, stage) {\n    try { history.replaceState(null, '', '#' + s.screen); } catch (e) {}"),
        ])
        self.assertEqual(self.problems(path), [])

    def test_dark_check_sees_the_screen(self):
        for path in (PHONE, DESKTOP):
            with self.subTest(path=path.name):
                self.assertNotEqual(self.center_bg(path, "light"), self.center_bg(path, "dark"))

    def hints(self, **context):
        """控制列的旁白：沒在導覽時一句，跳到第一段開頭再一句"""
        ctx = self.browser.new_context(**context)
        page = ctx.new_page()
        page.goto(PHONE.resolve().as_uri())
        idle = page.inner_text(".sd-narr div")
        page.evaluate("window.__scriptedDemo.goTo(0)")
        intro = page.inner_text(".sd-narr div")
        ctx.close()
        return idle, intro

    def test_hints_name_keys_only_where_there_is_a_keyboard(self):
        idle, intro = self.hints(viewport={"width": 1280, "height": 800})
        self.assertIn("鍵盤 →", idle)
        self.assertIn("按 →", intro)
        idle, intro = self.hints(viewport={"width": 393, "height": 852}, is_mobile=True, has_touch=True)
        for text in (idle, intro):
            self.assertNotIn("→", text)
            self.assertNotIn("鍵盤", text)
        self.assertIn("右邊的 ▶", idle)
        self.assertIn("右邊的 ▶", intro)

    def test_dark_check_catches_missing_dark_css(self):
        html = PHONE.read_text(encoding="utf-8")
        start = html.index('  [data-sd-theme="dark"] .app {')
        end = html.index("color-scheme: dark; }", start) + len("color-scheme: dark; }")
        path = self.variant("no-dark.html", [(html[start:end], "")])
        self.assertEqual(self.center_bg(path, "light"), self.center_bg(path, "dark"))


if __name__ == "__main__":
    unittest.main()
