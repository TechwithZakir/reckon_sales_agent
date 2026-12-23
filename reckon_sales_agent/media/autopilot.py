"""Media autopilot: each day's item goes generate -> approve -> post across scheduler runs.

It adds no power of its own. Pictures are made by ``MediaStudioService.create_generation``, approved by
``decide_approval`` and posted by ``PublishingService``, so the subscription, permission, monthly budget, kill switch,
vendor social switch, daily limit and approval fingerprint checks are the existing ones. It never writes an approval or
publication state itself.

* Every action is done in the name of a manager: the person who switched automatic approval on, otherwise the person who
  last saved the settings. Their permission is checked again on every run; if it is gone, autopilot stops.
* Without automatic approval the picture waits in the normal approval queue, and the post then waits there too.
* One item per (Company, day, slot); a failed item is closed with a plain message and is never made again.
* The port ``store`` holds the settings and items; ``lock`` keeps one run (or Stop) per Company at a time.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Protocol

from reckon_sales_agent.contracts.errors import PermissionDenied, SalesAgentError, ValidationFailed
from reckon_sales_agent.contracts.media import MediaGenerationRequest
from reckon_sales_agent.media import autopilot_rules as rules
from reckon_sales_agent.media.publishing import states as st

GENERIC = "Autopilot could not finish this one. Nothing more will be tried for it."
APPROVE_COMMENT = "Approved automatically by autopilot: the automatic checks found no problem."


class AutopilotStore(Protocol):
    def get_setting(self, company: str) -> dict | None: ...
    def save_setting(self, company: str, fields: dict) -> None: ...
    def get_item(self, name: str) -> dict | None: ...
    def create_item(self, fields: dict) -> None:
        """``fields['item_key']`` is the record name: a second one with the same key is refused by the database."""
    def update_item(self, name: str, **fields) -> None: ...
    def open_items(self, company: str) -> list[dict]: ...
    def list_items(self, company: str, limit: int) -> list[dict]: ...
    def lock(self, company: str, wait: float) -> AbstractContextManager:
        """Yields True when this caller holds the Company's autopilot lock, False when someone else kept it."""
    def commit(self) -> None: ...
    def rollback(self) -> None: ...


