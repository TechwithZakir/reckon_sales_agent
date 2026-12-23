"""A small in-memory stand-in for ``frappe`` so the CA1 services can be exercised without a bench (tests only).

It is deliberately narrow: documents are plain dicts per DocType, filters support the operators the services use, and
nothing here proves what a real MariaDB does (unique indexes, locks, rollbacks): CI's migrate job and a bench run still
have to. What it does prove is the service logic: who sees what, what is written, what is skipped, what stays after a
later step fails.
"""
from __future__ import annotations

import sys
import types
from datetime import datetime, timedelta
from typing import Any

BASE = datetime(2026, 12, 14, 9, 0, 0)


class DocMissing(Exception):
    pass


class _Dict(dict):
    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError:
            return None

    def __setattr__(self, key, value):
        self[key] = value


def _matches(row: dict, clause) -> bool:
    field, op, value = clause
    actual = row.get(field)
    if op == "=":
        return actual == value
    if op == "!=":
        return actual != value
    if op == "in":
        return actual in (value or [])
    if op == "not in":
        return actual not in (value or [])
    if op == "is":
        return bool(actual) if value == "set" else not actual
    if op in (">", "<", ">=", "<="):
        if actual is None:        # Frappe wraps the column in IFNULL(x, year 1): empty is older than everything
            return op in ("<", "<=")
        return {">": actual > value, "<": actual < value, ">=": actual >= value, "<=": actual <= value}[op]
    if op == "between":
        return actual is not None and value[0] <= actual <= value[1]
    if op in ("like", "not like"):
        needle = str(value).strip("%").lower()
        hit = needle in str(actual or "").lower()
        return hit if op == "like" else not hit
    raise AssertionError(f"fake frappe: operator {op!r} not supported")


def _clauses(filters) -> list:
    if filters in (None, {}, []):
        return []
    if isinstance(filters, dict):
        out = []
        for field, value in filters.items():
            if isinstance(value, (list, tuple)) and value and isinstance(value[0], str) and value[0] in (
                    "in", "not in", "!=", "=", ">", "<", ">=", "<=", "like", "between", "is"):
                out.append([field, value[0], value[1]])
            elif isinstance(value, (list, tuple)):
                out.append([field, "in", list(value)])
            else:
                out.append([field, "=", value])
        return out
    return [list(c) for c in filters]


class Doc(_Dict):
    """A document: item access like a dict and attribute access like Frappe's."""

    def __init__(self, world, data):
        super().__init__(data)
        object.__setattr__(self, "_world", world)

    def _store(self):
        return self._world.tables.setdefault(self["doctype"], {})

    def insert(self, ignore_permissions=False, **_kw):
        world = self._world
        hook = world.before_insert.get(self["doctype"])
        if hook:
            hook(self)
        world.n += 1
        if not self.get("name"):
            self["name"] = f"{self['doctype'][:4].upper().replace(' ', '')}-{world.n:05d}"
        for unique in world.unique.get(self["doctype"], []):
            if self.get(unique) and any(r.get(unique) == self[unique] for r in self._store().values()):
                raise world.frappe.DuplicateEntryError(self["doctype"])
        self.setdefault("creation", world.tick())
        self["modified"] = world.tick()
        row = {k: v for k, v in self.items() if not isinstance(v, list)}
        self._store()[self["name"]] = row
        world.inserted.append((self["doctype"], self["name"]))
        return self

    def save(self, **_kw):
        self["modified"] = self._world.tick()
        self._store()[self["name"]] = {k: v for k, v in self.items() if not isinstance(v, list)}
        return self

    def db_set(self, field, value=None, **_kw):
        values = field if isinstance(field, dict) else {field: value}
        self.update(values)
        self._store()[self["name"]].update(values)

    def reload(self):
        self.update(self._store()[self["name"]])
        return self

    def get(self, key, default=None):
        return super().get(key, default)


