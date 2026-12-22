"""AI providers: platform default, Company override, OpenAI and local OpenAI-compatible models (no bench)."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.providers.factory import choose_ai  # noqa: E402
from reckon_sales_agent.providers.llm import (  # noqa: E402
    LLMError,
    OpenAICompatibleProvider,
    blocks_account,
    is_usage_limit,
    parse_json,
    plain_message,
    regain_date,
    strict_schema,
)

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
PLATFORM = {"ai_provider": "Anthropic (Claude)", "ai_model": "claude-opus-5-5", "openai_model": "gpt-x",
            "local_ai_model": "qwen2.5:14b", "local_ai_base_url": "http://127.0.0.1:11434/v1"}


class Response:
    def __init__(self, status, body):
        self.status_code, self.body = status, body
        self.text = json.dumps(body)

    def json(self):
        return self.body


class Session:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        return self.responses.pop(0)


def answer(content, finish="stop", **message):
    return Response(200, {"choices": [{"message": {"content": content, **message}, "finish_reason": finish}]})


class ChooseAITests(unittest.TestCase):
    def test_platform_default_applies_to_every_company(self):
        setup = choose_ai(PLATFORM, {"company": "Acme"})
        self.assertEqual((setup["kind"], setup["model"], setup["source"]), ("anthropic", "claude-opus-5-5", "platform"))
        self.assertEqual((setup["scope"], setup["error"]), ("platform:anthropic", ""))
        local = choose_ai({**PLATFORM, "ai_provider": "Local (OpenAI-compatible)"}, {"company": "Acme"})
        self.assertEqual((local["kind"], local["base_url"], local["model"]),
                         ("local", "http://127.0.0.1:11434/v1", "qwen2.5:14b"))

    def test_company_override_only_when_the_vendor_allows_it(self):
        company = {"company": "Acme", "ai_provider_override": "OpenAI", "ai_model_override": "gpt-mini"}
        self.assertEqual(choose_ai(PLATFORM, company)["kind"], "anthropic")
        setup = choose_ai({**PLATFORM, "allow_company_ai_override": 1}, company)
        self.assertEqual((setup["kind"], setup["model"], setup["source"]), ("openai", "gpt-mini", "company"))
        self.assertEqual((setup["key_from"], setup["scope"]), ("platform", "platform:openai"))

    def test_company_key_pauses_only_that_company(self):
        company = {"company": "Acme", "ai_provider_override": "OpenAI", "has_api_key_override": True}
        setup = choose_ai({**PLATFORM, "allow_company_ai_override": 1}, company)
        self.assertEqual((setup["key_from"], setup["scope"], setup["model"]), ("company", "company:Acme", "gpt-x"))

    def test_company_endpoint_needs_permission_and_https(self):
        company = {"company": "Acme", "ai_provider_override": "Local (OpenAI-compatible)",
                   "ai_base_url_override": "https://ai.acme.example/v1"}
        allowed = {**PLATFORM, "allow_company_ai_override": 1}
        self.assertIn("does not allow", choose_ai(allowed, company)["error"])
        setup = choose_ai({**allowed, "allow_company_ai_endpoints": 1}, company)
        self.assertEqual((setup["base_url"], setup["custom_endpoint"], setup["scope"], setup["error"]),
                         ("https://ai.acme.example/v1", True, "company:Acme", ""))
        plain = choose_ai({**allowed, "allow_company_ai_endpoints": 1},
                          {**company, "ai_base_url_override": "http://10.0.0.5/v1"})
        self.assertIn("HTTPS", plain["error"])

    def test_missing_model_or_address_is_reported(self):
        self.assertIn("No model", choose_ai({"ai_provider": "OpenAI"}, {"company": "Acme"})["error"])
        local = choose_ai({"ai_provider": "Local (OpenAI-compatible)", "local_ai_model": "m"}, {"company": "Acme"})
        self.assertIn("No address", local["error"])

    def test_an_anthropic_compatible_address_is_passed_through(self):
        setup = choose_ai({**PLATFORM, "anthropic_base_url": "https://llm.example/apps/anthropic"}, {"company": "Acme"})
        self.assertEqual((setup["kind"], setup["base_url"]), ("anthropic", "https://llm.example/apps/anthropic"))
        self.assertIsNone(choose_ai(PLATFORM, {"company": "Acme"})["base_url"])

    def test_a_compatible_service_gets_a_plain_request_with_the_schema_in_the_instructions(self):
        from types import SimpleNamespace

        from reckon_sales_agent.providers.llm import ClaudeProvider

        calls = []

        class Messages:
            def create(self, **kwargs):
                calls.append(kwargs)
                return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text='noise {"ok": true} noise')])

        client = SimpleNamespace(messages=Messages(), beta=SimpleNamespace(messages=None))
        provider = ClaudeProvider("k", model="m", client=client, base_url="https://llm.example/apps/anthropic")
        self.assertEqual(provider.complete_json("sys", "hi", {"type": "object"}), {"ok": True})
        self.assertIn('"type": "object"', calls[0]["system"])
        self.assertNotIn("output_config", calls[0])  # structured-output options are Anthropic-only

    def test_unknown_provider_falls_back_to_claude(self):
        self.assertEqual(choose_ai({"ai_provider": "Gemini"}, {"company": "Acme"})["kind"], "anthropic")


class OpenAICompatibleTests(unittest.TestCase):
    def test_openai_sends_a_strict_schema(self):
        session = Session(answer('{"ok": true}'))
        llm = OpenAICompatibleProvider("sk-test", "gpt-x", session=session)
        self.assertEqual(llm.complete_json("sys", "user", SCHEMA, max_tokens=50), {"ok": True})
        call = session.calls[0]
        self.assertEqual(call["url"], "https://api.openai.com/v1/chat/completions")
        self.assertTrue(call["json"]["response_format"]["json_schema"]["strict"])
        self.assertEqual(call["json"]["max_completion_tokens"], 50)
        self.assertEqual(call["headers"]["Authorization"], "Bearer sk-test")

    def test_local_server_falls_back_to_json_mode(self):
        session = Session(Response(400, {"error": {"message": "response_format json_schema unsupported"}}),
                          answer('```json\n{"ok": false}\n```'))
        llm = OpenAICompatibleProvider(None, "qwen", "http://127.0.0.1:11434/v1/", kind="local",
                                       scope="platform:local", session=session)
        self.assertEqual(llm.complete_json("sys", "user", SCHEMA), {"ok": False})
        self.assertEqual(session.calls[0]["url"], "http://127.0.0.1:11434/v1/chat/completions")
        retry = session.calls[1]["json"]
        self.assertEqual(retry["response_format"], {"type": "json_object"})
        self.assertIn('"required"', retry["messages"][0]["content"])
        self.assertIn("max_tokens", retry)
        self.assertNotIn("Authorization", session.calls[0]["headers"])  # a local server without a key

    def test_errors_carry_the_providers_reason(self):
        session = Session(Response(429, {"error": {"message": "You exceeded your current quota"}}))
        with self.assertRaises(LLMError) as caught:
            OpenAICompatibleProvider("k", "gpt-x", session=session).complete_json("s", "u", SCHEMA)
        self.assertIn("no credit left", str(caught.exception))  # plain words for the person using the app
        self.assertIn("quota", caught.exception.detail)  # the provider's own reason stays for logs and administrators
        self.assertTrue(blocks_account(429, "You exceeded your current quota, check your billing"))
        self.assertFalse(blocks_account(429, "Rate limit reached for requests"))

    def test_usage_limit_pauses_the_account_and_names_the_date(self):
        message = "You have reached your specified API usage limits. You will regain access on 2027-01-01 at 00:00 UTC."
        self.assertTrue(blocks_account(400, message))
        self.assertTrue(blocks_account(429, "Your spending limit was reached"))
        self.assertEqual(regain_date(message), "2027-01-01")
        plain = plain_message(400, message)
        self.assertIn("AI is paused", plain)
        self.assertIn("2027-01-01", plain)
        self.assertNotIn("400", plain)
        self.assertIn("AI is paused", plain_message(400, "usage limit reached"))  # no date given: still plain, no date text
        self.assertNotIn(" on ", plain_message(400, "usage limit reached"))

    def test_an_ordinary_bad_request_does_not_pause_the_account(self):
        self.assertFalse(blocks_account(400, "output_config.format.schema: 'minimum' is not supported"))
        self.assertFalse(blocks_account(400, "max_tokens: Input should be less than or equal to 8192"))
        self.assertFalse(is_usage_limit("Rate limit reached for requests"))
        self.assertEqual(regain_date("nothing here"), "")

    def test_refusal_and_cut_off_answers_fail(self):
        refused = Session(answer(None, refusal="no"))
        with self.assertRaisesRegex(LLMError, "declined"):
            OpenAICompatibleProvider("k", "m", session=refused).complete_json("s", "u", SCHEMA)
        cut = Session(answer('{"ok"', finish="length"))
        with self.assertRaisesRegex(LLMError, "cut off"):
            OpenAICompatibleProvider("k", "m", session=cut).complete_json("s", "u", SCHEMA)


class ParseJsonTests(unittest.TestCase):
    def test_tolerates_text_around_the_object(self):
        self.assertEqual(parse_json('Here you go: {"a": 1} done'), {"a": 1})
        with self.assertRaises(LLMError):
            parse_json("[1, 2]")
        with self.assertRaises(LLMError):
            parse_json("no json")


class SettingsFieldTests(unittest.TestCase):
    def test_settings_have_the_provider_fields(self):
        doctypes = Path(__file__).parents[1] / "reckon_sales_agent" / "reckon_sales_agent" / "doctype"
        expected = {
            "sales_agent_platform_settings": ["ai_provider", "openai_api_key", "local_ai_base_url",
                                              "allow_company_ai_override", "allow_company_ai_endpoints"],
            "sales_agent_settings": ["ai_provider_override", "ai_model_override", "ai_api_key_override",
                                     "ai_base_url_override"],
        }
        for folder, names in expected.items():
            doc = json.loads((doctypes / folder / f"{folder}.json").read_text(encoding="utf-8"))
            fields = {f["fieldname"]: f for f in doc["fields"]}
            for name in names:
                self.assertIn(name, fields)
                self.assertIn(name, doc["field_order"])
        # Keys are stored encrypted, never as plain text.
        platform = json.loads((doctypes / "sales_agent_platform_settings" /
                               "sales_agent_platform_settings.json").read_text(encoding="utf-8"))
        kinds = {f["fieldname"]: f["fieldtype"] for f in platform["fields"]}
        self.assertEqual((kinds["openai_api_key"], kinds["local_ai_api_key"]), ("Password", "Password"))


if __name__ == "__main__":
    unittest.main()


class StrictSchema(unittest.TestCase):
    def test_every_object_is_closed_and_unsupported_limits_are_dropped(self):
        schema = {"type": "object", "properties": {
            "score": {"type": "integer", "minimum": 0, "maximum": 100},
            "name": {"type": "string", "maxLength": 20},
            "items": {"type": "array", "minItems": 3, "maxItems": 5,
                      "items": {"type": "object", "properties": {"id": {"type": "string"}}}},
            "kind": {"type": "string", "enum": ["a", "b"]},
            "either": {"oneOf": [{"type": "string"}, {"type": "null"}]}}, "required": ["score"]}
        out = strict_schema(schema)
        self.assertIs(out["additionalProperties"], False)
        self.assertIs(out["properties"]["items"]["items"]["additionalProperties"], False)
        self.assertEqual(out["properties"]["score"], {"type": "integer", "description": "Not below 0; Not above 100."})
        self.assertEqual(out["properties"]["name"], {"type": "string", "description": "At most 20 characters."})
        self.assertEqual(out["properties"]["items"].keys(), {"type", "items", "description"})
        self.assertIn("At least 3 items", out["properties"]["items"]["description"])
        self.assertEqual(out["properties"]["kind"]["enum"], ["a", "b"])
        self.assertIn("anyOf", out["properties"]["either"])
        self.assertEqual(out["required"], ["score"])
        self.assertNotIn("additionalProperties", schema)      # the original is untouched

    def test_a_property_called_minimum_is_kept(self):
        out = strict_schema({"type": "object", "properties": {"minimum": {"type": "string"}}})
        self.assertIn("minimum", out["properties"])

