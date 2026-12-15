"""CA5 criterion 1: the tenant isolation matrix for the Conversation Agent.

Two Companies x four roles x three visibility modes x four kinds of conversation (see ``conv_world``). The expected
answers come from the oracle ``conv_world.expected_visible`` (design 13), not from ``permissions.py``.

What is covered (the test id column of docs/security/conversation-agent-test-matrix.md):
  ISO-1  every whitelisted function and public route is inventoried and guarded (static)
  ISO-2  every Conv / Help DocType carries a required ``company`` and is in the tenant hook map (static)
  ISO-3  can_view / list / counts / changes_since match the oracle; nothing of the other Company is ever listed
  ISO-4  every write and read service call with another Company's name is refused with the same plain error and changes nothing
  ISO-5  settings records (labels, canned, teams, rules ...) cannot be listed, read, changed or deleted across Companies
  ISO-6  realtime reaches only people who may see the conversation, and the payload carries ids only
  ISO-7  public widget key / token / session never cross Companies; one uniform answer
  ISO-8  help slug resolves to its own Company only; CSAT token hashing; API channel key
  ISO-9  assistant retrieval (real code on the fake site) never crosses Companies
Nothing here proves what MariaDB does; the bench acceptance checklist covers that.
"""
import ast
import copy
import json
import re
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_world as W  # noqa: E402

APP = Path(__file__).parents[1] / "reckon_sales_agent"
API_FILES = sorted(p.name for p in APP.glob("api_v1_conversations*.py")) + ["api_help_public.py"]
UTC = timezone.utc
FORBIDDEN_PARAMS = {"company", "tenant", "site", "company_name", "tenant_id", "tenant_name"}
GUARDS = ("_require_role", "_company(", "current_company", "_manager(", "_ctx(", "user_ctx", "get_tenant_doc", "_inbox(",
          "_portal(")
FOREIGN_NOT_FOUND = ("not found", "permission", "does not exist")


