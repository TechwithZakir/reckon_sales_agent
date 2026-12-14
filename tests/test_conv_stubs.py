"""Step 0 guard: the Conversations stubs import and match docs/conversation-agent/contracts.md, the fakes behave, and
every hook the lead registered resolves to a real function. Static (no Frappe, no database)."""
import ast
import dataclasses
import importlib
import inspect
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import conv_fakes as F

from reckon_sales_agent import constants as C
from reckon_sales_agent.conversations import types as T

REPO = Path(__file__).parents[1]
CONTRACTS = (REPO / "docs" / "conversation-agent" / "contracts.md").read_text(encoding="utf-8")
PKG = "reckon_sales_agent.conversations"
# Functions that cron calls: they must return at once (not raise) until their sprint fills them.
SCHEDULED = {
    "service.wake_snoozed", "sla.check_sla", "assignment.mark_stale_offline", "assistant.usage.auto_resolve_due",
    "helpcenter.search.warm_cache", "retention.purge_expired_conversations", "widget.abuse.purge_old_sessions",
}
# Not in contracts.md sections 2 to 8 but required by hooks (lead-added): module -> names.
EXTRA = {"events": ["on_help_article_update"], "helpcenter.search": ["warm_cache"], "widget.abuse": ["purge_old_sessions"],
         "retention": ["purge_expired_conversations"]}


def contract_defs() -> list[tuple[list[str], str, list[str], bool, str | None]]:
    """(candidate modules, function, parameter names, is_method, class) read from the code blocks of contracts.md."""
    out = []
    heading_module = None
    for block_head, block in re.findall(r"(## [^\n]*\n)(?:[^`]*?)```python\n(.*?)```", CONTRACTS, re.S):
        m = re.search(r"`conversations/([\w/]+)\.py`", block_head)
        heading_module = [m.group(1).replace("/", ".")] if m else None
        modules = heading_module
        lines = block.split("\n")
        i, cls = 0, None
        while i < len(lines):
            line = lines[i]
            c = re.match(r"#\s*([\w/ .]+\.py)", line)
            if c:
                modules = [x.replace("/", ".") for x in re.findall(r"([\w/]+)\.py", line)]
                prefix = ""
                if len(modules) == 1 and "." in modules[0] and modules[0].split(".")[0] in ("channels", "widget"):
                    prefix = ""
                modules = [prefix + x for x in modules]
            if line.startswith("class "):
                cls = re.match(r"class (\w+)", line).group(1)
            elif line and not line.startswith((" ", "#")):
                cls = None
            d = re.match(r"(\s*)def (\w+)\(", line)
            if d and modules:
                text = line
                while text.count("(") > text.count(")") and i + 1 < len(lines):
                    i += 1
                    text += " " + lines[i].strip()
                text = re.sub(r"\s+#.*$", "", text).strip()
                head = text.split(") ->")[0] if ") ->" in text else text.rsplit(")", 1)[0]
                params_src = head[head.index("(") + 1:]
                tree = ast.parse(f"def f({params_src}): pass")
                names = [a.arg for a in tree.body[0].args.args + tree.body[0].args.kwonlyargs]
                if tree.body[0].args.kwarg:
                    names.append(tree.body[0].args.kwarg.arg)
                out.append((modules, d.group(2), names, bool(d.group(1)), cls))
            i += 1
    return out


