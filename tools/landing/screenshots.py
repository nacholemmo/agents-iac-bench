# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.48"]
# ///
"""Full-page screenshots of site/index.html at desktop (1280) and phone (390) widths.

Also reports elements wider than the viewport and text clipped by its own box, to catch
overflow on small screens. Tables sit in horizontal scroll containers and are ignored.

Usage: uv run --script tools/landing/screenshots.py OUT_DIR
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parents[2] / "site" / "index.html"

CHECK = """
() => {
  const vw = document.documentElement.clientWidth;
  const out = { pageOverflow: document.documentElement.scrollWidth - vw, wide: [], clipped: [] };
  for (const el of document.querySelectorAll('body *')) {
    if (el.closest('.table-wrap') || el.closest('pre')) continue;
    const r = el.getBoundingClientRect();
    if (r.width && (r.right > vw + 1 || r.left < -1)) out.wide.push(el.tagName + '.' + el.className + ' ' + Math.round(r.left) + '..' + Math.round(r.right));
    if (el.children.length === 0 && el.textContent.trim() && el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflow !== 'visible')
      out.clipped.push(el.tagName + '.' + el.className + ': ' + el.textContent.trim().slice(0, 40));
  }
  return out;
}
"""

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch()
    for name, width, scale, mobile in (("desktop", 1280, 1, False), ("mobile", 390, 2, True)):
        page = browser.new_page(viewport={"width": width, "height": 900}, device_scale_factor=scale, is_mobile=mobile, has_touch=mobile)
        page.goto(SITE.as_uri(), wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        path = out / f"{name}.png"
        page.screenshot(path=str(path), full_page=True)
        res = page.evaluate(CHECK)
        print(f"{name}: {path} pageOverflow={res['pageOverflow']} wide={res['wide'][:10]} clipped={res['clipped'][:10]}")
        page.close()
    browser.close()
