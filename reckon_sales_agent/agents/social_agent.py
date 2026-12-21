"""Social publishing: the Content agent writes, a person approves, the agent publishes through official APIs.

Publishing is "automatic within the approved scope" (see ``agents.policy``):
only an approved post whose content, media, accounts and schedule still
match the approval goes out, and only while the vendor has social
publishing switched on. A platform that cannot take a post through its API
(for example Instagram without an image) gets a task for a person instead.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import get_datetime, get_url, now_datetime

from reckon_sales_agent.agents.approvals import approval_current, fingerprint
from reckon_sales_agent.agents.content import check_step, knowledge_prompt
from reckon_sales_agent.agents.policy import ALLOW, decide
from reckon_sales_agent.agents.social import (
    SOCIAL_SCHEMA,
    SOCIAL_SYSTEM,
    SocialError,
    client_for,
    compose,
    post_payload,
    target_issues,
)
from reckon_sales_agent.constants import USAGE_AI
from reckon_sales_agent.providers.factory import get_llm
from reckon_sales_agent.providers.llm import LLMError, untrusted
from reckon_sales_agent.providers.social import health as social_health
from reckon_sales_agent.providers.social.errors import ChannelError, scrub_message
from reckon_sales_agent.providers.social.ports_bridge import (
    CHANNEL_SLUGS,
    to_comment_rows,
    to_metric_rows,
)
from reckon_sales_agent.usage import log_activity, platform_settings, remaining, reserve

POST = "Sales Social Post"
ACCOUNT = "Sales Social Account"


def _platform(target) -> str:
    return target.platform or frappe.db.get_value(ACCOUNT, target.social_account, "platform") or ""


def target_text(post, target) -> str:
    return compose(target.caption or post.content or "", post.hashtags)


def apply_check(post) -> None:
    """Content check for every target: claims, figures, offers (approved knowledge) and platform limits."""
    from reckon_sales_agent.agents.content_agent import _brand, approved_knowledge

    if not post.targets:
        post.content_status, post.content_issues = "Not checked", None
        return
    _voice, banned, _profile = _brand(post.company)
    knowledge = approved_knowledge(post.company, post.get("language"))
    knowledge_text = "\n".join(f"{k.title}\n{k.content}" for k in knowledge)
    pricing_text = "\n".join(k.content for k in knowledge if k.category in ("Pricing", "Offer"))
    issues = []
    for index, target in enumerate(post.targets, start=1):
        platform = _platform(target)
        text = target_text(post, target)
        issues += check_step({"step_no": index, "channel": platform, "subject_template": "", "body_template": text},
                             knowledge_text, pricing_text, banned)
        issues += target_issues(platform, text, bool(post.image))
    post.content_status = "Needs review" if issues else "Passed"
    post.content_issues = "\n".join(issues)[:5000] or None


def write_post(post) -> int:
    """Claude writes a caption per target platform, with hashtags and alt text, from approved knowledge."""
    from reckon_sales_agent.agents.content_agent import _brand, _segment, approved_knowledge

    if post.status not in ("Draft", "Pending Approval"):
        frappe.throw(_("Only drafts can be rewritten."))
    llm = get_llm(post.company, "outreach")
    if not llm:
        frappe.throw(_("Turn on AI in Sales Agent Settings to write with AI."))
    if remaining(post.company, USAGE_AI) <= 0:
        frappe.throw(_("Monthly AI limit reached."))
    if not post.targets:
        for account in frappe.get_all(ACCOUNT, filters={"company": post.company, "enabled": 1},
                                      fields=["name", "platform"]):
            post.append("targets", {"social_account": account.name, "platform": account.platform})
    platforms = sorted({_platform(t) for t in post.targets} - {""})
    if not platforms:
        frappe.throw(_("Add a social account first."))
    voice, banned, profile = _brand(post.company)
    knowledge = approved_knowledge(post.company, post.get("language"))
    reserve(post.company, USAGE_AI, 1, post)
    frappe.db.commit()
    segment = _segment(frappe._dict({"targeting_profile": post.targeting_profile, "discovery_campaign": None}))
    try:
        data = llm.complete_json(
            SOCIAL_SYSTEM + f" Brand voice: {voice}. Never use: {', '.join(banned) or 'n/a'}.",
            untrusted("seller", "\n".join(f"{k}: {v}" for k, v in profile.items() if v and k != "banned_phrases"))
            + "\n" + untrusted("audience", segment) + "\n"
            + untrusted("approved knowledge", knowledge_prompt(knowledge)) + "\n"
            + untrusted("topic", f"{post.title}\n{post.content or ''}") + "\n"
            + f"Language: {post.get('language') or 'English'}\nPlatforms: {', '.join(platforms)}",
            SOCIAL_SCHEMA, max_tokens=4000)
    except LLMError as exc:
        frappe.throw(str(exc))
    written = {p.get("platform"): p for p in data.get("posts") or [] if isinstance(p, dict)}
    count = 0
    for target in post.targets:
        draft = written.get(_platform(target))
        if draft and str(draft.get("caption") or "").strip():
            target.caption = compose(str(draft["caption"]).strip(), draft.get("hashtags") or [])[:3000]
            count += 1
    if not post.alt_text and data.get("alt_text"):
        post.alt_text = " ".join(str(data["alt_text"]).split())[:500]
    post.save()
    log_activity(post.company, "content_social_written", post, f"{count} platform captions", actor_type="agent",
                 agent="Social", policy_outcome="automatic (draft only)")
    return count


def submit(post) -> None:
    if post.status not in ("Draft", "Failed"):
        frappe.throw(_("Only drafts can be submitted."))
    if not post.targets:
        frappe.throw(_("Choose at least one account to publish to."))
    post.db_set("status", "Pending Approval")
    log_activity(post.company, "social_submitted", post, agent="Governance")


def approve(post, acknowledge_issues: bool = False) -> str:
    if post.status not in ("Pending Approval", "Draft"):
        frappe.throw(_("Submit the post for approval first."))
    if post.content_status == "Needs review" and not acknowledge_issues:
        frappe.throw(_("The content check found issues:") + "<br>" + "<br>".join(
            frappe.utils.escape_html(line) for line in (post.content_issues or "").splitlines()[:15]),
            title=_("Review the content first"))
    future = post.scheduled_at and get_datetime(post.scheduled_at) > now_datetime()
    status = "Scheduled" if future else "Approved"
    post.db_set({"status": status, "approved_by": frappe.session.user, "approved_on": now_datetime(),
                 "approval_fingerprint": fingerprint(post_payload(post))})
    log_activity(post.company, "social_approved", post, status, agent="Governance", policy_outcome="approved by a person")
    return status


def _image(post) -> tuple[str | None, bytes | None]:
    """Public URL (for Meta) and bytes (for LinkedIn's upload) of the post's image."""
    if not post.image:
        return None, None
    file_name = frappe.db.get_value("File", {"file_url": post.image}, "name")
    if not file_name:
        return None, None
    file = frappe.get_doc("File", file_name)
    if file.is_private:
        raise SocialError("The image is private; make the file public so the platform can fetch it.")
    return get_url(file.file_url), file.get_content()


def publish(post) -> str:
    """Publish an approved post to each target that is not yet published; returns the post's new status."""
    settings = platform_settings()
    decision = decide("publish_approved_content", {
        "approved": post.status in ("Approved", "Scheduled", "Partly Published", "Failed") and bool(post.approved_by),
        "approval_current": approval_current(post.approval_fingerprint, post_payload(post)),
    })
    if decision.outcome != ALLOW:
        frappe.throw(_(decision.reason))
    if not settings.get("social_enabled"):
        frappe.throw(_("Social publishing is switched off by the platform vendor."))
    try:
        image_url, image_bytes = _image(post)
    except SocialError as exc:
        frappe.throw(str(exc))
    for target in post.targets:
        if target.status == "Published":
            continue
        account = frappe.get_doc(ACCOUNT, target.social_account)
        platform = account.platform
        text = target_text(post, target)
        problems = target_issues(platform, text, bool(image_url))
        try:
            if not account.enabled:
                raise SocialError(f"{account.account_name} is disabled.")
            if problems and any("only publishes posts with an image" in p for p in problems):
                raise SocialError(problems[0], manual=True)
            client = client_for(platform, account.account_id,
                                account.get_password("access_token", raise_exception=False) or "",
                                meta_version=settings.get("meta_graph_version") or "v23.0",
                                linkedin_version=settings.get("linkedin_api_version") or "202509")
            frappe.db.commit()  # no open transaction while waiting on the platform
            result = client.publish(text, link=post.link_url, image_url=image_url, image_bytes=image_bytes,
                                    alt_text=post.alt_text, title=post.title)
            target.db_set({"status": "Published", "external_post_id": result["id"][:140], "post_url": result["url"],
                           "published_on": now_datetime(), "error": None})
        except SocialError as exc:
            reason = scrub_message(str(exc), account.get_password("access_token", raise_exception=False))
            target.db_set({"status": "Manual" if exc.manual else "Failed", "error": reason[:500]})
            if exc.manual:
                _manual_task(post, account, text, reason)
    states = [t.status for t in frappe.get_doc(POST, post.name).targets]
    status = ("Published" if all(s in ("Published", "Manual") for s in states) and "Published" in states
              else "Partly Published" if "Published" in states else "Failed")
    post.db_set({"status": status, "published_on": now_datetime() if "Published" in states else None})
    log_activity(post.company, "social_published", post, f"{status}: {states.count('Published')}/{len(states)}",
                 actor_type="agent", agent="Social", policy_outcome=decision.outcome)
    return status


def _manual_task(post, account, text: str, reason: str) -> None:
    """The platform's API cannot take this post: a person posts it by hand."""
    frappe.get_doc({
        "doctype": "ToDo",
        "description": f"Post manually on {account.platform} ({account.account_name}): {post.title}\n\n{reason}\n\n{text}",
        "allocated_to": post.owner,
        "reference_type": POST,
        "reference_name": post.name,
        "priority": "Medium",
    }).insert(ignore_permissions=True)


def publish_due_posts() -> None:
    """Hourly: publish scheduled posts whose time has come."""
    for name in frappe.get_all(POST, filters={"status": "Scheduled", "scheduled_at": ["<=", now_datetime()]},
                               pluck="name", limit=200):
        try:
            publish(frappe.get_doc(POST, name))
            frappe.db.commit()
        except Exception:
            frappe.db.rollback()
            frappe.db.set_value(POST, name, "status", "Failed")
            frappe.log_error(title="Sales Agent social publishing failed", reference_doctype=POST, reference_name=name)
            frappe.db.commit()


def _settings_versions() -> dict:
    settings = platform_settings()
    return {"meta_version": settings.get("meta_graph_version") or "v23.0",
            "linkedin_version": settings.get("linkedin_api_version") or "202509"}


def channel_adapter(account, transport=None, allow_publish: bool = False):
    """The typed adapter for a Sales Social Account (``providers/social``); never touches the database."""
    from reckon_sales_agent.providers.social.registry import adapter_for

    return adapter_for(account.platform, account.account_id, account.get_password("access_token", raise_exception=False) or "",
                       transport=transport, allow_publish=allow_publish, **_settings_versions())


def publish_flag(platform: str) -> bool:
    """Real publishing for X, TikTok and YouTube Shorts is off until the owner sets
    ``rsa_social_publish_<x|tiktok|youtube>`` in site config after the platform approved the app."""
    from reckon_sales_agent.providers.social.registry import slug_for

    return bool(frappe.conf.get(f"rsa_social_publish_{slug_for(platform)}"))


def publish_switches() -> dict:
    """For the Integrations page: is real posting switched on for X, TikTok and YouTube Shorts (site config only)."""
    from reckon_sales_agent.providers.social.registry import publish_switches as switches

    return switches(frappe.conf)


def account_for_variant(company: str, account: str, platform: str | None = None):
    """The Sales Social Account a variant chose. Never a default: a missing, disabled, other-Company or wrong-platform
    account stops the post, so a Company with several Pages can never post to the wrong one."""
    if not account or not frappe.db.exists(ACCOUNT, account):
        frappe.throw(_("Choose the account to post to."), frappe.PermissionError)
    doc = frappe.get_doc(ACCOUNT, account)
    if doc.company != company or not doc.enabled or (platform and doc.platform != platform):
        frappe.throw(_("That account is not available for this post."), frappe.PermissionError)
    return doc


def publish_with_adapter(company: str, account: str, text: str, platform: str | None = None, **kw) -> dict:
    """Publish through the typed adapter of exactly the chosen account (see ``account_for_variant``)."""
    doc = account_for_variant(company, account, platform)
    adapter = channel_adapter(doc, allow_publish=publish_flag(doc.platform))
    try:
        result = adapter.publish(text, **kw)
    except ChannelError as exc:
        raise SocialError(str(exc), manual=exc.manual) from None
    return {"id": result.id, "url": result.url, "account": doc.name}


def check_account(account) -> str:
    settings = platform_settings()
    try:
        client = client_for(account.platform, account.account_id,
                            account.get_password("access_token", raise_exception=False) or "",
                            meta_version=settings.get("meta_graph_version") or "v23.0",
                            linkedin_version=settings.get("linkedin_api_version") or "202509")
        name = client.check()
        _record_health(account, "", f"OK · {name}")
        return name
    except SocialError as exc:
        kind = getattr(exc, "kind", "") or ("review" if exc.manual else "rejected")
        message = scrub_message(str(exc), account.get_password("access_token", raise_exception=False))
        _record_health(account, kind, f"Failed · {message}", error=message)
        if kind in ("review", "paid", "permission") and account.platform in ("X", "TikTok", "YouTube Shorts"):
            return account.account_name or account.account_id       # a stub channel is not broken, it is waiting for approval
        frappe.throw(message)


def account_health(account) -> social_health.Health:
    from frappe.utils import getdate, nowdate

    meta = getdate(account.token_expires_on) if account.get("token_expires_on") else None
    from reckon_sales_agent.providers.social.registry import CHANNELS

    capability = getattr(CHANNELS.get(account.platform), "publish_capability", "manual")
    kind = (account.get("last_error_kind") or "") if account.get("last_error") else ""
    return social_health.assess(account.platform, meta, getdate(nowdate()), kind, capability)


def _record_health(account, kind: str, check_text: str, error: str | None = None) -> None:
    values = {"last_check": f"{check_text[:100]} · {now_datetime():%Y-%m-%d %H:%M}", "last_error": error}
    meta = frappe.get_meta(ACCOUNT)
    if meta.has_field("health_status"):                    # added by the lead when the DocType gains it
        from frappe.utils import getdate, nowdate

        expires = getdate(account.token_expires_on) if account.get("token_expires_on") else None
        health = social_health.assess(account.platform, expires, getdate(nowdate()), kind)
        values["health_status"] = health.status
        if meta.has_field("health_message"):
            values["health_message"] = health.message
    account.db_set(values)


# ------------------------------------------------------------------------ insights (the ChannelInsights port)

SLUGS = CHANNEL_SLUGS


def fetch_account_insights(account, post_ids, now: str | None = None, transport=None) -> list:
    """Normalised ``InsightRow`` list for posts of one account. A short-lived token is refreshed first.

    The caller stores the rows (Content Metric); this function only reads from the platform."""
    from reckon_sales_agent.agents.social_connect import (
        REFRESHABLE,
        SHORT_LIVED,
        refresh_account_token,
    )

    if account.platform in SHORT_LIVED and account.platform in REFRESHABLE and account.get("refresh_token"):
        refresh_account_token(account)
    try:
        return channel_adapter(account, transport).fetch_insights(list(post_ids), now)
    except ChannelError as exc:
        _record_health(account, exc.kind, f"Failed · {exc}", error=str(exc))
        raise


class SocialChannelInsights:
    """Implements ``content_studio.ports.ChannelInsights`` over the connected Sales Social Accounts.

    ``account`` is the Sales Social Account name; it must belong to ``company`` (checked here, on the server)."""

    def supports(self, channel: str) -> bool:
        return channel in SLUGS

    def _account(self, company: str, account: str):
        doc = frappe.get_doc(ACCOUNT, account) if frappe.db.exists(ACCOUNT, account) else None
        if not doc or doc.company != company or not doc.enabled:
            frappe.throw(_("That account was not found."), frappe.PermissionError)
        return doc

    def fetch_metrics(self, company: str, account: str, external_ids) -> list:
        doc = self._account(company, account)
        slug = next((k for k, v in SLUGS.items() if v == doc.platform), "")
        return to_metric_rows(fetch_account_insights(doc, external_ids), slug)

    def fetch_comments(self, company: str, account: str, external_id: str) -> list:
        doc = self._account(company, account)
        try:
            found = channel_adapter(doc).fetch_comments(external_id)
        except ChannelError as exc:
            frappe.throw(str(exc))
        return to_comment_rows(found)     # text is untrusted: callers wrap it with untrusted() before a model sees it


def register_ports() -> None:
    """Make the insights reader available to the content studio (called from the app's startup wiring)."""
    from reckon_sales_agent.content_studio.ports import register_port

    register_port("channel_insights", SocialChannelInsights())