class ContractTests(unittest.TestCase):
    def test_contract_blocks_were_found(self):
        self.assertGreater(len(contract_defs()), 80)

    def test_every_contract_function_exists_with_the_same_parameters(self):
        missing = []
        for modules, name, params, is_method, cls in contract_defs():
            found = None
            for module in modules:
                mod = importlib.import_module(f"{PKG}.{module}")
                target = getattr(mod, cls, None) if is_method and cls else mod
                if target is not None and hasattr(target, name):
                    found = getattr(target, name)
                    break
            if found is None:
                missing.append(f"{modules}.{name}")
                continue
            actual = [p for p in inspect.signature(found).parameters if p != "self"]
            expected = [p for p in params if p != "self"]
            self.assertEqual(actual, expected, f"{modules}.{name}")
        self.assertEqual(missing, [])

    def test_no_contract_function_is_still_a_stub(self):
        """Step 0 asserted every stub raised NotImplementedError. The sprints filled them: none may be left behind."""
        checked, stubs = 0, []
        for modules, name, _params, is_method, cls in contract_defs():
            for module in modules:
                mod = importlib.import_module(f"{PKG}.{module}")
                target = getattr(mod, cls, None) if is_method and cls else mod
                func = getattr(target, name, None) if target is not None else None
                if func is None:
                    continue
                checked += 1
                try:
                    source = inspect.getsource(func)
                except (OSError, TypeError):
                    break
                if "raise NotImplementedError" in source:
                    stubs.append(f"{module}.{name}")
                break
        self.assertGreater(checked, 60)
        self.assertEqual(stubs, [])

    def test_scheduler_and_event_entries_exist_and_are_callable(self):
        """They need Frappe to run (the bench smoke test and the unit tests with fakes cover that); here they must resolve."""
        for module, names in EXTRA.items():
            mod = importlib.import_module(f"{PKG}.{module}")
            for name in names:
                self.assertTrue(callable(getattr(mod, name)), f"{module}.{name}")
        for dotted in SCHEDULED:
            module, name = dotted.rsplit(".", 1)
            self.assertTrue(callable(getattr(importlib.import_module(f"{PKG}.{module}"), name)), dotted)

    def test_every_planned_module_exists_with_an_owner_line(self):
        planned = ("permissions service messages intake assignment rules canned macros labels teams views attributes sla hours "
                   "csat notify realtime reports retention channels.base channels.web channels.email channels.meta "
                   "channels.whatsapp channels.telegram channels.api widget.session widget.abuse widget.config "
                   "helpcenter.articles helpcenter.portals helpcenter.render helpcenter.search helpcenter.feedback "
                   "helpcenter.seo assistant.knowledge assistant.retrieve assistant.graph assistant.answer "
                   "assistant.policy assistant.copilot assistant.usage").split()
        for module in planned:
            mod = importlib.import_module(f"{PKG}.{module}")
            self.assertRegex(mod.__doc__ or "", r"Owner: CA[1-4]", module)

    def test_hook_targets_resolve(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("rsa_hooks_conv", REPO / "reckon_sales_agent" / "hooks.py")
        hooks = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hooks)
        targets = [t for t in hooks.scheduler_events["cron"]["0-59/5 * * * *"] + hooks.scheduler_events["hourly"]
                   + hooks.scheduler_events["daily"] if ".conversations." in t]
        targets.append(hooks.doc_events["Help Article"]["on_update"])
        self.assertGreaterEqual(len(targets), 8)
        for dotted in targets:
            module, name = dotted.rsplit(".", 1)
            self.assertTrue(callable(getattr(importlib.import_module(module), name)), dotted)
        routes = {r["from_route"]: r["to_route"] for r in hooks.website_route_rules}
        for route in ("/chat/<public_key>", "/chat/<public_key>/frame", "/rate/<token>", "/help/<portal>"):
            self.assertIn(route, routes)
            folder = routes[route]
            self.assertTrue((REPO / "reckon_sales_agent" / "www" / folder).with_suffix(".py").exists()
                            or (REPO / "reckon_sales_agent" / "www" / folder / "index.py").exists(), route)


class TypesTests(unittest.TestCase):
    def test_types_are_frozen_and_free_of_frappe(self):
        source = (REPO / "reckon_sales_agent" / "conversations" / "types.py").read_text(encoding="utf-8")
        self.assertNotIn("frappe", source)
        for name, obj in vars(T).items():
            if dataclasses.is_dataclass(obj):
                self.assertTrue(obj.__dataclass_params__.frozen, name)

    def test_the_contract_example_types_construct(self):
        inbound = F.make_inbound()
        self.assertEqual(inbound.channel, "Website")
        with self.assertRaises(dataclasses.FrozenInstanceError):
            inbound.text = "changed"
        self.assertEqual(T.SendDecision("draft", ("x",)).outcome, "draft")