class AutopilotService:
    def __init__(self, store: AutopilotStore, media, publishing, *, clock: Callable[[], float] = time.time,
                 log_error: Callable[[str, Exception], None] | None = None):
        self.store, self.media, self.publishing, self.clock = store, media, publishing, clock
        self.checks = media.checks
        self.log_error = log_error or (lambda title, exc: None)

    # ------------------------------------------------------------------ what a manager does
    def _guard(self, company: str, user: str) -> None:
        if not company or not user:
            raise PermissionDenied("Choose a company first.", "company or user missing")
        if not self.checks.company_active(company):
            raise PermissionDenied("This company is not active.", "company inactive")
        if not self.checks.user_can(company, user, "approve"):
            raise PermissionDenied("Ask a Sales Agent admin or manager to do this.", f"{user} cannot approve")

    def save(self, company: str, user: str, data: dict) -> dict:
        self._guard(company, user)
        brand, _row = self.media._brand(company)
        fields = rules.clean_settings(data, brand, st.MAX_CAPTION)
        if not fields["enabled"]:
            self.stop(company, user, keep={k: v for k, v in fields.items() if k not in ("enabled", "auto_approve")})
            return self.view(company)
        if not self.checks.entitled(company):
            raise PermissionDenied("The Sales Agent subscription is not active.", "not entitled")
        for channel, field, _publication in rules.CHANNEL_FIELDS:
            if fields[field] and not self.publishing.channels.account_ok(company, channel, fields[field]):
                raise ValidationFailed("Choose one of your connected accounts for this channel.", f"{field} not usable")
        before = self.store.get_setting(company) or {}
        now = self.clock()
        fields["changed_by"] = user
        # Also restarted when the times change, so that moving the post time earlier does not post at once.
        same_times = all(before.get(k) == fields[k] for k in ("post_time", "time_zone", "posts_per_day"))
        fields["enabled_on"] = before.get("enabled_on") if before.get("enabled") and same_times else now
        fields["last_problem"] = ""
        if not fields["auto_approve"]:
            fields.update(auto_approve_by="", auto_approve_on=None)
        elif not before.get("auto_approve") or before.get("auto_approve_by") != user:
            # Whoever saves with the switch on takes responsibility for what will go out, so their name is recorded.
            fields.update(auto_approve_by=user, auto_approve_on=now)
        self.store.save_setting(company, fields)
        self.store.commit()
        if before.get("auto_approve") and not fields["auto_approve"]:
            self._close_open(company, user, only_automatic=True,
                             note="Automatic approval was switched off, so this was not posted.")
        return self.view(company)

    def stop(self, company: str, user: str, keep: dict | None = None) -> dict:
        """Switch off and cancel what autopilot has not sent yet. Pictures already waiting stay in the approval queue."""
        self._guard(company, user)
        fields = {**(keep or {}), "enabled": 0, "auto_approve": 0, "auto_approve_by": "", "auto_approve_on": None,
                  "changed_by": user, "last_problem": ""}
        self.store.save_setting(company, fields)
        self.store.commit()                          # a running job sees this before its next step
        self._close_open(company, user, only_automatic=False, note="Autopilot was stopped.")
        return self.view(company)

    def _close_open(self, company: str, user: str, *, only_automatic: bool, note: str) -> None:
        with self.store.lock(company, 60) as held:
            if not held:
                raise ValidationFailed("Autopilot is busy right now. It is switched off; try Stop again in a minute to "
                                       "cancel what is waiting.", "lock busy")
            for item in self.store.open_items(company):
                if only_automatic and not item.get("automatic"):
                    continue
                left = self._cancel_posts(company, user, item)
                if item["status"] in ("new", "generating") and item.get("job"):
                    try:
                        self.media.cancel_job(company, user, item["job"])
                    except SalesAgentError as exc:
                        self.log_error("Autopilot picture job not cancelled", exc)
                self.store.update_item(item["name"], status="stopped", message=(left or note)[:300])
                self.store.commit()

    def _cancel_posts(self, company: str, user: str, item: dict) -> str:
        left = ""
        for _channel, _field, publication in rules.CHANNEL_FIELDS:
            name = item.get(publication)
            if not name:
                continue
            try:
                if self.publishing.get(company, user, name)["status"] not in ("published", "cancelled", "failed"):
                    self.publishing.cancel(company, user, name)
            except SalesAgentError as exc:
                left = f"One post could not be cancelled: {exc.message_for_user}"
        return left

    def view(self, company: str) -> dict:
        setting = self.store.get_setting(company) or {}
        keys = ("enabled", "auto_approve", "auto_approve_by", "auto_approve_on", "language", "aspect_ratio",
                "posts_per_day", "post_time", "time_zone", "facebook_account", "linkedin_account", "last_problem")
        out = {k: setting.get(k) for k in keys}
        out["topics"] = [{"brief": t.get("brief") or "", "caption": t.get("caption") or ""}
                         for t in setting.get("topics") or []]
        item_keys = ("day", "slot", "status", "brief", "message", "scheduled_for", "automatic", "asset")
        out["history"] = [{k: i.get(k) for k in item_keys} for i in self.store.list_items(company, 20)]
        return out

    # ------------------------------------------------------------------ the scheduled run
    def run(self, company: str) -> str:
        """One pass for one Company. Safe to run twice: it holds the lock and every step looks before it acts."""
        with self.store.lock(company, 0) as held:
            if not held:
                return "busy"
            return self._run(company)

    def _problem(self, company: str, setting: dict, message: str, outcome: str, **extra) -> str:
        if extra or (setting.get("last_problem") or "") != message:
            self.store.save_setting(company, {**extra, "last_problem": message})
            self.store.commit()
        return outcome

    def _run(self, company: str) -> str:
        self.store.commit()                          # read what is committed now, not an older snapshot
        setting = self.store.get_setting(company)
        if not setting or not setting.get("enabled"):
            return "off"
        if not (self.checks.company_active(company) and self.checks.entitled(company)):
            return self._problem(company, setting, "Paused: the Sales Agent subscription is not active.", "paused")
        automatic = bool(setting.get("auto_approve"))
        actor = (setting.get("auto_approve_by") if automatic else setting.get("changed_by")) or ""
        if not actor or not self.checks.user_can(company, actor, "approve"):
            who = actor or "The person who set it up"
            return self._problem(company, setting, f"Autopilot stopped: {who} can no longer approve pictures. A manager "
                                 "can switch it on again.", "stopped", enabled=0, auto_approve=0,
                                 auto_approve_by="", auto_approve_on=None)
        if self.publishing.policy.kill_switch(company):
            return self._problem(company, setting, "Paused: AI and sending are switched off for your business.", "paused")
        if not self.publishing.policy.publishing_enabled(company):
            return self._problem(company, setting, "Paused: posting to social media is switched off on this site.",
                                 "paused")
        targets = [(channel, setting.get(field), publication) for channel, field, publication in rules.CHANNEL_FIELDS
                   if setting.get(field) and self.publishing.channels.account_ok(company, channel, setting[field])]
        if not targets:
            return self._problem(company, setting, "Paused: the social account is not connected any more.", "paused")
        if self.media.storage.connection_status(company) != "connected":
            return self._problem(company, setting, "Paused: connect Google Drive. Pictures are saved there before they "
                                 "can be posted.", "paused")
        self._problem(company, setting, "", "ok")
        self._create_due(company, setting, actor)
        for item in self.store.open_items(company):
            self.store.commit()
            current = self.store.get_setting(company) or {}
            if not current.get("enabled"):
                return "off"
            self._step(company, current, actor, targets, item)
        return "ran"

    def _create_due(self, company: str, setting: dict, actor: str) -> None:
        topics, per_day = setting.get("topics") or [], int(setting.get("posts_per_day") or 1)
        if not topics:
            return
        slots = rules.due_slots(self.clock(), setting.get("post_time") or rules.DEFAULT_POST_TIME,
                                setting.get("time_zone") or rules.DEFAULT_TIME_ZONE, per_day,
                                float(setting.get("enabled_on") or 0))
        for day, slot, when in slots:
            key = rules.item_key(company, day, slot)
            if self.store.get_item(key):
                continue
            topic = rules.topic_for(topics, day, slot, per_day)
            self.store.create_item({"item_key": key, "company": company, "day": day, "slot": slot,
                                    "scheduled_for": when, "status": "new", "brief": topic["brief"],
                                    "caption": topic["caption"], "run_as": actor,
                                    "automatic": int(bool(setting.get("auto_approve")))})
            self.store.commit()

    def _step(self, company: str, setting: dict, actor: str, targets: list, item: dict) -> None:
        name = item["name"]
        try:
            self._advance(company, setting, actor, targets, item)
            self.store.commit()
        except SalesAgentError as exc:
            self._close(name, "failed", exc.message_for_user)
        except Exception as exc:  # noqa: BLE001 - detail may hold a URL or token: a plain message only
            self.log_error("Sales Agent autopilot failed", exc)
            self._close(name, "failed", GENERIC)

    def _close(self, name: str, status: str, message: str) -> None:
        self.store.rollback()
        self.store.update_item(name, status=status, message=(message or "")[:300])
        self.store.commit()

    def _set(self, item: dict, **fields) -> None:
        if any(item.get(k) != v for k, v in fields.items()):
            item.update(fields)
            self.store.update_item(item["name"], **fields)

    def _advance(self, company: str, setting: dict, actor: str, targets: list, item: dict) -> None:
        late = self.clock() > float(item.get("scheduled_for") or 0) + rules.EXPIRE_SECONDS
        has_posts = any(item.get(p) for _c, _f, p in rules.CHANNEL_FIELDS)
        if item["status"] in ("posting", "waiting_post_approval") and has_posts:
            if late and item["status"] == "waiting_post_approval":
                left = self._cancel_posts(company, actor, item)
                return self._set(item, status="skipped",
                                 message=left or "The post was not approved in time, so it was not posted.")
            return self._follow_posts(company, actor, item)
        if late:
            return self._set(item, status="skipped",
                             message="This was not ready or approved in time, so it was not posted.")
        if not item.get("job"):
            ref = self.media.create_generation(company, actor, MediaGenerationRequest(
                brief=item["brief"], asset_type="image", language=setting.get("language") or "English",
                aspect_ratio=setting.get("aspect_ratio") or "1:1", idempotency_key=item["name"][:64]))
            return self._set(item, job=ref.job_id, status="generating", message="")
        job = self.media.repo.get_job(item["job"])
        if not job or job["company"] != company:
            return self._set(item, status="failed", message="The picture job cannot be found.")
        if job["status"] in ("queued", "generating", "quality_check"):
            return self._set(item, status="generating")
        if not job.get("asset"):
            if job["status"] == "cancelled":
                return self._set(item, status="skipped", message="The picture was stopped.")
            return self._set(item, status="failed",
                             message=(job.get("error_message") or "The picture could not be made.")[:300])
        self._set(item, asset=job["asset"], revision=int(job["revision"]))
        row = self.media.repo.get_revision(job["asset"], int(job["revision"])) or {}
        if row.get("approval_status") == "approved":
            return self._post(company, setting, actor, targets, item)
        if row.get("approval_status") == "rejected" or job["status"] == "cancelled":
            return self._set(item, status="skipped", message="The picture was not approved.")
        decision = self.media.repo.get_approval(job["asset"], int(job["revision"]))
        if decision and decision.get("decision") == "approve":           # approved; saving to Drive is not finished
            if job["status"] == "failed" and not self.media.get_job(company, actor, job["name"])["can_retry_upload"]:
                return self._set(item, status="failed", message="The picture could not be saved to Google Drive.")
            return self._set(item, status="saving", message="Saving the approved picture to Google Drive.")
        if row.get("quality_status") == "failed":
            notes = str(row.get("quality_notes") or "").splitlines()
            return self._set(item, status="failed",
                             message=("The picture failed an automatic check. " + (notes[0] if notes else ""))[:300])
        if not (item.get("automatic") and setting.get("auto_approve")):
            return self._set(item, status="waiting_approval",
                             message="Waiting for a manager to approve the picture.")
        brand, _row = self.media._brand(company)
        reasons = rules.auto_approve_blockers(row, item["caption"], item["brief"], brand)
        if reasons:
            return self._set(item, status="waiting_approval", message=f"Waiting for a person: {reasons[0]}"[:300])
        try:
            self.media.decide_approval(company, actor, job["asset"], int(job["revision"]), "approve", APPROVE_COMMENT)
        except ValidationFailed:
            row = self.media.repo.get_revision(job["asset"], int(job["revision"])) or {}
            if row.get("approval_status") in ("approved", "rejected"):
                return None                        # a person decided at the same moment: follow that next run
            raise
        self.store.commit()
        after = self.media.repo.get_revision(job["asset"], int(job["revision"])) or {}
        if after.get("approval_status") != "approved":
            return self._set(item, status="saving", message="Saving the approved picture to Google Drive.")
        return self._post(company, setting, actor, targets, item)

    def _post(self, company: str, setting: dict, actor: str, targets: list, item: dict) -> None:
        brand, _row = self.media._brand(company)
        automatic = bool(item.get("automatic") and setting.get("auto_approve")) and not \
            rules.banned_claims_in(f"{item['caption']}\n{item['brief']}", brand)
        problems, made = [], 0
        for channel, account, publication in targets:
            try:
                name = item.get(publication)
                if not name:
                    name = self.publishing.create(company, actor, item["asset"], int(item["revision"]), channel,
                                                  account, item["caption"])["name"]
                    self._set(item, **{publication: name})
                    self.store.commit()
                status = self.publishing.get(company, actor, name)["status"]
                if automatic and status in ("draft", "pending_approval"):
                    when = max(float(item.get("scheduled_for") or 0), self.clock() + 90)
                    self.publishing.schedule(company, actor, name, when)
                elif status == "draft":
                    self.publishing.submit(company, actor, name)
                made += 1
            except SalesAgentError as exc:
                problems.append(f"{channel}: {exc.message_for_user}")
                self._set(item, **{publication: ""})       # not followed: an unsent draft is all that is left
        if not made:
            return self._set(item, status="failed", message=(" ".join(problems) or GENERIC)[:300])
        self._set(item, status="posting" if automatic else "waiting_post_approval",
                  message=(" ".join(problems) or ("" if automatic else
                           "A manager has to approve the post in the Approval Inbox."))[:300])

    def _follow_posts(self, company: str, actor: str, item: dict) -> None:
        rows = [self.publishing.get(company, actor, item[p]) for _c, _f, p in rules.CHANNEL_FIELDS if item.get(p)]
        status, message = rules.publication_outcome(rows)
        if not message and status in ("posting", "posted"):
            message = item.get("message") or ""          # keep what another channel could not do
        self._set(item, status=status, message=message[:300])


__all__ = ["AutopilotService", "AutopilotStore", "APPROVE_COMMENT"]