def whitelisted():
    out = []
    for name in API_FILES:
        tree = ast.parse((APP / name).read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            decs = [ast.unparse(d) for d in node.decorator_list]
            wl = next((d for d in decs if d.startswith("frappe.whitelist")), None)
            if wl:
                out.append((name, node, decs, "allow_guest=True" in wl, ast.unparse(node)))
    return out


# --------------------------------------------------------------------------- ISO-1, ISO-2: static inventories


class StaticInventory(unittest.TestCase):
    def test_the_inventory_is_not_empty(self):
        found = whitelisted()
        self.assertGreater(len(found), 120, "the conversation API files should hold well over 120 whitelisted functions")
        self.assertEqual({f for f, *_ in found}, set(API_FILES) - {'api_v1_conversations_public.py'} | {
            'api_v1_conversations_public.py'})

    def test_no_function_takes_a_company_or_kwargs(self):
        for name, node, _decs, _guest, _src in whitelisted():
            args = {a.arg for a in node.args.args + node.args.kwonlyargs}
            self.assertFalse(args & FORBIDDEN_PARAMS, f"{name}:{node.name} takes {sorted(args & FORBIDDEN_PARAMS)}")
            self.assertIsNone(node.args.kwarg, f"{name}:{node.name} takes **kwargs")

    def test_no_function_reads_a_company_from_the_request(self):
        pat = re.compile(r"form_dict\W+(get\()?\W*[\"'](company|tenant)|request\.args|get_json|request\.form|X-Company|X-Tenant",
                         re.I)
        for name in API_FILES:
            text = (APP / name).read_text(encoding="utf-8")
            self.assertIsNone(pat.search(text), f"{name} reads a Company from the request")

    def test_every_signed_in_function_resolves_the_company_on_the_server(self):
        for name, node, decs, guest, src in whitelisted():
            if guest:
                continue
            self.assertTrue(any(g in src or any(g in d for d in decs) for g in GUARDS),
                            f"{name}:{node.name} has no server-side Company or role resolution")

    def test_every_write_in_the_inbox_settings_needs_a_manager(self):
        for name, node, _decs, guest, src in whitelisted():
            if name != "api_v1_conversations_inboxes.py" or guest:
                continue
            methods = [ast.literal_eval(k.value) for d in node.decorator_list if isinstance(d, ast.Call)
                       and ast.unparse(d.func) == "frappe.whitelist" for k in d.keywords if k.arg == "methods"]
            if methods and methods[0] == ["POST"]:
                self.assertIn("_manager(", src, f"{node.name} changes settings without the manager check")

    def test_every_guest_function_is_inventoried_with_a_method_and_a_rate_limit(self):
        guests = [(n, node, decs) for n, node, decs, guest, _s in whitelisted() if guest]
        self.assertEqual(sorted(node.name for _n, node, _d in guests), sorted([
            "widget_open", "widget_send", "widget_poll", "widget_seen", "widget_typing", "widget_attach_begin",
            "widget_attach_finish", "widget_transcript", "csat_submit", "api_channel_post", "telegram_webhook",
            "help_search", "help_feedback", "sitemap", "robots"]),
            "a guest endpoint was added or removed: add it to this matrix, the abuse tests and the rate limit tests")
        for name, node, decs in guests:
            self.assertTrue(any(d.startswith("rate_limit") for d in decs), f"{name}:{node.name} has no rate limit")
            self.assertTrue(any("methods=" in d for d in decs), f"{name}:{node.name} names no method")

    def test_guest_functions_never_return_a_company(self):
        for name, node, _d, guest, src in whitelisted():
            if guest:
                self.assertNotRegex(src, r"[\"']company[\"']\s*:", f"{name}:{node.name} returns a company key")

    def test_every_new_doctype_has_a_required_company_and_a_tenant_hook(self):
        from reckon_sales_agent import constants as C

        hooks = (APP / "hooks.py").read_text(encoding="utf-8")
        for doctype in (*C.CONV_DOCTYPES, "Sales Conversation", "Sales Chat Message"):
            folder = APP / "reckon_sales_agent" / "doctype" / doctype.lower().replace(" ", "_")
            data = json.loads((folder / f"{folder.name}.json").read_text(encoding="utf-8"))
            field = next((f for f in data["fields"] if f["fieldname"] == "company"), None)
            self.assertIsNotNone(field, f"{doctype} has no company field")
            self.assertEqual(field["fieldtype"], "Link", doctype)
            self.assertEqual(field["options"], "Company", doctype)
            self.assertTrue(field.get("reqd"), f"{doctype}.company is not required")
            self.assertFalse(field.get("unique"), f"{doctype}.company must not be unique")
            self.assertFalse(data.get("istable"), doctype)
        self.assertIn("*_c.CONV_DOCTYPES", hooks.replace(" ", ""), "hooks.py does not map CONV_DOCTYPES to the tenant filter")
        self.assertIn("_CONV_LEGACY", hooks)

    def test_no_doctype_permission_row_gives_guest_or_all_access(self):
        from reckon_sales_agent import constants as C

        for doctype in (*C.CONV_DOCTYPES, "Sales Conversation", "Sales Chat Message"):
            folder = APP / "reckon_sales_agent" / "doctype" / doctype.lower().replace(" ", "_")
            data = json.loads((folder / f"{folder.name}.json").read_text(encoding="utf-8"))
            for perm in data.get("permissions", []):
                self.assertNotIn(perm["role"], ("Guest", "All"), f"{doctype} is open to {perm['role']}")

    def test_child_tables_hold_no_company_of_their_own_to_trust(self):
        from reckon_sales_agent import constants as C

        for doctype in C.CONV_CHILD_DOCTYPES:
            folder = APP / "reckon_sales_agent" / "doctype" / doctype.lower().replace(" ", "_")
            data = json.loads((folder / f"{folder.name}.json").read_text(encoding="utf-8"))
            self.assertTrue(data.get("istable"), f"{doctype} is not a child table")


# --------------------------------------------------------------------------- shared base


class Base(unittest.TestCase):
    def setUp(self):
        self.world = W.TwoCompanyWorld().install()
        self.addCleanup(self.world.uninstall)
        self.w = self.world.w
        from reckon_sales_agent.contracts.errors import PermissionDenied
        from reckon_sales_agent.conversations import messages, permissions, realtime, service
        from reckon_sales_agent.conversations.types import ConversationFilters, ConvEvent

        self.PermissionDenied = PermissionDenied
        self.service, self.messages, self.permissions, self.realtime = service, messages, permissions, realtime
        self.F, self.ConvEvent = ConversationFilters, ConvEvent

    def snapshot(self, company):
        """Every row of this Company in every table, deep-copied (to prove a refused call changed nothing)."""
        return {dt: {n: copy.deepcopy(r) for n, r in rows.items() if r.get("company") == company}
                for dt, rows in self.w.tables.items()}

    def listing(self, user, company, tab="all"):
        rows, _cursor, _count = self.service.list_rows(company, self.world.ctx(user), self.F(), tab, None, 200)
        return {r.name for r in rows}


# --------------------------------------------------------------------------- ISO-3: visibility


class Visibility(Base):
    def expected(self, company, role):
        return {name for (c, mode, kind), name in self.world.conv.items()
                if c == company and W.expected_visible(role, mode, kind)}

    def test_can_view_and_lists_match_the_design_for_every_cell(self):
        for company in W.COMPANIES:
            for role in W.ROLES:
                user = W.user_of(role, company)
                ctx = self.world.ctx(user)
                with self.subTest(company=company, role=role):
                    self.assertEqual(self.listing(user, company), self.expected(company, role))
                    for (c, mode, kind), name in self.world.conv.items():
                        facts = self.permissions.facts_for(company, name)
                        if c != company:
                            self.assertIsNone(facts, "a foreign conversation must look like it does not exist")
                            continue
                        self.assertEqual(self.permissions.can_view(ctx, facts), W.expected_visible(role, mode, kind),
                                         f"{role} {mode} {kind}")

    def test_no_tab_or_filter_ever_lists_the_other_company(self):
        for company in W.COMPANIES:
            foreign = self.world.names_of(self.world.other(company))
            for role in W.ROLES:
                for tab in ("mine", "unassigned", "all"):
                    self.assertFalse(self.listing(W.user_of(role, company), company, tab) & foreign, (company, role, tab))

    def test_counts_are_the_size_of_the_visible_lists(self):
        for company in W.COMPANIES:
            for role in W.ROLES:
                counts = self.service.counts(company, self.world.ctx(W.user_of(role, company)))
                self.assertIn("all", counts)
                self.assertEqual(counts["all"], len(self.expected(company, role)), (company, role, counts))

    def test_a_user_of_one_company_cannot_build_a_context_for_the_other(self):
        ctx = self.world.ctx(W.user_of("admin", W.A))
        with self.assertRaises(self.PermissionDenied):
            self.service.list_rows(W.B, ctx, self.F(), "all", None, 50)
        with self.assertRaises(self.PermissionDenied):
            self.realtime.changes_since(W.B, ctx, "")

    def test_filters_cannot_widen_a_restricted_agent(self):
        agent = W.user_of("agent", W.A)
        ctx = self.world.ctx(agent)
        foreign_inbox = W.inbox_of("All members", W.B)
        try:
            filters = self.F(inbox=foreign_inbox)
        except TypeError:
            self.skipTest("filter type has no inbox field")
        rows, _c, _n = self.service.list_rows(W.A, ctx, filters, "all", None, 100)
        self.assertEqual({r.name for r in rows}, set())

    def test_changes_since_follows_the_same_rule(self):
        for company in W.COMPANIES:
            for role in W.ROLES:
                ctx = self.world.ctx(W.user_of(role, company))
                events, _cursor = self.realtime.changes_since(company, ctx, "2000-01-01T00:00:00|")
                seen = {e.conversation for e in events}
                self.assertEqual(seen, self.expected(company, role), (company, role))


# --------------------------------------------------------------------------- ISO-4: cross-Company calls


class CrossCompanyCalls(Base):
    """Every person-facing service call, made by each role of Company A against Company B's rows."""

    def calls(self, foreign_conv, foreign_msg, foreign_prospect):
        s, m = self.service, self.messages
        return {
            "get": lambda co, u: s.get(co, foreign_conv),
            "set_status": lambda co, u: s.set_status(co, foreign_conv, "Resolved", u),
            "set_priority": lambda co, u: s.set_priority(co, foreign_conv, "High", u),
            "assign": lambda co, u: s.assign(co, foreign_conv, u, u),
            "add_label": lambda co, u: s.add_label(co, foreign_conv, "Label b", u),
            "mark_read": lambda co, u: s.mark_read(co, foreign_conv, u),
            "delete": lambda co, u: s.delete(co, foreign_conv, u),
            "add_note": lambda co, u: m.add_note(co, foreign_conv, u, "hello"),
            "send_reply": lambda co, u: m.send_reply(co, foreign_conv, u, "hello"),
            "approve_draft": lambda co, u: m.approve_draft(co, foreign_msg, u),
            "discard_draft": lambda co, u: m.discard_draft(co, foreign_msg, u),
            "retry_delivery": lambda co, u: m.retry_delivery(co, foreign_msg, u),
            "erase_contact": lambda co, u: s.erase_contact(co, foreign_prospect, u),
            "export_contact": lambda co, u: s.export_contact(co, foreign_prospect, u),
        }

    def test_every_role_is_refused_everywhere_and_nothing_changes(self):
        foreign = {k: v for k, v in self.world.conv.items() if k[0] == W.B}
        for role in W.ROLES:
            user = W.user_of(role, W.A)
            for key, conv in foreign.items():
                msg = self.world.msg[key][0]
                before = self.snapshot(W.B)
                for label, call in self.calls(conv, msg, self.world.prospect[W.B]).items():
                    with self.subTest(role=role, call=label, conv=conv):
                        with self.assertRaises(self.PermissionDenied) as caught:
                            call(W.A, user)
                        self.assertNotIn(W.B, str(caught.exception))
                        self.assertNotIn(conv, str(caught.exception).replace("conversation " + conv, ""), label)
                self.assertEqual(self.snapshot(W.B), before, f"{role} changed Company B's rows")

    def test_a_person_acting_for_the_wrong_company_is_refused_before_any_lookup(self):
        """The Company passed in must be the person's own (``authorize``), even for the person's own conversation."""
        mine = self.world.conv[(W.A, "All members", "free")]
        with self.assertRaises(self.PermissionDenied):
            self.service.set_status(W.B, mine, "Resolved", W.user_of("admin", W.A))

    def test_refusals_are_the_same_for_missing_and_foreign(self):
        user = W.user_of("admin", W.A)
        foreign = self.world.conv[(W.B, "All members", "free")]
        errors = []
        for name in (foreign, "SC-DOES-NOT-EXIST"):
            with self.assertRaises(self.PermissionDenied) as caught:
                self.service.set_status(W.A, name, "Resolved", user)
            errors.append(str(caught.exception))
        self.assertEqual(errors[0], errors[1])

    def test_viewers_cannot_write_in_their_own_company(self):
        mine = self.world.conv[(W.A, "All members", "free")]
        viewer = W.user_of("viewer", W.A)
        for call in (lambda: self.service.set_status(W.A, mine, "Resolved", viewer),
                     lambda: self.messages.add_note(W.A, mine, viewer, "x"),
                     lambda: self.messages.send_reply(W.A, mine, viewer, "x"),
                     lambda: self.service.assign(W.A, mine, viewer, viewer)):
            with self.assertRaises(self.PermissionDenied):
                call()

    def test_a_restricted_agent_cannot_act_on_a_hidden_conversation_of_their_own_company(self):
        hidden = self.world.conv[(W.A, "Assigned only", "manager")]
        agent = W.user_of("agent", W.A)
        for call in (lambda: self.service.set_status(W.A, hidden, "Resolved", agent),
                     lambda: self.messages.add_note(W.A, hidden, agent, "x"),
                     lambda: self.messages.send_reply(W.A, hidden, agent, "x"),
                     lambda: self.service.add_label(W.A, hidden, "Label a", agent)):
            with self.assertRaises(self.PermissionDenied):
                call()

    def test_only_the_company_admin_can_erase_and_a_manager_cannot_cross(self):
        pro_b = self.world.prospect[W.B]
        for role in ("agent", "viewer", "manager"):
            with self.assertRaises(self.PermissionDenied):
                self.service.erase_contact(W.A, pro_b, W.user_of(role, W.A))


# --------------------------------------------------------------------------- ISO-5: settings records


class SettingsRecords(Base):
    LIVE = (("Conv Label", ("title",)), ("Conv Canned Response", ("short_code", "content")), ("Conv Team", ("title",)))

    def test_lists_hold_only_the_own_company(self):
        for doctype, _fields in self.LIVE:
            for company in W.COMPANIES:
                rows = self.service.config_list(company, doctype, ["name", "company"])
                self.assertTrue(rows, doctype)
                self.assertEqual({r["company"] for r in rows}, {company}, doctype)

    def test_a_foreign_name_cannot_be_saved_or_deleted(self):
        admin = W.user_of("admin", W.A)
        for doctype, fields in self.LIVE:
            foreign = next(r["name"] for r in self.w.rows(doctype) if r["company"] == W.B)
            before = self.snapshot(W.B)
            with self.assertRaises(self.PermissionDenied):
                self.service.config_save(W.A, admin, doctype, {"title": "hijack", "content": "x"}, fields, name=foreign)
            with self.assertRaises(self.PermissionDenied):
                self.service.config_delete(W.A, admin, doctype, foreign)
            self.assertEqual(self.snapshot(W.B), before, doctype)

    def test_the_company_in_the_data_is_ignored(self):
        admin = W.user_of("admin", W.A)
        name = self.service.config_save(W.A, admin, "Conv Label", {"title": "New one", "company": W.B}, ("title",))
        self.assertEqual(self.w.row("Conv Label", name)["company"], W.A)

    def test_viewers_and_agents_cannot_change_settings(self):
        for role in ("viewer", "agent"):
            with self.assertRaises(self.PermissionDenied):
                self.service.config_save(W.A, W.user_of(role, W.A), "Conv Label", {"title": "x"}, ("title",))

    def test_settings_changes_are_audited_in_the_own_company_only(self):
        admin = W.user_of("admin", W.A)
        self.service.config_save(W.A, admin, "Conv Label", {"title": "Audited"}, ("title",))
        events = [r for r in self.w.rows("Conv Audit Event") if r.get("event") == "config_saved"]
        self.assertTrue(events)
        self.assertEqual({e["company"] for e in events}, {W.A})


# --------------------------------------------------------------------------- ISO-6: realtime


class Realtime(Base):
    def test_recipients_follow_visibility_and_stay_in_the_company(self):
        ctxs = [self.world.ctx(W.user_of(r, c)) for c in W.COMPANIES for r in W.ROLES]
        for (company, mode, kind), name in self.world.conv.items():
            facts = self.permissions.facts_for(company, name)
            got = set(self.realtime.recipients(ctxs, facts))
            want = {W.user_of(r, company) for r in W.ROLES if W.expected_visible(r, mode, kind)}
            self.assertEqual(got, want, (company, mode, kind))
            self.assertFalse(any(u.endswith(f"{W.tag(self.world.other(company))}@x.com") for u in got))

    def test_publish_sends_ids_only_to_permitted_people(self):
        for (company, mode, kind), name in self.world.conv.items():
            self.w.realtime.clear()
            event = self.ConvEvent("message_created", name, W.inbox_of(mode, company), datetime(2026, 12, 14, 9, tzinfo=UTC))
            self.realtime.publish(company, event)
            users = {u for _e, _p, u in self.w.realtime}
            want = {W.user_of(r, company) for r in W.ROLES if W.expected_visible(r, mode, kind)}
            self.assertEqual(users, want, (company, mode, kind))
            for _e, payload, _u in self.w.realtime:
                self.assertEqual(set(payload), {"type", "conversation", "inbox", "at"})
                blob = json.dumps(payload)
                self.assertNotIn("Customer words", blob)
                self.assertNotIn("@x.com", blob)

    def test_publishing_for_the_wrong_company_reaches_nobody(self):
        name = self.world.conv[(W.A, "All members", "free")]
        self.w.realtime.clear()
        self.realtime.publish(W.B, self.ConvEvent("message_created", name, "IN-A-ALL", datetime(2026, 12, 14, 9, tzinfo=UTC)))
        self.assertEqual(self.w.realtime, [])

    def test_the_realtime_event_name_is_one_constant(self):
        from reckon_sales_agent import constants as C

        self.assertTrue(C.CONV_REALTIME_EVENT.startswith("rsa"))


# --------------------------------------------------------------------------- ISO-7: public widget


class WidgetKeys(unittest.TestCase):
    def setUp(self):
        import conv_widget_fakes as WF

        self.WF = WF
        self.world = WF.World()
        self.addCleanup(self.world.close)

    def test_a_token_of_company_b_never_resumes_inside_company_a(self):
        from reckon_sales_agent.conversations.widget import service

        b = service.open_session(self.world.svc, self.WF.KEY_B, None, "ip1", "Mozilla", "https://b.example.com/")
        a = service.open_session(self.world.svc, self.WF.KEY_A, b["token"], "ip1", "Mozilla", "https://a.example.com/")
        self.assertFalse(a["resumed"])
        self.assertNotEqual(a["token"], b["token"])
        sid_a = self.world.svc.store.sessions[self.sid(a["token"])]
        self.assertEqual(sid_a["company"], "Company A")

    def sid(self, token):
        from reckon_sales_agent.conversations.widget import session

        return session.verify_token(token, self.world.clock.now).session_id

    def test_a_visitor_only_ever_reads_their_own_thread(self):
        a = self.world.open(self.WF.KEY_A)
        b = self.world.open(self.WF.KEY_B)
        self.world.send(a["token"], "secret from visitor A", "c0000001")
        self.world.send(b["token"], "secret from visitor B", "c0000002", ip="ip2")
        self.world.store.add_agent_reply("Company A", self.sid(a["token"]), "reply to A only")
        self.world.store.add_agent_reply("Company B", self.sid(b["token"]), "reply to B only")
        from reckon_sales_agent.conversations.widget import service

        pa = service.poll_messages(self.world.svc, a["token"], None, "ip1")["messages"]
        pb = service.poll_messages(self.world.svc, b["token"], None, "ip2")["messages"]
        self.assertEqual({m["text"] for m in pa}, {"secret from visitor A", "reply to A only"})
        self.assertEqual({m["text"] for m in pb}, {"secret from visitor B", "reply to B only"})

    def test_a_token_whose_inbox_was_edited_does_not_verify(self):
        import base64

        from reckon_sales_agent.conversations.errors import InvalidToken
        from reckon_sales_agent.conversations.widget import session

        a = self.world.open(self.WF.KEY_A)
        tag_, body, sig = a["token"].split(".")
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        payload["inbox"] = "INBOX-B"
        forged = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()).rstrip(b"=").decode()
        with self.assertRaises(InvalidToken):
            session.verify_token(f"{tag_}.{forged}.{sig}", self.world.clock.now)

    def test_a_session_row_moved_to_another_inbox_is_refused(self):
        from reckon_sales_agent.conversations.widget import service

        a = self.world.open(self.WF.KEY_A)
        sid = self.sid(a["token"])
        self.world.svc.store.sessions[sid]["inbox"] = "INBOX-B"   # a database mix-up
        with self.assertRaises(service.WidgetError) as caught:
            service.poll_messages(self.world.svc, a["token"], None, "ip1")
        self.assertEqual(caught.exception.status, 401)

    def test_unknown_malformed_and_foreign_keys_answer_the_same(self):
        from reckon_sales_agent.conversations.widget import service

        answers = set()
        for key in ("ZZZZZZZZZZZZZZZZZZZZZZZZ", "short", "", "A" * 24 + "' OR 1=1 --", "../../etc/passwd", "a" * 5000):
            with self.assertRaises(service.WidgetError) as caught:
                service.open_session(self.world.svc, key, None, "ip9", "UA", None)
            answers.add((caught.exception.status, caught.exception.message))
        self.assertEqual(len(answers), 1, answers)

    def test_a_key_with_no_allowed_website_looks_unknown(self):
        from reckon_sales_agent.conversations.widget import service

        self.world.store.configs[self.WF.KEY_A][0]["allowed_origins"] = ""
        with self.assertRaises(service.WidgetError) as off:
            service.open_session(self.world.svc, self.WF.KEY_A, None, "ip1", "UA", None)
        with self.assertRaises(service.WidgetError) as unknown:
            service.open_session(self.world.svc, "Q" * 24, None, "ip1", "UA", None)
        self.assertEqual((off.exception.status, off.exception.message), (unknown.exception.status, unknown.exception.message))

    def test_the_public_payload_never_names_a_company_or_a_secret(self):
        data = self.world.open(self.WF.KEY_A)
        blob = json.dumps(data["config"])
        for banned in ("Company A", "Company B", "company", "public_key", self.WF.KEY_A, "encryption", "secret"):
            self.assertNotIn(banned, blob)

    def test_attachment_tickets_belong_to_one_session(self):
        from reckon_sales_agent.conversations.widget import service

        self.world.store.configs[self.WF.KEY_A][0]["allow_visitor_attachments"] = 1
        self.world.store.configs[self.WF.KEY_A][1]["allow_attachments"] = 1
        a1 = self.world.open(self.WF.KEY_A)
        a2 = self.world.open(self.WF.KEY_A, ip="ip2")
        ticket = service.attach_begin(self.world.svc, a1["token"], "a.txt", "text/plain", 5, "ip1")["upload"]
        import base64
        with self.assertRaises(service.WidgetError):
            service.attach_finish(self.world.svc, a2["token"], ticket, base64.b64encode(b"hello").decode(), "ip2")
        with self.assertRaises(service.WidgetError) as caught:
            service.send_message(self.world.svc, a2["token"], "hi there", "c0000009", "ip2", attachments=[ticket])
        self.assertIn("could not be found", caught.exception.message)
        self.assertEqual(self.world.drive.file_rows_created, 0)


