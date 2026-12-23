"""Extension points for apps that plug into the Sales Agent: ``sales_agent_data_skills`` and ``sales_agent_sidebar_sections``.
Pure: no Frappe (a stub module stands in where install.py needs one)."""
import importlib
import sys
import types
import unittest
from unittest.mock import patch

from conv_dataskills_fakes import NOW, FakeData

from reckon_sales_agent.conversations.assistant import data_guard as g
from reckon_sales_agent.conversations.assistant import data_registry as r
from reckon_sales_agent.conversations.assistant import data_skills as ds
from reckon_sales_agent.conversations.assistant.data_registry import DataSkill, FieldSpec, NoArgs


def parcel_skill(name="my_parcels", owner="prospect_phone", owner_field="phone_key"):
    return DataSkill(name=name, title="Parcels", description="The contact's parcels.", doctype="Shop Parcel", owner=owner,
                     owner_field=owner_field, company_field="company", fields=(FieldSpec("status", "Status", "status"),),
                     args_model=NoArgs)


def catalogue_skill():
    return DataSkill(name="shop_products", title="Products", description="Products on sale.", doctype="Shop Product",
                     owner="company", owner_field="", company_field="company", fields=(FieldSpec("title", "Product"),),
                     args_model=NoArgs, forced=(("published", "=", 1),))


def hook_module(name, **funcs):
    mod = types.ModuleType(name)
    for k, v in funcs.items():
        setattr(mod, k, v)
    sys.modules[name] = mod
    return mod


class RegistryMerge(unittest.TestCase):
    def setUp(self):
        r.reset_extension_cache()
        self.addCleanup(r.reset_extension_cache)
        self.addCleanup(lambda: [sys.modules.pop(m, None) for m in ("ext_ok", "ext_bad", "ext_clash")])

    def use(self, *paths):
        p = patch.object(r, "_hook_paths", return_value=list(paths))
        p.start()
        self.addCleanup(p.stop)

    def test_no_extension_changes_nothing(self):
        self.use()
        self.assertEqual(list(r.SKILLS), list(r.BUILTIN_SKILLS))
        self.assertIsNone(r.get("my_parcels"))

    def test_extension_skills_are_merged_and_cached(self):
        calls = []
        hook_module("ext_ok", skills=lambda: calls.append(1) or [parcel_skill(), catalogue_skill()])
        self.use("ext_ok.skills")
        self.assertEqual(r.get("my_parcels").owner, "prospect_phone")
        self.assertIn("shop_products", r.SKILLS)
        self.assertIn("my_orders", r.SKILLS)
        r.get("my_parcels")
        self.assertEqual(len(calls), 1)
        self.assertEqual(g.registry_problems(), [])

    def test_bad_extension_is_ignored_and_the_good_one_still_loads(self):
        def boom():
            raise RuntimeError("broken")
        hook_module("ext_bad", skills=boom, junk=lambda: ["not a skill", parcel_skill("kept")])
        hook_module("ext_ok", skills=lambda: [parcel_skill()])
        self.use("missing_module.skills", "ext_bad.skills", "ext_bad.nothing", "ext_bad.junk", "ext_ok.skills")
        self.assertEqual(set(r.SKILLS) - set(r.BUILTIN_SKILLS), {"kept", "my_parcels"})

    def test_an_extension_cannot_replace_a_built_in_skill(self):
        hook_module("ext_clash", skills=lambda: [parcel_skill("my_orders", "company", "")])
        self.use("ext_clash.skills")
        self.assertEqual(r.get("my_orders").owner, "erp_customer")

    def test_enabled_skills_include_extension_skills(self):
        hook_module("ext_ok", skills=lambda: [parcel_skill()])
        self.use("ext_ok.skills")
        configs = {"my_parcels": g.SkillConfig("my_parcels", True)}
        self.assertEqual([s.name for s in ds.enabled_skills(configs)], ["my_parcels"])
        self.assertEqual(ds.enabled_skills({"unknown": g.SkillConfig("unknown", True)}), [])


class OwnerKinds(unittest.TestCase):
    def query(self, spec, identity):
        return g.build_query(spec, g.SkillConfig(spec.name, True), identity, g.parse_args(spec, {}), NOW)

    def test_phone_key_keeps_the_last_ten_digits(self):
        self.assertEqual(g.phone_key("+880 1712-345678"), "1712345678")
        self.assertEqual(g.phone_key("01712345678"), "1712345678")
        self.assertIsNone(g.phone_key("12345"))
        self.assertIsNone(g.phone_key(None))

    def test_prospect_phone_filters_are_company_then_phone(self):
        ident = g.Identity("Acme", "C1", "P-ann", None, None, True, "+880 1712-345678")
        q = self.query(parcel_skill(), ident)
        self.assertEqual(q.filters[:2], (("company", "=", "Acme"), ("phone_key", "=", "1712345678")))

    def test_prospect_phone_needs_a_phone_and_a_verified_contact(self):
        with self.assertRaises(g.Denied) as no_phone:
            self.query(parcel_skill(), g.Identity("Acme", "C1", "P-ann", None, None, True, None))
        self.assertEqual(no_phone.exception.code, g.NO_CONTACT)
        with self.assertRaises(g.Denied) as unverified:
            self.query(parcel_skill(), g.Identity("Acme", "C1", "P-ann", None, None, False, "01712345678"))
        self.assertEqual(unverified.exception.code, g.UNVERIFIED)

    def test_company_owner_has_only_the_company_filter_then_forced(self):
        q = self.query(catalogue_skill(), g.Identity("Acme", "C1", "P-ann", None, None, True))
        self.assertEqual(q.filters, (("company", "=", "Acme"), ("published", "=", 1)))

    def test_company_owner_never_runs_without_a_company(self):
        with self.assertRaises(g.Denied):
            self.query(catalogue_skill(), g.Identity("", "C1"))

    def test_existing_owners_keep_company_then_contact_key(self):
        ident = g.Identity("Acme", "C1", "P-ann", "LEAD-ann", "CUST-ann", True)
        q = self.query(r.BUILTIN_SKILLS["my_orders"], ident)
        self.assertEqual(q.filters[:2], (("company", "=", "Acme"), ("customer", "=", "CUST-ann")))

    def test_lookup_runs_a_phone_skill_end_to_end_with_the_fake(self):
        import conv_dataskills_fakes as fakes

        fakes.ROWS["Shop Parcel"] = [{"company": "Acme", "phone_key": "1712345678", "status": "Shipped"},
                                     {"company": "Acme", "phone_key": "1999999999", "status": "Other person"}]
        self.addCleanup(fakes.ROWS.pop, "Shop Parcel", None)
        r.reset_extension_cache()
        self.addCleanup(r.reset_extension_cache)
        with patch.object(r, "_hook_paths", return_value=["ext_ok.skills"]):
            hook_module("ext_ok", skills=lambda: [parcel_skill()])
            self.addCleanup(sys.modules.pop, "ext_ok", None)
            backend = FakeData(enable=("my_parcels",))
            backend._identity = g.Identity("Acme", "C1", "P-ann", None, None, True, "+8801712345678")
            spec = r.get("my_parcels")
            q = g.build_query(spec, backend.configs()["my_parcels"], backend.identity(), g.parse_args(spec, {}), NOW)
            self.assertEqual(backend.fetch(q), [{"status": "Shipped"}])


