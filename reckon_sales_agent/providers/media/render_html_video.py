"""Draw the frames of an animated-slide scene with the server's own headless Chromium (Playwright). No network, no scripts.

Each frame is a complete page (``media/video/html_scenes.build_scene_html``) put on a blank page with JavaScript OFF and
every request refused, then photographed as a JPEG. Playwright is imported only here and only when a scene is drawn.
Hard limits: frames per scene, seconds per scene and a deadline for the whole scene; the caller removes the frame folder.
"""

from __future__ import annotations

import importlib.util
import os
import time
from collections.abc import Callable
from pathlib import Path

from reckon_sales_agent.contracts.errors import ProviderRejected, ProviderUnavailable, Timeout
from reckon_sales_agent.providers.media.render_svg import SETUP_MESSAGE, bangla_font_available

MAX_FRAMES = 220
DEFAULT_DEADLINE_SECONDS = 240.0
BROWSER_DIRS = ("~/.cache/ms-playwright", "~/Library/Caches/ms-playwright")


def renderer_ready() -> bool:
    """True when Playwright and a Chromium for it are installed for this user (checked by looking, nothing is started)."""
    if importlib.util.find_spec("playwright") is None:
        return False
    candidates = [os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "", *BROWSER_DIRS]
    for folder in candidates:
        root = Path(os.path.expanduser(folder)) if folder else None
        if root and root.is_dir() and any(p.name.startswith(("chromium", "chromium_headless_shell")) for p in root.iterdir()):
            return True
    return False


def bangla_ready() -> bool:
    return bangla_font_available()


def render_frames(make_page: Callable[[float], str], times: list[float], width: int, height: int, out_dir: Path,
                  deadline_seconds: float = DEFAULT_DEADLINE_SECONDS) -> int:
    """Write ``frame-00001.jpg`` ... for each time in ``times`` into ``out_dir``. Returns the number of frames."""
    if not times or len(times) > MAX_FRAMES:
        raise ProviderRejected("The scene is too long to draw.", f"frame count {len(times)}", code="provider_rejected")
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ProviderRejected(SETUP_MESSAGE, "playwright not installed", code="provider_setup") from None
    started = time.monotonic()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=["--disable-gpu", "--no-first-run"])
            try:
                context = browser.new_context(viewport={"width": width, "height": height}, java_script_enabled=False,
                                              device_scale_factor=1)
                page = context.new_page()
                page.route("**/*", lambda route: route.abort())          # nothing may be fetched
                for index, moment in enumerate(times, 1):
                    if time.monotonic() - started > deadline_seconds:
                        raise Timeout("Drawing the scene took too long and was stopped. Please try again.",
                                      "html scene deadline")
                    page.set_content(make_page(moment), wait_until="load", timeout=30000)
                    page.screenshot(path=str(Path(out_dir) / f"frame-{index:05d}.jpg"), type="jpeg", quality=90,
                                    clip={"x": 0, "y": 0, "width": width, "height": height}, timeout=30000)
                return len(times)
            finally:
                browser.close()
    except PlaywrightError as exc:
        text = str(exc).lower()
        if "executable doesn't exist" in text or "playwright install" in text:
            raise ProviderRejected(SETUP_MESSAGE, "chromium not installed", code="provider_setup") from None
        raise ProviderUnavailable("The scene could not be drawn just now. Try again.", type(exc).__name__) from None
