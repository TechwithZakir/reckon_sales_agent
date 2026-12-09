"""Fakes for the Media Studio API tests: a Frappe stub, a werkzeug Response stub and an in-memory MediaService.

No bench is needed. The stubs are installed only while the API module is imported and called, so other tests that
assert Frappe is not loaded are not affected.
"""
import sys
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.contracts import (  # noqa: E402
    MediaAssetView,
    MediaGenerationRequest,
    MediaJobRef,
    PermissionDenied,
    ValidationFailed,
)

ADMIN = {"Reckon Sales Agent Admin"}
MANAGER = {"Reckon Sales Agent Manager"}
USER = {"Reckon Sales Agent User"}
NOBODY = {"Guest"}


class FrappeThrow(Exception):
    def __init__(self, message, exc):
        super().__init__(message)
        self.message, self.exc = message, exc


class FakeResponse:
    """Just enough of werkzeug.wrappers.Response."""

    def __init__(self, response=None, status=200, mimetype=None, direct_passthrough=False, **kw):
        self.chunks, self.status, self.mimetype, self.headers = response, status, mimetype, {}


def frappe_stub(state):
    frappe = ModuleType("frappe")
    frappe.PermissionError = type("PermissionError", (Exception,), {})
    frappe.ValidationError = type("ValidationError", (Exception,), {})
    frappe._ = lambda text: text

    def throw(message, exc=Exception):
        raise FrappeThrow(str(message), exc)

    frappe.throw = throw
    frappe.whitelist = lambda *a, **k: (lambda fn: setattr(fn, "_whitelist", k) or fn)
    frappe.session = SimpleNamespace(user="u@example.com")
    frappe.get_roles = lambda: list(state["roles"])
    rl = ModuleType("frappe.rate_limiter")

    def rate_limit(limit, seconds):
        def deco(fn):
            fn._rate = (limit, seconds)
            return fn
        return deco

    rl.rate_limit = rate_limit
    frappe.rate_limiter = rl
    wz = ModuleType("werkzeug")
    wzw = ModuleType("werkzeug.wrappers")
    wzw.Response = FakeResponse
    wz.wrappers = wzw
    return {"frappe": frappe, "frappe.rate_limiter": rl, "werkzeug": wz, "werkzeug.wrappers": wzw}


class FakeMediaService:
    """Company-scoped in-memory service. Foreign records look missing, like the real one must."""

    def __init__(self):
        self.calls = []
        self.assets = {}   # name -> (company, MediaAssetView)
        self.jobs = {}     # id -> (company, dict)
        self.files = {}    # name -> bytes
        self.fail = None
        self.estimate = None

    def _guard(self, what, company):
        self.calls.append((what, company))
        if self.fail:
            raise self.fail

    def add_asset(self, company, name, status="pending_approval", mime="image/png", filename="pic.png", revision=1):
        view = MediaAssetView(name=name, asset_type="image", filename=filename, mime_type=mime,
                              drive_file_id="DRIVEID-SECRET", revision=revision, approval_status=status,
                              created_by="u", created_at="2026-12-09", quality_notes=["Text is readable."])
        self.assets[name] = (company, view)
        self.files[name] = b"\x89PNG-bytes"

    def create_generation(self, company, user, request: MediaGenerationRequest):
        self._guard("create", company)
        job = f"JOB-{len(self.jobs) + 1}"
        self.jobs[job] = (company, {"job_id": job, "status": "queued", "brief": request.brief, "internal_token": "x"})
        self.last_request = request
        return MediaJobRef(job_id=job, status="queued", estimated_cost=0.04, approval_required=True, trace_id="t1")

    def estimate_cost(self, company, user, request):
        self._guard("estimate", company)
        return {"estimated_cost": 0.04} if self.estimate is None else self.estimate

    def get_job(self, company, user, job_id):
        self._guard("get_job", company)
        row = self.jobs.get(job_id)
        if not row or row[0] != company:
            raise PermissionDenied("You do not have access to that record.")
        return dict(row[1])

    def cancel_job(self, company, user, job_id):
        self._guard("cancel", company)
        self.get_job(company, user, job_id)
        return MediaJobRef(job_id=job_id, status="cancelled", trace_id="t2")

    def list_assets(self, company, user, campaign=None, approval_status=None, limit=50):
        self._guard("list", company)
        rows = [v for c, v in self.assets.values() if c == company]
        if approval_status:
            rows = [v for v in rows if v.approval_status == approval_status]
        return rows[:limit]

    def get_asset(self, company, user, asset):
        self._guard("get_asset", company)
        row = self.assets.get(asset)
        if not row or row[0] != company:
            raise PermissionDenied("You do not have access to that record.")
        return row[1]

    def decide_approval(self, company, user, asset, revision, decision, comment=""):
        self._guard("decide", company)
        view = self.get_asset(company, user, asset)
        if revision != view.revision:
            raise ValidationFailed("This picture has a newer version. Look at that one instead.")
        view = view.model_copy(update={"approval_status": "approved" if decision == "approve" else "rejected"})
        self.assets[asset] = (company, view)
        self.last_decision = (decision, comment)
        return view

    def open_asset(self, company, user, asset):
        self._guard("open", company)
        self.get_asset(company, user, asset)
        return iter([self.files[asset][:4], self.files[asset][4:]])


@contextmanager
def api(service=None, roles=USER, company="Acme", user="u@example.com"):
    """Yield (module, service, state) with the stubs in place and the seams pointed at the fake service."""
    state = {"roles": set(roles)}
    service = service or FakeMediaService()
    stubs = frappe_stub(state)
    with patch.dict(sys.modules, stubs):
        sys.modules.pop("reckon_sales_agent.api_v1_media", None)
        import reckon_sales_agent.api_v1_media as mod

        stubs["frappe"].session.user = user
        with patch.object(mod, "default_media_service", lambda: service), patch.object(mod, "_company", lambda: company):
            yield mod, service, state
    sys.modules.pop("reckon_sales_agent.api_v1_media", None)
