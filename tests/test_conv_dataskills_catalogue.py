"""A catalogue skill (owner "company") answers ordinary questions for any visitor; contact-owned skills still need "my" wording and a verified contact."""
import unittest
from unittest import mock

import conv_dataskills_fakes as fakes
from conv_assistant_fakes import not_answered
from conv_dataskills_fakes import DataPorts, FakeData, answer, pick
from pydantic import BaseModel, ConfigDict, Field

from reckon_sales_agent.conversations.assistant import data_registry as registry
from reckon_sales_agent.conversations.assistant import graph
from reckon_sales_agent.conversations.assistant.data_guard import SkillConfig
from reckon_sales_agent.conversations.assistant.fake_llm import FakeSupportLLM


class SearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, description="part of a product name", max_length=60)


SHOP = registry.DataSkill(
    name="shop_products", title="Products", description="The shop's products, prices and stock.", doctype="Shop Product",
    owner="company", owner_field="", company_field="company",
    fields=(registry.FieldSpec("title", "Product"), registry.FieldSpec("stock", "In stock", "number")),
    args_model=SearchArgs, like_args=(("name", "title"),), max_rows=3)
FAKE_ROWS = {"Shop Product": [{"company": "Acme", "title": "Able Brewing System", "stock": 4},
                              {"company": "Rival", "title": "Rival Kettle", "stock": 9}]}
CONFIGS = {"shop_products": SkillConfig("shop_products", True), "my_orders": SkillConfig("my_orders", True)}


def run(question, data, script, rows=FAKE_ROWS):
    llm = FakeSupportLLM(script=script)
    ports = DataPorts(data, question=question, llm=llm)
    with mock.patch.object(registry, "_extension_cache", {"shop_products": SHOP}), \
            mock.patch.dict(fakes.ROWS, rows):
        return graph.run_answer("Acme", "C1", "M1", "trace", ports), llm


class Catalogue(unittest.TestCase):
    def test_a_product_question_without_my_wording_reaches_the_catalogue(self):
        data = FakeData(configs=CONFIGS)
        a, _ = run("Do you have the Able Brewing System?", data,
                   [pick("shop_products"), answer("Yes, the Able Brewing System is in stock (4).")])
        self.assertEqual(data.audits[-1][:3], ("shop_products", "ok", ""))
        self.assertEqual(data.queries[0].filters, (("company", "=", "Acme"),))
        self.assertIn("Able Brewing System", a.text)
        self.assertTrue(a.text.rstrip().endswith("(From our catalogue.)"))
        self.assertNotIn("Rival", a.text)

    def test_a_name_search_finds_the_product_and_cannot_use_wildcards(self):
        data = FakeData(configs=CONFIGS)
        run("Do you have the Able Brewing System?", data, [pick("shop_products", name="Able Brewing"), answer("Yes.")])
        self.assertEqual(data.queries[0].filters[-1], ("title", "like", "%Able Brewing%"))
        data = FakeData(configs=CONFIGS)
        run("Do you have anything?", data, [pick("shop_products", name="%_\\"), answer("Yes.")])
        self.assertEqual(data.queries[0].filters, (("company", "=", "Acme"),))     # only wildcards: no filter, not "match all by pattern"

    def test_an_anonymous_visitor_may_use_the_catalogue_but_not_their_own_records(self):
        data = FakeData(configs=CONFIGS, prospect=None, verified=False)
        a, llm = run("Do you have the Able Brewing System?", data,
                     [pick("shop_products"), answer("Yes, it is in stock (4).")])
        self.assertEqual(data.audits[-1][:2], ("shop_products", "ok"))
        a, llm = run("Where is my order?", data, [pick("shop_products")])
        self.assertNotIn("my_orders", llm.calls[0]["user"])      # contact-owned skills are not even offered
        self.assertEqual(data.queries[-1].filters, (("company", "=", "Acme"),))

    def test_an_unverified_contact_with_only_contact_skills_is_refused_before_any_model_call(self):
        data = FakeData(configs={"my_orders": CONFIGS["my_orders"]}, verified=False)
        a, llm = run("Where is my order?", data, [])
        self.assertEqual(llm.calls, [])
        self.assertEqual(data.audits[-1][:2], ("-", "denied"))
        self.assertEqual(data.queries, [])

    def test_an_ordinary_question_the_catalogue_cannot_answer_is_not_handed_over_for_a_data_reason(self):
        data = FakeData(configs=CONFIGS)
        a, _ = run("Do you have the Zorb Kettle?", data, [pick("shop_products")], rows={"Shop Product": []})
        self.assertEqual(data.audits[-1][:3], ("shop_products", "empty", "no_rows"))
        self.assertTrue(not_answered(a))                          # falls on to the help articles, not "data_empty"

    def test_nothing_is_offered_when_no_skill_is_enabled(self):
        data = FakeData(configs={})
        _, llm = run("Do you have the Able Brewing System?", data, [])
        self.assertEqual(data.audits, [])


if __name__ == "__main__":
    unittest.main()
