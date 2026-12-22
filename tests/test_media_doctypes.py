import json
import py_compile
import unittest
from pathlib import Path

from media_world import World

from reckon_sales_agent.contracts.media import MediaGenerationRequest

ROOT = Path(__file__).parents[1] / "reckon_sales_agent"
DOCTYPES = ROOT / "reckon_sales_agent" / "doctype"
NAMES = {"media_asset": "Media Asset", "media_asset_revision": "Media Asset Revision",
         "media_generation_job": "Media Generation Job", "media_generation_usage": "Media Generation Usage", "media_run_log": "Media Run Log",
         "media_approval": "Media Approval", "brand_profile": "Brand Profile", "model_registry": "Model Registry"}
FORBIDDEN_TYPES = {"Attach", "Attach Image", "Long Text", "Text Editor", "Markdown Editor", "HTML Editor", "Code",
                   "Signature", "JSON", "Geolocation"}


def load(folder):
    return json.loads((DOCTYPES / folder / f"{folder}.json").read_text(encoding="utf-8"))


class DocTypeShapeTests(unittest.TestCase):
    def test_every_doctype_exists_with_a_controller(self):
        for folder, title in NAMES.items():
            doc = load(folder)
            self.assertEqual((doc["name"], doc["module"]), (title, "Reckon Sales Agent"))
            self.assertTrue((DOCTYPES / folder / f"{folder}.py").is_file())
            self.assertTrue((DOCTYPES / folder / "__init__.py").is_file())
            py_compile.compile(str(DOCTYPES / folder / f"{folder}.py"), doraise=True)

    def test_company_field_is_a_required_link_except_the_registry(self):
        for folder in NAMES:
            fields = {f["fieldname"]: f for f in load(folder)["fields"]}
            if folder == "model_registry":
                self.assertNotIn("company", fields)
                continue
            company = fields["company"]
            self.assertEqual((company["fieldtype"], company["options"], company.get("reqd")), ("Link", "Company", 1), folder)

    def test_no_field_can_hold_media_or_free_content(self):
        for folder in NAMES:
            for field in load(folder)["fields"]:
                self.assertNotIn(field["fieldtype"], FORBIDDEN_TYPES, f"{folder}.{field['fieldname']}")

    def test_field_order_matches_fields_and_names_are_unique(self):
        for folder in NAMES:
            doc = load(folder)
            names = [f["fieldname"] for f in doc["fields"]]
            self.assertEqual(names, doc["field_order"])
            self.assertEqual(len(names), len(set(names)), folder)

    def test_permissions(self):
        registry = load("model_registry")["permissions"]
        self.assertEqual({p["role"] for p in registry if p.get("write")}, {"System Manager"})
        approval = load("media_approval")["permissions"]
        self.assertFalse([p for p in approval if p.get("write") or p.get("delete")])
        for folder in NAMES:
            if folder in ("model_registry", "brand_profile"):
                continue
            tenant = [p for p in load(folder)["permissions"] if p["role"].startswith("Reckon Sales Agent")]
            self.assertTrue(tenant and not [p for p in tenant if p.get("write") or p.get("create") or p.get("delete")], folder)

    def test_asset_holds_only_the_drive_reference(self):
        fields = {f["fieldname"] for f in load("media_asset")["fields"]}
        self.assertTrue({"drive_file_id", "checksum_sha256", "current_revision", "approval_status"} <= fields)
        revision = {f["fieldname"] for f in load("media_asset_revision")["fields"]}
        self.assertTrue({"revision", "approval_status", "approved_by", "approved_on", "checksum_sha256"} <= revision)

    def test_status_options_match_the_contract(self):
        from reckon_sales_agent.contracts.media import ApprovalStatus, JobStatus

        for folder, field, contract in (("media_asset", "approval_status", ApprovalStatus),
                                        ("media_asset_revision", "approval_status", ApprovalStatus),
                                        ("media_generation_job", "status", JobStatus)):
            options = next(f["options"] for f in load(folder)["fields"] if f["fieldname"] == field).split("\n")
            self.assertEqual(options, list(contract.__args__), folder)


