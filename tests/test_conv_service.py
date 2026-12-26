"""CA1: ``conversations.service`` on an in-memory site: lists, counts, visibility, status, assignment, labels, realtime.
See conv_ca1_support for what the fake does and does not prove."""
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_ca1_support as S  # noqa: E402

UTC = timezone.utc
CO = "Acme Ltd"
T0 = datetime(2026, 12, 10, 9, 0)  # site time (UTC in the fake)


class Base(unittest.TestCase):
    def setUp(self):
        from reckon_sales_agent import constants as C
        self.C = C
        self.w = S.World().standard_site().install()
        self.addCleanup(self.w.uninstall)
        from reckon_sales_agent.conversations import permissions, realtime, service
        from reckon_sales_agent.conversations.types import ConversationFilters
        self.service, self.permissions, self.realtime, self.F = service, permissions, realtime, ConversationFilters
        w = self.w
        w.add("Conv Inbox", "IN-T", company=CO, title="Team", channel_type="Email", enabled=1,
              visibility_mode="Assigned and team", auto_assignment="Off", assistant_mode="Off")
        w.add("Conv Inbox", "IN-O", company=CO, title="Mine", channel_type="WhatsApp", enabled=1,
              visibility_mode="Assigned only", auto_assignment="Off", assistant_mode="Off")
        w.add("Conv Team", "Sales", company=CO, title="Sales")
        w.add("Conv Team", "Ops", company=CO, title="Ops")
        self.person("adm@x.com", C.ADMIN_ROLE)
        self.person("man@x.com", C.MANAGER_ROLE)
        self.person("ag@x.com", C.USER_ROLE, inboxes=("IN-A", "IN-T", "IN-O"), teams=("Sales",))
        self.person("ag2@x.com", C.USER_ROLE, inboxes=("IN-A", "IN-T"), teams=("Ops",))
        self.person("view@x.com", C.VIEWER_ROLE, inboxes=("IN-A", "IN-T"))
        self.person("out@x.com", C.ADMIN_ROLE, company="Other Ltd")
        self.n = 0

    def person(self, user, role, inboxes=(), teams=(), company=CO):
        w = self.w
        w.add("User", user, enabled=1, full_name=user.split("@")[0].title())
        w.roles[user] = [role]
        w.add("Tenant User Assignment", f"TUA-{user}", user=user, company=company, active=1)
        for inbox in inboxes:
            w.tables.setdefault("Conv Inbox Member", {})[f"M-{user}-{inbox}"] = {
                "name": f"M-{user}-{inbox}", "parent": inbox, "parenttype": "Conv Inbox", "user": user}
        for team in teams:
            w.tables.setdefault("Conv Team Member", {})[f"TM-{user}-{team}"] = {
                "name": f"TM-{user}-{team}", "parent": team, "parenttype": "Conv Team", "user": user}

    def conv(self, inbox="IN-A", assigned=None, team=None, status="Open", minutes=0, company=CO, **kw):
        self.n += 1
        data = dict(company=company, inbox=inbox, prospect="P1", title=f"Conv {self.n}", status=status, priority="None",
                    assigned_to=assigned, team=team, display_id=self.n, last_activity_at=T0 + timedelta(minutes=minutes),
                    unread_for_agent=0, sla_state="None", last_message_preview=f"preview {self.n}")
        data.update(kw)
        return self.w.add("Sales Conversation", f"SC-{self.n:03d}", **data)["name"]

    def ctx(self, user):
        return self.permissions.user_ctx(user)

    def page(self, user, tab="all", filters=None, cursor=None, limit=30):
        return self.service.list_rows(CO, self.ctx(user), filters or self.F(), tab, cursor, limit)

    def names(self, user, tab="all", **kw):
        return {r.name for r in self.page(user, tab, limit=100, **kw)[0]}


