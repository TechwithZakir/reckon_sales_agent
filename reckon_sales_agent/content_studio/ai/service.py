"""The content AI skills behind one small service (pure: the model, the meter and the clock are passed in).

Every model call goes through ``SkillRunner`` (``media/llm_skills.py``): the skill's prompt with all free text as quoted
data, JSON validated twice, one retry. Before each call the Company's AI quota is reserved through ``meter.reserve``;
when it is used up the caller gets ``AiLimitReached`` (plain words), never a silent downgrade. Whatever the model
returns, ``rules.py`` checks it again, so a wrong or hostile answer is flagged or dropped, never published: every
result is a draft for a person to approve.

Ports (``content_studio/ports.py`` belongs to SC1 and was not there when this was written): the classes below use the
method names proposed in ``docs/content-agent/ai.md`` so a one-line adapter can satisfy the final Protocols.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field

from reckon_sales_agent.content_studio import metrics as metrics_mod
from reckon_sales_agent.content_studio.ai import seasons
from reckon_sales_agent.content_studio.ai.rules import norm, rule_findings
from reckon_sales_agent.content_studio.ai.text import clean_tag
from reckon_sales_agent.content_studio.ai.types import (
    CHANNELS,
    LANGUAGES,
    RULES,
    AiLimitReached,
    AiUnavailable,
    BadRequest,
    Context,
    Finding,
    HashtagSuggestion,
    Idea,
    PlannedPost,
    ReplySuggestion,
    ToneReport,
    VariantDraft,
    WeeklyPlan,
)
from reckon_sales_agent.media.llm_skills import (
    BANGLA,
    NOTE_OFF,
    NOTE_QUOTA,
    SECRET_LIKE,
    SkillRunner,
)
from reckon_sales_agent.media.skills import SkillRegistry

MAX_SOURCE = 20000
MAX_BRIEF = 1500
MAX_COUNT = 12
UNTRUSTED = frozenset({"brief", "topic", "source_text", "draft", "comment", "post_caption", "saved_ideas", "campaigns",
                       "company_summary", "brand_summary", "approved_facts", "banned_claims", "hashtag_sets",
                       "brand_tags", "best_past_tags"})
_DAY_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def defang(text) -> str:
    """Take the data-block markers out of free text, so pasted text cannot close its own quote and write instructions."""
    return str(text).replace("DATA>>>", "DATA ›››").replace("<<<DATA", "‹‹‹DATA")


def content_registry() -> SkillRegistry:
    return SkillRegistry(group="content")


# --------------------------------------------------------------------------- validated model answers

class _Out(BaseModel):
    model_config = {"extra": "ignore"}


class IdeaOut(_Out):
    title: str = Field(min_length=2, max_length=120)
    angle: str = Field(min_length=2, max_length=400)
    why_now: str = Field(min_length=2, max_length=300)
    theme: str = Field(default="", max_length=60)
    suggested_channels: list[str] = Field(min_length=1, max_length=9)
    suggested_format: str
    effort: str


class IdeasOut(_Out):
    ideas: list[IdeaOut] = Field(min_length=1, max_length=MAX_COUNT)


class CaptionOut(_Out):
    caption: str = Field(min_length=1, max_length=20000)
    hashtags: list[str] = Field(default_factory=list, max_length=15)
    title: str = Field(default="", max_length=150)
    summary: str = Field(default="", max_length=400)


class HashtagsOut(_Out):
    hashtags: list[str] = Field(max_length=15)


class RepostOut(CaptionOut):
    channel: str


class RepurposeOut(_Out):
    posts: list[RepostOut] = Field(min_length=1, max_length=9)


class IssueOut(_Out):
    message: str = Field(max_length=240)
    fix: str = Field(max_length=240)
    kind: str = "tone"


class ToneOut(_Out):
    tone_ok: bool
    issues: list[IssueOut] = Field(max_length=10)


class WeekVariantOut(CaptionOut):
    channel: str


class WeekPostOut(_Out):
    day: int = Field(ge=0, le=6)
    time: str
    title: str = Field(min_length=1, max_length=120)
    theme: str = Field(default="", max_length=60)
    suggested_format: str = "image"
    idea: str = Field(default="", max_length=300)
    variants: list[WeekVariantOut] = Field(min_length=1, max_length=9)


class WeekOut(_Out):
    week: list[WeekPostOut] = Field(min_length=1, max_length=14)


class ReplyOut(_Out):
    text: str = Field(min_length=1, max_length=600)
    tone: str = ""


class RepliesOut(_Out):
    replies: list[ReplyOut] = Field(min_length=1, max_length=3)


# --------------------------------------------------------------------------- helpers

def clean_tags(tags, channel: str | None = None, limit: int | None = None) -> tuple[str, ...]:
    """Tags without # or spaces, unique, in order, capped for the channel."""
    seen: list[str] = []
    for tag in tags or []:
        word = clean_tag(tag)
        if word and word.lower() not in (s.lower() for s in seen):
            seen.append(word)
    cap = limit if limit is not None else (RULES[channel].recommended_hashtags if channel in RULES else 15)
    return tuple("#" + t for t in seen[:cap])


