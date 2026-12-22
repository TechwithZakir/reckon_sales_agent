"""Draw a safe SVG to a PNG with the server's own headless Chromium (Playwright). No network, no scripts.

``render_svg`` is the default drawer of ``ClaudeSvgImageProvider``; tests pass their own. Playwright is imported only
here, and only when a picture is drawn (it is the optional ``browser`` extra, with Chromium installed for the bench user).
The page has JavaScript off and every request is refused, so the SVG can load nothing even if the cleaner missed it.
"""

from __future__ import annotations

import os
from pathlib import Path

from reckon_sales_agent.contracts.errors import ProviderRejected, ProviderUnavailable

# Picture shape -> pixels. Wide enough for social media; the quality check wants a recommended side of about 1024.
SIZES = {"1:1": (1080, 1080), "4:5": (1080, 1350), "9:16": (1080, 1920), "16:9": (1280, 720), "1.91:1": (1200, 628)}
PAGE = ("<!doctype html><meta charset=utf-8><style>html,body{{margin:0;padding:0;background:#fff;overflow:hidden}}"
        "svg{{display:block}}</style>{svg}")
SETUP_MESSAGE = "Drawing pictures is not set up on the server yet. Ask your administrator."


FONT_DIRS = ("/usr/share/fonts", "/usr/local/share/fonts", "~/.fonts", "~/.local/share/fonts")
BANGLA_FONT_HINTS = ("bengali", "bangla", "freesans", "siyamrupali", "kalpurush", "solaimanlipi", "lohit-bn", "nikosh", "mukti")


def bangla_font_available(dirs: tuple[str, ...] = FONT_DIRS) -> bool:
    """True when the server has a font for Bangla letters (found by file name, no process is started). Without one
    Chromium would print boxes. GNU FreeSans covers Bangla (the bench renders it correctly with it). The bitmap Unifont fallback does not count: it looks broken on a banner."""
    for folder in dirs:
        root = Path(os.path.expanduser(folder))
        if not root.is_dir():
            continue
        for _base, _dirs, files in os.walk(root):
            if any(hint in name.lower() for name in files for hint in BANGLA_FONT_HINTS):
                return True
    return False


def render_svg(svg: str, width: int, height: int, timeout_s: float = 45.0) -> bytes:
    """The PNG of ``svg`` at ``width`` x ``height``. Raises ProviderRejected (not set up) or ProviderUnavailable (failed)."""
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ProviderRejected(SETUP_MESSAGE, "playwright not installed", code="provider_setup") from None
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--disable-gpu", "--no-first-run"])
            try:
                context = browser.new_context(viewport={"width": width, "height": height}, java_script_enabled=False,
                                              device_scale_factor=1)
                page = context.new_page()
                page.route("**/*", lambda route: route.abort())          # nothing may be fetched
                page.set_content(PAGE.format(svg=svg), wait_until="load", timeout=timeout_s * 1000)
                return page.screenshot(type="png", clip={"x": 0, "y": 0, "width": width, "height": height},
                                       timeout=timeout_s * 1000)
            finally:
                browser.close()
    except PlaywrightError as exc:
        text = str(exc).lower()
        if "executable doesn't exist" in text or "playwright install" in text:
            raise ProviderRejected(SETUP_MESSAGE, "chromium not installed", code="provider_setup") from None
        raise ProviderUnavailable("The picture could not be drawn just now. Try again.", type(exc).__name__) from None
