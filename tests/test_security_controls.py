"""17.3 unauthorised publishing, budget bypass, revoked Drive access and the storage invariants for Phases 3 to 5.

The policy module, budget ledger and Drive service are the real code. Only the stores and the Drive are in-memory.
"""
import ast
import math
import re
import unittest

from drive_fakes import RefreshError, make_world
from media_world import MemBudgetStore, MemMediaRepo
from s6_support import APP, doctype_inventory, parse, python_files, rel

from reckon_sales_agent.agents import policy
from reckon_sales_agent.contracts.errors import (
    BudgetExceeded,
    PermissionDenied,
    StorageNotConnected,
    ValidationFailed,
)
from reckon_sales_agent.media import budget as B


class PublishingPolicyTests(unittest.TestCase):
    def test_nothing_that_reaches_a_person_is_allowed_without_a_current_approval(self):
        for action in sorted(policy.CONTACT_ACTIONS):
            self.assertFalse(policy.decide(action, {}).allowed, action)
            self.assertFalse(policy.decide(action, {"approved": True, "approval_current": False}).allowed, action)
            self.assertFalse(policy.decide(action, {"approved": False}).allowed, action)

    def test_a_model_confidence_or_auto_flag_never_stands_in_for_approval(self):
        for action in sorted(policy.CONTACT_ACTIONS):
            for flag in ("confidence", "auto", "trusted", "score", "model_says_ok"):
                self.assertFalse(policy.decide(action, {flag: 1.0}).allowed, f"{action} accepted {flag}")

    def test_suppression_missing_consent_and_the_kill_switch_beat_an_approval(self):
        for action in sorted(policy.CONTACT_ACTIONS):
            base = {"approved": True, "approval_current": True, "within_limits": True, "channel_allows": True}
            self.assertTrue(policy.decide(action, base).allowed or action == "answer_routine_question", action)
            for blocker in ({"suppressed": True}, {"consent": False}, {"kill_switch": True}):
                self.assertEqual(policy.decide(action, {**base, **blocker}).outcome, policy.BLOCKED, (action, blocker))

    def test_unknown_actions_default_to_needing_a_person(self):
        self.assertEqual(policy.decide("some_new_action_nobody_listed").outcome, policy.NEEDS_APPROVAL)

    def test_publication_service_checks_approval_and_company_before_every_state_change(self):
        path = APP / "media" / "publishing" / "service.py"
        tree = parse(path)
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PublishingService")
        methods = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}
        for name in ("create", "submit", "publish_now", "schedule", "cancel", "retry"):
            calls = {ast.unparse(c.func) for c in ast.walk(methods[name]) if isinstance(c, ast.Call)}
            self.assertTrue(any(k in c for c in calls for k in ("_guard", "_authorise", "_row", "_approved_revision")),
                            f"PublishingService.{name} changes a publication without a permission check")
        worker = {ast.unparse(c.func) for c in ast.walk(methods["run_publication"]) if isinstance(c, ast.Call)}
        self.assertIn("self._preconditions", worker, "the worker must re-check approval, Company and kill switch itself")
        order = [ast.unparse(c.func) for c in ast.walk(methods["run_publication"]) if isinstance(c, ast.Call)]
        send = [i for i, c in enumerate(order) if "provider" in c.lower() or "publish" in c.lower() and "_" not in c.split(".")[-1][:1]]
        self.assertTrue(order.index("self._preconditions") < min(send or [999]))

    def test_only_the_approval_services_mark_a_media_revision_approved(self):
        allowed = {"media/service.py", "media/approval.py", "media/pack.py", "media/canva/designs.py",
                   "media/publishing/service.py", "media/publishing/states.py", "media/frappe_ports.py"}
        bad = []
        for path in python_files():
            if rel(path).startswith(("media/", "runtime/")) and rel(path) not in allowed:
                for node in ast.walk(parse(path)):
                    if isinstance(node, ast.keyword) and node.arg == "approval_status" \
                            and isinstance(node.value, ast.Constant) and node.value.value == "approved":
                        bad.append(f"{rel(path)}:{node.value.lineno}")
        self.assertEqual(bad, [], "Only decide_approval may set approval_status=approved")

    def test_an_agent_node_cannot_publish_or_send_by_itself(self):
        # The graph nodes call services; none of them may import a channel sender or provider publisher directly.
        for path in (APP / "runtime").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            for forbidden in ("providers.channels", "providers.twilio", "providers.brevo", "agents.social import",
                              "publishing.channels", "providers.sms", "providers.whatchimp"):
                self.assertNotIn(forbidden, text, f"{path.name} reaches {forbidden} without the approval service")


