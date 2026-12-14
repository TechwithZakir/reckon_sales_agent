"""SC3's implementations of SC1's ports (``content_studio/ports.py``): IdeaGenerator, VariantWriter, ToneChecker and
MetricsReader. Register them with ``register()`` (the API module does it on import; the lead may also call it from the
site's start-up so background code finds them).

The Company comes from the request object, which SC1's server code builds from the session, never from the browser.
``VariantRequest.knowledge`` is ignored for backing claims on purpose: the only facts that can back a price, date or
claim are the Company's approved, unexpired, non-competitor Knowledge items, read here by ``build_context``.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from datetime import datetime, timezone

from reckon_sales_agent.content_studio import metrics as metrics_mod
from reckon_sales_agent.content_studio import ports
from reckon_sales_agent.content_studio.ai.types import Context

SEVERITY = {"blocking": "block", "warning": "warn"}


def _default_context(company: str, language: str) -> Context:
    from reckon_sales_agent.content_studio.ai.context import build_context

    return build_context(company, language)


def _default_ai(company: str):
    from reckon_sales_agent.content_studio.ai.context import build_ai

    return build_ai(company)


class _Base:
    def __init__(self, context_for: Callable[[str, str], Context] | None = None, ai_for: Callable | None = None):
        self.context_for = context_for or _default_context
        self.ai_for = ai_for or _default_ai


class AiIdeaGenerator(_Base):
    def generate(self, request: ports.IdeaRequest) -> list[ports.Idea]:
        ctx = self.context_for(request.company, request.language)
        if request.campaign:
            ctx = dataclasses.replace(ctx, campaigns=(request.campaign, *ctx.campaigns))
        brief = " ".join(p for p in (request.brief, request.seasonal_hint) if p)
        ideas = self.ai_for(request.company).generate_ideas(ctx, brief, request.count, request.language)
        return [ports.Idea(i.title, i.angle, i.why_now, i.theme, i.suggested_channels, i.suggested_format, i.effort, "ai")
                for i in ideas]


class AiVariantWriter(_Base):
    def write(self, request: ports.VariantRequest) -> list[ports.VariantDraft]:
        ctx = self.context_for(request.company, request.language)
        if request.brand_tone:
            ctx = dataclasses.replace(ctx, brand_summary=(ctx.brand_summary + "\nTone: " + request.brand_tone).strip())
        topic = " ".join(p for p in (request.brief, request.base_text) if p)
        drafts = self.ai_for(request.company).write_variants(ctx, topic, request.channels, request.language)
        return [ports.VariantDraft(channel=d.channel, caption=d.caption, hashtags=d.hashtags, title=d.title, summary=d.summary)
                for d in drafts]


class AiToneChecker(_Base):
    def check(self, request: ports.ToneRequest) -> ports.ToneResult:
        ctx = self.context_for(request.company, request.language)
        ai = self.ai_for(request.company)
        findings: list[ports.ToneFinding] = []
        for v in request.variants:
            report = ai.check_tone(ctx, v.channel, v.caption, v.hashtags, request.language, title=v.title, summary=v.summary)
            findings += [ports.ToneFinding(SEVERITY[f.severity], f.code, f.message, f.fix, v.channel) for f in report.findings]
        return ports.ToneResult(tuple(findings))


class ContentMetricsReader:
    """Reads Content Metric rows of one Company as port rows (times are UTC epoch seconds)."""

    def __init__(self, store_for: Callable[[str], metrics_mod.FrappeMetricStore] | None = None):
        self.store_for = store_for or metrics_mod.FrappeMetricStore

    def read(self, company: str, start: float, end: float, channel: str = "") -> list[ports.MetricRow]:
        since = datetime.fromtimestamp(start, timezone.utc).replace(tzinfo=None) if start else None
        until = datetime.fromtimestamp(end, timezone.utc).replace(tzinfo=None) if end else None
        rows = self.store_for(company).read(since=since, until=until, channel=channel or None)
        return [ports.MetricRow(variant=r.variant, channel=r.channel, captured_at=r.captured_at.replace(tzinfo=timezone.utc).timestamp(),
                                impressions=r.impressions, reach=r.reach, likes=r.likes, comments=r.comments, shares=r.shares,
                                clicks=r.clicks, saves=r.saves, video_views=r.video_views, source=r.source) for r in rows]


def register() -> None:
    """Plug the four implementations into SC1's port registry (safe to call twice)."""
    ports.register_port("idea_generator", AiIdeaGenerator())
    ports.register_port("variant_writer", AiVariantWriter())
    ports.register_port("tone_checker", AiToneChecker())
    ports.register_port("metrics_reader", ContentMetricsReader())
