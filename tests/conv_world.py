"""CA5: the two-Company world every Conversation Agent safety test builds on. No bench, no network.

Built on ``conv_ca1_support.World`` (the in-memory stand-in for Frappe). It adds, for each of two Companies:

* four people (admin, manager, agent, viewer), the agent and viewer members of every inbox and of one team;
* one inbox per visibility mode (``All members``, ``Assigned and team``, ``Assigned only``);
* in every inbox four conversations (assigned to the agent, assigned to the manager, in the team, unassigned), each with a
  customer message and a private note;
* a prospect, a contact profile, a note, a survey, an AI answer and a visitor session per Company, so erase / export /
  retention tests have something to remove.

``expected_visible`` is the oracle the matrix tests compare the real code with. It is written from design section 13,
not from ``permissions.py``, so a mistake in one is caught by the other.

Also here: ``captured_logs`` (collect everything the app logs or sends to ``frappe.log_error``) and ``known_finding``
(marks a test that documents a real defect found in CA5; see docs/security/conversation-agent-test-matrix.md).
"""
from __future__ import annotations

import io
import logging
import sys
import types
import unittest
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from datetime import timezone  # noqa: E402

import conv_ca1_support as S  # noqa: E402

A, B = "Acme Ltd", "Other Ltd"
COMPANIES = (A, B)
ROLES = ("admin", "manager", "agent", "viewer")
MODES = ("All members", "Assigned and team", "Assigned only")
MODE_KEY = {"All members": "ALL", "Assigned and team": "TEAM", "Assigned only": "ONLY"}
KINDS = ("mine", "manager", "team", "free")     # who a conversation is assigned to
T0 = S.BASE


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def tag(company: str) -> str:
    return "a" if company == A else "b"


def user_of(role: str, company: str) -> str:
    return f"{role}.{tag(company)}@x.com"


def inbox_of(mode: str, company: str) -> str:
    return f"IN-{tag(company).upper()}-{MODE_KEY[mode]}"


def team_of(company: str) -> str:
    return f"TEAM-{tag(company).upper()}"


def expected_visible(role: str, mode: str, kind: str) -> bool:
    """Design 13, written out. ``kind``: mine = assigned to the agent, manager = assigned to the manager, team = assigned
    to the manager but in the agent's team, free = unassigned. For the viewer "mine" means nobody (the viewer is never
    assigned), so the same rows are simply "someone else's"."""
    if role in ("admin", "manager"):
        return True
    if mode == "All members":
        return True
    if mode == "Assigned only":
        return role == "agent" and kind == "mine"
    # Assigned and team
    if kind == "free":
        return True
    if kind == "mine":
        return role == "agent"
    if kind == "team":
        return role == "agent"  # the viewer is in no team
    return False


