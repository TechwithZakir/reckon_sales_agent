"""CA1: the visibility matrix. ``can_view``, ``visibility_groups`` (one query per group) and ``groups_to_sql`` (run on a
real SQLite table) must give the same answer for every role, mode and conversation (no Frappe)."""
import itertools
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.contracts.errors import PermissionDenied  # noqa: E402
from reckon_sales_agent.conversations import permissions as P  # noqa: E402
from reckon_sales_agent.conversations.types import ACTION_NAMES, ConversationFacts, UserCtx  # noqa: E402

CO = "Acme Ltd"
MODES = ("All members", "Assigned and team", "Assigned only")


def ctx(role, user="me@x.com", teams=("Sales",), inboxes=("In-All", "In-Team", "In-Mine"), company=CO, staff=False):
    return UserCtx(user=user, company=company, role=role, teams=tuple(teams), inboxes=tuple(inboxes),
                   is_platform_staff=staff)


INBOX_MODE = {"In-All": "All members", "In-Team": "Assigned and team", "In-Mine": "Assigned only",
              "In-Other": "All members", "In-Weird": "Whatever"}


def rows():
    out = []
    n = 0
    for inbox, assignee, team, company in itertools.product(INBOX_MODE, (None, "me@x.com", "you@x.com"),
                                                            (None, "Sales", "Ops"), (CO, "Other Ltd")):
        n += 1
        out.append({"name": f"C{n}", "company": company, "inbox": inbox, "assigned_to": assignee, "team": team})
    return out


def facts_of(row):
    return ConversationFacts(company=row["company"], inbox=row["inbox"], visibility_mode=INBOX_MODE[row["inbox"]],
                             assigned_to=row["assigned_to"], team=row["team"])


def sql_visible(groups, data):
    db = sqlite3.connect(":memory:")
    db.execute("create table `tabSales Conversation` (name text, company text, inbox text, assigned_to text, team text)")
    db.executemany("insert into `tabSales Conversation` values (?,?,?,?,?)",
                   [(r["name"], r["company"], r["inbox"], r["assigned_to"], r["team"]) for r in data])
    clause = P.groups_to_sql(groups, lambda v: "'" + str(v).replace("'", "''") + "'")
    return {r[0] for r in db.execute(f"select name from `tabSales Conversation` where {clause}")}