class ServiceWritesExistingFieldsTests(unittest.TestCase):
    """Every field the service writes must exist in the DocType, or a bench save would fail."""

    def test_all_written_fields_exist(self):
        w = World()
        self.addCleanup(w.cleanup)
        svc = w.service
        svc.create_carousel("acme", "usr@acme", MediaGenerationRequest(brief="Tips for a faster checkout", asset_type="carousel"), 3)
        ref = svc.create_generation("acme", "usr@acme", MediaGenerationRequest(brief="A bakery window in spring"))
        w.run_queue()
        asset = w.repo.jobs[ref.job_id]["asset"]
        svc.decide_approval("acme", "mgr@acme", asset, 1, "approve")
        svc.create_variation("acme", "usr@acme", asset, "make the sky darker")
        w.run_queue()
        svc.decide_approval("acme", "mgr@acme", asset, 2, "reject", "no")
        for kind, folder in (("job", "media_generation_job"), ("asset", "media_asset"),
                             ("revision", "media_asset_revision"), ("approval", "media_approval"),
                             ("usage", "media_generation_usage")):
            fields = {f["fieldname"] for f in load(folder)["fields"]} | {"name"}
            self.assertEqual(w.repo.written[kind] - fields, set(), kind)

    def test_brand_and_registry_fields_the_service_reads_exist(self):
        brand = {f["fieldname"] for f in load("brand_profile")["fields"]}
        self.assertTrue({"colours", "tone", "do_rules", "dont_rules", "banned_claims", "logo_required",
                         "logo_drive_file_id", "monthly_media_budget", "allowed_providers", "allow_cross_retention"} <= brand)
        registry = {f["fieldname"] for f in load("model_registry")["fields"]}
        self.assertTrue({"provider", "model", "tier", "enabled", "availability", "price_per_image", "effective_from",
                         "languages", "supports_reference", "priority", "retention_policy", "tenant_allowlist"} <= registry)

    def test_processing_job_fields_set_by_the_service_exist(self):
        proc = {f["fieldname"] for f in json.loads((DOCTYPES / "media_processing_job" / "media_processing_job.json")
                                                   .read_text(encoding="utf-8"))["fields"]}
        self.assertTrue({"output_folder_id", "temp_file", "mime_type", "expected_sha256", "idempotency_key",
                         "operation", "connection"} <= proc)


class MediaCodeInvariantTests(unittest.TestCase):
    def test_pure_media_modules_do_not_import_frappe_or_sdks(self):
        pure = ["media/service.py", "media/quality.py", "media/budget.py", "media/skills.py", "media/approval.py",
                "media/brand.py", "media/carousel.py", "media/prompting.py", "media/ports.py", "media/usage_media.py",
                "providers/media/base.py", "providers/media/registry.py", "providers/media/routing.py",
                "providers/media/fake.py", "providers/media/factory.py"]
        for rel in pure:
            text = (ROOT / rel).read_text(encoding="utf-8")
            for banned in ("import frappe", "from frappe", "import openai", "from openai", "from google", "import google"):
                self.assertNotIn(banned, text, f"{rel}: {banned}")

    def test_sdks_are_imported_only_inside_their_adapter_and_lazily(self):
        for rel, needle in (("providers/media/image_openai.py", "import openai"),
                            ("providers/media/image_gemini.py", "from google")):
            for line in (ROOT / rel).read_text(encoding="utf-8").splitlines():
                if needle in line:
                    self.assertTrue(line.startswith(" "), f"{rel}: SDK import must be inside a function: {line}")

    def test_media_code_never_logs_keys_or_bytes(self):
        import re

        for path in list((ROOT / "media").glob("*.py")) + list((ROOT / "providers" / "media").glob("*.py")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if line.lstrip().startswith("#"):
                    continue
                self.assertFalse(re.search(r"(print|logger?\.\w+|log_error|frappe\.logger)\(.*(api_key|secret|\.data\b)", line, re.I),
                                 f"{path.name}:{number}: {line.strip()}")


if __name__ == "__main__":
    unittest.main()