class BudgetBypassTests(unittest.TestCase):
    def setUp(self):
        self.store = MemBudgetStore(MemMediaRepo())

    def reserve(self, job, amount, company="acme", limit=1.0, job_limit=None):
        return B.reserve(self.store, company, job, "2026-12", "fake", "fake", amount, limit, job_limit)

    def test_two_jobs_cannot_both_spend_the_same_remaining_budget(self):
        self.reserve("j1", 0.6)
        with self.assertRaises(BudgetExceeded):
            self.reserve("j2", 0.6)
        self.assertEqual(B.spent(self.store, "acme", "2026-12"), 0.6)

    def test_repeating_a_job_keeps_one_reservation(self):
        a = self.reserve("j1", 0.5)
        self.assertEqual(self.reserve("j1", 0.5), a)
        self.assertEqual(B.spent(self.store, "acme", "2026-12"), 0.5)

    def test_one_companys_spend_never_uses_anothers_budget(self):
        self.reserve("j1", 0.9, company="acme")
        self.reserve("j2", 0.9, company="beta")
        self.assertEqual(B.spent(self.store, "beta", "2026-12"), 0.9)

    def test_negative_and_infinite_estimates_are_refused(self):
        for bad in (-0.01, float("-inf"), float("inf")):
            with self.assertRaises((ValidationFailed, BudgetExceeded), msg=repr(bad)):
                self.reserve(f"bad-{bad}", bad)
        self.assertEqual(B.spent(self.store, "acme", "2026-12"), 0.0)

    @unittest.expectedFailure
    def test_a_nan_estimate_is_refused(self):
        # Finding F-5 (media/budget.py reserve): ``nan < 0`` is False and ``spent + nan > limit`` is False, so a NaN
        # estimate is reserved and then poisons spent() with NaN, after which no comparison ever blocks. Remove the
        # decorator when reserve() rejects non-finite amounts.
        with self.assertRaises((ValidationFailed, BudgetExceeded)):
            self.reserve("bad-nan", float("nan"))

    @unittest.expectedFailure
    def test_a_negative_actual_cost_cannot_refund_the_budget(self):
        # Finding F-5 (media/budget.py reconcile): actual is not validated, so a negative provider-reported cost
        # lowers spend.
        name = self.reserve("j1", 0.5)
        B.reconcile(self.store, name, -5.0)
        self.assertGreaterEqual(B.spent(self.store, "acme", "2026-12"), 0.0, "a negative actual cost reduces spend (F-5)")

    def test_an_actual_cost_above_the_estimate_is_counted_and_blocks_the_next_job(self):
        name = self.reserve("j1", 0.1)
        B.reconcile(self.store, name, 0.95)
        with self.assertRaises(BudgetExceeded):
            self.reserve("j2", 0.1)

    def test_release_only_frees_a_reservation_never_a_reconciled_cost(self):
        name = self.reserve("j1", 0.5)
        B.reconcile(self.store, name, 0.5)
        B.release(self.store, name)
        self.assertEqual(B.spent(self.store, "acme", "2026-12"), 0.5)

    def test_the_per_job_limit_is_enforced_before_the_monthly_one(self):
        with self.assertRaises(BudgetExceeded):
            self.reserve("j1", 0.5, limit=100, job_limit=0.1)

    def test_remaining_never_goes_negative(self):
        name = self.reserve("j1", 0.1)
        B.reconcile(self.store, name, 9.0)
        self.assertEqual(B.remaining(self.store, "acme", "2026-12", 1.0), 0.0)
        self.assertFalse(math.isnan(B.remaining(self.store, "acme", "2026-12", 1.0)))


