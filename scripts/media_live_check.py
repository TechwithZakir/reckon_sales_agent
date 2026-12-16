"""One-off real-service check for the Content Agent media providers. NOT run by CI; costs real money.

Usage (keys come from the environment only, never from arguments or files):
  set OPENAI_API_KEY=...   then   python scripts/media_live_check.py image [flare|sunburst] --yes
  set GOOGLE_AI_API_KEY=... then  python scripts/media_live_check.py video --yes      (3 s, 360p, 9:16)
Without --yes it only prints what it would do and the planned cost. Writes the result to the current folder as
live_check_<kind>.<ext> for you to look at, then delete: it is a test file, never customer media. The key is never printed.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PROMPT_IMAGE = "A plain blue square with the word TEST in white, flat design."
PROMPT_VIDEO = "A calm 3 second shot of a blue sky with slow moving white clouds."


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("image", "video"):
        print(__doc__)
        return 2
    kind, go = argv[0], "--yes" in argv
    if kind == "image":
        from reckon_sales_agent.providers.media.image_openai import OpenAIImageProvider
        model = "gpt-image-2.6-sunburst" if "sunburst" in argv else "gpt-image-2.6-flare"
        key, price = os.environ.get("OPENAI_API_KEY", ""), 0.15 if "sunburst" in argv else 0.05
        print(f"Would make one 1:1 picture with {model}; planned cost about ${price:.2f}.")
        if not go or not key:
            print("Not run: add --yes and set OPENAI_API_KEY." if not key or not go else "")
            return 0
        res = OpenAIImageProvider(api_key=key, model=model, price_per_image=price).generate(PROMPT_IMAGE, "1:1", [])
        data = res.data
        open("live_check_image.png", "wb").write(data)
        print(f"Saved live_check_image.png ({len(data)} bytes). Usage: {res.usage}")
        return 0
    from reckon_sales_agent.providers.video_google import GoogleVideoProvider
    key = os.environ.get("GOOGLE_AI_API_KEY", "")
    prov = GoogleVideoProvider(api_key=key)
    print(f"Would make one 3 s 9:16 clip at 360p; planned cost about ${prov.estimate_cost(3, '9:16', 'economy'):.2f}.")
    if not go or not key:
        print("Not run: add --yes and set GOOGLE_AI_API_KEY.")
        return 0
    clip, meta = prov.generate_scene(PROMPT_VIDEO, 3, "9:16", [])
    open("live_check_video.mp4", "wb").write(clip)
    print(f"Saved live_check_video.mp4 ({len(clip)} bytes). Meta keys: {sorted(meta)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
