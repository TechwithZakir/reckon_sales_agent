"""Shared dependencies and guards for the Canva design and export services."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from reckon_sales_agent.contracts.canva import CanvaDesignView, CanvaSettings
from reckon_sales_agent.contracts.errors import PermissionDenied
from reckon_sales_agent.media.canva.credentials import CanvaCredentials
from reckon_sales_agent.media.canva.ports import DesignRepo, Enqueue
from reckon_sales_agent.media.ports import MediaChecks, MediaRepo

IDEMPOTENCY_WINDOW = 3600          # seconds: the same (asset, revision, user) reuses its open design
DEFAULT_CAMPAIGN = "General"


def _iso(epoch: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(epoch))


@dataclass
class CanvaDeps:
    media: MediaRepo
    checks: MediaChecks
    storage: Any                      # StorageService (Drive)
    workspaces: Any                   # WorkspaceManager
    credentials: CanvaCredentials
    client: Any                       # CanvaClient
    designs: DesignRepo
    enqueue: Enqueue
    settings: CanvaSettings = field(default_factory=CanvaSettings)
    clock: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    poll_seconds: float = 20.0         # how long bring_back waits in the request before handing over to the worker
    export_valid_seconds: float = 23 * 3600   # Canva keeps export results 24 hours

    def guard(self, company: str, user: str, action: str) -> None:
        """Company live, subscription active, user allowed in that Company. Fails closed, same rules as Media Studio."""
        if not company or not user:
            raise PermissionDenied("Choose a company first.", "company or user missing")
        if not self.checks.company_active(company):
            raise PermissionDenied("This company is not active.", "company inactive")
        if not self.checks.entitled(company):
            raise PermissionDenied("The Sales Agent subscription is not active.", "not entitled")
        if not self.checks.user_can(company, user, action):
            raise PermissionDenied("You do not have permission to do this.", f"{user} cannot {action}")

    def asset(self, company: str, name: str) -> dict:
        row = self.media.get_asset(name) if name else None
        if not row or row["company"] != company:
            raise PermissionDenied("That picture cannot be found.", f"{name} not in {company}")
        return row

    def design(self, company: str, name: str) -> dict:
        row = self.designs.get(name) if name else None
        if not row or row["company"] != company:            # same answer for missing and someone else's
            raise PermissionDenied("That Canva design cannot be found.", f"{name} not in {company}")
        return row

    def view(self, row: dict, edit_url: str = "") -> CanvaDesignView:
        return CanvaDesignView(name=row["name"], source_asset=row["source_asset"], source_revision=int(row["source_revision"]),
                               canva_design_id=row["canva_design_id"], edit_url=edit_url, status=row["status"],
                               created_at=str(row.get("creation") or ""))

    def job_id(self) -> str:
        return f"canva-{uuid.uuid4().hex[:20]}"