def facts_text(ctx: Context) -> str:
    return "\n".join(f"- {f.title}: {f.text}"[:600] for f in ctx.facts[:40]) or "(no approved facts yet)"


def check_language(language: str, text: str) -> None:
    """The words must be in the asked language: Bangla needs Bangla letters, English must not carry any."""
    if language == "Bangla" and not BANGLA.search(text):
        raise ValueError("the words are not in Bangla")
    if language == "English" and BANGLA.search(text):
        raise ValueError("the words are not in English")


def need_channels(channels) -> tuple[str, ...]:
    if isinstance(channels, str):
        channels = [c for c in re.split(r"[,\s]+", channels) if c]
    out = tuple(dict.fromkeys(str(c).strip().lower() for c in (channels or [])))
    if not out:
        raise BadRequest("Choose at least one channel.")
    if any(c not in CHANNELS for c in out):
        raise BadRequest("Choose channels from the list.")
    return out


def need_language(language: str | None) -> str:
    value = (language or "English").strip().title()
    if value not in LANGUAGES:
        raise BadRequest("Choose English or Bangla.")
    return value


def need_text(value, what: str, maximum: int, minimum: int = 3) -> str:
    text = " ".join(str(value or "").split()) if maximum <= MAX_BRIEF else str(value or "").strip()
    if len(text) < minimum:
        raise BadRequest(f"Write a few words for {what}.")
    if len(text) > maximum:
        raise BadRequest(f"Keep {what} under {maximum:,} characters.")
    return text


