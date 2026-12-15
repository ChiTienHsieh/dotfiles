"""extract-taste 的 measure.mjs：命令列檢查，和送進瀏覽器執行的那幾段程式。

不用瀏覽器的部分每次都跑。
要開瀏覽器的部分，Node 找得到 Playwright 才跑，沒有就略過，例如：
    npm install --no-save playwright && npx playwright install chromium
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/shared/extract-taste"
MEASURE = SKILL / "measure.mjs"

# measure.mjs 把頁面要跑的程式寫在 template literal 裡，交給瀏覽器執行。
# 這段 Node 程式拿掉檔尾的命令列分派，各載入一次「瀏覽器實際收到的字串」和「原始碼原文」（String.raw）。
LOAD_PAGE_SCRIPTS = r"""
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import vm from 'node:vm'

const NAMES = ['SETTLE', 'DIGEST', 'CONSENT', 'GRID', 'PICK', 'CHECK']
// 這兩段是函式本體的片段，頁面上會包在有 img、pts 的 async 函式裡執行
const FRAGMENTS = ['GRID', 'PICK']
const src = readFileSync(process.env.MEASURE, 'utf8')
const cut = src.indexOf('\nconst [cmd, a, b, ...rest] = process.argv.slice(2)')
if (cut < 0) throw new Error('measure.mjs: command-line dispatch not found')
const body = src.slice(0, cut)
const dir = mkdtempSync(join(tmpdir(), 'taste-test-'))
const load = async (file, text) => {
  writeFileSync(join(dir, file), text + `\nexport { ${NAMES.join(', ')} }\n`)
  return import(pathToFileURL(join(dir, file)).href)
}
let cooked, raw
try {
  cooked = await load('cooked.mjs', body)
  raw = await load('raw.mjs', body.replace(new RegExp(`^const (${NAMES.join('|')}) = \``, 'gm'), 'const $1 = String.raw`'))
} finally {
  rmSync(dir, { recursive: true, force: true })
}
const out = {}
for (const name of NAMES) {
  let syntax = null
  try {
    new vm.Script(FRAGMENTS.includes(name) ? `(async (img, pts) => {${cooked[name]}})` : cooked[name])
  } catch (e) {
    syntax = String(e)
  }
  out[name] = { cooked: cooked[name], raw: raw[name], syntax }
}
process.stdout.write(JSON.stringify(out))
"""

# 用 Playwright 開一個頁面（有給 PAGE 就開那個檔），執行 SCRIPT，回傳結果。
RUN_IN_PAGE = r"""
import { createRequire } from 'node:module'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

