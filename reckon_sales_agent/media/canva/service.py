"""CanvaService (contracts.md section 14) assembled from the OAuth, design and export services.

Everything runs on the caller's thread (request or RQ worker): no thread is started and no database access happens
elsewhere. The Company always comes from the server session.
"""

from __future__ import annotations

from reckon_sales_agent.contracts.canva import CanvaConnectionView, CanvaDesignView, ExportFormat
from reckon_sales_agent.media.canva.deps import CanvaDeps
from reckon_sales_agent.media.canva.designs import DesignService
from reckon_sales_agent.media.canva.export import ExportService
from reckon_sales_agent.media.canva.oauth import CanvaOAuth


class CanvaServiceImpl:
    def __init__(self, deps: CanvaDeps, oauth: CanvaOAuth):
        self.deps, self.oauth = deps, oauth
        self._designs, self._exports = DesignService(deps), ExportService(deps)

    # -- connection ----------------------------------------------------------------------------------------
    def connection_status(self, company: str, user: str) -> CanvaConnectionView:
        self.deps.guard(company, user, "view")
        record = self.deps.credentials.repo.get(company)
        if record is None or record.tokens is None or record.state == "not_connected":
            return CanvaConnectionView(state="not_connected")
        return CanvaConnectionView(state=record.state, account_label=record.account_label)

    def start_oauth(self, company: str, user: str) -> str:
        self.deps.guard(company, user, "create")
        return self.oauth.start(company, user)

    def finish_oauth(self, state: str, code: str, session_user: str | None = None,
                     session_company: str | None = None) -> CanvaConnectionView:
        """The company and user come from the signed state and the server-held nonce. Pass the session's own user and
        company when known: a mismatch is refused."""
        return self.oauth.finish(state, code, session_user, session_company)

    def disconnect(self, company: str, user: str) -> CanvaConnectionView:
        self.deps.guard(company, user, "approve")
        return self.oauth.disconnect(company)

    # -- designs -------------------------------------------------------------------------------------------
    def edit_in_canva(self, company: str, user: str, asset: str, revision: int) -> CanvaDesignView:
        return self._designs.edit_in_canva(company, user, asset, revision)

    def get_edit_link(self, company: str, user: str, design: str) -> CanvaDesignView:
        return self._designs.get_edit_link(company, user, design)

    def list_designs(self, company: str, user: str, asset: str | None = None) -> list[CanvaDesignView]:
        return self._designs.list_designs(company, user, asset)

    def bring_back(self, company: str, user: str, design: str, fmt: ExportFormat = "png") -> dict:
        return self._exports.bring_back(company, user, design, fmt)

    # -- worker and scheduler ------------------------------------------------------------------------------
    def complete_export(self, design: str) -> dict:
        return self._exports.complete_export(design)

    def sweep(self) -> dict:
        return self._exports.sweep()


def build_canva_service() -> CanvaServiceImpl:
    """The service wired to Frappe, Drive and Canva. Imports Frappe lazily."""
    from reckon_sales_agent.media.canva.frappe_ports import build

    return build()


def run_canva_export(design: str, kind: str = "export") -> None:
    """RQ job: ``frappe.enqueue("reckon_sales_agent.media.canva.service.run_canva_export", design=...)``."""
    build_canva_service().complete_export(design)


def sweep() -> None:
    """Scheduler job (the lead registers it in hooks.py): finish or fail exports whose worker died."""
    build_canva_service().sweep()


__all__ = ["CanvaServiceImpl", "build_canva_service", "run_canva_export", "sweep"]