class SidebarMerge(unittest.TestCase):
    def setUp(self):
        self.frappe = types.ModuleType("frappe")
        self.installed = {("Page", "shop-orders"), ("DocType", "Shop Parcel")}
        self.frappe.db = types.SimpleNamespace(exists=lambda dt, name=None: (dt, name) in self.installed)
        self.frappe._ = lambda text, *a, **k: text
        self.frappe.get_hooks = lambda name: self.paths
        self.paths = []
        patcher = patch.dict(sys.modules, {"frappe": self.frappe})
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("reckon_sales_agent.install", None)
        self.addCleanup(sys.modules.pop, "reckon_sales_agent.install", None)
        self.addCleanup(lambda: sys.modules.pop("ext_sb", None))
        self.install = importlib.import_module("reckon_sales_agent.install")
        self.base = self.install.json.loads(self.install.SIDEBAR_FILE.read_text(encoding="utf-8"))["items"]

    def labels(self, items):
        return [i["label"] for i in items]

    def section(self, links):
        return {"label": "Commerce Agent", "items": links}

    def link(self, label, to, kind="Page"):
        return {"type": "Link", "label": label, "link_to": to, "link_type": kind, "icon": "package", "child": 1, "indent": 0}

    def test_section_goes_after_conversations_and_before_find_customers(self):
        merged = self.install.merge_sidebar_sections(self.base, [self.section([self.link("Orders", "shop-orders")])])
        labels = self.labels(merged)
        at = labels.index("Commerce Agent")
        self.assertEqual(labels[at - 1], "Conversation reports")
        self.assertEqual(labels[at + 1:at + 3], ["Orders", "Find customers"])
        self.assertEqual(merged[at]["type"], "Section Break")
        self.assertEqual(merged[at + 1]["child"], 1)
        self.assertEqual([i for i in labels if i != "Commerce Agent" and i != "Orders"], self.labels(self.base))

    def test_a_link_sent_as_top_level_is_still_put_under_the_heading(self):
        link = {**self.link("Orders", "shop-orders"), "child": 0}
        merged = self.install.merge_sidebar_sections(self.base, [self.section([link])])
        self.assertEqual(merged[self.labels(merged).index("Orders")]["child"], 1)

    def test_links_to_things_not_installed_are_dropped_and_an_empty_section_is_hidden(self):
        links = [self.link("Orders", "shop-orders"), self.link("Gone", "shop-gone"), self.link("Parcels", "Shop Parcel", "DocType")]
        merged = self.install.merge_sidebar_sections(self.base, [self.section(links)])
        self.assertEqual(self.labels(merged)[self.labels(merged).index("Commerce Agent") + 1:][:2], ["Orders", "Parcels"])
        self.assertNotIn("Gone", self.labels(merged))
        empty = self.install.merge_sidebar_sections(self.base, [self.section([self.link("Gone", "shop-gone")])])
        self.assertEqual(empty, self.base)

    def test_no_extension_leaves_the_sidebar_unchanged(self):
        self.installed |= {(i["link_type"], i["link_to"]) for i in self.base if i["type"] == "Link"}
        self.assertEqual(self.install._sidebar_definition()["items"], self.base)

    def test_hook_functions_are_called_and_broken_ones_skipped(self):
        def boom():
            raise RuntimeError("no")
        hook_module("ext_sb", good=lambda: self.section([self.link("Orders", "shop-orders")]), boom=boom,
                    shape=lambda: {"items": []})
        self.paths = ["nope.fn", "ext_sb.boom", "ext_sb.shape", "ext_sb.good"]
        self.installed |= {(i["link_type"], i["link_to"]) for i in self.base if i["type"] == "Link"}
        labels = self.labels(self.install._sidebar_definition()["items"])
        self.assertEqual(labels.count("Commerce Agent"), 1)
        self.assertIn("Orders", labels)

    def test_a_failing_hook_lookup_never_breaks_migrate(self):
        def broken(name):
            raise RuntimeError("no site")
        self.frappe.get_hooks = broken
        self.assertEqual(self.install._extension_sections(), [])


if __name__ == "__main__":
    unittest.main()
