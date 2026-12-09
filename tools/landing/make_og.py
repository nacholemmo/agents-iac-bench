# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.48"]
# ///
"""Regenerate site/og.png from og.html and write SITE_URL into the landing's meta tags.

Usage (from the repo root):
    uv run --script tools/landing/make_og.py
First time only, install the browser:
    uv run --with playwright playwright install chromium

Social crawlers (LinkedIn, X) do not run JavaScript and need absolute URLs, so the URL lives
here and is written into site/index.html between the SITE_URL comment markers.
"""

import re
from pathlib import Path

from playwright.sync_api import sync_playwright

# The only place to change the landing's public URL. Keep the trailing slash.
SITE_URL = "https://agents-iac-bench.onrender.com/"

HERE = Path(__file__).resolve().parent
SITE = HERE.parents[1] / "site"


def write_url(url: str) -> None:
    index = SITE / "index.html"
    html = index.read_text()
    start, end = html.index("<!-- SITE_URL"), html.index("<!-- /SITE_URL -->")
    block = html[start:end]
    block = re.sub(r'(rel="canonical" href=")[^"]*', rf"\g<1>{url}", block)
    block = re.sub(r'(property="og:url" content=")[^"]*', rf"\g<1>{url}", block)
    block = re.sub(r'((?:property="og:image"|name="twitter:image") content=")[^"]*', rf"\g<1>{url}og.png", block)
    index.write_text(html[:start] + block + html[end:])


def render_png() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 627}, device_scale_factor=1)
        page.goto((HERE / "og.html").as_uri(), wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        page.screenshot(path=str(SITE / "og.png"), clip={"x": 0, "y": 0, "width": 1200, "height": 627})
        browser.close()


if __name__ == "__main__":
    write_url(SITE_URL)
    render_png()
    print(f"wrote {SITE / 'og.png'} and set SITE_URL={SITE_URL} in {SITE / 'index.html'}")