const { chromium } = createRequire(join(process.cwd(), 'noop.js'))('playwright')
const browser = await chromium.launch()
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  if (process.env.PAGE) await page.goto(pathToFileURL(process.env.PAGE).href + '?check')
  process.stdout.write(JSON.stringify(await page.evaluate(process.env.SCRIPT)))
} finally {
  await browser.close()
}
"""


def node(code: str, **env: str) -> str:
    result = subprocess.run(
        ["node", "--input-type=module", "-e", code],
        capture_output=True,
        text=True,
        env={**os.environ, **env},
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr)
    return result.stdout


def measure(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["node", str(MEASURE), *args], capture_output=True, text=True, check=False)


def has_playwright() -> bool:
    if shutil.which("node") is None:
        return False
    probe = subprocess.run(["node", "-e", "require.resolve('playwright')"], capture_output=True, check=False)
    return probe.returncode == 0


class CommandLineTests(unittest.TestCase):
    def test_no_command_prints_usage(self):
        r = measure()
        self.assertEqual(r.returncode, 0)
        self.assertTrue(r.stdout.startswith("node measure.mjs site <url> <dir>"))

    def test_unknown_command_fails(self):
        self.assertEqual(measure("nope").returncode, 1)

    def test_bad_crop_region_fails_before_opening_a_browser(self):
        r = measure("crop", "x.png", "1,2,3", "out.png")
        self.assertEqual(r.returncode, 1)
        self.assertIn("x,y,w,h", r.stderr)

    def test_image_needs_a_picture_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = measure("image", str(Path(tmp) / "notes.txt"), str(Path(tmp) / "out"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("png", r.stderr)


class PageScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scripts = json.loads(node(LOAD_PAGE_SCRIPTS, MEASURE=str(MEASURE)))

    def test_page_scripts_compile(self):
        for name, script in self.scripts.items():
            with self.subTest(name):
                self.assertIsNone(script["syntax"])

    def test_every_backslash_reaches_the_page(self):
        # template literal 裡寫 `\s` 會變成 `s`：頁面上的 regex 要寫成 `\\s`。
        # 所以瀏覽器收到的字串，應該等於原文把每對 `\\` 換成一個 `\`。
        for name, script in self.scripts.items():
            with self.subTest(name):
                self.assertEqual(script["cooked"], script["raw"].replace("\\\\", "\\"))


@unittest.skipUnless(has_playwright(), "Node 找不到 Playwright")
class InBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scripts = json.loads(node(LOAD_PAGE_SCRIPTS, MEASURE=str(MEASURE)))
        cls.check = scripts["CHECK"]["cooked"]
        cls.pick = scripts["PICK"]["cooked"]
        cls.consent = scripts["CONSENT"]["cooked"]

    def problems(self, extra: str = "") -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            canvas = Path(tmp) / "index.html"
            shutil.copy(SKILL / "canvas/canvas.js", tmp)
            html = (SKILL / "canvas/index.html").read_text(encoding="utf-8")
            canvas.write_text(html.replace("</body>", extra + "</body>"), encoding="utf-8")
            return json.loads(node(RUN_IN_PAGE, SCRIPT=self.check, PAGE=str(canvas)))["problems"]

    def test_template_is_not_done(self):
        problems = self.problems()
        self.assertTrue(any("still the example from the template" in p for p in problems), problems)
        self.assertTrue(any("template placeholders" in p for p in problems), problems)

    def test_same_headline_in_two_pieces_is_caught(self):
        # 範本的 Signature 已經有 "Made to be held."；同一句換行寫，比對前要先把空白合併。
        dup = (
            '<template id="dup-headline" data-name="Layout · same headline" data-w="480">'
            "<style>:host{display:block;background:#fff} h2{font-size:40px;margin:24px}</style>"
            "<h2>Made to be\n      held.</h2></template>\n"
        )
        problems = self.problems(dup)
        self.assertTrue(any("is a large line in signature, dup-headline" in p for p in problems), problems)

    def test_pick_stays_inside_the_image(self):
        # 白色的圖：角落和邊上取色也要是白色，取樣框不能算到圖片外面的透明像素；小於 3px 的圖也一樣。
        script = (
            "(async () => {"
            "const white = async (w, h) => { const o = new OffscreenCanvas(w, h), g = o.getContext('2d');"
            " g.fillStyle = '#fff'; g.fillRect(0, 0, w, h);"
            " const img = new Image(); img.src = URL.createObjectURL(await o.convertToBlob({ type: 'image/png' })); await img.decode(); return img };"
            "const pick = async (img, pts) => {" + self.pick + "};"
            "return [...await pick(await white(10, 10), [[0, 0], [9, 9], [9, 0], [5, 5]]), ...await pick(await white(2, 1), [[1, 0]])]"
            "})()"
        )
        picked = json.loads(node(RUN_IN_PAGE, SCRIPT=script))
        self.assertEqual(len(picked), 5)
        for line in picked:
            with self.subTest(line):
                self.assertIn("#ffffff", line)

    def run_consent(self, html: str) -> dict:
        script = (
            "(() => {"
            f"document.body.innerHTML = {json.dumps(html)};"
            "const clicked = [];"
            "document.querySelectorAll('button').forEach((b) => b.addEventListener('click', () => clicked.push(b.textContent)));"
            "const result = " + self.consent + ";"
            "return { result, clicked } })()"
        )
        return json.loads(node(RUN_IN_PAGE, SCRIPT=script))

    def test_consent_leaves_other_buttons_alone(self):
        # 沒有 cookie 同意視窗時，「Accept invitation」「OK」這類按鈕都不能按。
        r = self.run_consent("<main><h1>Team</h1><button>Accept invitation</button> <button>OK</button></main>")
        self.assertEqual(r, {"result": "", "clicked": []})

    def test_consent_clicks_only_inside_the_banner(self):
        r = self.run_consent(
            "<main><button>Accept invitation</button></main>"
            '<div style="position:fixed;left:0;right:0;bottom:0;height:120px">We use cookies. '
            "<button>Reject all</button> <button>Accept all</button></div>"
        )
        self.assertEqual(r, {"result": "Accept all", "clicked": ["Accept all"]})

    def test_consent_ignores_hidden_text_in_the_banner(self):
        # 橫幅裡藏著很長的明細（沒顯示出來），一樣認得出是同意視窗。
        details = "<p>cookie details</p>" * 400
        r = self.run_consent(
            '<div role="dialog" style="position:fixed;left:0;right:0;bottom:0;height:120px">We use cookies. '
            f'<div style="display:none">{details}</div><button>Accept all</button></div>'
        )
        self.assertEqual(r, {"result": "Accept all", "clicked": ["Accept all"]})

    def test_consent_skips_a_privacy_link_in_a_fixed_header(self):
        r = self.run_consent(
            '<header style="position:sticky;top:0"><a href="#">Privacy</a> <button>OK</button></header>'
        )
        self.assertEqual(r, {"result": "", "clicked": []})

if __name__ == "__main__":
    unittest.main()
