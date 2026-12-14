"""The only place where Content Variants meet the publishers. Pure: talks to ports, no Frappe.

There is no second publisher here. The bridge hands work to:

* ``media.publishing.service.PublishingService`` for a post with one approved picture (it re-checks the picture's
  approval, the account, the daily limit and its own fingerprint when the post goes out);
* the existing social post path (``agents/social_agent``, behind ``TextPostPort``) for a text-only post;
* a "post by hand" task (``ManualTaskPort``) for channels that have no official API route yet, and for Instagram.

The caller (``ContentService``) has already checked the item fingerprint against the approved one. The bridge validates
every variant first and, if one of them fails halfway, cancels what it just created, so a post never goes out half done.
"""

from __future__ import annotations

from reckon_sales_agent.content_studio import channel_rules as cr
from reckon_sales_agent.content_studio import workflow as wf
from reckon_sales_agent.content_studio.ports import Deps
from reckon_sales_agent.content_studio.workflow import ContentError
from reckon_sales_agent.contracts.errors import ApprovalRequired, SalesAgentError

STARTABLE = frozenset({"Approved", "Failed", "Draft", "Pending Approval"})   # variant statuses the bridge may start
LIVE = frozenset({"Scheduled", "Publishing"})


GENERIC_FAILURE = "The post could not be sent. Try again in a few minutes. If it fails again, ask your administrator."


def plain_failure(exc: BaseException) -> str:
    """The reason to show next to a post that did not go out. Only a message the app wrote itself (a validation or
    app error) is passed on, trimmed to plain text; anything else could hold a URL or token, so it becomes a generic line."""
    names = {c.__name__ for c in type(exc).__mro__}
    if not names & {"ValidationError", "SalesAgentError", "ContentError"}:
        return GENERIC_FAILURE
    text = " ".join(str(exc).replace("<", " ").replace(">", " ").split())[:300]
    return text if text and "http" not in text.lower() and "token" not in text.lower() else GENERIC_FAILURE


def variant_route(variant: dict) -> str:
    return cr.publish_route(variant["channel"], [m.get("kind") or "image" for m in variant.get("media") or []])


def variant_text(variant: dict) -> str:
    """The exact text that is sent (caption plus hashtags). Titles of blog and email drafts travel in the task text."""
    return cr.compose(variant.get("caption") or "", variant.get("hashtags") or [])


def _platform(channel: str) -> str:
    return cr.rule(channel).account_platform