class ContentAI:
    """Implements the IdeaGenerator, VariantWriter, ToneChecker and reply/plan skills for one call's Company.

    ``llm`` is anything with ``complete_json`` (the real provider from ``providers.factory.get_llm`` or a fake); ``meter``
    has ``reserve() -> bool`` and ``record(...)`` (see ``LlmMeter``). ``today`` is a function returning the Dhaka date.
    """

    def __init__(self, llm, meter, registry: SkillRegistry | None = None, today=None):
        self.registry = registry or content_registry()
        self.runner = SkillRunner(self.registry, llm, meter)
        self.today = today or (lambda: datetime.now(metrics_mod.DHAKA).date())
        self.has_llm = llm is not None

    # ------------------------------------------------------------ the one place a model is called

    def _run(self, skill: str, values: dict, model: type[BaseModel], language: str, max_tokens: int, extra_check=None):
        values = {k: (defang(v) if k in UNTRUSTED else v) for k, v in values.items()}
        run = self.runner.run(skill, values, UNTRUSTED, model, language, max_tokens, extra_check)
        if run.data is not None:
            return run.data
        if run.note == NOTE_QUOTA:
            raise AiLimitReached()
        if run.note == NOTE_OFF:
            raise AiUnavailable("AI writing is not switched on for your company. Ask your administrator, or write by hand.")
        raise AiUnavailable("The AI did not give a usable answer. Try again in a moment, or write by hand.")

    # ------------------------------------------------------------ ideas

    def generate_ideas(self, ctx: Context, brief: str, count: int = 5, language: str | None = None) -> list[Idea]:
        language = need_language(language or ctx.language)
        brief = need_text(brief, "the idea request", MAX_BRIEF, 0) if brief else "Ideas for this week's posts."
        count = max(1, min(int(count or 5), MAX_COUNT))
        values = {"brief": brief, "language": language, "count": str(count), "company_summary": ctx.business_summary or ctx.company,
                  "brand_summary": ctx.brand_summary or "(none)", "approved_facts": facts_text(ctx),
                  "campaigns": "; ".join(ctx.campaigns) or "(none)",
                  "upcoming_dates": seasons.describe(seasons.upcoming(self.today(), 21))}

        def check(parsed: IdeasOut) -> None:
            if len(parsed.ideas) != count:
                raise ValueError(f"expected {count} ideas")
            for idea in parsed.ideas:
                check_language(language, f"{idea.title} {idea.angle}")
                if SECRET_LIKE.search(f"{idea.title}{idea.angle}{idea.why_now}"):
                    raise ValueError("looks like a secret")

        data = self._run("idea-generator", values, IdeasOut, language, 3000, check)
        ideas = []
        for item in data.ideas:
            text = f"{item.title} {item.angle}"
            if any(f.severity == "blocking" for f in rule_findings(text, "facebook", ctx)):
                continue                     # a competitor, a banned claim or an unbacked price: do not offer it
            channels = tuple(c for c in dict.fromkeys(item.suggested_channels) if c in CHANNELS) or ("facebook",)
            fmt = item.suggested_format if item.suggested_format in ("image", "carousel", "video", "text", "story", "article") else "image"
            effort = item.effort if item.effort in ("low", "medium", "high") else "medium"
            ideas.append(Idea(item.title, item.angle, item.why_now, channels, fmt, effort, item.theme))
        if not ideas:
            raise AiUnavailable("The AI ideas broke your brand or fact rules. Try again with a more specific request.")
        return ideas

    # ------------------------------------------------------------ captions

    def _limits(self, channel: str) -> str:
        rule = RULES[channel]
        text = f"aim for about {rule.recommended_chars} characters, never more than {rule.max_chars}"
        text += f"; up to {rule.recommended_hashtags} hashtags" if rule.recommended_hashtags else "; no hashtags"
        if rule.has_title:
            text += f"; title up to {rule.title_max} characters"
        if rule.has_summary:
            text += f"; summary up to {rule.summary_max} characters"
        return text

    def _draft(self, ctx: Context, channel: str, language: str, caption: str, tags, title: str = "", summary: str = "") -> VariantDraft:
        tags = clean_tags(tags, channel)
        rule = RULES[channel]
        title, summary = title.strip()[:rule.title_max] if rule.has_title else "", summary.strip()[:rule.summary_max] if rule.has_summary else ""
        findings = rule_findings(caption, channel, ctx, tags, title=title, summary=summary, language=language)
        return VariantDraft(channel, language, caption.strip(), tags, title, summary, tuple(findings))

    def write_variant(self, ctx: Context, channel: str, topic: str, language: str | None = None) -> VariantDraft:
        channel = need_channels([channel])[0]
        language = need_language(language or ctx.language)
        topic = need_text(topic, "what the post is about", MAX_BRIEF)
        values = {"channel": channel, "language": language, "topic": topic, "limits": self._limits(channel),
                  "brand_summary": ctx.brand_summary or "(none)", "approved_facts": facts_text(ctx),
                  "banned_claims": "; ".join(ctx.banned_claims) or "(none)", "hashtag_sets": ", ".join(ctx.hashtag_sets) or "(none)"}
        data = self._run("caption-writer", values, CaptionOut, language, 1800, lambda p: check_language(language, p.caption))
        return self._draft(ctx, channel, language, data.caption, data.hashtags, data.title, data.summary)

    def write_variants(self, ctx: Context, topic: str, channels, language: str | None = None) -> list[VariantDraft]:
        """One draft per channel, each written for that channel and checked on its own."""
        return [self.write_variant(ctx, c, topic, language) for c in need_channels(channels)]

    # ------------------------------------------------------------ hashtags

    def suggest_hashtags(self, ctx: Context, channel: str, topic: str, language: str | None = None, max_tags: int | None = None) -> HashtagSuggestion:
        channel = need_channels([channel])[0]
        language = need_language(language or ctx.language)
        topic = need_text(topic, "the post topic", MAX_BRIEF)
        cap = RULES[channel].recommended_hashtags
        if cap == 0:
            return HashtagSuggestion(channel, language, ())
        limit = max(1, min(int(max_tags or cap), cap))
        values = {"channel": channel, "language": language, "topic": topic, "max_tags": str(limit),
                  "brand_tags": ", ".join(ctx.hashtag_sets) or "(none)", "best_past_tags": ", ".join(ctx.top_hashtags) or "(none)"}
        data = self._run("hashtag-suggester", values, HashtagsOut, language, 600)
        banned = [n.casefold() for n in ctx.competitor_names if n.strip()]
        tags = [t for t in clean_tags(data.hashtags, channel, 15) if not any(b in norm(t).casefold() for b in banned)]
        return HashtagSuggestion(channel, language, tuple(tags[:limit]))

    # ------------------------------------------------------------ repurpose

    def repurpose(self, ctx: Context, source_text: str, channels, language: str | None = None) -> list[VariantDraft]:
        channels = need_channels(channels)
        language = need_language(language or ctx.language)
        source = need_text(source_text, "the text to repurpose", MAX_SOURCE, 20)
        values = {"source_text": source, "channels": ", ".join(channels), "language": language,
                  "brand_summary": ctx.brand_summary or "(none)", "approved_facts": facts_text(ctx),
                  "banned_claims": "; ".join(ctx.banned_claims) or "(none)"}

        def check(parsed: RepurposeOut) -> None:
            if [p.channel for p in parsed.posts] != list(channels):
                raise ValueError("one post per channel, in order")
            for post in parsed.posts:
                check_language(language, post.caption)

        data = self._run("content-repurposer", values, RepurposeOut, language, 4000, check)
        return [self._draft(ctx, p.channel, language, p.caption, p.hashtags, p.title, p.summary) for p in data.posts]

    # ------------------------------------------------------------ tone and facts

    def check_tone(self, ctx: Context, channel: str, text: str, hashtags=(), language: str | None = None,
                   title: str = "", summary: str = "") -> ToneReport:
        """Rule findings always; the AI tone and claim check is added when AI is on and the quota allows it."""
        channel = need_channels([channel])[0]
        language = need_language(language or ctx.language)
        body = str(text or "")
        if len(body) > MAX_SOURCE:
            raise BadRequest(f"Keep the post under {MAX_SOURCE:,} characters.")
        findings = rule_findings(body, channel, ctx, tuple(hashtags or ()), title=title, summary=summary, language=language)
        note, tone_ok = "", True
        if (body.strip() or title.strip()) and self.has_llm:
            values = {"draft": "\n".join(p for p in (title, summary, body) if p)[:4000], "channel": channel, "language": language,
                      "brand_summary": ctx.brand_summary or "(none)", "approved_facts": facts_text(ctx)}
            try:
                data = self._run("tone-checker", values, ToneOut, language, 1200)
            except (AiLimitReached, AiUnavailable) as exc:
                note = "Checked by rules only. " + exc.message_for_user
            else:
                tone_ok = data.tone_ok
                known = {f.message for f in findings}
                for issue in data.issues:
                    message = " ".join(issue.message.split())[:240]
                    if SECRET_LIKE.search(message + issue.fix) or message in known:
                        continue
                    findings.append(Finding("warning", "ai_claim" if issue.kind == "claim" else "ai_tone", message,
                                            " ".join(issue.fix.split())[:240]))
        elif body.strip() or title.strip():
            note = "Checked by rules only. AI is not switched on for your company."
        findings.sort(key=lambda f: f.severity != "blocking")
        return ToneReport(channel, tuple(findings), tone_ok, note)

    # ------------------------------------------------------------ replies (draft only)

    def suggest_replies(self, ctx: Context, comment: str, post_caption: str = "", language: str | None = None) -> list[ReplySuggestion]:
        comment = need_text(comment, "the comment", 1500, 1)
        language = need_language(language or (ctx.language if not BANGLA.search(comment) else "Bangla"))
        if BANGLA.search(comment):
            language = "Bangla"
        values = {"comment": comment, "language": language, "post_caption": (post_caption or "(not given)")[:1500],
                  "brand_summary": ctx.brand_summary or "(none)", "approved_facts": facts_text(ctx)}
        data = self._run("reply-suggester", values, RepliesOut, language, 800, lambda p: check_language(language, " ".join(r.text for r in p.replies)))
        out = [ReplySuggestion(" ".join(r.text.split()), r.tone[:40]) for r in data.replies
               if not any(f.severity == "blocking" for f in rule_findings(r.text, "facebook", ctx))]
        if not out:
            raise AiUnavailable("The suggested replies broke your brand or fact rules. Try again, or reply by hand.")
        return out[:2]

    # ------------------------------------------------------------ weekly plan

    def weekly_plan(self, ctx: Context, start: str | date, channels, post_count: int = 10, language: str | None = None,
                    best_times_text: str = "", saved_ideas: tuple[str, ...] = ()) -> WeeklyPlan:
        monday = week_start(start, self.today())
        channels = need_channels(channels)
        language = need_language(language or ctx.language)
        count = max(1, min(int(post_count or 10), 14))
        values = {"week_start": monday.isoformat(), "language": language, "channels": ", ".join(channels), "post_count": str(count),
                  "company_summary": ctx.business_summary or ctx.company, "brand_summary": ctx.brand_summary or "(none)",
                  "approved_facts": facts_text(ctx), "campaigns": "; ".join(ctx.campaigns) or "(none)",
                  "upcoming_dates": seasons.describe(seasons.upcoming(monday, 6)), "best_times": best_times_text or "(use common sense)",
                  "saved_ideas": "; ".join(saved_ideas)[:1500] or "(none)"}

        def check(parsed: WeekOut) -> None:
            if len(parsed.week) != count:
                raise ValueError(f"expected {count} posts")
            for post in parsed.week:
                if not _DAY_TIME.match(post.time):
                    raise ValueError("time must be HH:MM")
                for v in post.variants:
                    if v.channel not in channels:
                        raise ValueError("a channel that was not asked for")
                    check_language(language, v.caption)

        data = self._run("weekly-planner", values, WeekOut, language, 7000, check)
        posts = []
        for item in sorted(data.week, key=lambda p: (p.day, p.time)):
            when = datetime.combine(monday + timedelta(days=item.day), datetime.strptime(item.time, "%H:%M").time())
            variants = tuple(self._draft(ctx, v.channel, language, v.caption, v.hashtags, v.title, v.summary) for v in item.variants)
            fmt = item.suggested_format if item.suggested_format in ("image", "carousel", "video", "text", "story", "article") else "image"
            posts.append(PlannedPost(item.title, item.theme, fmt, when.strftime("%Y-%m-%dT%H:%M:00"),
                                     tuple(dict.fromkeys(v.channel for v in variants)), variants, item.idea))
        return WeeklyPlan(monday.isoformat(), tuple(posts), "Every post is a draft. Nothing is scheduled or sent until a person approves it.")


def week_start(value, today: date) -> date:
    """The Monday of the week that holds ``value`` (an ISO date). Weeks that ended before this week are refused."""
    try:
        day = value if isinstance(value, date) else datetime.strptime(str(value or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        raise BadRequest("Choose the first day of the week.") from None
    monday = day - timedelta(days=day.weekday())
    if monday < today - timedelta(days=today.weekday()):
        raise BadRequest("Choose this week or a later week.")
    if monday > today + timedelta(days=120):
        raise BadRequest("Plan up to four months ahead.")
    return monday


class ListMetricsReader:
    """MetricsReader over a list (tests, and any caller that already has rows). Method names follow the proposal in ai.md."""

    def __init__(self, rows):
        self._rows = list(rows)

    def rows(self, since=None, until=None, channel=None):
        return metrics_mod.filter_rows(self._rows, since, until, channel)
