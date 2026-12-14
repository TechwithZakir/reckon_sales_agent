"""Metrics and alerts for the Conversation Agent (CA5, design 16).

What an operator needs to see, in numbers only (never a message, a name, a token or an address):

* **intake**    how long a customer message takes from "sent" to "stored" (p95), for channels that deliver at once
* **outbound**  messages sent and failed in the window, how many wait to go out and how long the oldest has waited
* **assistant** answers, drafts, hand-overs, blocked answers, tokens and cost
* **widget**    new visitor sessions, sessions blocked as spam, requests refused by a rate limit

Everything that decides is a pure function (``summarise_*``, ``evaluate_conversations``) so it is tested without a bench.
Reading the database is ``conversation_snapshot``; it filters by Company when asked and returns counts only.

Wiring (the lead adds these; this file edits nothing else). In ``observability/alerts.py`` ``check()``, after the line
``alerts += _lead_alerts(thresholds, stamp)``, add this ONE line::

    alerts += __import__("reckon_sales_agent.observability.conversations", fromlist=["check_alerts"]).check_alerts(stamp)

Optional, so the numbers also appear on the observability page: in ``metrics.default_registry`` add::

    registry.register("conversations", _lazy("reckon_sales_agent.observability.conversations", "conversation_snapshot"), company_scoped=True)

Optional, so refused widget requests are counted: where the guest shell builds ``widget.service.Services``, pass
``on_rate_limited=conversations.record_rate_limited``.

Thresholds can be overridden in site config: ``rsa_conv_alert_thresholds`` = {"send_failure_rate": 0.2, ...}.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, fields
from datetime import datetime, timedelta, timezone

from reckon_sales_agent.observability.alerts import CRITICAL, WARNING, Alert

WINDOW_HOURS = 24
ARRIVAL_CHANNELS = ("Web Chat", "API")      # channels that deliver the moment the customer sends; email and others lag at the source
SENT_OK = ("Sent", "Delivered", "Read")
RATE_LIMIT_KEY = "rsa_conv_rl"
SAMPLE_LIMIT = 5000


@dataclass(frozen=True)
class ConvThresholds:
    intake_p95_seconds: float = 30.0           # a customer message should be stored within seconds
    intake_min_messages: int = 10              # ... judged only on enough samples
    send_failure_rate: float = 0.10            # failed / (sent + failed) in the window
    send_failures_min: int = 5                 # ... and at least this many failed
    outbound_oldest_seconds: int = 600         # a queued message waited longer than this: the sender is stuck
    outbound_queue_depth: int = 50
    handoff_rate: float = 0.60                 # share of answers handed to a person (assistant not coping)
    handoff_min_answers: int = 10
    assistant_blocked_rate: float = 0.25       # share blocked by the policy or the answer checks
    assistant_cost_per_day: float = 5.0        # USD, one Company, the estimate on the answers
    widget_blocked_per_day: int = 30           # sessions blocked as spam
    widget_rate_limited_per_hour: int = 300    # requests refused by a limit: a flood or a broken page


def thresholds_from(config: dict | None) -> ConvThresholds:
    allowed = {f.name for f in fields(ConvThresholds)}
    clean = {}
    for key, value in (config or {}).items():
        if key in allowed and isinstance(value, (int, float)) and not isinstance(value, bool):
            clean[key] = type(getattr(ConvThresholds(), key))(value)
    return ConvThresholds(**clean)


# --------------------------------------------------------------------------- pure summaries


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile (0 for no values)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * pct // 100))  # ceil
    return float(ordered[int(rank) - 1])


def _aware(value) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def summarise_intake(rows: list[dict]) -> dict:
    """``rows`` = [{"sent_at", "creation"}] of incoming messages; seconds from sent to stored."""
    lags = []
    for row in rows:
        sent, stored = _aware(row.get("sent_at")), _aware(row.get("creation"))
        if sent and stored:
            lags.append(max((stored - sent).total_seconds(), 0.0))
    return {"messages": len(lags), "p50_seconds": round(percentile(lags, 50), 1), "p95_seconds": round(percentile(lags, 95), 1),
            "max_seconds": round(max(lags), 1) if lags else 0.0}


def summarise_outbound(rows: list[dict], now: datetime) -> dict:
    """``rows`` = [{"delivery_status", "creation"}] of customer-facing outgoing messages in the window."""
    now = _aware(now) or datetime.now(timezone.utc)
    sent = failed = queued = pending = 0
    oldest = 0.0
    for row in rows:
        status = row.get("delivery_status")
        if status in SENT_OK:
            sent += 1
        elif status == "Failed":
            failed += 1
        elif status == "Queued":
            queued += 1
            created = _aware(row.get("creation"))
            if created:
                oldest = max(oldest, (now - created).total_seconds())
        elif status == "Pending approval":
            pending += 1
    done = sent + failed
    return {"sent": sent, "failed": failed, "failure_rate": round(failed / done, 3) if done else 0.0, "queued": queued,
            "oldest_queued_seconds": round(max(oldest, 0.0)), "waiting_for_approval": pending}


def summarise_assistant(rows: list[dict]) -> dict:
    """``rows`` = [{"decision", "tokens_in", "tokens_out", "cost_estimate"}] of Conv AI Answer in the window."""
    counts = {"Sent": 0, "Drafted": 0, "Handed off": 0, "Blocked": 0}
    tokens_in = tokens_out = 0
    cost = 0.0
    for row in rows:
        decision = row.get("decision")
        if decision in counts:
            counts[decision] += 1
        tokens_in += int(row.get("tokens_in") or 0)
        tokens_out += int(row.get("tokens_out") or 0)
        cost += float(row.get("cost_estimate") or 0)
    total = sum(counts.values())
    return {"answers": total, "sent": counts["Sent"], "drafted": counts["Drafted"], "handed_off": counts["Handed off"],
            "blocked": counts["Blocked"], "handoff_rate": round(counts["Handed off"] / total, 3) if total else 0.0,
            "blocked_rate": round(counts["Blocked"] / total, 3) if total else 0.0, "tokens_in": tokens_in,
            "tokens_out": tokens_out, "cost": round(cost, 4)}


def summarise_widget(rows: list[dict], rate_limited: int = 0) -> dict:
    """``rows`` = [{"blocked"}] of Conv Visitor Session created in the window."""
    blocked = sum(1 for r in rows if int(r.get("blocked") or 0))
    return {"new_sessions": len(rows), "blocked_sessions": blocked, "rate_limited_last_hour": int(rate_limited)}


# --------------------------------------------------------------------------- pure alert rules


def evaluate_conversations(data: dict, scope: str = "platform", t: ConvThresholds | None = None) -> list[Alert]:
    """A snapshot (the shape ``conversation_snapshot`` returns) in, plain-language alerts out. Counts only."""
    t = t or ConvThresholds()
    out: list[Alert] = []

    def add(code, severity, message, action, value, threshold):
        out.append(Alert(code, severity, message, action, scope, float(value), float(threshold)))

    intake = data.get("intake") or {}
    if intake.get("messages", 0) >= t.intake_min_messages and intake.get("p95_seconds", 0) > t.intake_p95_seconds:
        add("conv_intake_slow", WARNING,
            f"Customer messages take about {round(intake['p95_seconds'])} seconds to arrive in the inbox.",
            "Check the background workers and the queue (conversation agent runbook, intake slow).",
            intake["p95_seconds"], t.intake_p95_seconds)
    outbound = data.get("outbound") or {}
    if outbound.get("failed", 0) >= t.send_failures_min and outbound.get("failure_rate", 0) > t.send_failure_rate:
        add("conv_send_failures", CRITICAL,
            f"{outbound['failed']} replies could not be sent ({round(outbound['failure_rate'] * 100)}% of today's replies).",
            "Open Inboxes, check the channel's health, reconnect it if needed, then retry the failed replies "
            "(conversation agent runbook, channel outage).", outbound["failure_rate"], t.send_failure_rate)
    if outbound.get("oldest_queued_seconds", 0) > t.outbound_oldest_seconds and outbound.get("queued", 0) > 0:
        add("conv_outbound_stuck", CRITICAL,
            f"{outbound['queued']} reply(s) are waiting to be sent; the oldest has waited "
            f"{round(outbound['oldest_queued_seconds'] / 60)} minutes.",
            "Check that the background workers are running (conversation agent runbook, outbound stuck).",
            outbound["oldest_queued_seconds"], t.outbound_oldest_seconds)
    elif outbound.get("queued", 0) >= t.outbound_queue_depth:
        add("conv_outbound_backlog", WARNING, f"{outbound['queued']} replies are waiting to be sent.",
            "Check the background workers and the channel's health.", outbound["queued"], t.outbound_queue_depth)
    assistant = data.get("assistant") or {}
    if assistant.get("answers", 0) >= t.handoff_min_answers:
        if assistant.get("handoff_rate", 0) > t.handoff_rate:
            add("conv_assistant_handoffs", WARNING,
                f"The assistant handed {round(assistant['handoff_rate'] * 100)}% of today's questions to a person.",
                "Review the knowledge it can use and the questions it could not answer (assistant misbehaviour runbook).",
                assistant["handoff_rate"], t.handoff_rate)
        if assistant.get("blocked_rate", 0) > t.assistant_blocked_rate:
            add("conv_assistant_blocked", WARNING,
                f"{round(assistant['blocked_rate'] * 100)}% of the assistant's answers were blocked by the safety checks.",
                "Open the assistant's answer log and read the reasons; pause the assistant if answers look wrong.",
                assistant["blocked_rate"], t.assistant_blocked_rate)
    if scope != "platform" and assistant.get("cost", 0) > t.assistant_cost_per_day:   # a per-Company limit; the platform total is the sum of them
        add("conv_assistant_cost", CRITICAL, f"The assistant's estimated cost today is ${assistant['cost']:.2f}.",
            "Check for a loop or a flood of questions; lower the monthly limit or pause the assistant (quota alarm runbook).",
            assistant["cost"], t.assistant_cost_per_day)
    widget = data.get("widget") or {}
    if widget.get("blocked_sessions", 0) >= t.widget_blocked_per_day:
        add("conv_widget_spam", WARNING, f"{widget['blocked_sessions']} chat visitors were blocked as spam today.",
            "Review the blocked sessions; if it is an attack, tighten the widget's session limit (widget abuse runbook).",
            widget["blocked_sessions"], t.widget_blocked_per_day)
    if widget.get("rate_limited_last_hour", 0) >= t.widget_rate_limited_per_hour:
        add("conv_widget_flood", CRITICAL,
            f"{widget['rate_limited_last_hour']} chat requests were refused in the last hour for coming too fast.",
            "A flood or a broken page is hitting the widget (widget abuse runbook, first ten minutes).",
            widget["rate_limited_last_hour"], t.widget_rate_limited_per_hour)
    return out


# --------------------------------------------------------------------------- reading the site


def _since(now: float | None, hours: int) -> datetime:
    stamp = datetime.fromtimestamp(time.time() if now is None else now, tz=timezone.utc)
    return stamp - timedelta(hours=hours)


def _site(value: datetime) -> datetime:
    return value.replace(tzinfo=None)


def conversation_snapshot(company: str | None = None, hours: int = WINDOW_HOURS, now: float | None = None) -> dict:
    """Counts for ``company`` (every Company when None) over the last ``hours``. Fields are chosen so no text is read."""
    import frappe

    since = _site(_since(now, hours))
    scope = {"company": company} if company else {}
    stamp = datetime.fromtimestamp(time.time() if now is None else now, tz=timezone.utc)
    incoming = frappe.get_all("Sales Chat Message", filters={**scope, "message_type": "Incoming", "channel": ["in", list(ARRIVAL_CHANNELS)],
                                                             "creation": [">=", since]},
                              fields=["sent_at", "creation"], limit=SAMPLE_LIMIT)
    outgoing = frappe.get_all("Sales Chat Message", filters={**scope, "message_type": "Outgoing", "private": 0,
                                                             "creation": [">=", since]},
                              fields=["delivery_status", "creation"], limit=SAMPLE_LIMIT)
    answers = frappe.get_all("Conv AI Answer", filters={**scope, "creation": [">=", since]},
                             fields=["decision", "tokens_in", "tokens_out", "cost_estimate"], limit=SAMPLE_LIMIT)
    sessions = frappe.get_all("Conv Visitor Session", filters={**scope, "created_at": [">=", since]}, fields=["blocked"],
                              limit=SAMPLE_LIMIT)
    return {"window_hours": hours, "intake": summarise_intake(incoming), "outbound": summarise_outbound(outgoing, stamp),
            "assistant": summarise_assistant(answers), "widget": summarise_widget(sessions, rate_limited_count(company, now))}


def _bucket(now: float | None) -> int:
    return int((time.time() if now is None else now) // 3600)


def record_rate_limited(kind: str, inbox: str, now: float | None = None) -> None:
    """``widget.service.Services.on_rate_limited``: count one refused request in this hour's counter. Never raises.

    Only the Company-less total is kept per hour, plus one counter per Company when the inbox is known; no address, token
    or visitor detail is stored.
    """
    try:
        import frappe

        company = frappe.db.get_value("Conv Inbox", inbox, "company") if inbox and inbox != "-" else None
        for key in (f"{RATE_LIMIT_KEY}:all:{_bucket(now)}", f"{RATE_LIMIT_KEY}:{company}:{_bucket(now)}" if company else None):
            if key:
                count = frappe.cache.incrby(key, 1)
                if count == 1:
                    frappe.cache.expire(key, 2 * 3600)
    except Exception:  # noqa: BLE001 - a broken counter must never break a visitor's request
        pass


def rate_limited_count(company: str | None, now: float | None = None) -> int:
    try:
        import frappe

        value = frappe.cache.get_value(f"{RATE_LIMIT_KEY}:{company or 'all'}:{_bucket(now)}")
        return int(value or 0)
    except Exception:  # noqa: BLE001
        return 0


def _companies_with_activity(since: datetime) -> list[str]:
    import frappe

    return sorted({c for c in frappe.get_all("Sales Conversation", filters={"last_activity_at": [">=", since]}, pluck="company",
                                             limit=5000) if c})


def check_alerts(now: float | None = None) -> list[Alert]:
    """Alerts for the platform and for each Company with activity. Never raises: a broken check must not stop the others."""
    try:
        import frappe

        thresholds = thresholds_from(frappe.conf.get("rsa_conv_alert_thresholds"))
        stamp = time.time() if now is None else now
        alerts = evaluate_conversations(conversation_snapshot(None, now=stamp), "platform", thresholds)
        for company in _companies_with_activity(_site(_since(stamp, WINDOW_HOURS))):
            alerts += evaluate_conversations(conversation_snapshot(company, now=stamp), company, thresholds)
        return alerts
    except Exception as exc:  # noqa: BLE001
        try:
            import frappe

            frappe.log_error(title="Conversation alert check failed", message=type(exc).__name__)
        except Exception:  # noqa: BLE001
            pass
        return []
