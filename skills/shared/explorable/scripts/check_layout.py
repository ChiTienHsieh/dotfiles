"""Check an explorable page at six window sizes: nothing scrolls, nothing is cut, no JS errors.

Usage:
    uv run --with playwright python check_layout.py page.html [--out shots/] [--browser chromium] [--every]

What it does, for each size:
  1. opens the page with reduced motion (animations off, so every state is final at once);
  2. clicks every tab ([role=tab]); in each tab clicks every visible [data-id] element
     (on both sides, even when they share an id), presses the [data-step] button (the "next step"
     button) until it is disabled or gone, and toggles every button[aria-pressed] twice;
  3. after each click checks:
     - the page itself does not scroll (document height and width fit the window);
     - every [data-nocut] element shows all of its content (caption, tree...) and sits fully
       inside the window and inside every parent that clips its overflow;
     - every [data-fit] element (a scaled mock) stays inside its parent box;
     - no [data-nocut] or [data-fit] element overlaps another one;
     - no uncaught error and no console error;
  4. saves one screenshot per tab (with --every: one per click) to --out
     (default: <system temp folder>/<page name>-shots, so nothing lands in your repo).

Exit code 0 when every check passes, 1 otherwise.
"""
import argparse
import re
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError, sync_playwright

SIZES = [
    (685, 570, "artifact-pane"),  # the Claude app's artifact pane
    (1280, 800, "laptop"),
    (390, 640, "phone"),
    (560, 570, "narrow"),
    (360, 560, "small-phone"),
    (844, 390, "phone-landscape"),
]

MAX_STEPS = 80  # a [data-step] button that never runs out is a bug too

PROBE = """() => {
  const de = document.documentElement, bad = [];
  const shown = el => el.getClientRects().length > 0;
  if (de.scrollHeight > innerHeight + 1) bad.push(`page scrolls down ${de.scrollHeight - innerHeight}px`);
  if (de.scrollWidth > innerWidth + 1) bad.push(`page scrolls sideways ${de.scrollWidth - innerWidth}px`);
  const name = el => el.id ? '#' + el.id : el.className ? '.' + String(el.className).split(' ')[0] : el.tagName;
  const outside = (a, b) => a.left < b.left - 1 || a.right > b.right + 1 || a.top < b.top - 1 || a.bottom > b.bottom + 1;
  const clips = el => { const s = getComputedStyle(el); return s.overflowX !== 'visible' || s.overflowY !== 'visible'; };
  const win = {left: 0, top: 0, right: innerWidth, bottom: innerHeight};
  for (const el of document.querySelectorAll('[data-nocut]')) {
    if (!shown(el)) continue;
    const h = el.scrollHeight - el.clientHeight, w = el.scrollWidth - el.clientWidth;
    if (h > 1 || w > 1) { bad.push(`${name(el)} cut by ${Math.max(h, w)}px`); continue; }
    const r = el.getBoundingClientRect();
    if (outside(r, win)) { bad.push(`${name(el)} goes past the window`); continue; }
    if (getComputedStyle(el).position === 'fixed') continue;  // a fixed box escapes its parents' overflow
    for (let p = el.parentElement; p && p !== document.body && p !== de; p = p.parentElement)
      if (clips(p) && outside(r, p.getBoundingClientRect())) { bad.push(`${name(el)} clipped by ${name(p)}`); break; }
  }
  for (const el of document.querySelectorAll('[data-fit]')) {
    if (!shown(el)) continue;
    if (outside(el.getBoundingClientRect(), el.parentElement.getBoundingClientRect()))
      bad.push(`${name(el)} sticks out of its box`);
  }
  // a caption or a mock that another one covers is cut too, even when each fits its own box
  const marked = [...document.querySelectorAll('[data-nocut],[data-fit]')].filter(el => shown(el) && getComputedStyle(el).visibility !== 'hidden');
  marked.forEach((a, i) => marked.slice(i + 1).forEach(b => {
    if (a.contains(b) || b.contains(a)) return;
    const r = a.getBoundingClientRect(), q = b.getBoundingClientRect();
    if (Math.min(r.right, q.right) - Math.max(r.left, q.left) > 1 && Math.min(r.bottom, q.bottom) - Math.max(r.top, q.top) > 1)
      bad.push(`${name(a)} overlaps ${name(b)}`);
  }));
  return bad;
}"""


