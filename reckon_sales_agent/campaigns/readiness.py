"""Should this person move to the CRM? (pure: no Frappe imports).

One score from 0 to 100 and one plain suggestion per prospect, from what they did with our campaigns plus how well
they fit. An opened message is a weak sign (mail apps load images in advance and scanners open messages), so opens
alone can never make someone ready. A click or a reply is a strong sign. Someone who must not be contacted is never
suggested.

    score = engagement (0 to 100) + 30% of the fit score, capped at 100
    engagement = opened 5 (10 when more than one) + clicked 30 (40 when more than one)
                 + answered 50 (65 when interested) - bounced 15
"""

from __future__ import annotations

from reckon_sales_agent.campaigns.replies import POSITIVE, classify_rules

READY, FOLLOW_UP, NOT_YET, IN_CRM, DO_NOT_CONTACT, SET_ASIDE = (
    "Ready for CRM", "Follow up", "Not yet", "Already in CRM", "Do not contact", "Set aside")
SUGGESTIONS = (READY, FOLLOW_UP, NOT_YET, IN_CRM, DO_NOT_CONTACT, SET_ASIDE)

READY_SCORE = 50
GOOD_FIT = 60
FIT_SHARE = 0.3

OPENS = frozenset({"opened", "read"})
ANSWERS = frozenset({"replied", "positive_reply", "meeting_requested", "call_interested", "call_callback"})
INTERESTED = frozenset({"positive_reply", "meeting_requested", "call_interested"})
STOPS = frozenset({"unsubscribed", "complained"})
NEGATIVE_CLASSES = frozenset({"not_interested", "wrong_person"})
NOISE_CLASSES = frozenset({"irrelevant", "out_of_office"})
NEGATIVE_EVENTS = frozenset({"call_not_interested", "call_wrong_number"})
# Messages that are a task for a person rather than something we sent them.
TASK_CHANNELS = frozenset({"Call Task", "LinkedIn Task"})
EVENT_TYPES = tuple(sorted(OPENS | ANSWERS | STOPS | NEGATIVE_EVENTS | {"clicked", "bounced"}))

REASONS = {
    DO_NOT_CONTACT: "Asked not to be contacted, or is on the do-not-contact list.",
    IN_CRM: "Already a CRM lead.",
    SET_ASIDE: "Rejected or merged into another record.",
    "not_interested": "Answered that they are not interested, or we reached the wrong person.",
    "interested": "Answered and showed interest.",
    "answered": "Answered or wrote to us.",
    "score": "Clicked a link and fits well.",
    "clicked": "Clicked a link.",
    "opened": "Opened a message and fits well. An open alone is a weak sign.",
    "quiet": "No click or reply yet.",
}


def campaign_stats(members: list[dict], messages: list[dict], events: list[dict], inbound: list[dict]) -> dict:
    """Counts for one prospect.

    ``members``: campaign, status, reply_classification. ``messages``: name, status, channel, sent_on.
    ``events``: event_type, message. ``inbound``: text, at (chat messages the person wrote to us).
    """
    sent = [m for m in messages if m.get("status") == "Sent" and (m.get("channel") or "") not in TASK_CHANNELS]
    by_kind: dict[str, set] = {}
    for index, event in enumerate(events):
        by_kind.setdefault(event.get("event_type") or "", set()).add(event.get("message") or f"#{index}")

    def messages_with(kinds) -> set:
        return set().union(*[by_kind.get(kind, set()) for kind in kinds])

    # What they wrote to us after our first message (or at any time, when nothing was sent): a reply can arrive in the
    # Inbox after a one-step campaign has finished, where it is not recorded against a campaign message.
    first_sent = min((str(m["sent_on"]) for m in sent if m.get("sent_on")), default="")
    wrote = [classify_rules(r.get("text") or "") for r in inbound if str(r.get("at") or "") >= first_sent]
    wrote = [c for c in wrote if c != "out_of_office"]
    classes = {m.get("reply_classification") for m in members} | set(wrote)
    classes.discard(None)
    classes.discard("")
    answered = messages_with(ANSWERS)
    if classes and classes <= NOISE_CLASSES:
        answered = set()  # an automatic or unrelated reply is not an answer
    return {
        "campaigns": len({m.get("campaign") for m in members if m.get("campaign") and m.get("status") != "Ineligible"}),
        "sent": len(sent),
        "opened": len(messages_with(OPENS)),
        "clicked": len(messages_with({"clicked"})),
        "replied": len(answered) or (1 if wrote else 0),
        "interested": bool(messages_with(INTERESTED)) or bool(classes & POSITIVE),
        "negative": bool(messages_with(NEGATIVE_EVENTS)) or bool(classes & NEGATIVE_CLASSES),
        "stopped": bool(messages_with(STOPS)) or bool(classes & {"unsubscribe", "complaint"}),
        "bounced": bool(by_kind.get("bounced")),
    }