class Matrix(unittest.TestCase):
    def check(self, who):
        data = rows()
        groups = P.visibility_groups(who, INBOX_MODE)
        by_rule = {r["name"] for r in data if P.can_view(who, facts_of(r))}
        by_groups = {r["name"] for r in data if P.row_visible(groups, r)}
        by_sql = sql_visible(groups, data)
        self.assertEqual(by_rule, by_groups, who.role)
        self.assertEqual(by_rule, by_sql, who.role)
        return by_rule, data

    def test_admin_and_manager_see_the_whole_company_only(self):
        for role in ("admin", "manager"):
            seen, data = self.check(ctx(role))
            self.assertEqual(seen, {r["name"] for r in data if r["company"] == CO})

    def test_agent_matrix(self):
        seen, data = self.check(ctx("agent"))
        chosen = [r for r in data if r["name"] in seen]
        self.assertTrue(chosen)
        for r in chosen:
            self.assertEqual(r["company"], CO)
            self.assertIn(r["inbox"], ("In-All", "In-Team", "In-Mine"))
            mode = INBOX_MODE[r["inbox"]]
            if mode == "Assigned only":
                self.assertEqual(r["assigned_to"], "me@x.com")
            if mode == "Assigned and team":
                self.assertTrue(r["assigned_to"] in (None, "me@x.com") or r["team"] == "Sales")

    def test_assigned_and_team_exact(self):
        who = ctx("agent")
        yes = [(None, None), (None, "Ops"), ("me@x.com", "Ops"), ("you@x.com", "Sales")]
        no = [("you@x.com", None), ("you@x.com", "Ops")]
        for assignee, team in yes:
            self.assertTrue(P.can_view(who, ConversationFacts(CO, "In-Team", "Assigned and team", assignee, team)), (assignee, team))
        for assignee, team in no:
            self.assertFalse(P.can_view(who, ConversationFacts(CO, "In-Team", "Assigned and team", assignee, team)), (assignee, team))

    def test_viewer_sees_same_rows_as_agent_but_cannot_write(self):
        a, _ = self.check(ctx("agent"))
        v, _ = self.check(ctx("viewer"))
        self.assertEqual(a, v)
        facts = ConversationFacts(CO, "In-All", "All members")
        for action in ACTION_NAMES:
            self.assertEqual(P.can(ctx("viewer"), action, facts), action in ("view", "view_reports"), action)

    def test_non_member_inbox_is_hidden(self):
        who = ctx("agent", inboxes=("In-All",))
        seen, data = self.check(who)
        self.assertTrue(all(r["inbox"] == "In-All" for r in data if r["name"] in seen))
        none = ctx("agent", inboxes=())
        seen, _ = self.check(none)
        self.assertEqual(seen, set())

    def test_unknown_mode_fails_closed(self):
        f = ConversationFacts(CO, "In-Weird", "Whatever", "me@x.com", "Sales")
        self.assertFalse(P.can_view(ctx("agent", inboxes=("In-Weird",)), f.__class__(CO, "In-Weird", "Whatever", None, None)))
        groups = P.visibility_groups(ctx("agent", inboxes=("In-Weird",)), {"In-Weird": "Whatever"})
        self.assertTrue(all(["assigned_to", "=", "me@x.com"] in g for g in groups))
        self.assertEqual(P.visibility_groups(ctx("agent", inboxes=("Unlisted",)), {}),
                         [[["company", "=", CO], ["inbox", "in", ["Unlisted"]], ["assigned_to", "=", "me@x.com"]]])

    def test_other_company_never(self):
        for role in ("admin", "manager", "agent", "viewer"):
            self.assertFalse(P.can_view(ctx(role), ConversationFacts("Other Ltd", "In-All", "All members")))

    def test_unknown_role_sees_nothing(self):
        who = ctx("stranger")
        self.assertEqual(P.visibility_groups(who, INBOX_MODE), [])
        self.assertEqual(P.groups_to_sql([], str), "1=0")
        self.assertFalse(P.can_view(who, ConversationFacts(CO, "In-All", "All members")))
        self.assertTrue(P.list_filter(who).deny_all)

    def test_sql_values_are_escaped(self):
        who = ctx("agent", user="o'brien@x.com", inboxes=("A'B",))
        data = [{"name": "C1", "company": CO, "inbox": "A'B", "assigned_to": "o'brien@x.com", "team": None},
                {"name": "C2", "company": CO, "inbox": "A'B", "assigned_to": "x", "team": None}]
        self.assertEqual(sql_visible(P.visibility_groups(who, {"A'B": "Assigned only"}), data), {"C1"})

    def test_bad_field_name_is_refused(self):
        self.assertEqual(P.groups_to_sql([[["name; drop table x", "=", "1"]]], str), "1=0")


class ActionsByRole(unittest.TestCase):
    facts = ConversationFacts(CO, "In-All", "All members")

    def test_table(self):
        allowed = {
            "admin": set(ACTION_NAMES),
            "manager": set(ACTION_NAMES) - {"enable_auto_reply"},
            "agent": {"view", "reply", "note", "assign", "set_status", "set_priority", "label", "view_reports"},
            "viewer": {"view", "view_reports"},
        }
        for role, want in allowed.items():
            got = {a for a in ACTION_NAMES if P.can(ctx(role), a, self.facts)}
            self.assertEqual(got, want, role)

    def test_conversation_actions_need_visibility(self):
        hidden = ConversationFacts(CO, "In-Mine", "Assigned only", "you@x.com", None)
        self.assertFalse(P.can(ctx("agent"), "reply", hidden))
        self.assertTrue(P.can(ctx("admin"), "reply", hidden))

    def test_wrong_company_and_unknown_action(self):
        self.assertFalse(P.can(ctx("admin"), "view", ConversationFacts("Other Ltd", "I", "All members")))
        self.assertFalse(P.can(ctx("admin"), "launch_missiles"))
        self.assertFalse(P.can(None, "view"))

    def test_assert_can_raises_plain_message(self):
        with self.assertRaises(PermissionDenied) as caught:
            P.assert_can(ctx("viewer"), "reply")
        self.assertEqual(str(caught.exception), P.DENIED)


class Hooks(unittest.TestCase):
    class Doc:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    def test_signature(self):
        import inspect
        self.assertEqual(list(inspect.signature(P.permission_query_conditions).parameters), ["user", "doctype"])
        self.assertEqual(list(inspect.signature(P.has_permission).parameters), ["doc", "ptype", "user"])


if __name__ == "__main__":
    unittest.main()
