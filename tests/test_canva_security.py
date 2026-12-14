"""Canva security and design-conformance gaps found in the S4 audit (the main suites are test_canva_*.py)."""
import json
import unittest
from pathlib import Path

from canva_world import new_world
from test_canva_client import PUBLIC, Resp, client

from reckon_sales_agent.contracts.canva import CANVA_SCOPES
from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.media.canva import export as export_mod
from reckon_sales_agent.media.canva.credentials import REQUIRED_SCOPES, missing_scopes
from reckon_sales_agent.providers.canva import check_download_url

ROOT = Path(__file__).parents[1] / "reckon_sales_agent" / "reckon_sales_agent" / "doctype"
USER = "usr@acme"


class ScopeTests(unittest.TestCase):
    def test_polling_an_upload_needs_asset_read_so_it_is_required(self):
        self.assertIn("asset:read", REQUIRED_SCOPES)
        self.assertTrue(set(CANVA_SCOPES) <= set(REQUIRED_SCOPES))
        self.assertEqual(missing_scopes(CANVA_SCOPES), ["asset:read"])
        self.assertEqual(missing_scopes(REQUIRED_SCOPES), [])


class UrlTrickTests(unittest.TestCase):
    def test_userinfo_lookalike_and_numeric_hosts_are_refused(self):
        for bad in ("https://x.canva.com@evil.example.com/a", "https://evilcanva.com/a", "https://canva.com@127.0.0.1/a",
                    "https://2130706433/a", "https://0x7f.0.0.1/a", "https://x.canva.com.evil.example.com/a",
                    "https://x.canva.com:443@evil.example.com/a", "https://x.canva.com\\@evil.example.com/a",
                    "javascript:alert(1)", "file:///etc/passwd", "//x.canva.com/a"):
            with self.assertRaises(ValidationFailed, msg=bad):
                check_download_url(bad, resolver=PUBLIC)

    def test_mapped_and_special_addresses_are_refused(self):
        for address in ("::ffff:10.0.0.1", "::ffff:127.0.0.1", "0.0.0.0", "100.64.0.1", "224.0.0.1", "fe80::1", "64:ff9b::a00:1"):
            with self.assertRaises(ValidationFailed, msg=address):
                check_download_url("https://x.canva.com/a", resolver=lambda h, a=address: [a])

    def test_every_redirect_hop_is_resolved_again(self):
        seen = []

        def resolver(host):
            seen.append(host)
            return ["10.0.0.9"] if host == "y.canva.com" else ["93.184.216.34"]

        c, http = client(Resp(302, headers={"Location": "https://y.canva.com/b"}), resolver=resolver)
        with self.assertRaises(ValidationFailed):
            c.download("https://x.canva.com/a")
        self.assertEqual((seen, len(http.requests)), (["x.canva.com", "y.canva.com"], 1))

    def test_no_request_follows_redirects_on_its_own_and_none_sends_cookies(self):
        c, http = client(Resp(200, chunks=[b"x"]))
        c.download("https://x.canva.com/a")
        self.assertIs(http.requests[0][2]["allow_redirects"], False)
        self.assertNotIn("cookies", http.requests[0][2])


class DesignFieldTests(unittest.TestCase):
    def test_canva_design_has_the_design_8_4_fields(self):
        fields = {f["fieldname"]: f for f in json.loads((ROOT / "canva_design" / "canva_design.json").read_text("utf-8"))["fields"]}
        for name in ("company", "campaign", "source_asset", "source_revision", "canva_design_id", "exported_drive_file_id",
                     "exported_revision", "status"):
            self.assertIn(name, fields)
        self.assertEqual(fields["status"]["options"].split("\n"), ["open", "exporting", "exported", "failed", "expired"])
        self.assertFalse(any(f.get("unique") for f in fields.values()))             # many designs per picture
        self.assertNotIn("edit_url", fields)                                       # the link expires; never stored

    def test_every_field_the_repo_writes_exists_in_the_doctype(self):
        fields = {f["fieldname"] for f in json.loads((ROOT / "canva_design" / "canva_design.json").read_text("utf-8"))["fields"]}
        src = (Path(__file__).parents[1] / "reckon_sales_agent" / "media" / "canva" / "frappe_ports.py").read_text("utf-8")
        line = [x for x in src.splitlines() if x.startswith("DESIGN_FIELDS")][0]
        written = set(__import__("re").findall(r'"(\w+)"', line + src.split(line)[1].split(")")[0]))
        self.assertTrue(written <= fields | {"creation"}, written - fields)


class ExportRecordTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(self)
        self.svc = self.w.service
        self.asset, self.rev = self.w.seed_revision("acme", campaign="Spring")

    def test_design_and_export_record_campaign_and_the_exported_drive_file(self):
        view = self.svc.edit_in_canva("acme", USER, self.asset, self.rev)
        self.assertEqual(self.w.designs.rows[view.name]["campaign"], "Spring")
        out = self.svc.bring_back("acme", USER, view.name, "png")
        row = self.w.designs.rows[view.name]
        self.assertEqual((out["status"], row["status"], row["exported_revision"]), ("exported", "exported", 2))
        new = self.w.repo.get_revision(self.asset, 2)
        self.assertEqual(row["exported_drive_file_id"], new["drive_file_id"])
        self.assertNotEqual(new["drive_file_id"], self.w.repo.get_revision(self.asset, 1)["drive_file_id"])

    def test_poll_waits_get_longer_up_to_a_cap(self):
        self.w2 = new_world(self, polls_before_ready=6, poll_seconds=120.0)
        asset, rev = self.w2.seed_revision("acme")
        view = self.w2.service.edit_in_canva("acme", USER, asset, rev)
        waits = []
        real = self.w2.deps.sleep
        self.w2.deps.sleep = lambda s: (waits.append(s), real(s))[1]
        self.w2.service.bring_back("acme", USER, view.name, "png")
        self.assertGreaterEqual(len(waits), 5)
        self.assertEqual(waits, sorted(waits))
        self.assertLessEqual(max(waits), export_mod.POLL_MAX_INTERVAL)
        self.assertGreater(waits[-1], waits[0])


class CrossTenantDesignTests(unittest.TestCase):
    def test_foreign_company_cannot_open_export_or_list_a_design(self):
        w = new_world(self)
        asset, rev = w.seed_revision("acme")
        view = w.service.edit_in_canva("acme", USER, asset, rev)
        for call in (lambda: w.service.get_edit_link("beta", "usr@beta", view.name),
                     lambda: w.service.bring_back("beta", "usr@beta", view.name),
                     lambda: w.service.list_designs("beta", "usr@beta", asset),
                     lambda: w.service.edit_in_canva("beta", "usr@beta", asset, rev)):
            with self.assertRaises(PermissionDenied):
                call()
        self.assertEqual(w.service.list_designs("beta", "usr@beta"), [])
        self.assertEqual([c for c in w.canva.calls if c[0] in ("start_export", "get_design")], [])


if __name__ == "__main__":
    unittest.main()


class FakeSignInTests(unittest.TestCase):
    def test_fake_sign_in_returns_to_this_site_and_real_mode_is_unchanged(self):
        from urllib.parse import parse_qs, urlparse

        from reckon_sales_agent.providers.canva import CanvaAuth
        from reckon_sales_agent.providers.canva_fake import FakeCanvaAuth

        cb = "https://erpdev.example/api/method/reckon_sales_agent.api_v1_canva.oauth_callback"
        url = FakeCanvaAuth(REQUIRED_SCOPES, redirect_uri=cb).authorization_url("STATE.x", "v")
        parts = urlparse(url)
        self.assertEqual(f"{parts.scheme}://{parts.netloc}{parts.path}", cb)
        self.assertEqual(parse_qs(parts.query), {"code": ["fake-code"], "state": ["STATE.x"]})
        self.assertTrue(FakeCanvaAuth(REQUIRED_SCOPES).authorization_url("s", "v").startswith("https://www.canva.com/"))
        real = CanvaAuth("id", "secret", cb, REQUIRED_SCOPES, http=object()).authorization_url("s", "v" * 43)
        self.assertTrue(real.startswith("https://www.canva.com/api/oauth/authorize?"))
        self.assertIn("code_challenge_method=S256", real)
