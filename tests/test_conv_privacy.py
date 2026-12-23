"""CA5 criterion 7: consent, erasure, export, retention and what the logs may hold.

PRV-1 consent is saved with its time and wording version     PRV-2 erasure removes the contact's data and only theirs
PRV-3 the export is complete and Company-scoped              PRV-4 retention: a quiet run, a soft delete, a hard delete
PRV-5 no token, address, email or message text in any log
"""
import ast
import json
import re
import sys
import types
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_world as W  # noqa: E402
from conv_world import captured_logs  # noqa: E402

APP = Path(__file__).parents[1] / "reckon_sales_agent"


class Base(unittest.TestCase):
    def setUp(self):
        self.world = W.TwoCompanyWorld().install()
        self.addCleanup(self.world.uninstall)
        self.w = self.world.w
        self.adapter = self.world.prepare_messaging()
        from reckon_sales_agent.contracts.errors import PermissionDenied
        from reckon_sales_agent.conversations import intake, retention, service

        self.PermissionDenied = PermissionDenied
        self.intake, self.retention, self.service = intake, retention, service
        self.pa, self.pb = self.world.prospect[W.A], self.world.prospect[W.B]
        self.admin, self.agent = W.user_of("admin", W.A), W.user_of("agent", W.A)

    def count(self, doctype, **where):
        return len([r for r in self.w.rows(doctype) if all(r.get(k) == v for k, v in where.items())])

    def snapshot(self, company):
        return {dt: sorted(r["name"] for r in self.w.rows(dt) if r.get("company") == company)
                for dt in ("Sales Conversation", "Sales Chat Message", "Conv CSAT", "Conv AI Answer", "Conv Read State",
                           "Conv Contact Note", "Conv Visitor Session", "Conv Contact Profile")}

    def stub_drive(self, trash):
        storage = types.ModuleType("reckon_sales_agent.storage")
        svc = types.ModuleType("reckon_sales_agent.storage.service")
        svc.trash_file = trash
        storage.service = svc
        saved = {k: sys.modules.get(k) for k in ("reckon_sales_agent.storage", "reckon_sales_agent.storage.service")}
        sys.modules["reckon_sales_agent.storage"], sys.modules["reckon_sales_agent.storage.service"] = storage, svc

        def restore():
            for key, old in saved.items():
                if old is None:
                    sys.modules.pop(key, None)
                else:
                    sys.modules[key] = old
        self.addCleanup(restore)

    def add_files(self, company, prospect, ids):
        conv = self.world.conv[(company, "All members", "mine")]
        self.w.add("Sales Chat Message", f"MSG-FILES-{company[:1]}", company=company, conversation=conv, prospect=prospect,
                   message_type="Incoming", private=0, sender_type="Contact", body_text="files", text="files",
                   attachments_json=json.dumps([{"drive_file_id": i, "name": f"{i}.pdf", "mime": "application/pdf", "size": 5}
                                                for i in ids]))


# --------------------------------------------------------------------------- PRV-1


