"""Run offline with Playwright and Chromium. No climbing footage required."""
from pathlib import Path
import unittest

PAGE = Path(__file__).resolve().parents[1] / "skills/shared/boulder-replay/references/reels.html"


class ReelsReview(unittest.TestCase):
    def test_crop_and_independent_overlays(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("requires Playwright")

        with sync_playwright() as pw:
            if not Path(pw.chromium.executable_path).exists():
                self.skipTest("requires Chromium")
            browser = pw.chromium.launch()
            page = browser.new_page(offline=True, viewport={"width": 375, "height": 667})
            page.set_default_timeout(3000)
            page.goto(PAGE.as_uri())
            el = page.locator
            el("#file").set_input_files({
                "name": "test.svg", "mimeType": "image/svg+xml",
                "buffer": b'<svg xmlns="http://www.w3.org/2000/svg" width="180" height="320"/>',
            })
            el("#screen").wait_for(state="visible")

            def check(ratio, buttons, post, captions):
                size = el("#screen").bounding_box()
                self.assertAlmostEqual(size["width"] / size["height"], ratio, places=3)
                self.assertEqual(el("#icons").is_visible(), buttons)
                self.assertEqual(el("#post").is_visible(), post)
                self.assertEqual(el("#cc").is_visible(), captions)

            check(9 / 17.6, True, True, False)
            el("#buttons").uncheck()
            el("#copy").select_option("more")
            self.assertTrue(el("#more").is_visible())
            check(9 / 17.6, False, True, False)
            el("#copy").select_option("none")
            el("#captions").check()
            check(9 / 17.6, False, False, True)
            el("#crop").select_option("0")
            check(9 / 16, False, False, False)
            el("#crop").select_option("19.5")
            check(9 / 19.5, False, False, True)
            browser.close()
