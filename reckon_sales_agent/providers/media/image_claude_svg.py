"""Claude-made graphics: Claude draws the picture as an SVG, the server draws it to a PNG.

Claude has no image model, but it writes good flat graphics (banners, carousel slides, explainer cards) as SVG. This adapter
fits the same ``ImageProvider`` interface as the OpenAI and Gemini ones, so the job, the quality check, the budget and the
Google Drive save run unchanged. The model call itself is made by the media service (``bind_designer``) through the
Company's own AI, so the Company's AI quota, model setting, pause-on-billing-problem and usage rows all apply, and no key
is read here. No picture is ever sent to Claude, and no reference pictures are used.
"""

from __future__ import annotations

from collections.abc import Callable

from reckon_sales_agent.contracts.errors import ProviderRejected, ProviderUnavailable
from reckon_sales_agent.contracts.providers import CostEstimate
from reckon_sales_agent.media import runlog
from reckon_sales_agent.media.svg_safety import SvgRejected, has_bangla, sanitize_svg
from reckon_sales_agent.providers.media.base import ImageResult, ImageUsage, check_inputs
from reckon_sales_agent.providers.media.render_svg import SIZES, bangla_font_available, render_svg

PROVIDER = "anthropic"
MODEL = "claude-svg-designer"

Designer = Callable[[str, str, int, int], str]          # (prompt, aspect_ratio, width, height) -> svg text
Drawer = Callable[[str, int, int], bytes]               # (svg, width, height) -> png bytes


class ClaudeSvgImageProvider:
    provider = PROVIDER

    def __init__(self, model: str = MODEL, price_per_image: float = 0.05, render: Drawer | None = None,
                 designer: Designer | None = None, fonts_ok: Callable[[], bool] = bangla_font_available):
        self.model, self.price = model, price_per_image
        self._render, self._designer, self._fonts_ok = render or render_svg, designer, fonts_ok

    def __repr__(self) -> str:
        return f"ClaudeSvgImageProvider(model={self.model!r})"

    def bind_designer(self, designer: Designer) -> None:
        """The media service hands in the function that asks the Company's AI for the SVG (counted and paused as usual)."""
        self._designer = designer

    def _draw_clean(self, prompt: str, aspect_ratio: str, width: int, height: int) -> str:
        """Ask for the drawing and clean it. A drawing the safety clean-up refuses is asked for once more; the reason
        (a short fixed phrase, never the drawing) goes to the run log so the owner can see why."""
        for attempt in (1, 2):
            raw = self._designer(prompt, aspect_ratio, width, height)
            try:
                return sanitize_svg(raw, width, height)
            except SvgRejected as exc:
                again = attempt == 1
                runlog.note(runlog.KIND_RETRY if again else runlog.KIND_NOTICE, "The AI drawing was refused",
                            f"The safety clean-up did not accept the drawing ({str(exc)[:100]}). "
                            + ("Asking the AI to draw it once more." if again else "It was refused twice."),
                            runlog.INFO if again else runlog.FAILED, attempt=attempt)
                if not again:
                    raise ProviderUnavailable("The AI drawing could not be used. Try again.",
                                              f"svg rejected twice: {exc}") from None
        raise AssertionError("unreachable")

    def generate(self, prompt: str, aspect_ratio: str, reference_bytes: list[bytes]) -> ImageResult:
        check_inputs(prompt, aspect_ratio, reference_bytes)
        if self._designer is None:
            raise ProviderRejected("Drawing pictures with AI is not set up for this company. Ask your administrator.",
                                   "no designer bound", code="provider_auth")
        width, height = SIZES[aspect_ratio]
        svg = self._draw_clean(prompt, aspect_ratio, width, height)
        if has_bangla(svg) and not self._fonts_ok():
            raise ProviderRejected("Pictures with Bangla words need a Bangla font on the server. Ask your administrator.",
                                   "no Bangla font", code="provider_setup")
        png = self._render(svg, width, height)
        if not png.startswith(b"\x89PNG"):
            raise ProviderUnavailable("The picture could not be drawn just now. Try again.", "renderer returned no PNG")
        return ImageResult(png, "image/png", ImageUsage(images=1), self.provider, self.model)

    def estimate_cost(self, aspect_ratio: str, reference_count: int = 0) -> CostEstimate:
        return CostEstimate(amount=self.price, basis="1 AI-drawn graphic, flat planning price (AI text cost, no image model)")