# --------------------------------------------------------------------------- ISO-8: help slug, CSAT, API channel


class PublicLookups(unittest.TestCase):
    def test_a_help_slug_resolves_to_its_own_company_only(self):
        from reckon_sales_agent.conversations.helpcenter import portals
        from reckon_sales_agent.conversations.types import PortalRef

        table = {("slug", "acme-help"): PortalRef("HP-A", "Company A", "acme-help", "en", ("en",), False),
                 ("slug", "other-help"): PortalRef("HP-B", "Company B", "other-help", "en", ("en",), False),
                 ("domain", "help.other.example"): PortalRef("HP-B", "Company B", "other-help", "en", ("en",), False)}
        look = lambda kind, value: table.get((kind, value))  # noqa: E731
        self.assertEqual(portals.resolve_portal_with(look, "x.example", "/help/acme-help/en/a/x").company, "Company A")
        self.assertEqual(portals.resolve_portal_with(look, "x.example", "/help/other-help").company, "Company B")
        for path in ("/help/Acme-Help", "/help/acme%2dhelp", "/help/../other-help", "/help/acme-help%00", "/help/admin",
                     "/help/", "/help/a", "/help/acme--help", "/help/ACME-HELP/", "/help/acme-help\\..\\other"):
            got = portals.resolve_portal_with(look, "x.example", path)
            self.assertTrue(got is None or got.company == "Company A", (path, got))
        self.assertIsNone(portals.resolve_portal_with(look, "x.example", "/help/unknown-help"))
        self.assertEqual(portals.resolve_portal_with(look, "help.other.example", "/anything").company, "Company B")
        self.assertIsNone(portals.resolve_portal_with(look, "help.evil.example", "/anything"))

    def test_the_public_help_api_takes_a_slug_and_nothing_else_about_the_company(self):
        for name in ("api_help_public.py",):
            tree = ast.parse((APP / name).read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.FunctionDef) and any("whitelist" in ast.unparse(d) for d in node.decorator_list):
                    self.assertTrue({a.arg for a in node.args.args} <= {"portal", "q", "locale", "article", "helpful",
                                                                          "comment", "limit", "kind"}, node.name)

    def test_csat_tokens_are_long_random_and_stored_only_hashed(self):
        from reckon_sales_agent.conversations import csat

        tokens = {csat.new_token() for _ in range(200)}
        self.assertEqual(len(tokens), 200)
        for token in tokens:
            self.assertGreaterEqual(len(token), 30)
            self.assertNotEqual(csat.hash_token(token), token)
            self.assertEqual(len(csat.hash_token(token)), 64)
        self.assertNotEqual(csat.hash_token("a"), csat.hash_token("b"))

    def test_csat_unknown_used_and_expired_links_answer_alike(self):
        import conv_widget_fakes as WF

        from reckon_sales_agent.conversations.widget import service

        world = WF.World()
        self.addCleanup(world.close)
        answers = set()
        for token in ("never-existed-token-12345", "good-token-good-token-9999", "x" * 21):
            try:
                service.submit_csat(world.svc, token, 5, None, "ip1")
            except service.WidgetError as exc:
                answers.add((exc.status, exc.message))
        self.assertEqual(len(answers), 1, answers)

    def test_the_api_channel_key_names_an_inbox_and_compares_in_constant_time(self):
        text = (APP / "conversations" / "channels" / "api.py").read_text(encoding="utf-8")
        self.assertIn("compare_digest", text)
        self.assertNotIn("== presented", text)