def check_page(browser, page_path, out, sizes=SIZES, every=False):
    """Open page_path at each size in an open Playwright browser; return a list of problems."""
    failures = []
    for w, h, tag in sizes:
        ctx = browser.new_context(viewport={"width": w, "height": h}, reduced_motion="reduce")
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)[:200]))
        page.on("console", lambda m: m.type == "error" and errors.append(m.text[:200]))
        page.goto(Path(page_path).resolve().as_uri())
        page.wait_for_timeout(300)

        def check(where):
            for problem in page.evaluate(PROBE):
                failures.append(f"{tag} {w}x{h} | {where}: {problem}")
            while errors:
                failures.append(f"{tag} {w}x{h} | {where}: JS error: {errors.pop(0)}")

        def click(target, where):  # something covering a control is a layout bug too
            try:
                target.click(timeout=2000)
                return True
            except PlaywrightError:
                failures.append(f"{tag} {w}x{h} | {where}: could not click it (covered or hidden?)")
                return False

        tabs = page.locator("[role=tab]")
        n_tabs = max(tabs.count(), 1)
        for t in range(n_tabs):
            label = "page"
            if tabs.count():
                tab = tabs.nth(t)
                label = (tab.inner_text() or f"tab {t + 1}").strip()
                click(tab, f"[{label}] tab")
            page.wait_for_timeout(250)
            check(f"[{label}] on open")
            page.screenshot(path=str(Path(out) / f"{tag}-{t + 1}.png"))
            # every visible [data-id] element, both sides included: the two views share ids
            items = page.locator("[data-id]:visible")
            for k in range(items.count()):
                if k >= items.count():  # a click re-drew the page with fewer items
                    break
                pid = items.nth(k).get_attribute("data-id") or ""
                click(items.nth(k), f"[{label}] click {pid} (#{k + 1})")
                page.wait_for_timeout(120)
                check(f"[{label}] click {pid} (#{k + 1})")
                if every:
                    safe = re.sub(r"[^\w-]", "_", pid)
                    page.screenshot(path=str(Path(out) / f"{tag}-{t + 1}-{k + 1}-{safe}.png"))
            # the "next step" button walks through every step, into the next story when it has one
            steps = page.locator("[data-step]:visible:not([disabled])")
            for k in range(MAX_STEPS + 1):
                if not steps.count():
                    break
                if k == MAX_STEPS:
                    failures.append(f"{tag} {w}x{h} | [{label}]: [data-step] still enabled after {MAX_STEPS} presses")
                    break
                if not click(steps.first, f"[{label}] step {k + 1}"):
                    break
                page.wait_for_timeout(120)
                check(f"[{label}] step {k + 1}")
                if every:
                    page.screenshot(path=str(Path(out) / f"{tag}-{t + 1}-step{k + 1}.png"))
            toggles = page.locator("button[aria-pressed]:visible")
            for k in range(toggles.count()):
                for flip in range(2):
                    click(toggles.nth(k), f"[{label}] toggle {k + 1}")
                    page.wait_for_timeout(120)
                    check(f"[{label}] toggle {k + 1} ({'on' if flip == 0 else 'back'})")
        ctx.close()
    return failures


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("page")
    ap.add_argument("--out", help="screenshot folder (default: <temp>/<page>-shots/)")
    ap.add_argument("--browser", default="msedge", choices=["msedge", "chromium"],
                    help="msedge borrows the system Edge; chromium needs `playwright install chromium`")
    ap.add_argument("--executable", help="path to a Chromium binary to use instead")
    ap.add_argument("--every", action="store_true", help="save a screenshot after every click")
    args = ap.parse_args()

    page_path = Path(args.page).resolve()
    out = Path(args.out) if args.out else Path(tempfile.gettempdir()) / (page_path.stem + "-shots")
    out.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        if args.executable:
            launch = {"executable_path": args.executable}
        elif args.browser == "msedge":
            launch = {"channel": "msedge"}
        else:
            launch = {}
        browser = pw.chromium.launch(**launch)
        failures = check_page(browser, page_path, out, every=args.every)
        browser.close()

    if failures:
        print(f"{len(failures)} problem(s):")
        for f in failures:
            print("  " + f)
        print(f"screenshots: {out}")
        sys.exit(1)
    print(f"all checks passed at {len(SIZES)} sizes; screenshots: {out}")


if __name__ == "__main__":
    main()
