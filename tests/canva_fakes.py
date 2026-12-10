"""Fakes for the Canva API tests: reuses the Frappe stub from media_fakes and adds an in-memory CanvaService.

No bench is needed. The stubs are installed only while the API module is imported and called.
"""
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from media_fakes import ADMIN, MANAGER, NOBODY, USER, FrappeThrow, frappe_stub  # noqa: E402,F401

from reckon_sales_agent.contracts import PermissionDenied, ValidationFailed  # noqa: E402
from reckon_sales_agent.contracts.canva import CanvaConnectionView, CanvaDesignView  # noqa: E402


class HeaderResponse:
    """werkzeug's Response keeps the headers it is given; media_fakes' stand-in does not."""

    def __init__(self, response=None, status=200, headers=None, **kw):
        self.body, self.status, self.headers = response, status, dict(headers or {})


EDIT_URL = "https://www.canva.com/design/DAF123/edit?token-like=1"


class FakeCanvaService:
    """Company-scoped in-memory CanvaService. Foreign records look missing, like the real one must."""

    def __init__(self):
        self.calls = []
        self.connected = {}   # company -> state
        self.designs = {}     # name -> (company, CanvaDesignView)
        self.approved = {}    # asset name -> company (only approved pictures may be edited)
        self.fail = None
        self.oauth_url = "https://www.canva.com/api/oauth/authorize?state=abc"
        self.edit_url = EDIT_URL
        self.finished = []

    def _guard(self, what, company):
        self.calls.append((what, company))
        if self.fail:
            raise self.fail

    def connection_status(self, company, user):
        self._guard("status", company)
        return CanvaConnectionView(state=self.connected.get(company, "not_connected"), account_label="Sam's Canva",
                                   plan_hint="")

    def start_oauth(self, company, user):
        self._guard("start", company)
        return self.oauth_url

    def finish_oauth(self, state, code):
        self.calls.append(("finish", None))
        if self.fail:
            raise self.fail
        if state != "good-state":
            raise ValidationFailed("The sign-in took too long. Please start again.")
        self.finished.append((state, code))
        return CanvaConnectionView(state="connected")

    def disconnect(self, company, user):
        self._guard("disconnect", company)
        self.connected.pop(company, None)
        return CanvaConnectionView(state="not_connected")

    def edit_in_canva(self, company, user, asset, revision):
        self._guard("edit", company)
        if self.approved.get(asset) != company:
            raise PermissionDenied("You do not have access to that record.")
        name = f"CD-{len(self.designs) + 1}"
        view = CanvaDesignView(name=name, source_asset=asset, source_revision=revision, canva_design_id="DAF123",
                               edit_url="https://www.canva.com/stored-old-link", status="open", created_at="2026-12-10")
        self.designs[name] = (company, view)
        return view

    def get_edit_link(self, company, user, design):
        self._guard("link", company)
        row = self.designs.get(design)
        if not row or row[0] != company:
            raise PermissionDenied("You do not have access to that record.")
        return row[1].model_copy(update={"edit_url": self.edit_url})

    def bring_back(self, company, user, design, fmt="png"):
        self._guard("bring_back", company)
        row = self.designs.get(design)
        if not row or row[0] != company:
            raise PermissionDenied("You do not have access to that record.")
        self.last_format = fmt
        return {"asset": row[1].source_asset, "revision": row[1].source_revision + 1, "approval_status": "pending_approval",
                "download_url": "https://canva-export.example/secret", "access_token": "nope"}

    def list_designs(self, company, user, asset=None):
        self._guard("list", company)
        return [v for c, v in self.designs.values() if c == company and (asset is None or v.source_asset == asset)]


@contextmanager
def canva_api(service=None, roles=USER, company="Acme", user="u@example.com"):
    """Yield (module, service, state) with the stubs in place and the seams pointed at the fake service."""
    state = {"roles": set(roles)}
    service = service or FakeCanvaService()
    stubs = frappe_stub(state)
    stubs["werkzeug.wrappers"].Response = HeaderResponse
    stubs["frappe"].db = SimpleNamespace(commit=lambda: state.__setitem__("commits", state.get("commits", 0) + 1),
                                         rollback=lambda: state.__setitem__("rollbacks", state.get("rollbacks", 0) + 1))
    with patch.dict(sys.modules, stubs):
        sys.modules.pop("reckon_sales_agent.api_v1_canva", None)
        import reckon_sales_agent.api_v1_canva as mod

        stubs["frappe"].session.user = user
        with patch.object(mod, "default_canva_service", lambda: service), patch.object(mod, "_company", lambda: company):
            yield mod, service, state
    sys.modules.pop("reckon_sales_agent.api_v1_canva", None)
