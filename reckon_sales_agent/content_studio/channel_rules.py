"""The one table of per-channel rules (length, hashtags, links, media, how a post goes out). Pure: no Frappe.

Used by the caption writer, the live preview in the composer and the checks before approval, so the three never
disagree. Numbers are the platforms' published limits plus a "recommended" figure for good practice; a hard limit
blocks a post, a recommendation only warns. ``publish_mode`` says whether the system sends the post through the
platform's official API (``auto``) or prepares it for a person to post by hand (``manual``).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from reckon_sales_agent.content_studio.workflow import ContentError

CHANNELS = ("facebook", "instagram", "linkedin", "x", "whatsapp_status", "tiktok", "youtube_shorts", "email_newsletter",
            "blog")
MEDIA_KINDS = ("image", "carousel", "video")
HASHTAG = re.compile(r"#[\wঀ-৿]+")
LANGUAGES = ("English", "Bangla")
HARD_TEXT_CAP = 100_000


@dataclass(frozen=True)
class ChannelRule:
    channel: str
    label: str
    publish_mode: str                      # "auto" or "manual"
    max_chars: int                         # hard limit of the text that is sent
    see_more_at: int                       # where the feed cuts the text ("see more"); 0 = never cut
    recommended_chars: int
    max_hashtags: int                      # hard limit
    recommended_hashtags: int
    hashtag_placement: str = "end"         # "end" or "inline"
    has_title: bool = False
    title_max: int = 0
    title_required: bool = False
    has_summary: bool = False
    summary_max: int = 0
    supports_link: bool = True
    link_mode: str = "link_card"           # "in_text", "link_card", "bio" or "none"
    requires_media: bool = False
    media_kinds: tuple[str, ...] = MEDIA_KINDS
    max_media: int = 1
    line_breaks: bool = True
    account_platform: str = ""             # Sales Social Account platform for ``auto`` channels
    notes: str = ""
    extra: dict = field(default_factory=dict)

    def public(self) -> dict:
        out = asdict(self)
        out.pop("extra", None)
        out.pop("account_platform", None)
        out["media_kinds"] = list(self.media_kinds)
        return out


RULES: dict[str, ChannelRule] = {r.channel: r for r in (
    ChannelRule("facebook", "Facebook", "auto", 63000, 477, 500, 30, 3, supports_link=True, link_mode="link_card",
                max_media=10, account_platform="Facebook Page",
                notes="Short posts with one clear picture do best. Links show as a card under the text."),
    ChannelRule("instagram", "Instagram", "manual", 2200, 125, 600, 30, 8, supports_link=False, link_mode="bio",
                requires_media=True, max_media=10, account_platform="Instagram",
                notes="Needs a picture or video. Links in the text are not clickable; use the link in your bio. "
                      "Instagram is posted by hand so your pictures stay in your Google Drive."),
    ChannelRule("linkedin", "LinkedIn", "auto", 3000, 210, 1300, 30, 5, link_mode="link_card", max_media=9,
                account_platform="LinkedIn",
                notes="Professional tone. The first two lines show before \"see more\"."),
    ChannelRule("x", "X", "manual", 280, 0, 250, 10, 2, link_mode="in_text", max_media=4,
                notes="280 characters. A link counts as 23 characters."),
    ChannelRule("whatsapp_status", "WhatsApp Status", "manual", 700, 0, 300, 5, 0, supports_link=False, link_mode="none",
                max_media=1, notes="Posted by hand from the business phone. Links are not clickable."),
    ChannelRule("tiktok", "TikTok", "manual", 2200, 100, 300, 10, 5, supports_link=False, link_mode="none",
                requires_media=True, media_kinds=("video",), max_media=1,
                notes="Needs a video. Posted by hand until TikTok approves publishing for this app."),
    ChannelRule("youtube_shorts", "YouTube Shorts", "manual", 5000, 100, 1000, 15, 3, has_title=True, title_max=100,
                title_required=True, supports_link=True, link_mode="in_text", requires_media=True,
                media_kinds=("video",), max_media=1,
                notes="Needs a short vertical video and a title of up to 100 characters."),
    ChannelRule("email_newsletter", "Email newsletter", "manual", 50000, 0, 4000, 0, 0, has_title=True, title_max=150,
                title_required=True, has_summary=True, summary_max=300, link_mode="in_text", max_media=5,
                notes="Title is the subject line, summary is the preview text. Sent by hand from your email tool."),
    ChannelRule("blog", "Blog", "manual", HARD_TEXT_CAP, 0, 8000, 0, 0, has_title=True, title_max=120,
                title_required=True, has_summary=True, summary_max=300, link_mode="in_text", max_media=10,
                notes="Title, short summary and the article text. Published by hand on your website."),
)}


@dataclass(frozen=True)
class Issue:
    severity: str      # "block" stops submitting for approval, "warn" is advice
    code: str
    message: str

    def as_dict(self) -> dict:
        return {"severity": self.severity, "code": self.code, "message": self.message}


def rule(channel: str) -> ChannelRule:
    found = RULES.get((channel or "").strip().lower())
    if found is None:
        raise ContentError("Choose where to post from the list.", "content_invalid_channel", f"channel {channel!r}")
    return found


def public_rules() -> list[dict]:
    return [RULES[c].public() for c in CHANNELS]


def clean_hashtags(value) -> list[str]:
    """Hashtags as ``#word`` in the order given, no repeats (case-insensitive). Accepts a list or free text."""
    items = value if isinstance(value, (list, tuple)) else re.split(r"[\s,]+", str(value or ""))
    tags: list[str] = []
    seen: set[str] = set()
    for item in items:
        word = re.sub(r"[^\wঀ-৿]", "", str(item).lstrip("#"))
        if word and word.lower() not in seen:
            seen.add(word.lower())
            tags.append("#" + word)
    return tags[:60]