class Listing(Base):
    def test_paging_has_no_gaps_or_repeats_and_newest_first(self):
        made = [self.conv(minutes=i) for i in range(7)]
        made += [self.conv(minutes=3) for _ in range(2)]  # ties on activity time
        seen, cursor = [], None
        for _ in range(10):
            rows, cursor, _c = self.page("adm@x.com", cursor=cursor, limit=4)
            seen += [r.name for r in rows]
            if not cursor:
                break
        self.assertEqual(sorted(seen), sorted(made))
        self.assertEqual(len(seen), len(set(seen)))
        times = [self.w.row("Sales Conversation", n)["last_activity_at"] for n in seen]
        self.assertEqual(times, sorted(times, reverse=True))

    def test_paging_merges_visibility_groups(self):
        a = [self.conv("IN-A", minutes=i * 3) for i in range(4)]
        b = [self.conv("IN-T", assigned="ag@x.com", minutes=i * 3 + 1) for i in range(4)]
        c = [self.conv("IN-O", assigned="ag@x.com", minutes=i * 3 + 2) for i in range(4)]
        seen, cursor = [], None
        while True:
            rows, cursor, _c = self.page("ag@x.com", cursor=cursor, limit=5)
            seen += [r.name for r in rows]
            if not cursor:
                break
        self.assertEqual(sorted(seen), sorted(a + b + c))
        stamps = [self.w.row("Sales Conversation", n)["last_activity_at"] for n in seen]
        self.assertEqual(stamps, sorted(stamps, reverse=True))

    def test_visibility_by_role(self):
        mine_a = self.conv("IN-A", assigned="ag2@x.com")
        team_ok = self.conv("IN-T", assigned="ag2@x.com", team="Sales")
        team_no = self.conv("IN-T", assigned="ag2@x.com", team="Ops")
        free_t = self.conv("IN-T")
        only_me = self.conv("IN-O", assigned="ag@x.com")
        only_other = self.conv("IN-O", assigned="ag2@x.com")
        foreign = self.conv("IN-B", company="Other Ltd")
        everything = {mine_a, team_ok, team_no, free_t, only_me, only_other}
        self.assertEqual(self.names("adm@x.com"), everything)
        self.assertEqual(self.names("man@x.com"), everything)
        self.assertEqual(self.names("ag@x.com"), {mine_a, team_ok, free_t, only_me})
        self.assertEqual(self.names("ag2@x.com"), {mine_a, team_ok, team_no, free_t})  # not a member of IN-O
        self.assertEqual(self.names("view@x.com"), {mine_a, free_t})  # no team, so only the unassigned one of IN-T
        self.assertNotIn(foreign, self.names("adm@x.com"))

    def test_tabs(self):
        mine = self.conv(assigned="ag@x.com")
        free = self.conv()
        other = self.conv(assigned="ag2@x.com")
        self.assertEqual(self.names("ag@x.com", "mine"), {mine})
        self.assertEqual(self.names("ag@x.com", "unassigned"), {free})
        self.assertEqual(self.names("ag@x.com", "all"), {mine, free, other})

    def test_counts_match_the_lists(self):
        self.conv(assigned="ag@x.com")
        self.conv(assigned="ag@x.com", status="Pending")
        self.conv(assigned="ag@x.com", status="Resolved")
        self.conv(assigned="ag@x.com", status="Snoozed")
        self.conv()
        self.conv("IN-T", assigned="ag2@x.com", team="Ops")
        self.conv("IN-O", assigned="ag2@x.com")
        for user in ("adm@x.com", "ag@x.com", "ag2@x.com", "view@x.com"):
            counts = self.service.counts(CO, self.ctx(user))
            self.assertEqual(counts["all"], len(self.names(user, "all")), user)
            self.assertEqual(counts["mine"], len(self.names(user, "mine")), user)
            self.assertEqual(counts["unassigned"], len(self.names(user, "unassigned")), user)
        self.assertEqual(self.service.counts(CO, self.ctx("ag@x.com"))["inbox:IN-A"], 3)

    def test_filters(self):
        a = self.conv(priority="High", labels_text="Billing, vip", sla_state="Breached", waiting_since=T0)
        b = self.conv(priority="Low", status="Resolved")
        c = self.conv("IN-T", team="Sales")
        f = self.F
        self.assertEqual(self.names("adm@x.com", filters=f(priority=("High",))), {a})
        self.assertEqual(self.names("adm@x.com", filters=f(status=("Resolved",))), {b})
        self.assertEqual(self.names("adm@x.com", filters=f(inbox=("IN-T",))), {c})
        self.assertEqual(self.names("adm@x.com", filters=f(team="Sales")), {c})
        self.assertEqual(self.names("adm@x.com", filters=f(sla_state=("Breached",))), {a})
        self.assertEqual(self.names("adm@x.com", filters=f(waiting=True)), {a})

    def test_filter_validation(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        good = self.service.validate_filters({"status": ["Open"], "assignee": "me", "priority": "High", "text": " hi "})
        self.assertEqual((good.status, good.assignee, good.priority, good.text), (("Open",), "me", ("High",), "hi"))
        for bad in ({"company": "Other Ltd"}, {"status": ["Weird"]}, {"assignee": "not an address"}, {"text": "x" * 101},
                    {"created_between": ["2026-01-01", "2028-01-01"]}, {"attribute": {"Bad Key": "x"}}, "nope",
                    {"label": ["a"] * 21}):
            with self.assertRaises(ValidationFailed, msg=bad):
                self.service.validate_filters(bad)

    def test_a_ctx_of_another_company_is_refused(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        with self.assertRaises(PermissionDenied):
            self.service.list_rows("Other Ltd", self.ctx("adm@x.com"), self.F(), "all", None, 10)
        with self.assertRaises(PermissionDenied):
            self.service.counts("Other Ltd", self.ctx("adm@x.com"))

    def test_a_viewer_reads_but_a_bad_cursor_is_refused(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        self.conv()
        self.assertEqual(len(self.page("view@x.com")[0]), 1)
        with self.assertRaises(ValidationFailed):
            self.page("adm@x.com", cursor="garbage|x")

    def test_rows_hold_a_preview_but_no_message_body(self):
        self.conv()
        row = self.page("adm@x.com")[0][0]
        self.assertEqual(row.preview, "preview 1")
        self.assertFalse(hasattr(row, "text"))


class Status(Base):
    def setUp(self):
        super().setUp()
        self.c = self.conv(assigned="ag@x.com", waiting_since=T0)

    def row(self):
        return self.w.row("Sales Conversation", self.c)

    def events(self):
        return [e["event"] for e in self.w.rows("Conv Audit Event")]

    def test_resolve_and_reopen(self):
        self.service.set_status(CO, self.c, "Resolved", "ag@x.com")
        r = self.row()
        self.assertEqual((r["status"], r["resolved_by"], r["waiting_since"]), ("Resolved", "Person", None))
        self.assertIsNotNone(r["resolved_on"])
        self.service.set_status(CO, self.c, "Open", "ag@x.com")
        self.assertEqual((self.row()["status"], self.row()["resolved_on"]), ("Open", None))
        self.assertIn("status_changed", self.events())

    def test_resolved_by_the_system_is_a_timeout(self):
        self.service.set_status(CO, self.c, "Resolved", "system")
        self.assertEqual(self.row()["resolved_by"], "Timeout")
        self.assertEqual(self.service._resolved_by("rule:Close old"), "Rule")
        self.assertEqual(self.service._resolved_by("assistant"), "Assistant")

    def test_snooze_rules(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        now = self.service.utcnow()
        for bad in (None, now - timedelta(hours=1), now + timedelta(days=91)):
            with self.assertRaises(ValidationFailed):
                self.service.set_status(CO, self.c, "Snoozed", "ag@x.com", bad)
        self.service.set_status(CO, self.c, "Snoozed", "ag@x.com", now + timedelta(hours=2))
        self.assertEqual(self.row()["status"], "Snoozed")
        self.assertIsNotNone(self.row()["snoozed_until"])

    def test_unknown_status_refused(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        with self.assertRaises(ValidationFailed):
            self.service.set_status(CO, self.c, "Deleted", "ag@x.com")

    def test_wake_snoozed(self):
        now = self.service.utcnow()
        self.service.set_status(CO, self.c, "Snoozed", "ag@x.com", now + timedelta(hours=1))
        self.assertEqual(self.service.wake_snoozed(now), 0)
        self.assertEqual(self.service.wake_snoozed(now + timedelta(hours=2)), 1)
        self.assertEqual(self.row()["status"], "Open")

    def test_sla_pause_and_resume_move_the_deadlines(self):
        due = self.service.to_site(self.service.utcnow()) + timedelta(hours=1)
        self.w.row("Sales Conversation", self.c).update(sla_first_response_due=due, sla_resolution_due=due)
        self.service.set_status(CO, self.c, "Pending", "ag@x.com")
        self.assertIn("sla_paused", self.events())
        # pretend the pause began three hours ago
        for e in self.w.rows("Conv Audit Event"):
            if e["event"] == "sla_paused":
                e["detail_json"] = json.dumps({"at": self.service.iso(self.service.utcnow() - timedelta(hours=3))})
        self.service.set_status(CO, self.c, "Open", "ag@x.com")
        moved = self.row()["sla_first_response_due"] - due
        self.assertTrue(timedelta(hours=2, minutes=59) < moved < timedelta(hours=3, minutes=1), moved)
        self.assertIn("sla_resumed", self.events())

    def test_who_may_change_status(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        hidden = self.conv("IN-O", assigned="ag2@x.com")
        for user, target, ok in (("view@x.com", self.c, False), ("ag2@x.com", hidden, False), ("ag@x.com", hidden, False),
                                 ("adm@x.com", hidden, True), ("man@x.com", hidden, True), ("ag@x.com", self.c, True)):
            if ok:
                self.service.set_status(CO, target, "Pending", user)
            else:
                with self.assertRaises(PermissionDenied, msg=(user, target)):
                    self.service.set_status(CO, target, "Pending", user)

    def test_another_company_cannot_touch_it(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        with self.assertRaises(PermissionDenied):
            self.service.set_status("Other Ltd", self.c, "Resolved", "out@x.com")
        with self.assertRaises(PermissionDenied):
            self.service.set_status(CO, self.c, "Resolved", "out@x.com")
        self.assertEqual(self.row()["status"], "Open")

    def test_hand_back_lets_the_assistant_answer_again(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied

        self.w.add("Sales Conversation", "H1", company=CO, inbox=self.row()["inbox"], status="Open", assigned_to="ag@x.com",
                   ai_mode="Human only", handoff_reason="The customer asked for a person.")
        with self.assertRaises(PermissionDenied):
            self.service.hand_back(CO, "H1", "nobody@x.com")
        self.service.hand_back(CO, "H1", "ag@x.com")
        row = next(r for r in self.w.rows("Sales Conversation") if r["name"] == "H1")
        self.assertEqual((row["ai_mode"], row.get("handoff_reason")), ("Company default", None))
        self.assertEqual(len([r for r in self.w.rows("Conv Audit Event") if r["event"] == "assistant_resumed"]), 1)
        self.service.hand_back(CO, "H1", "ag@x.com")  # already the assistant's: nothing more happens
        self.assertEqual(len([r for r in self.w.rows("Conv Audit Event") if r["event"] == "assistant_resumed"]), 1)

    def test_priority(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        self.service.set_priority(CO, self.c, "Urgent", "ag@x.com")
        self.assertEqual(self.row()["priority"], "Urgent")
        with self.assertRaises(ValidationFailed):
            self.service.set_priority(CO, self.c, "Whenever", "ag@x.com")


class Assign(Base):
    def setUp(self):
        super().setUp()
        self.c = self.conv("IN-O", assigned="ag@x.com")

    def test_assign_and_unassign(self):
        free = self.conv("IN-A")
        self.service.assign(CO, free, "ag2@x.com", "ag2@x.com")
        self.assertEqual(self.w.row("Sales Conversation", free)["assigned_to"], "ag2@x.com")
        self.service.assign(CO, free, "ag2@x.com", None)
        self.assertIsNone(self.w.row("Sales Conversation", free)["assigned_to"])

    def test_cannot_assign_to_someone_without_the_inbox_or_outside_the_company_or_a_viewer(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        for target in ("ag2@x.com", "out@x.com", "view@x.com", "nobody@x.com"):
            with self.assertRaises(ValidationFailed, msg=target):
                self.service.assign(CO, self.c, "adm@x.com", target)
        self.assertEqual(self.w.row("Sales Conversation", self.c)["assigned_to"], "ag@x.com")

    def test_team_assignment_checks_the_company(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        self.w.add("Conv Team", "Foreign", company="Other Ltd", title="F")
        with self.assertRaises(PermissionDenied):
            self.service.assign(CO, self.c, "adm@x.com", "ag@x.com", "Foreign")
        self.service.assign(CO, self.c, "adm@x.com", "ag@x.com", "Sales")
        self.assertEqual(self.w.row("Sales Conversation", self.c)["team"], "Sales")

    def test_viewer_cannot_assign(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        with self.assertRaises(PermissionDenied):
            self.service.assign(CO, self.conv(), "view@x.com", "ag@x.com")


class Labels(Base):
    def setUp(self):
        super().setUp()
        self.c = self.conv()
        self.w.add("Conv Label", "L1", company=CO, title="Billing")
        self.w.add("Conv Label", "L2", company=CO, title="VIP")
        self.w.add("Conv Label", "LX", company="Other Ltd", title="Foreign")

    def test_add_is_idempotent_and_keeps_labels_text(self):
        self.service.add_label(CO, self.c, "L1", "ag@x.com")
        self.service.add_label(CO, self.c, "L1", "ag@x.com")
        self.service.add_label(CO, self.c, "L2", "ag@x.com")
        self.assertEqual(len(self.w.rows("Conv Conversation Label")), 2)
        self.assertEqual(self.w.row("Sales Conversation", self.c)["labels_text"], "Billing, VIP")
        self.service.remove_label(CO, self.c, "L1", "ag@x.com")
        self.assertEqual(self.w.row("Sales Conversation", self.c)["labels_text"], "VIP")
        self.service.remove_label(CO, self.c, "L1", "ag@x.com")  # nothing to remove: fine

    def test_foreign_label_and_viewer_refused(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        with self.assertRaises(PermissionDenied):
            self.service.add_label(CO, self.c, "LX", "ag@x.com")
        with self.assertRaises(PermissionDenied):
            self.service.add_label(CO, self.c, "L1", "view@x.com")


class Reading(Base):
    def test_mark_read_and_unread(self):
        c = self.conv(assigned="ag@x.com", unread_for_agent=3, last_inbound_at=T0)
        self.assertEqual(self.page("ag@x.com")[0][0].unread, 3)
        self.service.mark_read(CO, c, "ag@x.com")
        self.assertEqual(self.page("ag@x.com")[0][0].unread, 0)
        self.service.mark_unread(CO, c, "ag@x.com")
        self.assertGreaterEqual(self.page("ag@x.com")[0][0].unread, 1)

    def test_mark_read_needs_visibility(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        c = self.conv("IN-O", assigned="ag2@x.com")
        with self.assertRaises(PermissionDenied):
            self.service.mark_read(CO, c, "ag@x.com")


class SoftDelete(Base):
    def test_without_the_field_it_refuses_plainly(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        with self.assertRaises(ValidationFailed):
            self.service.delete(CO, self.conv(), "adm@x.com")

    def test_with_the_field_it_hides_from_lists_and_counts(self):
        self.w.soft_delete = True
        self.w.add("Sales Prospect", "P1", company=CO, business_name="V")
        keep, gone = self.conv(), self.conv()
        self.service.delete(CO, gone, "adm@x.com")
        self.assertEqual(self.names("adm@x.com"), {keep})
        self.assertEqual(self.service.counts(CO, self.ctx("adm@x.com"))["all"], 1)

    def test_agents_and_viewers_may_not_delete(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        self.w.soft_delete = True
        for user in ("ag@x.com", "view@x.com"):
            with self.assertRaises(PermissionDenied):
                self.service.delete(CO, self.conv(), user)


class Realtime(Base):
    def test_only_permitted_people_get_an_event_and_it_holds_ids_only(self):
        secret = self.conv("IN-O", assigned="ag@x.com", last_message_preview="card 4111 secret")
        self.service._publish(CO, secret, "IN-O")
        users = {u for _e, _m, u in self.w.realtime}
        self.assertEqual(users, {"adm@x.com", "man@x.com", "ag@x.com"})
        for _e, message, _u in self.w.realtime:
            self.assertEqual(set(message), {"type", "conversation", "inbox", "at"})
            self.assertNotIn("secret", str(message))

    def test_a_failing_publish_never_raises(self):
        c = self.conv()
        self.w.frappe.publish_realtime = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("redis"))
        self.service._publish(CO, c, "IN-A")
        self.assertTrue(self.w.errors)

    def test_changes_since_gives_the_same_set_as_the_list(self):
        for _ in range(3):
            self.conv("IN-A")
            self.conv("IN-T", assigned="ag2@x.com", team="Ops")
            self.conv("IN-O", assigned="ag@x.com")
        for user in ("adm@x.com", "ag@x.com", "ag2@x.com", "view@x.com"):
            events, _cursor = self.realtime.changes_since(CO, self.ctx(user), "2026-12-14T00:00:00+00:00|")  # a fixed start: the default is "the last hour" of the real clock
            self.assertEqual({e.conversation for e in events}, self.names(user), user)

    def test_changes_since_refuses_another_company(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        with self.assertRaises(PermissionDenied):
            self.realtime.changes_since("Other Ltd", self.ctx("adm@x.com"), "")

    def test_payload_shape(self):
        from reckon_sales_agent.conversations.types import ConvEvent
        p = self.realtime.payload(ConvEvent("message_created", "SC-1", "IN-A", datetime(2026, 1, 1, tzinfo=UTC)))
        self.assertEqual(p, {"type": "message_created", "conversation": "SC-1", "inbox": "IN-A", "at": "2026-01-01T00:00:00Z"})


class Webhook(Base):
    def test_a_rule_webhook_queues_the_companys_own_subscription_with_ids_only(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        self.w.add("Sales Webhook Subscription", "WH1", company=CO, active=1)
        self.w.add("Sales Webhook Subscription", "WH2", company=CO, active=0)
        self.w.add("Sales Webhook Subscription", "WH3", company="Other Ltd", active=1)
        conv = self.conv()
        self.service.send_webhook(CO, conv, "WH1")
        self.assertEqual(len(self.w.enqueued), 1)
        method, kw = self.w.enqueued[0]
        self.assertTrue(method.endswith("webhook_service.deliver"))
        self.assertEqual((kw["subscription"], kw["hook_event"]), ("WH1", "conversation.rule"))
        self.assertEqual(json.loads(kw["payload"]), {"conversation": conv})
        self.service.send_webhook(CO, conv, "WH2")      # switched off: audited, not sent
        self.assertEqual(len(self.w.enqueued), 1)
        with self.assertRaises(PermissionDenied):
            self.service.send_webhook(CO, conv, "WH3")  # another Company's subscription


class Consent(Base):
    def setUp(self):
        super().setUp()
        self.w.add("Sales Prospect", "P1", company=CO, business_name="V")
        from reckon_sales_agent.conversations import attributes
        self.attributes = attributes

    def state(self):
        rows = [r for r in self.w.rows("Conv Contact Profile") if r["prospect"] == "P1"]
        return rows[0]["consent_state"] if rows else None

    def test_a_person_records_that_the_contact_asked_to_stop(self):
        self.assertTrue(self.attributes.set_consent(CO, "ag@x.com", "P1", "Withdrawn"))
        self.assertEqual(self.state(), "Withdrawn")
        self.assertFalse(self.attributes.set_consent(CO, "ag@x.com", "P1", "Withdrawn"))   # nothing changed
        events = [e["event"] for e in self.w.rows("Conv Audit Event")]
        self.assertEqual(events.count("consent_withdrawn"), 1)

    def test_a_person_cannot_turn_a_withdrawal_back_into_consent(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        self.attributes.set_consent(CO, "ag@x.com", "P1", "Withdrawn")
        with self.assertRaises(ValidationFailed):
            self.attributes.set_consent(CO, "adm@x.com", "P1", "Given")
        self.assertEqual(self.state(), "Withdrawn")

    def test_viewers_and_other_companies_are_refused(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied
        with self.assertRaises(PermissionDenied):
            self.attributes.set_consent(CO, "view@x.com", "P1", "Withdrawn")
        with self.assertRaises(PermissionDenied):
            self.attributes.set_consent(CO, "out@x.com", "P1", "Withdrawn")
        self.assertIsNone(self.state())


class RetentionSettings(Base):
    def setUp(self):
        super().setUp()
        from reckon_sales_agent.conversations import retention
        self.retention = retention
        self.w.row("Sales Agent Settings", CO)["conversation_retention_months"] = None

    def test_default_then_changed_by_an_admin_only(self):
        from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
        self.assertEqual(self.retention.get_months(CO), 24)
        self.assertEqual(self.retention.set_months(CO, "adm@x.com", "12"), 12)
        self.assertEqual(self.retention.get_months(CO), 12)
        self.assertEqual(self.retention.set_months(CO, "adm@x.com", 0), 0)
        for bad in ("abc", -1, 121, None):
            with self.assertRaises(ValidationFailed):
                self.retention.set_months(CO, "adm@x.com", bad)
        with self.assertRaises(PermissionDenied):
            self.retention.set_months(CO, "ag@x.com", 6)
        self.assertEqual(self.retention.get_months(CO), 0)
        self.assertIn("retention_changed", [e["event"] for e in self.w.rows("Conv Audit Event")])


if __name__ == "__main__":
    unittest.main()