class PublishBridge:
    def __init__(self, deps: Deps):
        self.d = deps

    # ------------------------------------------------------------------ checks before anything is created
    def preflight(self, company: str, variants: list[dict]) -> None:
        for v in variants:
            label = cr.rule(v["channel"]).label
            route = variant_route(v)
            issues = [i for i in cr.check_variant(
                v["channel"], caption=v.get("caption", ""), hashtags=v.get("hashtags") or [], link=v.get("link", ""),
                title=v.get("title", ""), summary=v.get("summary", ""),
                media_kinds=[m.get("kind") or "image" for m in v.get("media") or []]) if i.severity == "block"]
            if issues:
                raise ContentError(f"{label}: {issues[0].message}", "content_blocking_issues")
            for m in v.get("media") or []:
                rev = self.d.catalog.revision(company, m["asset"], int(m["revision"]))
                if rev is None:
                    raise ContentError(f"A picture in the {label} post cannot be found any more.", "content_media_not_found")
                if not rev.get("approved"):
                    raise ContentError(f"A picture in the {label} post is not approved. Approve it in Media Studio first.",
                                       "content_media_not_approved")
            if route != "manual" and not self.d.accounts.ok(company, v["channel"], v.get("account") or ""):
                raise ContentError(f"Choose a connected {label} account for this post.", "content_account_invalid")

    # ------------------------------------------------------------------ start (schedule or publish now)
    def start(self, company: str, user: str, item: dict, variants: list[dict], when: float | None) -> dict[str, dict]:
        """Create and start the publication of every variant that is not already out. ``when`` None means now.
        Returns ``{variant name: fields to store}``. On a failure the publications made in this call are cancelled."""
        todo = [v for v in variants if v["status"] in STARTABLE]
        self.preflight(company, todo)
        made: list[tuple[str, str]] = []
        out: dict[str, dict] = {}
        try:
            for v in todo:
                out[v["name"]] = self._start_one(company, user, item, v, when, made)
        except Exception:
            self._undo(company, user, made)
            raise
        return out

    def _start_one(self, company, user, item, v, when, made) -> dict:
        route, text, label = variant_route(v), variant_text(v), cr.rule(v["channel"]).label
        base = {"last_error": "", "external_id": "", "external_url": "", "scheduled_for": when or 0}
        if route == "manual":
            task = self.d.tasks.create(company, user, item["name"], item["title"], label,
                                       self._manual_text(v, text), when)
            made.append(("task", task))
            return {**base, "status": "Scheduled", "manual": 1, "publication": task, "publication_doctype": "ToDo"}
        if route == "text_post":
            post = self.d.text_posts.schedule(company, user, item["name"], v, text, when)
            made.append(("text", post))
            return {**base, "status": "Scheduled" if when else "Publishing", "manual": 0, "publication": post,
                    "publication_doctype": "Sales Social Post"}
        media = v["media"][0]
        try:
            view = self.d.media_publisher.create(company, user, media["asset"], int(media["revision"]),
                                                 _platform(v["channel"]), v.get("account") or "", text,
                                                 v.get("link") or "", v.get("alt_text") or "")
            if view.get("status") in ("published", "publishing"):
                raise ContentError(f"This exact {label} post is already published or being sent.", "content_in_flight")
            if view["name"] != v.get("publication") and view["name"] in self.d.repo.publication_refs(company, "Media Publication"):
                raise ContentError(f"This exact {label} post is already planned in another content item.", "content_in_flight")
            made.append(("media", view["name"]))
            view = (self.d.media_publisher.schedule(company, user, view["name"], when) if when
                    else self.d.media_publisher.publish_now(company, user, view["name"]))
        except ApprovalRequired:
            raise ContentError(f"A picture in the {label} post is not approved. Approve it in Media Studio first.",
                               "content_media_not_approved") from None
        return {**base, "status": wf.publication_to_variant_status(view.get("status")) if not when else "Scheduled",
                "manual": 0, "publication": view["name"], "publication_doctype": "Media Publication"}

    @staticmethod
    def _manual_text(v: dict, text: str) -> str:
        head = "\n".join(x for x in ((v.get("title") or "").strip(), (v.get("summary") or "").strip()) if x)
        link = (v.get("link") or "").strip()
        return "\n\n".join(x for x in (head, text, link if link and link not in text else "") if x)

    def _undo(self, company: str, user: str, made: list[tuple[str, str]]) -> None:
        for kind, ref in reversed(made):
            try:
                if kind == "media":
                    self.d.media_publisher.cancel(company, user, ref)
                elif kind == "text":
                    self.d.text_posts.cancel(company, ref)
                else:
                    self.d.tasks.close(company, ref)
            except SalesAgentError:
                pass                                              # best effort: the original error is the one to show

    # ------------------------------------------------------------------ move or stop what is already queued
    def reschedule(self, company: str, user: str, variants: list[dict], when: float) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for v in variants:
            if v["status"] == "Publishing":
                raise ContentError("This post is being sent right now. Try again in a minute.", "content_in_flight")
        for v in variants:
            if v["status"] not in ("Scheduled", "Approved") or not v.get("publication"):
                continue
            if v.get("manual"):
                self.d.tasks.move(company, v["publication"], when)
            elif v.get("publication_doctype") == "Sales Social Post":
                self.d.text_posts.reschedule(company, v["publication"], when)
            else:
                self.d.media_publisher.schedule(company, user, v["publication"], when)
            out[v["name"]] = {"scheduled_for": when, "status": "Scheduled"}
        return out

    def cancel(self, company: str, user: str, variants: list[dict]) -> None:
        """Stop every publication that has not gone out. Raises if one is being sent at this moment."""
        for v in variants:
            if v["status"] == "Publishing":
                raise ContentError("This post is being sent right now. Try again in a minute.", "content_in_flight")
        for v in variants:
            if v["status"] not in LIVE and v["status"] != "Failed" or not v.get("publication"):
                continue
            if v.get("manual"):
                self.d.tasks.close(company, v["publication"])
            elif v.get("publication_doctype") == "Sales Social Post":
                self.d.text_posts.cancel(company, v["publication"])
            elif v["status"] != "Failed":
                self.d.media_publisher.cancel(company, user, v["publication"])

    # ------------------------------------------------------------------ mirror the publishers' state
    def sync(self, company: str, user: str, variant: dict) -> dict:
        """Fields to store when the publisher's record moved on (published, failed, retried), else ``{}``."""
        ref = variant.get("publication")
        if not ref or variant.get("manual") or variant["status"] not in LIVE | {"Approved"}:
            return {}
        try:
            if variant.get("publication_doctype") == "Sales Social Post":
                state = self.d.text_posts.state(company, ref)
                status, error = wf.publication_to_variant_status(state.get("status")), state.get("error") or ""
                ext_id, ext_url = state.get("external_id") or "", state.get("external_url") or ""
            else:
                state = self.d.media_publisher.get(company, user, ref)
                status, error = wf.publication_to_variant_status(state.get("status")), state.get("error") or ""
                ext_id, ext_url = state.get("external_id") or "", state.get("external_url") or ""
        except SalesAgentError:
            return {}
        fields: dict = {}
        if status != variant["status"]:
            fields["status"] = status
        if error != (variant.get("last_error") or ""):
            fields["last_error"] = error[:300]
        if ext_id and ext_id != variant.get("external_id"):
            fields["external_id"] = ext_id
        if ext_url and ext_url != variant.get("external_url"):
            fields["external_url"] = ext_url
        return fields