def compose(caption: str, hashtags) -> str:
    """The text that is sent: the caption, then the hashtags that are not already in it."""
    text = (caption or "").strip()
    present = {t.lower() for t in HASHTAG.findall(text)}
    extra = [t for t in clean_hashtags(hashtags) if t.lower() not in present]
    return f"{text}\n\n{' '.join(extra)}".strip() if extra else text


def effective_length(rule_: ChannelRule, text: str, link: str = "") -> int:
    """Characters the platform counts. On X every link counts 23."""
    length = len(text)
    if rule_.channel == "x" and link:
        length += 24
    return length


def publish_route(channel: str, media_kinds: list[str]) -> str:
    """``media_publication`` (one picture through the publishing service), ``text_post`` (text only through the social
    post path) or ``manual`` (a person posts it by hand)."""
    r = rule(channel)
    if r.publish_mode != "auto":
        return "manual"
    if not media_kinds:
        return "text_post"
    if len(media_kinds) == 1 and media_kinds[0] == "image":
        return "media_publication"
    return "manual"


def check_variant(channel: str, *, caption: str = "", hashtags=(), link: str = "", title: str = "", summary: str = "",
                  media_kinds: list[str] | None = None) -> list[Issue]:
    """Problems with one channel's draft. Plain words; a ``block`` must be fixed before approval."""
    r = rule(channel)
    media_kinds = list(media_kinds or [])
    issues: list[Issue] = []
    caption = (caption or "").strip()
    tags = clean_hashtags(hashtags)
    text = compose(caption, tags)
    name = r.label
    if not caption:
        issues.append(Issue("block", "caption_empty", f"Write the {name} text."))
    if r.has_title and r.title_required and not (title or "").strip():
        issues.append(Issue("block", "title_empty", f"{name} needs a title."))
    if r.has_title and len((title or "").strip()) > r.title_max:
        issues.append(Issue("block", "title_too_long", f"The {name} title can be up to {r.title_max:,} characters."))
    if r.has_summary and len((summary or "").strip()) > r.summary_max:
        issues.append(Issue("block", "summary_too_long", f"The {name} summary can be up to {r.summary_max:,} characters."))
    length = effective_length(r, text, link)
    if length > r.max_chars:
        issues.append(Issue("block", "too_long",
                            f"{name} posts can have up to {r.max_chars:,} characters. This one has {length:,}."))
    elif r.recommended_chars and length > r.recommended_chars:
        issues.append(Issue("warn", "long", f"A shorter {name} post usually gets read more. Aim for about "
                                            f"{r.recommended_chars:,} characters."))
    if r.see_more_at and length > r.see_more_at:
        issues.append(Issue("warn", "see_more", f"{name} cuts the text after about {r.see_more_at} characters. "
                                                "Put the main point first."))
    if r.max_hashtags == 0 and tags:
        issues.append(Issue("warn", "hashtags_unused", f"{name} does not use hashtags; they will be left out."))
    elif len(tags) > r.max_hashtags:
        issues.append(Issue("block", "too_many_hashtags", f"{name} allows up to {r.max_hashtags} hashtags."))
    elif r.recommended_hashtags and len(tags) > r.recommended_hashtags:
        issues.append(Issue("warn", "many_hashtags", f"Fewer hashtags work better on {name}. Try {r.recommended_hashtags} or less."))
    if link and (not r.supports_link or r.link_mode in ("none", "bio")):
        issues.append(Issue("warn", "link_not_clickable", f"A link in a {name} post is not clickable."
                            + (" Use the link in your bio." if r.link_mode == "bio" else "")))
    if r.requires_media and not media_kinds:
        issues.append(Issue("block", "media_required", f"{name} needs " + ("a video." if r.media_kinds == ("video",)
                                                                           else "a picture or a video.")))
    for kind in media_kinds:
        if kind not in r.media_kinds:
            issues.append(Issue("block", "media_kind", f"{name} cannot take a {kind} here."))
            break
    if len(media_kinds) > r.max_media:
        issues.append(Issue("block", "too_many_media", f"{name} takes up to {r.max_media} "
                            + ("file." if r.max_media == 1 else "files.")))
    if r.publish_mode == "auto" and media_kinds and publish_route(channel, media_kinds) == "manual":
        issues.append(Issue("warn", "post_by_hand", f"{name} posts one picture automatically. This one will be "
                                                   "prepared for you to post by hand."))
    if r.publish_mode == "manual":
        issues.append(Issue("info", "manual_channel", f"{name} posts are prepared here and posted by hand."))
    return issues