class World:
    """One fake site. ``install()`` puts a fake ``frappe`` in ``sys.modules``; ``uninstall()`` removes it again and
    forgets every reckon_sales_agent module imported meanwhile, so no other test sees the fake."""

    def __init__(self):
        self.tables: dict[str, dict[str, dict]] = {}
        self.n = 0
        self.clock = BASE
        self.inserted: list = []
        self.unique: dict[str, list[str]] = {}
        self.before_insert: dict[str, Any] = {}
        self.errors: list[tuple] = []
        self.realtime: list[tuple] = []
        self.enqueued: list[tuple] = []
        self.cache: dict[str, Any] = {}
        self.roles: dict[str, list[str]] = {}
        self.soft_delete = False
        self.user = "Administrator"
        self.fail_inserts: set[str] = set()
        self._saved_modules: dict = {}
        self._before: set = set()
        self.frappe = self._build()

    # ------------------------------------------------------------------ time and data helpers
    def tick(self):
        self.clock += timedelta(seconds=1)
        return self.clock

    def add(self, doctype: str, name: str | None = None, **fields) -> dict:
        self.n += 1
        name = name or f"{doctype[:4].upper().replace(' ', '')}-{self.n:05d}"
        row = {"doctype": doctype, "name": name, "creation": self.tick(), "modified": self.clock, **fields}
        self.tables.setdefault(doctype, {})[name] = {k: v for k, v in row.items() if not isinstance(v, list)}
        return row

    def rows(self, doctype: str) -> list[dict]:
        return list(self.tables.get(doctype, {}).values())

    def row(self, doctype: str, name: str) -> dict:
        return self.tables[doctype][name]

    # ------------------------------------------------------------------ the fake module
    def _find(self, doctype, filters):
        table = self.tables.get(doctype, {})
        if isinstance(filters, str):
            return [table[filters]] if filters in table else []
        clauses = _clauses(filters)
        return [r for r in table.values() if all(_matches(r, c) for c in clauses)]

    def _build(self):
        world = self
        frappe = types.ModuleType("frappe")

        class FrappeError(Exception):
            pass

        class ValidationError(FrappeError):
            pass

        class PermissionError_(FrappeError):  # noqa: N801
            pass

        class DuplicateEntryError(FrappeError):
            pass

        class DoesNotExistError(FrappeError):
            pass

        frappe.ValidationError = ValidationError
        frappe.PermissionError = PermissionError_
        frappe.DuplicateEntryError = DuplicateEntryError
        frappe.DoesNotExistError = DoesNotExistError
        frappe._dict = _Dict
        frappe._ = lambda text, *a, **k: text
        frappe.local = types.SimpleNamespace(response={}, site="test.local")

        def pick(row, fields, as_dict):
            if row is None:
                return None
            if isinstance(fields, str):
                return row.get(fields)
            if fields in (None, "*"):
                return _Dict(row)
            data = _Dict({f: row.get(f) for f in fields})
            return data if as_dict else tuple(row.get(f) for f in fields)

        def get_value(doctype, filters=None, fieldname="name", as_dict=False, for_update=False, **_kw):
            found = world._find(doctype, filters)
            return pick(found[0] if found else None, fieldname, as_dict)

        def exists(doctype, filters=None):
            found = world._find(doctype, filters)
            return found[0]["name"] if found else None

        def set_value(doctype, name, field, value=None, update_modified=True, **_kw):
            values = field if isinstance(field, dict) else {field: value}
            for row in world._find(doctype, name):
                row.update(values)
                if update_modified:
                    row["modified"] = world.tick()

        def count(doctype, filters=None):
            return len(world._find(doctype, filters))

        def get_all(doctype, filters=None, or_filters=None, fields=None, order_by=None, limit=None, pluck=None,
                    distinct=False, start=0, limit_page_length=None, limit_start=None, as_list=False, **_kw):
            rows = world._find(doctype, filters)
            if or_filters:
                rows = [r for r in rows if any(_matches(r, c) for c in _clauses(or_filters))]
            if order_by:
                for part in reversed([p.strip() for p in order_by.split(",") if p.strip()]):
                    bits = part.split()
                    desc = len(bits) > 1 and bits[1].lower() == "desc"
                    rows = sorted(rows, key=lambda r, f=bits[0]: (r.get(f) is None, r.get(f) or 0) if not isinstance(
                        r.get(f), str) else (False, r.get(f)), reverse=desc)
            start = start or limit_start or 0
            size = limit or limit_page_length
            if size:
                rows = rows[start:start + size]
            elif start:
                rows = rows[start:]
            if pluck:
                values = [r.get(pluck) for r in rows]
                return list(dict.fromkeys(values)) if distinct else values
            if fields and fields != ["*"]:
                return [_Dict({f: r.get(f) for f in fields}) for r in rows]
            return [_Dict(r) for r in rows]

        def get_doc(arg, name=None, **kw):
            if isinstance(arg, dict):
                data = dict(arg, **kw)
                if data["doctype"] in world.fail_inserts:
                    class Boom(Doc):
                        def insert(self, *a, **k):
                            raise RuntimeError("injected failure")
                    return Boom(world, data)
                return Doc(world, data)
            row = world.tables.get(arg, {}).get(name)
            if row is None:
                raise DoesNotExistError(f"{arg} {name}")
            return Doc(world, dict(row, doctype=arg))

        def delete_doc(doctype, name, **_kw):
            world.tables.get(doctype, {}).pop(name, None)

        db = types.SimpleNamespace(
            get_value=get_value, exists=exists, set_value=set_value, count=count, commit=lambda: None,
            has_column=lambda doctype, column: True, table_exists=lambda doctype: doctype in world.tables, savepoint=lambda name: None, rollback=lambda save_point=None: None, escape=lambda v: "'" + str(v) + "'",
            sql=lambda *a, **k: [], delete=lambda doctype, filters=None: [
                world.tables.get(doctype, {}).pop(r["name"]) for r in world._find(doctype, filters)] and None)
        frappe.db = db
        frappe.get_all = get_all
        frappe.get_list = get_all
        frappe.get_doc = get_doc
        frappe.get_cached_doc = get_doc
        frappe.delete_doc = delete_doc
        frappe.log_error = lambda title=None, message=None, **k: world.errors.append((title, message))
        frappe.clear_messages = lambda: None
        frappe.publish_realtime = lambda event, message=None, user=None, **k: world.realtime.append((event, message, user))
        frappe.enqueue = lambda method, **kw: world.enqueued.append((method, kw))
        frappe.get_roles = lambda user=None: world.roles.get(user or world.user, [])
        frappe.get_attr = lambda path: (_ for _ in ()).throw(ImportError(path))

        def throw(message, exc=None, **_kw):
            raise (exc or ValidationError)(message)

        frappe.throw = throw
        frappe.cache = types.SimpleNamespace(
            set_value=lambda key, value, expires_in_sec=None, **k: world.cache.__setitem__(key, value),
            get_value=lambda key, **k: world.cache.get(key))
        frappe.get_meta = lambda doctype: types.SimpleNamespace(
            has_field=lambda field: field != "deleted_on" or world.soft_delete)

        class Session:
            @property
            def user(self_inner):
                return world.user

        frappe.session = Session()
        utils = types.ModuleType("frappe.utils")
        utils.now_datetime = lambda: world.clock
        utils.get_datetime = lambda v=None: v if isinstance(v, datetime) else (
            datetime.fromisoformat(str(v)) if v else world.clock)
        utils.add_days = lambda d, n: d + timedelta(days=n)
        utils.add_to_date = lambda d, **kw: d + timedelta(**{k: v for k, v in kw.items() if k in (
            "days", "hours", "minutes", "seconds", "weeks")})
        utils.nowdate = lambda: world.clock.date().isoformat()
        utils.get_system_timezone = lambda: "UTC"
        utils.get_url = lambda: "https://desk.example.com"
        utils.escape_html = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        frappe.utils = utils
        rate = types.ModuleType("frappe.rate_limiter")
        rate.rate_limit = lambda **k: (lambda fn: fn)
        frappe.rate_limiter = rate
        self._extra = {"frappe.utils": utils, "frappe.rate_limiter": rate}
        return frappe

    # ------------------------------------------------------------------ install / uninstall
    KEEP = ("reckon_sales_agent", "reckon_sales_agent.constants", "reckon_sales_agent.conversations",
            "reckon_sales_agent.conversations.types", "reckon_sales_agent.conversations.errors")

    @staticmethod
    def _forget(name):
        parent, _, child = name.rpartition(".")
        if parent in sys.modules and hasattr(sys.modules[parent], child):  # else "from pkg import child" still finds it
            delattr(sys.modules[parent], child)

    def install(self):
        """Put the fake in place. Every app module (except the plain type modules) is set aside and imported afresh, so
        nothing a test patched, or a module that cached a real or fake ``frappe``, leaks between tests."""
        self._saved_modules = {k: sys.modules.get(k) for k in ("frappe", "frappe.utils", "frappe.rate_limiter")}
        self._set_aside = {}
        for name in [m for m in sys.modules if m.startswith("reckon_sales_agent") and m not in self.KEEP
                     and not m.startswith("reckon_sales_agent.contracts")]:
            self._set_aside[name] = sys.modules.pop(name)
            self._forget(name)
        self._before = set(sys.modules)
        sys.modules["frappe"] = self.frappe
        sys.modules.update(self._extra)
        return self

    def uninstall(self):
        for name in [m for m in sys.modules if m not in self._before and m.startswith("reckon_sales_agent")]:
            del sys.modules[name]
            self._forget(name)
        for name, module in self._set_aside.items():  # put the originals back, as they were
            sys.modules[name] = module
            parent, _, child = name.rpartition(".")
            if parent in sys.modules:
                setattr(sys.modules[parent], child, module)
        for key, old in self._saved_modules.items():
            if old is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = old

    # ------------------------------------------------------------------ a standard site
    def standard_site(self):
        """Two Companies, an inbox each, four people for company A (admin, manager, agent, viewer)."""
        for company in ("Acme Ltd", "Other Ltd"):
            self.add("Company", company)
            self.add("Sales Agent Settings", company, company=company, kill_switch=0, auto_assign=0, chat_agents="")
        self.add("Conv Inbox", "IN-A", company="Acme Ltd", title="Website chat", channel_type="Website", enabled=1,
                 visibility_mode="All members", auto_assignment="Off", assistant_mode="Off", csat_enabled=0,
                 reopen_window_hours=0, external_ref="widget-a")
        self.add("Conv Inbox", "IN-B", company="Other Ltd", title="Website chat", channel_type="Website", enabled=1,
                 visibility_mode="All members", auto_assignment="Off", assistant_mode="Off", csat_enabled=0,
                 reopen_window_hours=0, external_ref="widget-b")
        return self