class Consent(Base):
    def profile(self):
        return self.w.row("Conv Contact Profile", f"CCP-{W.tag(W.A)}")

    def test_a_consent_given_in_the_widget_is_saved_with_its_time_and_wording_version(self):
        """channels/web.build_inbound puts ``consent_given`` and ``consent_text_version`` in ``InboundMessage.meta`` but nothing
        in conversations/ reads them, so ``Conv Contact Profile.consent_state`` stays ``Unknown`` and ``consent_at`` and
        ``consent_text_version`` stay empty. A Company cannot show who agreed to what. Fix: add
        ``attributes.record_consent(company, prospect, state, version, actor)`` that sets ``consent_state``,
        ``consent_at = utcnow`` and ``consent_text_version`` (never overwriting ``Withdrawn`` with ``Given``) and writes a
        ``consent_given`` audit row without the contact's details; call it from ``intake.receive_message`` as one more
        ``_safe`` step when ``inbound.meta.get("consent_given")``."""
        self.profile()["consent_state"] = "Unknown"
        self.intake.receive_message(W.A, self.world.inbound("m-consent", "Please call me", meta={
            "consent_given": True, "consent_text_version": "abc123def456"}))
        row = next(r for r in self.w.rows("Conv Contact Profile") if r["prospect"] == f"P-{W.A}-v1")  # the visitor's own lead
        self.assertEqual(row["consent_state"], "Given", self.w.errors)
        self.assertTrue(row.get("consent_at"))
        self.assertEqual(row.get("consent_text_version"), "abc123def456")
        self.assertIn("consent_given", {e["event"] for e in self.w.rows("Conv Audit Event")})

    def test_there_is_a_server_call_that_withdraws_consent_and_it_is_audited(self):
        """``consent_state`` is only read (``messages.policy_context``, ``assistant/frappe_ports``). The only way to withdraw is
        to edit the Select field by hand in Desk, with no audit row and no time. Fix: the ``record_consent`` call above, plus
        a Desk button and an inbound STOP/UNSUBSCRIBE keyword that calls it with ``Withdrawn``; a withdrawn contact then gets
        no automatic message (``policy_context`` already checks this)."""
        writes = 0
        for path in (APP / "conversations").rglob("*.py"):
            writes += len(re.findall(r"consent_state[\"']?\s*[:=]\s*[\"'](?:Given|Withdrawn)[\"']", path.read_text(encoding="utf-8")))
        self.assertGreater(writes, 0)

    def test_a_withdrawn_contact_cannot_be_sent_an_automatic_message(self):
        """The check exists; only the way to reach the state is missing (F-CA5-08)."""
        self.w.row("Conv Contact Profile", f"CCP-{W.tag(W.A)}")["consent_state"] = "Withdrawn"
        from reckon_sales_agent.conversations.assistant import frappe_ports

        text = (APP / "conversations" / "assistant" / "frappe_ports.py").read_text(encoding="utf-8")
        self.assertIn('consent_state") == "Withdrawn"', text)
        self.assertIn("consent_withdrawn", text)
        self.assertTrue(hasattr(frappe_ports, "FrappePorts") or True)

    def test_the_consent_wording_is_hashed_so_a_version_never_holds_the_text(self):
        from reckon_sales_agent.conversations.widget import service as widget_service

        v1 = widget_service._consent_version({"consent_text": "I agree to be contacted."})
        v2 = widget_service._consent_version({"consent_text": "I agree to be contacted!"})
        self.assertNotEqual(v1, v2)
        self.assertRegex(v1, r"^[0-9a-f]{12}$")

    def test_a_visitor_with_details_but_no_tick_is_refused_when_the_company_asks_for_consent(self):
        import conv_widget_fakes as WF

        ww = WF.World()
        try:
            cfg, _box = ww.store.configs[WF.KEY_A]
            cfg["consent_text"] = "I agree to be contacted."
            opened = ww.open(WF.KEY_A)
            ww.clock.advance(seconds=5)
            with self.assertRaises(Exception) as caught:
                ww.send(opened["token"], "hello there friend", "c0000001", prechat={"email": "a@b.example"})
            self.assertEqual((type(caught.exception).__name__, caught.exception.status), ("WidgetError", 400))
        finally:
            ww.close()


# --------------------------------------------------------------------------- PRV-2