class ConstantsTests(unittest.TestCase):
    def test_conversations_constants(self):
        self.assertEqual(C.USAGE_SUPPORT_AI, "Support AI Call")
        self.assertEqual(C.USAGE_LIMIT_FIELDS[C.USAGE_SUPPORT_AI], "monthly_support_ai_limit")
        self.assertIn("monthly_support_ai_limit", C.DEFAULT_LIMITS)
        self.assertEqual(C.VIEWER_ROLE, "Reckon Sales Agent Viewer")
        self.assertIn(C.VIEWER_ROLE, C.SAAS_ROLES)
        self.assertEqual(C.CONV_REALTIME_EVENT, "rsa_conv")
        for name in C.CONV_DOCTYPES:
            self.assertIn(name, C.COMPANY_DOCTYPES)
        for name in C.CONV_CHILD_DOCTYPES:
            self.assertIn(name, C.CHILD_DOCTYPES)
        for page in C.CONVERSATION_PAGES:
            self.assertIn(page, C.ALLOWED_PAGES)
            folder = REPO / "reckon_sales_agent" / "reckon_sales_agent" / "page" / page.replace("-", "_")
            self.assertTrue((folder / f"{page.replace('-', '_')}.json").exists(), page)

    def test_the_usage_ledger_accepts_the_new_type(self):
        import json

        ledger = json.loads((REPO / "reckon_sales_agent" / "reckon_sales_agent" / "doctype" / "sales_usage_ledger"
                             / "sales_usage_ledger.json").read_text(encoding="utf-8"))
        usage = next(f for f in ledger["fields"] if f["fieldname"] == "usage_type")
        self.assertIn(C.USAGE_SUPPORT_AI, usage["options"].split("\n"))
        for doctype in ("sales_agent_settings", "sales_agent_platform_settings"):
            doc = json.loads((REPO / "reckon_sales_agent" / "reckon_sales_agent" / "doctype" / doctype
                              / f"{doctype}.json").read_text(encoding="utf-8"))
            self.assertIn("monthly_support_ai_limit", {f["fieldname"] for f in doc["fields"]})


class FakesTests(unittest.TestCase):
    def test_fake_clock_only_moves_when_told(self):
        clock = F.FakeClock()
        first = clock()
        self.assertEqual(clock(), first)
        clock.advance(minutes=5)
        self.assertEqual(clock() - first, timedelta(minutes=5))

    def test_fake_adapter_enforces_the_reply_window(self):
        adapter = F.FakeChannelAdapter("WhatsApp", window_hours=24)
        now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
        ref = T.ConversationRef("Acme", "C1", "I1", "WhatsApp", "wa", last_inbound_at=now - timedelta(hours=25))
        window = adapter.can_reply(ref, now)
        self.assertTrue(window.needs_template and not window.open)
        self.assertTrue(adapter.can_reply(T.ConversationRef("Acme", "C1", "I1", "WhatsApp", "wa", now), now).open)

    def test_fake_adapter_records_sends_and_scripts_failures(self):
        adapter = F.FakeChannelAdapter()
        out = T.OutboundMessage("M1", "C1", "Hi", (), None)
        inbox = T.InboxRef("Acme", "I1", "Website")
        adapter.fail_next = T.SendResult(False, None, "down", True)
        self.assertFalse(adapter.send(inbox, out).ok)
        self.assertTrue(adapter.send(inbox, out).ok)
        self.assertEqual(len(adapter.sent), 1)

    def test_fake_drive_never_crosses_companies_and_creates_no_file_rows(self):
        drive = F.FakeDrive()
        ref = drive.upload_inbound_attachment("Acme", "a.png", "image/png", b"data")
        self.assertEqual(b"".join(drive.open_attachment("Acme", ref.drive_file_id)), b"data")
        with self.assertRaises(F.PermissionDenied):
            list(drive.open_attachment("Beta", ref.drive_file_id))
        self.assertEqual(drive.file_rows_created, 0)

    def test_fake_llm_is_scripted_and_loud(self):
        llm = F.FakeLLM([{"answer": "x"}])
        self.assertEqual(llm.complete_json("s", "u", {}), {"answer": "x"})
        with self.assertRaises(AssertionError):
            llm.complete_json("s", "u", {})
        self.assertEqual(len(llm.calls), 2)

    def test_fake_registry_and_realtime(self):
        registry = F.FakeAdapterRegistry()
        with self.assertRaises(F.ChannelError):
            registry.get_adapter("Telegram")
        adapter = F.FakeChannelAdapter("Telegram")
        registry.register_adapter(adapter)
        self.assertIs(registry.get_adapter("Telegram"), adapter)
        realtime = F.FakeRealtime(lambda company, event: ("a@x.com",))
        event = T.ConvEvent("message_created", "C1", "I1", datetime(2026, 12, 14, tzinfo=timezone.utc))
        realtime.publish("Acme", event)
        self.assertEqual(realtime.recipients("Acme", event), ("a@x.com",))


if __name__ == "__main__":
    unittest.main()