class RevokedDriveTests(unittest.TestCase):
    def setUp(self):
        def refresher(tokens):
            raise RefreshError("invalid_grant: Token has been expired or revoked.")

        self.service, self.conn, _f, self.drives, self.clock = make_world(("acme", "beta"), refresher=refresher)
        self.clock.now += 4000                                     # the access token has expired: a refresh is needed

    def test_every_drive_operation_fails_closed_with_a_reconnect_message_and_touches_nothing(self):
        beta_file = self.drives["beta"].add_foreign({"rsa_tenant": "beta"})
        operations = (lambda: self.service.ensure_folder("acme", "brand_assets", None),
                      lambda: self.service.get_reference("acme", beta_file),
                      lambda: list(self.service.open_stream("acme", beta_file)),
                      lambda: self.service.upload("acme", __file__, None, "key-12345678", "text/plain", "0" * 64),
                      lambda: self.service.select_root("acme", None))
        for operation in operations:
            with self.assertRaises(StorageNotConnected) as ctx:
                operation()
            self.assertEqual(ctx.exception.code, "reconnect")
            self.assertNotRegex(ctx.exception.message_for_user + ctx.exception.detail, r"ya29|refresh|invalid_grant: Token")
        self.assertEqual(self.drives["acme"].upload_calls, 0)
        self.assertEqual(self.service.connection_status("acme"), "revoked")

    def test_revoking_one_company_leaves_the_other_working(self):
        service, conn, _f, drives, _clock = make_world(("acme", "beta"))
        conn.rows["acme"].status = "Revoked"
        with self.assertRaises(StorageNotConnected):
            service.ensure_folder("acme", "brand_assets", None)
        service.select_root("beta")
        self.assertTrue(service.ensure_folder("beta", "brand_assets", None).folder_id)
        self.assertEqual(drives["acme"].upload_calls, 0)

    def test_a_company_cannot_open_a_file_that_belongs_to_another_company_even_when_connected(self):
        service, _c, _f, drives, _clock = make_world(("acme", "beta"))
        foreign = drives["acme"].add_foreign({"rsa_tenant": "beta"})
        with self.assertRaises(PermissionDenied):
            service.get_reference("acme", foreign)
        with self.assertRaises(PermissionDenied):
            list(service.open_stream("acme", foreign))


# ----------------------------------------------------------------------------------- storage invariants, phases 3 to 5

PHASE_DOCTYPE_PREFIXES = ("Media ", "Video ", "Canva ", "Publication", "Brand Profile", "Agent Execution")
BINARY_FIELD_TYPES = {"Attach", "Attach Image", "Signature", "Geolocation"}
BINARY_NAMES = re.compile(r"(_bytes|_base64|_b64|_blob|_binary|image_data|file_data|raw_data|pixels|thumbnail_data)$", re.I)