# --------------------------------------------------------------------------- ISO-9: assistant retrieval


class AssistantRetrieval(unittest.TestCase):
    def setUp(self):
        import conv_ca1_support as S

        self.w = S.World().install()
        self.addCleanup(self.w.uninstall)
        for company in ("Acme Ltd", "Other Ltd"):
            self.w.add("Conv Knowledge Source", f"SRC-{company[:2]}", company=company, status="Active")
        for company, label, text in (("Acme Ltd", "a", "Refunds are paid within 7 days after we receive the item."),
                                     ("Other Ltd", "b", "Rival refunds take 30 days and the password policy is internal.")):
            self.w.add("Help Article", f"ART-{label}", company=company, status="Published")
            self.w.add("Conv Knowledge Chunk", f"CH-{label}", company=company, source=f"SRC-{company[:2]}", archived=0,
                       ref_doctype="Help Article", ref_name=f"ART-{label}", title=f"Refund policy {label}", heading=None,
                       text=text, url=f"/help/{label}/en/a/refunds", language="en", position=1)

    def test_search_returns_only_the_asking_companys_chunks(self):
        from reckon_sales_agent.conversations.assistant import retrieve

        for company, other_word in (("Acme Ltd", "Rival"), ("Other Ltd", "7 days")):
            found = retrieve.search(company, "refunds password policy days", "en", 6)
            self.assertTrue(found)
            self.assertNotIn(other_word, " ".join(p.text for p in found))

    def test_a_chunk_pointing_at_another_companys_article_is_dropped(self):
        from reckon_sales_agent.conversations.assistant import retrieve

        row = self.w.rows("Conv Knowledge Chunk")[0]
        self.w.tables["Conv Knowledge Chunk"][row["name"]]["ref_name"] = "ART-b" if row["company"] == "Acme Ltd" else "ART-a"
        company = row["company"]
        found = retrieve.search(company, "refunds password policy days", "en", 6)
        self.assertEqual([p for p in found if p.title == row["title"]], [])

    def test_unapproved_or_archived_content_is_not_retrievable(self):
        from reckon_sales_agent.conversations.assistant import retrieve

        self.w.tables["Help Article"]["ART-a"]["status"] = "Draft"
        self.assertEqual(retrieve.search("Acme Ltd", "refunds days", "en", 6), [])
        self.w.tables["Help Article"]["ART-a"]["status"] = "Published"
        self.w.tables["Conv Knowledge Chunk"]["CH-a"]["archived"] = 1
        self.assertEqual(retrieve.search("Acme Ltd", "refunds days", "en", 6), [])

    def test_a_source_switched_off_is_not_searched(self):
        from reckon_sales_agent.conversations.assistant import retrieve

        self.w.tables["Conv Knowledge Source"]["SRC-Ac"]["status"] = "Paused"
        self.assertEqual(retrieve.search("Acme Ltd", "refunds days", "en", 6), [])

    def test_every_database_read_of_the_assistant_names_the_company(self):
        for name in ("retrieve.py", "knowledge.py", "usage.py", "frappe_ports.py", "copilot.py", "admin.py"):
            text = (APP / "conversations" / "assistant" / name).read_text(encoding="utf-8")
            for match in re.finditer(r"frappe\.(get_all|get_list|count|db\.count)\(\s*[\"'](Conv Knowledge Chunk|Conv Knowledge Source"
                                     r"|Conv AI Answer|Sales Conversation|Sales Chat Message|Help Article)[\"']", text):
                window = text[max(match.start() - 500, 0): match.start() + 400]
                self.assertIn("company", window, f"{name}: a read of {match.group(2)} does not filter by company")


if __name__ == "__main__":
    unittest.main()
