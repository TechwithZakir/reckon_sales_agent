"""Publishing service (design 15.5, Phase 5): an APPROVED picture version goes to a social channel, now or scheduled.

Rules, all re-checked by the worker (never trusted from the request that scheduled the post):
* Company comes from the server session; every row read is filtered by it; a foreign name looks missing.
* Only an approved version of the Company's own asset (Media Approval, per version) can be published, and only the
  exact text, link, channel and account a manager approved (fingerprint).
* The kill switch, the vendor's social switch, the Company's subscription, the approver's permission and a daily limit
  per channel are checked again at publish time. Revoking the approval after scheduling stops the post.
* The picture is read from the Company's Drive into the temporary workspace only if the channel needs the bytes, and
  deleted again. Nothing is stored anywhere else.
* One publication per (Company, version, channel, account, text): scheduling twice returns the same record.
* A worker claims the row atomically before calling the channel, so a duplicate job cannot post twice. If a worker dies
  after calling the channel the outcome is unknown: the row is marked failed with a warning and a person decides.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from reckon_sales_agent.contracts.errors import (
    RETRYABLE,
    ApprovalRequired,
    PermissionDenied,
    SalesAgentError,
    StorageNotConnected,
    ValidationFailed,
)
from reckon_sales_agent.media.ports import MediaChecks, MediaRepo
from reckon_sales_agent.media.publishing import states as st
from reckon_sales_agent.media.publishing.ports import (
    ChannelFactory,
    Enqueue,
    PublicationRepo,
    PublishPolicy,
    PublishRequest,
)
from reckon_sales_agent.storage.drive_errors import scrub

IMAGE_MIMES = frozenset({"image/png", "image/jpeg", "image/webp"})
MAX_SCHEDULE_AHEAD = 90 * 86400
MISSED_AFTER = 24 * 3600            # a scheduled post this late is not sent silently any more
GENERIC = "The post could not be published. Please try again, or post it by hand."
NOT_FOUND = "That post cannot be found."


def _iso(epoch: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(epoch))


class PublishingService:
    def __init__(self, repo: PublicationRepo, media: MediaRepo, checks: MediaChecks, storage, workspaces,
                 channels: ChannelFactory, policy: PublishPolicy, enqueue: Enqueue, *, allow_fake: bool = False,
                 clock: Callable[[], float] = time.time, log_error: Callable[[str, Exception], None] | None = None):
        self.repo, self.media, self.checks, self.storage, self.workspaces = repo, media, checks, storage, workspaces
        self.channels, self.policy, self.enqueue, self.allow_fake, self.clock = channels, policy, enqueue, allow_fake, clock
        self.log_error = log_error or (lambda title, exc: None)

    # ------------------------------------------------------------------ guards
    def _guard(self, company: str, user: str, action: str) -> None:
        if not company or not user:
            raise PermissionDenied("Choose a company first.", "company or user missing")
        if not self.checks.company_active(company):
            raise PermissionDenied("This company is not active.", "company inactive")
        if not self.checks.entitled(company):
            raise PermissionDenied("The Sales Agent subscription is not active.", "not entitled")
        if not self.checks.user_can(company, user, action):
            raise PermissionDenied("You do not have permission to do this.", f"{user} cannot {action}")

    def _row(self, company: str, name: str) -> dict:
        row = self.repo.get(name) if name else None
        if not row or row["company"] != company:                  # same answer for missing and someone else's
            raise PermissionDenied(NOT_FOUND, f"{name} not in {company}")
        return row

    def _revision(self, company: str, asset: str, revision: int) -> tuple[dict, dict]:
        record = self.media.get_asset(asset) if asset else None
        if not record or record["company"] != company:
            raise PermissionDenied("That picture cannot be found.", f"{asset} not in {company}")
        row = self.media.get_revision(asset, int(revision))
        if row is None or row["company"] != company:
            raise PermissionDenied("That picture cannot be found.", "revision missing")
        return record, row

    def _approved_revision(self, company: str, asset: str, revision: int) -> dict:
        """The Media Approval record of this exact version. Raises ``ApprovalRequired`` unless the version is approved
        now (the version's status AND an approve decision on record)."""
        _record, row = self._revision(company, asset, revision)
        approval = self.media.get_approval(asset, int(revision))
        if row.get("approval_status") != "approved" or not row.get("drive_file_id") or not approval \
                or approval.get("decision") != "approve" or approval.get("company") not in (company, None):
            raise ApprovalRequired("This picture version is not approved. Approve it in Media Studio first.",
                                   "revision not approved", code="approval_required")
        return approval

    # ------------------------------------------------------------------ views
    @staticmethod
    def view(row: dict) -> dict:
        keep = ("name", "asset", "revision", "channel", "account", "status", "caption", "link_url", "alt_text",
                "external_id", "external_url", "error", "approved_by", "requested_by", "attempts", "outcome_unknown")
        out = {k: row.get(k) for k in keep if k in row}
        for key in ("scheduled_for", "approved_on", "published_on", "revision_approved_on"):
            if row.get(key):
                out[key] = _iso(float(row[key]))
        out["revision_approved_by"] = row.get("revision_approved_by") or ""
        return out

    # ------------------------------------------------------------------ requests
    def create(self, company: str, user: str, asset: str, revision: int, channel: str, account: str, caption: str,
               link_url: str = "", alt_text: str = "") -> dict:
        self._guard(company, user, "create")
        if channel not in st.CHANNELS or (channel == st.FAKE_CHANNEL and not self.allow_fake):
            raise ValidationFailed("Choose where to post: Facebook Page, LinkedIn or Instagram.", f"channel {channel!r}")
        if channel == "Instagram":
            raise ValidationFailed("Instagram only takes a picture from a public web address, which would take it out of "
                                   "your Google Drive. Please post it on Instagram by hand.", "instagram needs url",
                                   code="publish_manual")
        caption = (caption or "").strip()
        if not caption or len(caption) > st.MAX_CAPTION:
            raise ValidationFailed(f"Write the post text (up to {st.MAX_CAPTION} characters).", "caption length")
        record, row = self._revision(company, asset, revision)
        mime = row.get("mime_type") or record.get("mime_type") or ""
        if channel != st.FAKE_CHANNEL and mime not in IMAGE_MIMES:
            raise ValidationFailed("Only pictures can be posted from here at the moment.", f"mime {mime!r}",
                                   code="publish_not_a_picture")
        if not self.channels.account_ok(company, channel, account or ""):
            raise ValidationFailed("Choose one of your connected accounts for this channel.", "account not usable",
                                   code="publish_bad_account")
        key = st.idempotency_key(company, asset, int(revision), channel, account or "", caption, link_url)
        with self.repo.locked(key):
            existing = self.repo.find_active_by_key(company, key)
            if existing:
                return self.view(existing)
            name = self.repo.create({
                "company": company, "asset": asset, "revision": int(revision), "channel": channel,
                "account": account or "", "caption": caption, "link_url": (link_url or "").strip()[:500],
                "alt_text": (alt_text or "").strip()[:1000], "status": "draft", "requested_by": user,
                "idempotency_key": key, "attempts": 0})
            self.repo.commit()
        return self.view(self.repo.get(name))

    def submit(self, company: str, user: str, publication: str) -> dict:
        self._guard(company, user, "create")
        row = self._row(company, publication)
        if row["status"] != "draft":
            raise ValidationFailed("Only a draft can be sent for approval.", f"status {row['status']}")
        self.repo.update(publication, status="pending_approval")
        self.repo.commit()
        return self.view(self.repo.get(publication))

    def publish_now(self, company: str, user: str, publication: str) -> dict:
        row = self._authorise(company, user, publication)
        self.repo.update(publication, status="approved", scheduled_for=None, error="", outcome_unknown=0, **self._approval(row, user))
        self.repo.commit()
        self.enqueue(publication, 0.0)
        return self.view(self.repo.get(publication))

    def schedule(self, company: str, user: str, publication: str, scheduled_for: float) -> dict:
        row = self._authorise(company, user, publication)
        now = self.clock()
        try:
            when = float(scheduled_for)
        except (TypeError, ValueError):
            raise ValidationFailed("Choose a date and time in the future.", "bad time") from None
        if when < now + 60 or when > now + MAX_SCHEDULE_AHEAD:
            raise ValidationFailed("Choose a date and time in the future, within 90 days.", "time out of range")
        self.repo.update(publication, status="scheduled", scheduled_for=when, error="", outcome_unknown=0, attempts=0,
                         **self._approval(row, user))
        self.repo.commit()
        return self.view(self.repo.get(publication))

    def cancel(self, company: str, user: str, publication: str) -> dict:
        self._guard(company, user, "approve")
        row = self._row(company, publication)
        if row["status"] == "publishing":
            raise ValidationFailed("This post is being sent right now. Try again in a minute.", "in flight")
        if not st.can_move(row["status"], "cancelled"):
            raise ValidationFailed("This post can no longer be cancelled.", f"status {row['status']}")
        self.repo.update(publication, status="cancelled")
        self.repo.commit()
        return self.view(self.repo.get(publication))

    def retry(self, company: str, user: str, publication: str, confirm_not_posted: bool = False) -> dict:
        self._guard(company, user, "approve")
        row = self._row(company, publication)
        if row["status"] != "failed":
            raise ValidationFailed("Only a failed post can be tried again.", f"status {row['status']}")
        if row.get("outcome_unknown") and not confirm_not_posted:
            raise ValidationFailed("We could not tell whether this post went out. Check the channel, then confirm that "
                                   "it did not before trying again.", "outcome unknown", code="publish_confirm_needed")
        self.repo.update(publication, attempts=0)
        return self.publish_now(company, user, publication)

    def _authorise(self, company: str, user: str, publication: str) -> dict:
        self._guard(company, user, "approve")                              # managers only
        row = self._row(company, publication)
        if not st.can_move(row["status"], "approved") and row["status"] != "approved":
            raise ValidationFailed("This post can no longer be sent.", f"status {row['status']}")
        self._approved_revision(company, row["asset"], row["revision"])
        if not self.channels.account_ok(company, row["channel"], row.get("account") or ""):
            raise ValidationFailed("The account for this post is not connected any more.", "account not usable",
                                   code="publish_bad_account")
        return row

    def _approval(self, row: dict, user: str) -> dict:
        approval = self.media.get_approval(row["asset"], int(row["revision"])) or {}
        return {"approved_by": user, "approved_on": self.clock(),
                "approval_fingerprint": st.fingerprint(row["company"], row["asset"], row["revision"], row["channel"],
                                                       row.get("account") or "", row["caption"], row.get("link_url") or ""),
                "revision_approved_by": approval.get("decided_by") or "",
                "revision_approved_on": self._epoch(approval.get("decided_on"))}

    @staticmethod
    def _epoch(value) -> float:
        if isinstance(value, (int, float)):
            return float(value)
        if hasattr(value, "timestamp"):
            return float(value.timestamp())
        return 0.0

    # ------------------------------------------------------------------ reads
    def get(self, company: str, user: str, publication: str) -> dict:
        self._guard(company, user, "view")
        return self.view(self._row(company, publication))

    def list(self, company: str, user: str, status: str | None = None, asset: str | None = None, limit: int = 50) -> list[dict]:
        self._guard(company, user, "view")
        if status and status not in st.STATUSES:
            raise ValidationFailed("Unknown status.", f"status {status!r}")
        rows = self.repo.list(company, status, asset, max(1, min(int(limit), 200)))
        return [self.view(r) for r in rows if r["company"] == company]

    # ------------------------------------------------------------------ worker
    def run_publication(self, publication: str) -> str:
        """RQ worker. Idempotent: a duplicate or late run finds the row already claimed or finished and does nothing."""
        row = self.repo.get(publication)
        if not row or row["status"] not in ("approved", "scheduled"):
            return "skipped"
        company, now = row["company"], self.clock()
        stop = self._preconditions(row, now)
        if stop:
            return stop
        if not self.repo.claim(publication, (row["status"],), now):
            return "skipped"                                              # another worker has it
        self.repo.commit()
        row = self.repo.get(publication)
        try:
            request = self._request(row)
            channel = self.channels.channel_for(company, row["channel"], row.get("account") or "")
            if channel.needs_bytes:
                request.media = self._read_drive(company, row)
            result = channel.publish(request)
        except SalesAgentError as exc:
            return self._failed(row, exc.message_for_user, retryable=isinstance(exc, RETRYABLE), code=exc.code)
        except Exception as exc:  # noqa: BLE001 - unknown: detail may hold a URL or token, so only a generic message
            self.log_error("Sales Agent publishing failed", exc)
            return self._failed(row, GENERIC, retryable=False, code="error")
        self.repo.update(publication, status="published", external_id=str(result.external_id)[:140],
                         external_url=str(result.url or "")[:500], published_on=self.clock(), error="")
        self.repo.commit()
        return "published"

    def _preconditions(self, row: dict, now: float) -> str:
        """Everything that must still be true. Returns "" to go on, else the outcome (the row is already updated)."""
        name, company = row["name"], row["company"]
        if not (self.checks.company_active(company) and self.checks.entitled(company)):
            return self._stop(name, "This company's subscription is not active, so the post was not sent.")
        if row["status"] == "scheduled" and row.get("scheduled_for") and now - float(row["scheduled_for"]) > MISSED_AFTER:
            return self._stop(name, "This post missed its time (publishing was paused). Schedule it again.")
        if self.policy.kill_switch(company):
            return "held"                                                 # stays as it is; the sweep tries again later
        if not self.policy.publishing_enabled(company):
            return "held"
        approver = row.get("approved_by") or ""
        if not approver or not self.checks.user_can(company, approver, "approve"):
            return self._stop(name, "The person who approved this post can no longer approve it. Ask a manager to approve it again.")
        try:
            self._approved_revision(company, row["asset"], row["revision"])
        except SalesAgentError as exc:
            return self._stop(name, "The approval of this picture was withdrawn, so the post was not sent."
                              if isinstance(exc, ApprovalRequired) else exc.message_for_user)
        expected = st.fingerprint(company, row["asset"], row["revision"], row["channel"], row.get("account") or "",
                                  row["caption"], row.get("link_url") or "")
        if row.get("approval_fingerprint") != expected:
            return self._stop(name, "This post was changed after it was approved. Approve it again.")
        if not self.channels.account_ok(company, row["channel"], row.get("account") or ""):
            return self._stop(name, "The account for this post is not connected any more. Reconnect it, then try again.")
        limit = self.policy.daily_limit(company, row["channel"])
        if self.repo.count_since(company, row["channel"], now - 86400) >= limit:
            if row["status"] == "scheduled":
                return "held"                                             # rolls forward as older posts leave the window
            return self._stop(name, f"The daily limit of {limit} posts for this channel is reached. Schedule it for tomorrow.")
        return ""

    def _stop(self, name: str, message: str) -> str:
        self.repo.update(name, status="failed", error=message[:300])
        self.repo.commit()
        return "failed"

    def _request(self, row: dict) -> PublishRequest:
        return PublishRequest(company=row["company"], caption=row["caption"], link=row.get("link_url") or "",
                              alt_text=row.get("alt_text") or "", idempotency_key=row.get("idempotency_key") or "",
                              account=row.get("account") or "",
                              mime_type=(self.media.get_revision(row["asset"], int(row["revision"])) or {}).get("mime_type", ""))

    def _read_drive(self, company: str, row: dict) -> bytes:
        """Bytes from the Company's own Drive through the temporary workspace; the temp copy is always deleted. A revoked
        or expired Drive connection raises ``StorageNotConnected`` (not retried: a person must reconnect)."""
        revision = self.media.get_revision(row["asset"], int(row["revision"]))
        if not revision or revision["company"] != company or not revision.get("drive_file_id"):
            raise ValidationFailed("The picture file cannot be found.", "revision file missing")
        job = f"publish-{row['name']}"
        try:
            self.storage.get_reference(company, revision["drive_file_id"])
            path = self.workspaces.write(job, "post.bin", self.storage.open_stream(company, revision["drive_file_id"]))
            return path.read_bytes()
        finally:
            try:
                self.workspaces.release(job)
            except Exception:  # noqa: BLE001 - the hourly sweep removes leftovers
                pass

    def _failed(self, row: dict, message: str, *, retryable: bool, code: str) -> str:
        name, attempts = row["name"], int(row.get("attempts") or 1)
        message = scrub(message, 280)
        if retryable and attempts < st.MAX_ATTEMPTS:
            when = self.clock() + st.retry_delay(attempts)
            self.repo.update(name, status="scheduled", scheduled_for=when, error=f"{message} We will try again.")
            self.repo.commit()
            return "retry"
        self.repo.update(name, status="failed", error=message)
        self.repo.commit()
        return "failed"

    # ------------------------------------------------------------------ scheduler
    def publish_due(self) -> dict:
        """Scheduler (every few minutes): queue scheduled posts whose time has come; settle posts a dead worker left."""
        now, out = self.clock(), {"queued": 0, "unknown": 0}
        for row in self.repo.due(now, 200):
            self.enqueue(row["name"], 0.0)
            out["queued"] += 1
        for row in self.repo.stale_publishing(now - st.STALE_PUBLISHING_SECONDS):
            self.repo.update(row["name"], status="failed", outcome_unknown=1,
                             error="We could not tell whether this post went out. Check the channel before trying again.")
            out["unknown"] += 1
        self.repo.commit()
        return out

    # ------------------------------------------------------------------ metrics
    def metrics(self, company: str | None = None) -> dict:
        return snapshot_from_rows(self.repo.rows_for_metrics(company), self.clock())


def snapshot_from_rows(rows: list[dict], now: float) -> dict:
    """Counts for the monitoring view (S6). Pure; ``company=None`` rows are all Companies (platform staff only)."""
    by_status = dict.fromkeys(st.STATUSES, 0)
    failed_24h, overdue, oldest = 0, 0, 0.0
    for row in rows:
        by_status[row["status"]] = by_status.get(row["status"], 0) + 1
        if row["status"] == "failed" and now - float(row.get("modified") or 0) <= 86400:
            failed_24h += 1
        if row["status"] == "scheduled" and row.get("scheduled_for") and float(row["scheduled_for"]) < now - 600:
            overdue += 1
        if row["status"] in ("pending_approval", "approved", "scheduled"):
            oldest = max(oldest, now - float(row.get("creation") or now))
    return {"by_status": by_status, "failed_last_24h": failed_24h, "scheduled_overdue": overdue,
            "oldest_waiting_seconds": round(oldest), "total": len(rows)}


# --------------------------------------------------------------------------- Frappe wiring and entry points

def build_publishing_service() -> PublishingService:
    """The service wired to Frappe, Drive and the connected social accounts. Imports Frappe lazily."""
    from reckon_sales_agent.media.publishing.frappe_ports import build

    return build()


def default_publish_service() -> PublishingService:
    return build_publishing_service()


def run_publication(publication: str) -> None:
    """RQ job: ``frappe.enqueue("reckon_sales_agent.media.publishing.service.run_publication", publication=...)``."""
    build_publishing_service().run_publication(publication)


def publish_due() -> None:
    """Scheduler job (the lead registers it in hooks.py, every 5 minutes)."""
    build_publishing_service().publish_due()


def publishing_metrics_snapshot(company: str | None = None) -> dict:
    """For monitoring (S6): counts by status, failures in 24 h, overdue scheduled posts, age of the oldest waiting post."""
    return build_publishing_service().metrics(company)


__all__ = ["PublishingService", "snapshot_from_rows", "StorageNotConnected", "build_publishing_service",
           "default_publish_service", "run_publication", "publish_due", "publishing_metrics_snapshot"]