class TwoCompanyWorld:
    """``self.w`` is the in-memory site; ``install()`` / ``uninstall()`` wrap it like ``conv_ca1_support.World``."""

    def __init__(self):
        self.w = S.World().standard_site()
        self.conv: dict[tuple[str, str, str], str] = {}     # (company, mode, kind) -> conversation name
        self.msg: dict[tuple[str, str, str], tuple[str, str]] = {}   # same key -> (customer message, private note)
        self.prospect: dict[str, str] = {}
        self._n = 0

    # ------------------------------------------------------------------ lifecycle
    def install(self):
        self.w.install()
        self.build()
        return self

    def uninstall(self):
        self.w.uninstall()

    # ------------------------------------------------------------------ building
    def person(self, user: str, role_name: str, company: str, inboxes=(), teams=()):
        w = self.w
        w.add("User", user, enabled=1, full_name=user.split("@")[0].title())
        w.roles[user] = [role_name]
        w.add("Tenant User Assignment", f"TUA-{user}", user=user, company=company, active=1)
        for inbox in inboxes:
            w.tables.setdefault("Conv Inbox Member", {})[f"M-{user}-{inbox}"] = {
                "name": f"M-{user}-{inbox}", "parent": inbox, "parenttype": "Conv Inbox", "user": user}
        for team in teams:
            w.tables.setdefault("Conv Team Member", {})[f"TM-{user}-{team}"] = {
                "name": f"TM-{user}-{team}", "parent": team, "parenttype": "Conv Team", "user": user}

    def build(self):
        from reckon_sales_agent import constants as C

        w = self.w
        def new_doc(doctype):
            doc = S.Doc(w, {"doctype": doctype})
            doc["flags"] = types.SimpleNamespace()
            return doc
        w.frappe.new_doc = new_doc
        real_exists = w.frappe.db.exists

        def exists(doctype, filters=None, *a, **k):
            if doctype == "DocType":  # every Conversation Agent DocType is installed on the real site
                return filters if isinstance(filters, str) else True
            return real_exists(doctype, filters)
        w.frappe.db.exists = exists
        role_name = {"admin": C.ADMIN_ROLE, "manager": C.MANAGER_ROLE, "agent": C.USER_ROLE, "viewer": C.VIEWER_ROLE}
        for company in COMPANIES:
            w.add("Conv Team", team_of(company), company=company, title="Sales")
            inboxes = [inbox_of(m, company) for m in MODES]
            for mode in MODES:
                w.add("Conv Inbox", inbox_of(mode, company), company=company, title=f"{mode} inbox", channel_type="Website",
                      enabled=1, visibility_mode=mode, auto_assignment="Off", assistant_mode="Off", csat_enabled=0,
                      reopen_window_hours=0, allow_attachments=0)
            for role in ROLES:
                restricted = role in ("agent", "viewer")
                self.person(user_of(role, company), role_name[role], company, inboxes if restricted else (),
                            (team_of(company),) if role == "agent" else ())
            prospect = w.add("Sales Prospect", f"PRO-{tag(company).upper()}", company=company)
            self.prospect[company] = prospect["name"]
            w.add("Conv Contact Profile", f"CCP-{tag(company)}", company=company, prospect=prospect["name"],
                  attributes_json='{"plan": "gold"}', consent_state="Given", preferred_language="en", blocked=0)
            w.add("Conv Contact Note", f"CCN-{tag(company)}", company=company, prospect=prospect["name"],
                  note=f"Private note about customer {tag(company)}")
            for mode in MODES:
                for kind in KINDS:
                    self._conversation(company, mode, kind)
            conv0 = self.conv[(company, MODES[0], "mine")]
            w.add("Conv CSAT", f"CSAT-{tag(company)}", company=company, conversation=conv0, prospect=prospect["name"],
                  token_hash=f"hash-{tag(company)}", requested_at=T0, expires_at=T0 + timedelta(days=7), rating=5)
            w.add("Conv AI Answer", f"ANS-{tag(company)}", company=company, conversation=conv0,
                  answer_text=f"Answer for {tag(company)}", cost_estimate=0.01)
            w.add("Conv Read State", f"RS-{tag(company)}", company=company, conversation=conv0, user=user_of("agent", company))
            w.add("Conv Visitor Session", f"VS-{tag(company)}", company=company, session_id=f"S{tag(company)}" * 12,
                  inbox=inbox_of(MODES[0], company), ip_hash="h", blocked=0, token_version=1)
            w.add("Conv Label", f"LAB-{tag(company)}", company=company, title=f"Label {tag(company)}")
            w.add("Conv Canned Response", f"CAN-{tag(company)}", company=company, short_code=f"hi{tag(company)}",
                  content="Hello")
        return self

    def _conversation(self, company, mode, kind):
        w = self.w
        self._n += 1
        t = tag(company)
        assigned = {"mine": user_of("agent", company), "manager": user_of("manager", company),
                    "team": user_of("manager", company), "free": None}[kind]
        team = team_of(company) if kind == "team" else None
        name = f"SC-{t.upper()}{self._n:03d}"
        w.add("Sales Conversation", name, company=company, inbox=inbox_of(mode, company), prospect=self.prospect[company],
              title=f"Conv {name}", status="Open", priority="None", assigned_to=assigned, team=team, display_id=self._n,
              last_activity_at=T0 + timedelta(minutes=self._n), unread_for_agent=0, sla_state="None",
              last_message_preview=f"preview {name}", csat_state="None")
        m1 = w.add("Sales Chat Message", f"MSG-{name}-1", company=company, conversation=name, prospect=self.prospect[company],
                   message_type="Incoming", private=0, sender_type="Contact", body_text=f"Customer words {name}",
                   text=f"Customer words {name}", delivery_status="Received")["name"]
        m2 = w.add("Sales Chat Message", f"MSG-{name}-2", company=company, conversation=name, prospect=self.prospect[company],
                   message_type="Note", private=1, sender_type="Agent", body_text=f"Private note {name}",
                   text=f"Private note {name}", delivery_status="None")["name"]
        self.conv[(company, mode, kind)] = name
        self.msg[(company, mode, kind)] = (m1, m2)

    # ------------------------------------------------------------------ messaging helpers
    def prepare_messaging(self, channel_type: str = "Website", window_hours=None):
        """Wire a fake channel adapter into ``messages`` and make intake use stub contacts, like the CA1 tests do.
        Returns the adapter. Call after ``install()``."""
        import conv_fakes as F

        from reckon_sales_agent.conversations import intake, messages

        adapter = F.FakeChannelAdapter(channel_type, window_hours=window_hours)
        messages._adapter = lambda _channel_type: adapter
        self.w.unique["Sales Chat Message"] = ["external_id"]
        self.side_effects: list[str] = []

        def contact(company, inbound, channel):
            name = f"P-{company}-{inbound.sender_ref}"
            if not self.w.tables.get("Sales Prospect", {}).get(name):
                self.w.add("Sales Prospect", name, company=company, business_name=inbound.sender_name or "Visitor")
            return name

        intake._contact = contact
        intake._legacy_side_effects = lambda *a, **k: self.side_effects.append("legacy")
        for company in COMPANIES:
            for conv in self.names_of(company):
                row = self.w.row("Sales Conversation", conv)
                row.setdefault("last_inbound_at", T0)
                row["last_inbound_at"] = row.get("last_inbound_at") or T0
                row["ai_mode"] = "Company default"
        return adapter

    def inbound(self, ext="m1", text="Hello there", inbox=None, thread="t1", sender="v1", channel="Website", **kw):
        from reckon_sales_agent.conversations.types import InboundMessage

        base = dict(channel=channel, inbox=inbox or inbox_of(MODES[0], A), external_id=ext, thread_ref=thread, sender_ref=sender,
                    sender_name="Visitor", sender_email=None, sender_phone=None, text=text, html=None, at=T0.replace(tzinfo=None) if False else _utc(T0))
        base.update(kw)
        return InboundMessage(**base)

    def messages_of(self, company: str, **where):
        return [m for m in self.w.rows("Sales Chat Message")
                if m.get("company") == company and all(m.get(k) == v for k, v in where.items())]

    # ------------------------------------------------------------------ helpers for tests
    def ctx(self, user: str):
        from reckon_sales_agent.conversations import permissions

        return permissions.user_ctx(user)

    def names_of(self, company: str) -> set[str]:
        return {v for (c, _m, _k), v in self.conv.items() if c == company}

    def other(self, company: str) -> str:
        return B if company == A else A