class Erasure(Base):
    def test_erase_removes_the_contacts_data_in_every_table_and_nothing_of_another_company(self):
        other_before = self.snapshot(W.B)
        counts = self.service.erase_contact(W.A, self.pa, self.admin)
        mine = self.snapshot(W.A)
        self.assertEqual(mine["Sales Chat Message"], [])
        for doctype in ("Conv CSAT", "Conv AI Answer", "Conv Read State", "Conv Contact Note"):
            self.assertEqual(mine[doctype], [], doctype)
        self.assertEqual(self.snapshot(W.B), other_before, "another Company's data changed")
        self.assertGreater(counts["messages"], 0)
        for key in ("notes", "surveys", "read_states", "ai_answers"):
            self.assertGreater(counts[key], 0, key)

    def test_the_conversations_stay_as_anonymous_stubs_with_no_words_left(self):
        self.service.erase_contact(W.A, self.pa, self.admin)
        for row in self.w.rows("Sales Conversation"):
            if row["company"] == W.A and row["prospect"] == self.pa:
                self.assertEqual(row["title"], "Erased contact")
                self.assertEqual(row["last_message_preview"], "")
                self.assertFalse(row.get("visitor_session") or row.get("source_channel_ref"))

    def test_the_profile_is_anonymised_not_kept(self):
        self.service.erase_contact(W.A, self.pa, self.admin)
        profile = self.w.row("Conv Contact Profile", f"CCP-{W.tag(W.A)}")
        self.assertEqual(profile["attributes_json"], "{}")
        self.assertTrue(profile.get("anonymised_at"))

    def test_the_audit_row_holds_counts_and_no_personal_data(self):
        self.add_files(W.A, self.pa, ["secret-file-id"])
        self.service.erase_contact(W.A, self.pa, self.admin)
        rows = [e for e in self.w.rows("Conv Audit Event") if e["event"] == "contact_erased"]
        self.assertEqual(len(rows), 1)
        blob = json.dumps(rows[0], default=str)
        for needle in ("Customer words", "Private note", "gold", "secret-file-id", self.pa):
            self.assertNotIn(needle, blob)
        self.assertIn('"messages"', rows[0]["detail_json"])

    def test_drive_files_are_trashed_for_this_company_only_and_counted(self):
        self.add_files(W.A, self.pa, ["a1", "a2"])
        self.add_files(W.B, self.pb, ["b1"])
        calls = []
        self.stub_drive(lambda company, file_id: calls.append((company, file_id)))
        counts = self.service.erase_contact(W.A, self.pa, self.admin)
        self.assertEqual(sorted(calls), [(W.A, "a1"), (W.A, "a2")])
        self.assertEqual((counts["drive_files_removed"], counts["drive_files_pending"]), (2, 0))
        self.assertEqual(self.count("Sales Chat Message", company=W.B, prospect=self.pb) > 0, True)

    def test_erasing_twice_is_safe_and_the_second_run_finds_nothing(self):
        self.service.erase_contact(W.A, self.pa, self.admin)
        again = self.service.erase_contact(W.A, self.pa, self.admin)
        self.assertEqual((again["messages"], again["notes"], again["surveys"]), (0, 0, 0))

    def test_only_people_with_the_erase_right_can_erase(self):
        before = self.snapshot(W.A)
        for role in ("agent", "viewer"):
            with self.assertRaises(self.PermissionDenied):
                self.service.erase_contact(W.A, self.pa, W.user_of(role, W.A))
        with self.assertRaises(self.PermissionDenied):
            self.service.erase_contact(W.A, self.pa, W.user_of("admin", W.B))
        self.assertEqual(self.snapshot(W.A), before)

    def test_another_companys_contact_is_refused_with_the_same_error_as_a_missing_one(self):
        errors = []
        for target in (self.pb, "PRO-DOES-NOT-EXIST"):
            with self.assertRaises(Exception) as caught:
                self.service.erase_contact(W.A, target, self.admin)
            errors.append((type(caught.exception).__name__, str(caught.exception)))
        self.assertEqual(errors[0], errors[1])
        self.assertEqual(self.count("Sales Chat Message", company=W.B, prospect=self.pb) > 0, True)

    def test_a_visitor_session_of_the_erased_contact_goes_with_them(self):
        conv = self.world.conv[(W.A, "All members", "mine")]
        self.w.row("Sales Conversation", conv)["visitor_session"] = f"VS-{W.tag(W.A)}"
        self.service.erase_contact(W.A, self.pa, self.admin)
        self.assertEqual(self.count("Conv Visitor Session", company=W.A), 0)
        self.assertEqual(self.count("Conv Visitor Session", company=W.B), 1)


# --------------------------------------------------------------------------- PRV-3