def engagement_points(stats: dict) -> int:
    points = 0
    if stats.get("opened"):
        points += 10 if stats["opened"] > 1 else 5
    if stats.get("clicked"):
        points += 40 if stats["clicked"] > 1 else 30
    if stats.get("interested"):
        points += 65
    elif stats.get("replied") and not stats.get("negative"):
        points += 50
    if stats.get("bounced"):
        points -= 15
    return max(0, min(100, points))


def assess(stats: dict, *, fit_score: float = 0, do_not_contact: bool = False, in_crm: bool = False,
           review_status: str = "") -> dict:
    """``{"score", "suggestion", "reason"}`` for one prospect."""
    fit = max(0.0, min(100.0, float(fit_score or 0)))
    score = min(100, int(engagement_points(stats) + fit * FIT_SHARE + 0.5))
    negative = bool(stats.get("negative")) and not stats.get("interested")
    if negative:
        score = min(score, 10)
    if do_not_contact or stats.get("stopped"):
        return _result(0, DO_NOT_CONTACT, DO_NOT_CONTACT)
    if in_crm:
        return _result(score, IN_CRM, IN_CRM)
    if review_status in ("Rejected", "Merged"):
        return _result(score, SET_ASIDE, SET_ASIDE)
    if negative:
        return _result(score, NOT_YET, "not_interested")
    if stats.get("interested"):
        return _result(score, READY, "interested")
    if stats.get("replied"):
        return _result(score, READY, "answered")
    if stats.get("clicked"):
        return _result(score, READY, "score") if score >= READY_SCORE else _result(score, FOLLOW_UP, "clicked")
    if stats.get("opened") and fit >= GOOD_FIT:
        return _result(score, FOLLOW_UP, "opened")
    return _result(score, NOT_YET, "quiet")


def _result(score: int, suggestion: str, reason: str) -> dict:
    return {"score": score, "suggestion": suggestion, "reason": REASONS[reason]}


def duplicate_groups(rows: list[dict]) -> list[dict]:
    """Records that look like the same business or person: same email, same phone, or same name.

    Only reports. ``rows``: name, business_name, email, normalized_phone, normalized_name, merged_into.
    """
    live = [r for r in rows if not r.get("merged_into")]
    groups, seen = [], set()
    for field, label in (("email", "email"), ("normalized_phone", "phone number"), ("normalized_name", "name")):
        buckets: dict[str, list[dict]] = {}
        for row in live:
            value = str(row.get(field) or "").strip().lower()
            if value:
                buckets.setdefault(value, []).append(row)
        for members in buckets.values():
            names = tuple(sorted(r["name"] for r in members))
            if len(names) > 1 and names not in seen:
                seen.add(names)
                groups.append({"same": label, "records": [
                    {"name": r["name"], "business_name": r.get("business_name") or r["name"]} for r in members]})
    return groups
