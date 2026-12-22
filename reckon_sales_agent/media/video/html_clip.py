"""One animated-slide scene to MP4 bytes: draw the frames, encode them, always remove the scratch folder (pure core).

The drawing and the encoding are passed in (``render``, ``encode``), so unit tests use fakes and the Frappe wiring passes
the Chromium drawer and the isolated FFmpeg step. Nothing here is kept: the frame folder is released in ``finally``.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.media.video import html_scenes as hs

Render = Callable[[Callable[[float], str], list[float], int, int, Path], int]
Encode = Callable[[Path, int, float], bytes]


def make_html_clip(prompt: str, seconds: float, aspect_ratio: str, *, render: Render, encode: Encode, workspaces,
                   fps: int = hs.FPS) -> bytes:
    if aspect_ratio not in hs.SHAPES:
        raise ValidationFailed("That video shape is not supported.", f"html shape {aspect_ratio!r}")
    width, height = hs.SHAPES[aspect_ratio]
    count = hs.frame_count(seconds, fps)
    spec = hs.prompt_to_spec(prompt)
    palette = hs.palette_for(spec.colours)
    times = [min(i / fps, seconds) for i in range(count)]
    job = f"htmlscene-{os.urandom(6).hex()}"
    folder = workspaces.allocate(job)
    try:
        def page(moment: float) -> str:
            html = hs.build_scene_html(spec, palette, width, height, seconds, moment)
            hs.check_page(html)
            return html

        render(page, times, width, height, Path(folder))
        return encode(Path(folder), fps, seconds)
    finally:
        workspaces.release(job)