class KnownFinding(Exception):
    pass


def known_finding(ticket: str, summary: str):
    """Mark a test that proves a real defect CA5 found (feature code is not CA5's to fix). It is an expected failure,
    so CI stays green while the finding is open; the day the defect is fixed the test reports "unexpected success",
    which tells the lead to delete this decorator. ``ticket`` is the id in the findings table."""
    def wrap(fn):
        fn.__doc__ = f"[{ticket}] {summary}. {fn.__doc__ or ''}".strip()
        return unittest.expectedFailure(fn)
    return wrap


@contextmanager
def captured_logs(world=None):
    """Everything logged through ``logging`` or ``frappe.log_error`` while the block runs, as one string (for the
    "no token, IP or message body in logs" checks). Yields a callable returning the text so far."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setLevel(logging.DEBUG)
    root = logging.getLogger()
    old = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    try:
        def text() -> str:
            parts = [stream.getvalue()]
            if world is not None:
                parts += [f"{t}\n{m}" for t, m in world.errors]
            return "\n".join(parts)
        yield text
    finally:
        root.removeHandler(handler)
        root.setLevel(old)


# --------------------------------------------------------------------------- the guest HTTP shell


class GuestHttp:
    """Runs the real guest endpoints of ``api_v1_conversations_public`` (their body reading, size checks, JSON errors and
    response headers) against the in-memory widget world, with a stub ``frappe`` and ``werkzeug`` just for the call.

    ``call("widget_send", {...})`` returns ``(status, parsed body, headers)``. ``raw=`` sends exact bytes;
    ``content_type=`` and ``content_length=`` can lie, like an attacker's client."""

    def __init__(self, widget_world):
        import types

        self.ww = widget_world
        self.errors: list[tuple] = []
        self.headers_in: dict[str, str] = {}
        self.request = types.SimpleNamespace(content_type="text/plain", content_length=None, _data=b"",
                                             get_data=lambda cache=False: self.request._data)
        self._saved: dict = {}
        self._added: list[str] = []
        self.module = None

    def __enter__(self):
        import importlib
        import types

        frappe = types.ModuleType("frappe")
        frappe.whitelist = lambda **kw: (lambda fn: fn)
        frappe.request = self.request
        frappe.get_request_header = lambda name: self.headers_in.get(name)
        frappe.log_error = lambda title=None, message=None, **k: self.errors.append((title, message))
        frappe.set_user = lambda user: None
        frappe.db = types.SimpleNamespace(commit=lambda: None, rollback=lambda: None, get_value=lambda *a, **k: None)
        frappe.local = types.SimpleNamespace(site="test.local", conf={})
        frappe.conf = {}
        frappe._ = lambda text, *a, **k: text
        frappe.PermissionError = type("PermissionError", (Exception,), {})
        frappe.ValidationError = type("ValidationError", (Exception,), {})
        frappe.DoesNotExistError = type("DoesNotExistError", (Exception,), {})
        frappe.DuplicateEntryError = type("DuplicateEntryError", (Exception,), {})
        frappe.throw = lambda message, exc=None, **k: (_ for _ in ()).throw((exc or frappe.ValidationError)(message))
        limiter = types.ModuleType("frappe.rate_limiter")
        limiter.rate_limit = lambda **kw: (lambda fn: fn)
        frappe.rate_limiter = limiter
        utils = types.ModuleType("frappe.utils")
        utils.now_datetime = lambda: self.ww.clock.now
        utils.get_url = lambda: "https://desk.example.com"
        frappe.utils = utils
        wz = types.ModuleType("werkzeug")
        wrappers = types.ModuleType("werkzeug.wrappers")

        class Response:
            def __init__(self, body="", status=200, mimetype="text/plain"):
                self.data, self.status_code, self.mimetype, self.headers = body, status, mimetype, {}

        wrappers.Response = Response
        wz.wrappers = wrappers
        stubs = {"frappe": frappe, "frappe.rate_limiter": limiter, "frappe.utils": utils, "werkzeug": wz,
                 "werkzeug.wrappers": wrappers}
        for name, mod in stubs.items():
            self._saved[name] = sys.modules.get(name)
            sys.modules[name] = mod
        for name in ("reckon_sales_agent.api_v1_conversations_public", "reckon_sales_agent.conversations.widget.store"):
            self._saved[name] = sys.modules.pop(name, None)
        self.module = importlib.import_module("reckon_sales_agent.api_v1_conversations_public")
        self.module.frappe_services = lambda: self.ww.svc
        self.module.ip_hash_today = lambda: self.ip
        self.ip = "ip1"
        return self

    def __exit__(self, *exc):
        for name, old in self._saved.items():
            if old is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old
        parent = sys.modules.get("reckon_sales_agent.conversations.widget")
        if parent is not None and "reckon_sales_agent.conversations.widget.store" not in sys.modules:
            if hasattr(parent, "store"):
                delattr(parent, "store")
        return False

    def call(self, function: str, body=None, raw: bytes | None = None, content_type: str = "text/plain",
             content_length: int | None = None, ip: str = "ip1"):
        import json as _json

        data = raw if raw is not None else _json.dumps(body if body is not None else {}).encode("utf-8")
        self.request.content_type = content_type
        self.request.content_length = len(data) if content_length is None else content_length
        self.request._data = data
        self.ip = ip
        response = getattr(self.module, function)()
        try:
            parsed = _json.loads(response.data)
        except ValueError:
            parsed = None
        return response.status_code, parsed, dict(response.headers)