class StorageInvariantPhases3To5Tests(unittest.TestCase):
    def phase_doctypes(self):
        return {n: d for n, d in doctype_inventory().items() if n.startswith(PHASE_DOCTYPE_PREFIXES)}

    def test_no_media_doctype_can_hold_a_file_or_binary_blob(self):
        found = self.phase_doctypes()
        self.assertTrue({"Media Asset", "Media Asset Revision", "Video Generation Job", "Canva Design"} <= set(found))
        for name, definition in found.items():
            for field in definition["fields"]:
                self.assertNotIn(field["fieldtype"], BINARY_FIELD_TYPES, f"{name}.{field['fieldname']} can store a file")
                if field["fieldtype"] not in ("Int", "Float", "Data", "Check", "Link", "Select", "Small Text"):
                    self.assertIsNone(BINARY_NAMES.search(field["fieldname"]), f"{name}.{field['fieldname']} looks like stored media")
                if field["fieldtype"] in ("Data", "Small Text"):
                    self.assertIsNone(re.search(r"(_base64|_b64|_blob)$", field["fieldname"]), f"{name}.{field['fieldname']}")

    def test_media_revisions_keep_only_drive_ids_and_checksums(self):
        fields = {f["fieldname"] for f in doctype_inventory()["Media Asset Revision"]["fields"]}
        self.assertTrue({"drive_file_id", "checksum_sha256"} <= fields)

    def test_scratch_space_has_one_owner_the_workspace_manager(self):
        users = {rel(p) for p in python_files() if re.search(r"\b(mkdtemp|TemporaryDirectory|NamedTemporaryFile|gettempdir)\b",
                                                              p.read_text(encoding="utf-8"))}
        self.assertEqual(users, {"storage/frappe_adapters.py"}, "only the scratch-root helper may touch the OS temp folder")

    def test_media_code_writes_files_only_through_the_workspace(self):
        patterns = [re.compile(p) for p in (r"\bopen\([^)]*,\s*[\"'][wax]b?\+?[\"']", r"\.write_bytes\(", r"\.write_text\(",
                                             r"\bshutil\.(copy|copy2|copyfile|move|copytree)\(", r"\bos\.(rename|replace|makedirs|mkdir)\(",
                                             r"\.mkdir\(")]
        bad = []
        for path in python_files():
            r = rel(path)
            # media/video/ffmpeg.py writes only inside the job workspace it is handed (``self.workdir /``), checked below.
            if r.startswith(("media/", "providers/", "runtime/", "api_v1_")) and r not in (
                    "media/video/fake_runner.py", "media/video/ffmpeg.py"):
                for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                    if not line.lstrip().startswith("#") and "BytesIO" not in line and "wave.open(out" not in line \
                            and any(p.search(line) for p in patterns):
                        bad.append(f"{r}:{number}: {line.strip()}")
        self.assertEqual(bad, [])

    def test_ffmpeg_module_writes_only_inside_its_workdir(self):
        for number, line in enumerate((APP / "media" / "video" / "ffmpeg.py").read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\.write_text\(|\.write_bytes\(|os\.replace\(|os\.rename\(|open\([^)]*[\"'][wa]", line) \
                    and not line.lstrip().startswith("#"):
                self.assertIn("workdir", line, f"ffmpeg.py:{number} writes outside the job workdir: {line.strip()}")

    def test_fake_runner_writes_only_inside_the_workdir_it_is_given(self):
        text = (APP / "media" / "video" / "fake_runner.py").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"open\([\"'/]|Path\([\"'/]|gettempdir|expanduser")

    def test_no_provider_adapter_persists_a_returned_file_or_url(self):
        for path in [p for p in (APP / "providers").rglob("*.py")
                     if p.parent.name == "media" or any(w in p.name for w in ("canva", "video", "tts", "stt"))]:
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"frappe\.get_doc|frappe\.new_doc|save_file|save_url|\.insert\(", rel(path))

    def test_canva_and_video_services_never_hand_bytes_to_the_database_layer(self):
        for sub in ("media/canva", "media/video"):
            for path in (APP / sub).glob("*.py"):
                for node in ast.walk(parse(path)):
                    if isinstance(node, ast.Call) and ast.unparse(node.func).endswith(("db_set", "set_value", "insert")):
                        for arg in list(node.args) + [k.value for k in node.keywords]:
                            self.assertFalse(isinstance(arg, ast.Name) and arg.id in {"data", "content", "blob", "payload_bytes"},
                                             f"{rel(path)}:{node.lineno} stores media bytes")

    def test_no_object_storage_sdk_or_ftp_or_dropbox_client_anywhere(self):
        pattern = re.compile(r"\b(boto3|botocore|minio|s3fs|swiftclient|oss2|azure\.storage|dropbox|paramiko|ftplib|pysftp|"
                             r"google\.cloud\.storage)\b")
        bad = [rel(p) for p in python_files() if pattern.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