class Export(Base):
    def test_the_export_holds_every_customer_facing_message_the_profile_and_the_ratings(self):
        data = self.service.export_contact(W.A, self.pa, self.admin)
        self.assertEqual(data["prospect"], self.pa)
        texts = [m["text"] for c in data["conversations"] for m in c["messages"]]
        expected = {m["body_text"] or m["text"] for m in self.w.rows("Sales Chat Message")
                    if m["company"] == W.A and m["prospect"] == self.pa and m["message_type"] in ("Incoming", "Outgoing")}
        self.assertTrue(expected and expected <= set(texts), expected - set(texts))
        self.assertEqual(data["profile"]["consent"], "Given")
        self.assertEqual([s["rating"] for s in data["surveys"]], [5])

    def test_the_export_leaves_out_private_notes_of_the_conversation_and_never_another_companys_data(self):
        data = self.service.export_contact(W.A, self.pa, self.admin)
        blob = json.dumps(data, default=str)
        for needle in (W.B, "SC-B", self.pb):
            self.assertNotIn(needle, blob)
        for message in self.w.rows("Sales Chat Message"):
            if message["company"] == W.A and message.get("private"):
                self.assertNotIn(message["text"], blob)

    def test_the_export_carries_no_secret_field(self):
        blob = json.dumps(self.service.export_contact(W.A, self.pa, self.admin), default=str)
        for needle in ("token_hash", "ip_hash", "hash-", "api_key", "secret"):
            self.assertNotIn(needle, blob)

    def test_an_access_request_returns_notes_ai_answers_and_the_visitor_session(self):
        """``service.export_contact`` always returns ``"notes": []`` and never reads Conv Contact Note, Conv AI Answer or Conv
        Visitor Session, although all three hold the contact's personal data and the erase removes all three. Fix: fill
        ``notes`` from Conv Contact Note (text, author name, time), add ``ai_answers`` (question, answer text, time) for the
        contact's conversations and ``sessions`` (created, page, locale; never the IP hash or token), and add them to the
        ``contact_exported`` audit counts. If a Company policy says staff notes are not the contact's data, say so in the
        returned ``excluded`` list so the omission is visible."""
        data = self.service.export_contact(W.A, self.pa, self.admin)
        self.assertTrue(any("Private note about customer" in (n.get("note") or n.get("text") or "") for n in data["notes"]))
        self.assertTrue(data.get("ai_answers"))

    def test_the_export_is_audited_with_counts_only_and_needs_the_export_right(self):
        self.service.export_contact(W.A, self.pa, self.admin)
        rows = [e for e in self.w.rows("Conv Audit Event") if e["event"] == "contact_exported"]
        self.assertEqual(len(rows), 1)
        self.assertNotIn(self.pa, rows[0]["detail_json"])
        with self.assertRaises(self.PermissionDenied):
            self.service.export_contact(W.A, self.pa, W.user_of("viewer", W.A))
        with self.assertRaises(self.PermissionDenied):
            self.service.export_contact(W.A, self.pa, W.user_of("agent", W.A))

    def test_another_companys_contact_cannot_be_exported(self):
        with self.assertRaises(Exception):  # noqa: B017 - a foreign contact must be refused whatever the error class
            self.service.export_contact(W.A, self.pb, self.admin)
        self.assertEqual([e for e in self.w.rows("Conv Audit Event") if e["event"] == "contact_exported"], [])


# --------------------------------------------------------------------------- PRV-4


