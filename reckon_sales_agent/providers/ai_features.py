"""Which Claude model each AI feature uses. Pure: no Frappe, no network.

Every feature has a built-in recommendation (``RECOMMENDED``, from the live test in ``docs/ai-live-test/results.md``) but the
recommendation is only advice. What runs is, in this order:

1. the Company's own row for the feature (only when the vendor lets Companies override the AI: ``allow_company_ai_override``);
2. the platform row for the feature (Sales Agent Platform Settings > Claude AI > "Model per feature");
3. the platform default model and effort (``ai_model`` and ``ai_effort``), which is also what a feature without a row uses.

So a site that sets nothing behaves exactly as before. A feature row only applies to Anthropic (Claude); an OpenAI or local
model keeps its one model. The Company is always the one the server resolved, never one sent by the browser.
"""

from __future__ import annotations

EFFORTS = ("low", "medium", "high")

# key -> (label shown in Settings, where it is used, recommended model, recommended effort)
FEATURES: dict[str, tuple[str, str, str, str]] = {
    "classify": ("Classify and sort", "Reply classification, prospect triage, listing extraction", "claude-haiku-5-5", "low"),
    "summarize": ("Short summaries", "CRM summary, call summary, campaign insight, phone assistant", "claude-haiku-5-5", "low"),
    "qualify": ("Lead qualification", "AI assessment of a prospect's fit", "claude-sonnet-5-5", "medium"),
    "outreach": ("Writing and drafting", "Sequences, templates, social posts, replies, proposals, content studio", "claude-sonnet-5-5", "medium"),
    "research": ("Research and planning", "Market research, competitors, discovery plan, onboarding, channel guide", "claude-sonnet-5-5", "medium"),
    "support_answer": ("Support assistant answers", "Customer answers, suggested replies, conversation summaries, data skills", "claude-sonnet-5-5", "low"),
    "support_search": ("Support assistant search", "Widening and re-ranking the help-article search", "claude-haiku-5-5", "low"),
    "media": ("Media Studio planning", "Image prompts, carousel plans, quality notes", "claude-sonnet-5-5", "medium"),
    "video": ("Video storyboard", "Scene plan and voice-over script", "claude-sonnet-5-5", "medium"),
}
FEATURE_KEYS = tuple(FEATURES)
RECOMMENDED = {key: {"model": row[2], "effort": row[3]} for key, row in FEATURES.items()}


def _row_for(rows, feature: str) -> tuple[str, str]:
    """(model, effort) from the first row of ``rows`` (dicts or Frappe child rows) for ``feature``; blanks when none."""
    for row in rows or []:
        get = row.get if hasattr(row, "get") else (lambda k, d=None, r=row: getattr(r, k, d))
        if str(get("feature") or "").strip() == feature:
            return str(get("model") or "").strip(), str(get("effort") or "").strip()
    return "", ""


def resolve(feature: str | None, platform_rows, company_rows, default_model: str, default_effort: str,
            company_may_override: bool, company_override_active: bool = False) -> tuple[str, str]:
    """The (model, effort) for one feature. Unknown or missing feature: the defaults.

    ``company_override_active`` is true when the Company already replaced the AI provider (then its single model rules and no
    feature row is applied: the Company chose one model for everything).
    """
    effort = default_effort if default_effort in EFFORTS else "medium"
    if not feature or feature not in FEATURES or company_override_active:
        return default_model, effort
    model, row_effort = _row_for(platform_rows, feature)
    if company_may_override:
        c_model, c_effort = _row_for(company_rows, feature)
        model, row_effort = c_model or model, c_effort or row_effort
    return model or default_model, row_effort if row_effort in EFFORTS else effort
