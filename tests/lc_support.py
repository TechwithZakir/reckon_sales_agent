"""LC1 test world: the in-memory Frappe of ``conv_ca1_support`` plus what the Save to Reckon API needs (users, roles, token
store hooks, request headers, a stub ``werkzeug``). No bench, no network. Two Companies: Acme Ltd (A) and Other Ltd (B)."""
from __future__ import annotations

import importlib
import json
import sys
import types
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from conv_ca1_support import BASE, World  # noqa: E402

A, B = "Acme Ltd", "Other Ltd"
PEPPER = "test-pepper-not-a-secret"


class Counters:
    """In-memory limit counters that follow ``LCWorld.ts`` instead of the wall clock."""

    def __init__(self, world):
        from reckon_sales_agent.leadcapture.limits import MemoryCounters

        self.inner = MemoryCounters(lambda: world.ts)

    def hit(self, key, ttl):
        return self.inner.hit(key, ttl)

    def get(self, key):
        return self.inner.get(key)


class LCWorld(World):
    def __init__(self):
        super().__init__()
        self.ts = BASE.timestamp()          # epoch seconds the limiter sees
        self.headers: dict[str, str] = {}
        self.request = types.SimpleNamespace(method="GET", content_type="application/json", content_length=None, args={},
                                             _data=b"", get_data=lambda cache=True: self.request._data)
        self.keys = {A: "KEY-A", B: ""}
        self.details_calls: list = []
        self.search_calls: list = []
        self.activity: list = []
        self.ledger = {A: 0, B: 0}
        self.limit = {A: 1000, B: 1000}
        self.fail_places = None
        self.candidates: list = []
        self.detail: object = None
        self.module_names: list[str] = []
        self._stubs: dict = {}

    # ------------------------------------------------------------------ build
    def standard_site(self):
        super().standard_site()
        for company, code in ((A, "Bangladesh"), (B, "Bangladesh")):
            self.tables["Company"][company]["country"] = code
            self.tables["Sales Agent Settings"][company]["leadcapture_enabled"] = 1
        for user, roles, company in (("rahim@a.com", ["Reckon Sales Agent User"], A),
                                     ("boss@a.com", ["Reckon Sales Agent Manager"], A),
                                     ("sara@a.com", ["Reckon Sales Agent User"], A),
                                     ("bob@b.com", ["Reckon Sales Agent User"], B),
                                     ("chief@b.com", ["Reckon Sales Agent Manager"], B)):
            self.add("User", user, enabled=1, full_name=user.split("@")[0].title())
            self.roles[user] = roles
            self.add("Tenant User Assignment", f"TUA-{user}", user=user, company=company, active=1)
        f = self.frappe
        f.conf = {"leadcapture_token_pepper": PEPPER}
        f.local.request_ip = "10.0.0.1"
        f.local.conf = f.conf
        f.set_user = lambda user: setattr(self, "user", user)
        f.request = self.request
        f.get_request_header = lambda name, default=None: self.headers.get(name, default)
        f.whitelist = lambda **kw: (lambda fn: fn)
        f.DuplicateEntryError = f.DuplicateEntryError
        f.__dict__.setdefault("get_roles", f.get_roles)
        self.before_insert["Sales Extension Token"] = lambda d: d.__setitem__("name", d["token_id"])
        self.before_insert["Sales Capture Receipt"] = lambda d: d.__setitem__("name", d["receipt_key"])
        self.unique["Sales Extension Token"] = ["token_id"]
        self.unique["Sales Capture Receipt"] = ["receipt_key"]
        return self

    def install(self):
        super().install()
        self._saved_stub = {k: sys.modules.get(k) for k in ("werkzeug", "werkzeug.wrappers")}
        wz, wrappers = types.ModuleType("werkzeug"), types.ModuleType("werkzeug.wrappers")

        class Response:
            def __init__(self, body="", status=200, mimetype="text/plain"):
                self.data, self.status_code, self.mimetype, self.headers = body, status, mimetype, {}

        wrappers.Response = Response
        wz.wrappers = wrappers
        sys.modules["werkzeug"], sys.modules["werkzeug.wrappers"] = wz, wrappers
        return self

    def uninstall(self):
        for key, old in self._saved_stub.items():
            if old is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = old
        super().uninstall()

    def wire(self):
        """Import the feature under the fake and replace what needs a real site: quota, entitlement, Places, counters, logs."""
        from reckon_sales_agent import usage
        from reckon_sales_agent.leadcapture import limits, places, service, store

        self.usage, self.service, self.store, self.places, self.limits = usage, service, store, places, limits
        world = self

        def reserve(company, usage_type, quantity=1, reference=None):
            if world.ledger[company] + quantity > world.limit[company]:
                raise usage.QuotaExceeded("limit")
            world.ledger[company] += quantity

        service.reserve = reserve
        service.get_used = lambda company, usage_type: world.ledger[company]
        service.get_limit = lambda company, usage_type: world.limit[company]
        service.assert_entitled = lambda company: world.entitled(company)
        service.log_activity = lambda company, action, reference=None, summary="", **k: world.activity.append(
            (company, action, summary, world.user))
        service.places_key = lambda company: world.keys.get(company, "")
        service.clock = lambda: world.ts
        service.set_counters(Counters(self))
        self.entitled = lambda company: None

        class Connector:
            FIELD_POLICY = {"persist": True, "retention_days": 30, "crm_sync": False, "attribution": "Google Maps"}

            @staticmethod
            def parse_maps_reference(url, title=""):
                from reckon_sales_agent.connectors import places_lookup
                return places_lookup.parse_maps_reference(url, title)

            @staticmethod
            def search_reference(api_key, name, lat, lng, region, session=None):
                world.search_calls.append((api_key, name, lat, lng, region))
                if world.fail_places:
                    raise world.fail_places
                return list(world.candidates)

            @staticmethod
            def place_details(api_key, place_id, session=None):
                world.details_calls.append((api_key, place_id))
                if world.fail_places:
                    raise world.fail_places
                return world.detail

        places.connector = lambda: Connector
        return self

    # ------------------------------------------------------------------ helpers
    def advance(self, seconds=0, days=0):
        self.ts += seconds + days * 86400
        self.clock += timedelta(seconds=seconds, days=days)

    def issue(self, user="rahim@a.com", company=A, label="Laptop"):
        issued = self.store.issue(company, user, label, self.clock)
        return issued["token"], issued["token_id"]

    def bearer(self, token):
        self.headers["Authorization"] = f"Bearer {token}"

    def prospects(self, company=None):
        rows = self.rows("Sales Prospect")
        return [r for r in rows if company is None or r.get("company") == company]

    def candidate(self, place_id="ChIJplace0001", name="Dhaka Fresh Foods", address="House 4, Dhanmondi, Dhaka"):
        from reckon_sales_agent.connectors.places_lookup import PlaceCandidate

        return PlaceCandidate(place_id, name, address, 23.78, 90.41, "Grocery store", "https://maps.example/x",
                              "2026-12-14T09:00:00+00:00", "2027-01-13T09:00:00+00:00")

    def place_detail(self, place_id="ChIJplace0001", website="https://dhakafresh.example", phone="+8801711000000"):
        from reckon_sales_agent.connectors.places_lookup import PlaceDetails

        return PlaceDetails(place_id, website, phone, phone, 4.5, 20, "2026-12-14T09:00:00+00:00", "2027-01-13T09:00:00+00:00")

    # ------------------------------------------------------------------ HTTP
    def api(self):
        return importlib.import_module("reckon_sales_agent.api_v1_leadcapture")

    def call(self, fn, method="GET", body=None, query=None, **headers):
        """Call one real whitelisted function; returns (status, parsed JSON, response headers)."""
        api = self.api()
        self.request.method = method
        self.request.args = query or {}
        self.request._data = json.dumps(body or {}).encode()
        for k, v in headers.items():
            self.headers[k.replace("_", "-")] = v
        out = getattr(api, fn)()
        return out.status_code, json.loads(out.data), out.headers