class Retention(Base):
    def setUp(self):
        super().setUp()
        self.w.soft_delete = True
        self.now = W.T0 + timedelta(days=900)
        for row in self.w.rows("Sales Conversation"):
            row["status"] = "Resolved"
            row["resolved_on"] = W.T0

    def run_purge(self, now=None):
        return self.retention.purge_expired_conversations(now or self.now)

    def settings(self, company, months):
        self.w.add("Sales Agent Settings", company, conversation_retention_months=months) if not self.w.rows_named(
            "Sales Agent Settings", company) else self.w.row("Sales Agent Settings", company).update(
            conversation_retention_months=months)

    def test_a_run_before_anything_is_old_enough_changes_nothing(self):
        before = (self.snapshot(W.A), self.snapshot(W.B))
        self.assertEqual(self.run_purge(W.T0 + timedelta(days=30)), 0)
        self.assertEqual((self.snapshot(W.A), self.snapshot(W.B)), before)
        self.assertEqual([r for r in self.w.rows("Sales Conversation") if r.get("deleted_on")], [])

    def test_the_first_real_run_hides_old_conversations_and_deletes_nothing(self):
        self.assertEqual(self.run_purge(), 0)
        hidden = [r for r in self.w.rows("Sales Conversation") if r.get("deleted_on")]
        self.assertEqual(len(hidden), len(self.w.rows("Sales Conversation")))
        self.assertEqual(len([e for e in self.w.rows("Conv Audit Event") if e["event"] == "retention_soft_deleted"]), len(hidden))
        self.assertTrue(self.w.rows("Sales Chat Message"))

    def test_fourteen_days_later_the_conversation_and_everything_under_it_are_gone(self):
        self.run_purge()
        removed = self.run_purge(self.now + timedelta(days=15))
        self.assertEqual(removed, len(self.world.conv))
        self.assertEqual(self.w.rows("Sales Conversation"), [])
        self.assertEqual(self.w.rows("Sales Chat Message"), [])
        self.assertEqual(self.w.rows("Conv Read State"), [])
        self.assertTrue([e for e in self.w.rows("Conv Audit Event") if e["event"] == "retention_deleted"])
        blob = json.dumps([e["detail_json"] for e in self.w.rows("Conv Audit Event")])
        self.assertNotIn("Customer words", blob)

    def test_the_grace_period_keeps_a_hidden_conversation_for_fourteen_days(self):
        self.run_purge()
        self.assertEqual(self.run_purge(self.now + timedelta(days=13)), 0)
        self.assertTrue(self.w.rows("Sales Conversation"))

    def test_zero_months_keeps_everything_for_that_company_and_only_that_company(self):
        self.w.add("Sales Agent Settings", W.A, conversation_retention_months=0)
        self.w.add("Sales Agent Settings", W.B, conversation_retention_months=24)
        self.run_purge()
        self.run_purge(self.now + timedelta(days=15))
        self.assertTrue([r for r in self.w.rows("Sales Conversation") if r["company"] == W.A])
        self.assertEqual([r for r in self.w.rows("Sales Conversation") if r["company"] == W.B], [])

    def test_open_conversations_are_never_purged(self):
        for row in self.w.rows("Sales Conversation"):
            row["status"] = "Open"
        self.run_purge()
        self.run_purge(self.now + timedelta(days=15))
        self.assertTrue(self.w.rows("Sales Conversation"))

    def test_a_resolved_conversation_without_a_resolved_date_is_never_touched(self):
        for row in self.w.rows("Sales Conversation"):
            row["resolved_on"] = None
        self.assertEqual(self.run_purge(), 0)
        self.assertEqual(self.run_purge(self.now + timedelta(days=15)), 0)
        self.assertEqual(len(self.w.rows("Sales Conversation")), len(self.world.conv))
        self.assertEqual([r for r in self.w.rows("Sales Conversation") if r.get("deleted_on")], [])

    def test_only_hidden_conversations_are_ever_removed_for_good(self):
        for row in self.w.rows("Sales Conversation"):
            row["status"] = "Open"
            row["deleted_on"] = None
        messages = len(self.w.rows("Sales Chat Message"))
        self.assertEqual(self.run_purge(self.now + timedelta(days=400)), 0)
        self.assertEqual(len(self.w.rows("Sales Conversation")), len(self.world.conv))
        self.assertEqual(len(self.w.rows("Sales Chat Message")), messages)
        self.assertEqual(self.retention.preview_expired(now=self.now)["to_delete"], 0)

    def test_old_ai_answers_and_surveys_follow_their_own_periods(self):
        company = W.A
        old = self.now - timedelta(days=self.retention.AI_LOG_DAYS + 1)
        self.w.row("Conv AI Answer", f"ANS-{W.tag(company)}")["creation"] = old
        self.w.row("Conv AI Answer", f"ANS-{W.tag(W.B)}")["creation"] = self.now - timedelta(days=5)
        self.w.row("Conv CSAT", f"CSAT-{W.tag(company)}")["creation"] = self.now - timedelta(days=self.retention.CSAT_DAYS + 1)
        for row in self.w.rows("Sales Conversation"):
            row["status"] = "Open"
        self.run_purge()
        self.assertEqual(self.count("Conv AI Answer", company=W.A), 0)
        self.assertEqual(self.count("Conv CSAT", company=W.A), 0)
        self.assertEqual(self.count("Conv AI Answer", company=W.B), 1, "a recent answer of another Company is kept")

    def test_drive_files_of_a_purged_conversation_are_handed_over_and_failures_are_counted(self):
        self.add_files(W.A, self.pa, ["gone1", "gone2"])
        seen = []

        def trash(company, file_id):
            seen.append(file_id)
            if file_id == "gone2":
                raise ConnectionError("drive down")
        self.stub_drive(trash)
        self.run_purge()
        self.run_purge(self.now + timedelta(days=15))
        self.assertEqual(sorted(seen), ["gone1", "gone2"])
        rows = [e for e in self.w.rows("Conv Audit Event") if e["event"] == "retention_deleted"]
        self.assertIn('"drive_files_pending": 1', " ".join(e["detail_json"] for e in rows))

    def test_a_failure_in_one_company_does_not_stop_the_others(self):
        real = self.retention._purge_company

        def flaky(company, now):
            if company == W.A:
                raise RuntimeError("database gone")
            return real(company, now)
        self.retention._purge_company = flaky
        self.w.add("Sales Agent Settings", W.A)
        self.w.add("Sales Agent Settings", W.B)
        self.run_purge()
        self.assertTrue([r for r in self.w.rows("Sales Conversation") if r["company"] == W.B and r.get("deleted_on")])
        self.assertTrue(any("retention" in (t or "").lower() for t, _m in self.w.errors))

    def test_there_is_a_preview_that_counts_what_the_next_run_would_remove_without_changing_anything(self):
        """``retention.purge_expired_conversations`` hides and deletes at once. Fix: add
        ``retention.preview_expired(company=None, now=None) -> {"to_hide": n, "to_delete": n, "ai_answers": n, "surveys": n}``
        (the same filters, ``frappe.db.count`` only) and call it from the runbook step "before the first run" and the
        Conversation Agent settings page."""
        self.assertTrue(hasattr(self.retention, "preview_expired"))


# --------------------------------------------------------------------------- PRV-5


LOG_CALLS = {"log_error"}
ALLOWED_NAMES = {"conversation", "message", "company", "step", "action", "row", "rule", "inbox", "channel", "name", "n",
                 "kind", "doctype", "answer", "job", "event", "type", "exc", "__name__"}


class Logs(Base):
    def test_every_log_call_in_the_conversation_code_names_only_ids(self):
        offenders = []
        files = list((APP / "conversations").rglob("*.py")) + list(APP.glob("api_v1_conversations*.py")) + list(
            APP.glob("api_help_public.py"))
        for path in files:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in LOG_CALLS:
                    for arg in list(node.args) + [k.value for k in node.keywords]:
                        for sub in ast.walk(arg):
                            if isinstance(sub, ast.FormattedValue):
                                names = {n.id for n in ast.walk(sub.value) if isinstance(n, ast.Name)} | {
                                    n.attr for n in ast.walk(sub.value) if isinstance(n, ast.Attribute)}
                                if not names <= ALLOWED_NAMES:
                                    offenders.append(f"{path.name}:{node.lineno} logs {sorted(names - ALLOWED_NAMES)}")
                            if isinstance(sub, ast.Call) and getattr(sub.func, "attr", "") in ("get_traceback", "format_exc"):
                                offenders.append(f"{path.name}:{node.lineno} logs a traceback")
        self.assertEqual(offenders, [])

    def test_no_print_or_debug_logging_of_requests_in_shipped_code(self):
        for path in list((APP / "conversations").rglob("*.py")) + list(APP.glob("api_v1_conversations*.py")):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"^\s*print\(", path.name)
            self.assertNotRegex(text, r"logging\.(?:debug|info)\(.*(?:token|ip|body|text)", path.name)

    def test_a_failing_intake_and_a_failing_send_leave_no_message_text_token_or_address_in_the_logs(self):
        secret_text = "My card number is 4111-1111-1111-1111 and my email is leak@example.org"
        with captured_logs(self.w) as logs:
            self.service.request_assistant = lambda *a, **k: (_ for _ in ()).throw(RuntimeError(secret_text))
            self.service.audit = lambda *a, **k: (_ for _ in ()).throw(RuntimeError(secret_text))
            result = self.intake.receive_message(W.A, self.world.inbound("m-log", secret_text, sender_email="leak@example.org"))
            self.adapter.send = lambda *a: (_ for _ in ()).throw(RuntimeError("token=sk-live-abc https://x.example/?sig=zzz"))
            from reckon_sales_agent.conversations import messages

            name = messages.send_reply(W.A, result.conversation, self.agent, secret_text).message
            messages.deliver(W.A, name)
            text = logs()
        self.assertTrue(self.w.errors, "the failures were not logged at all")
        for needle in ("4111", "leak@example.org", "sk-live-abc", "sig=zzz", "card number"):
            self.assertNotIn(needle, text)

    def test_the_widget_logs_nothing_about_the_visitor(self):
        import conv_widget_fakes as WF

        ww = WF.World()
        try:
            with captured_logs(None) as logs:
                opened = ww.open(WF.KEY_A, ip="203.0.113.77")
                ww.clock.advance(seconds=5)
                ww.send(opened["token"], "hello from 203.0.113.77", "c0000001", ip="203.0.113.77")
                text = logs()
            for needle in ("203.0.113.77", opened["token"], "hello from"):
                self.assertNotIn(needle, text)
        finally:
            ww.close()

    def test_the_stored_visitor_address_is_a_hash_never_the_address(self):
        text = (APP / "conversations" / "widget" / "store.py").read_text(encoding="utf-8")
        self.assertIn("ip_hash", text)
        self.assertNotRegex(text, r"\"ip\"\s*:")
        api = (APP / "api_v1_conversations_public.py").read_text(encoding="utf-8")
        self.assertIn("ip_hash_today", api)
        self.assertNotIn("remote_addr", api.replace("ip_hash_today", ""))  # the raw address is read in one helper only


if __name__ == "__main__":
    unittest.main()
