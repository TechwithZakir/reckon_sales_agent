"""17.3 OAuth token exposure: nothing secret is logged, returned or put in an error message.

Static: AST scan of every log, print and throw call in the app for secret-looking names, and of the API modules for
Drive-internal or signed-address fields. Dynamic: the real error translators and scrubbers are fed exception text that
contains tokens and must not repeat them; the real Media API is called and its JSON checked.
"""
import ast
import json
import re
import unittest

from media_fakes import USER, api
from s6_support import APP, parse, python_files, rel, whitelisted_functions

from reckon_sales_agent.contracts import ProviderUnavailable, SalesAgentError
from reckon_sales_agent.providers.media.base import translate_sdk_error
from reckon_sales_agent.storage import drive_errors as de

SENSITIVE = re.compile(r"(token|secret|password|passwd|api_key|apikey|credential|authorization|signature|signed_url|"
                       r"access_key|bearer|refresh)", re.I)
SINKS = re.compile(r"(^|\.)(log_error|error|warning|info|debug|exception|critical|print|msgprint|throw|add_comment|"
                   r"publish_realtime|log)$")
# Names that merely contain a sensitive word: a count, a flag, an expiry, a kind. Not secret values.
HARMLESS = re.compile(r"(has_|is_|_count|_expires|_at$|_kind|_type|_status|_scope|_field|_label|_ttl|_name$|needs_|"
                      r"tokens?_used|max_tokens|token_count|total_tokens|prompt_tokens|completion_tokens|input_tokens|"
                      r"output_tokens|_tokens$|^tokens$)", re.I)

# Shapes Google Drive errors can carry. Vendor API keys (OpenAI "sk-...", Google "AIza...") are covered by
# VENDOR_KEYS below (scrub hides them; provider paths still never copy SDK text).
FAKE_TOKENS = ["ya29.a0AfH6SMBx-secretvalue123", "1//0gRefreshTokenValue-abc", "Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig",
               "refresh_token=abc123def456", "access_token=zzz999", "https://x.example/file?X-Goog-Signature=deadbeef01"]


class LoggingScanTests(unittest.TestCase):
    def test_no_log_print_or_throw_call_names_a_secret(self):
        bad = []
        for path in python_files():
            for node in ast.walk(parse(path)):
                if not isinstance(node, ast.Call) or not SINKS.search(ast.unparse(node.func)):
                    continue
                names = [x.id for a in node.args for x in ast.walk(a) if isinstance(x, ast.Name)]
                names += [x.attr for a in node.args for x in ast.walk(a) if isinstance(x, ast.Attribute)]
                names += [x.id for k in node.keywords for x in ast.walk(k.value) if isinstance(x, ast.Name)]
                hits = [n for n in names if SENSITIVE.search(n) and not HARMLESS.search(n)]
                if hits:
                    bad.append(f"{rel(path)}:{node.lineno} {ast.unparse(node.func)}({hits})")
        self.assertEqual(bad, [])

    def test_no_secret_is_formatted_into_exception_text(self):
        bad = []
        for path in python_files():
            for node in ast.walk(parse(path)):
                if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
                    for sub in ast.walk(node.exc):
                        if isinstance(sub, ast.FormattedValue):
                            inner = ast.unparse(sub.value)
                            if SENSITIVE.search(inner) and not HARMLESS.search(inner):
                                bad.append(f"{rel(path)}:{node.lineno} raises with {{{inner}}}")
        self.assertEqual(bad, [])

    def test_api_modules_never_name_drive_internal_or_signed_address_fields(self):
        forbidden = ("webContentLink", "webViewLink", "thumbnailLink", "downloadUrl", "exportLinks", "X-Goog-Signature",
                     "drive_file_id", "refresh_token", "access_token")
        for path in APP.glob("api_v1_*.py"):
            if path.name == "api_v1_webhooks.py":
                continue
            for node in ast.walk(parse(path)):
                if isinstance(node, ast.Dict):
                    for key in node.keys:
                        if isinstance(key, ast.Constant) and key.value in forbidden:
                            self.fail(f"{path.name}:{node.lineno} puts {key.value!r} in a response dictionary")

    def test_nothing_in_the_app_uses_a_debug_dump_of_a_whole_request_or_token_set(self):
        for path in python_files():
            for number, line in ((n, ln) for n, ln in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)):
                if line.lstrip().startswith("#"):
                    continue
                self.assertNotRegex(line, r"(print|log_error|logger\.\w+)\(\s*(tokens|token_set|creds|credentials|frappe\.form_dict|"
                                          r"frappe\.request\.headers)\s*[,)]", f"{rel(path)}:{number}")


VENDOR_KEYS = ["sk-proj-AbCdEf0123456789xyz", "AIzaSyD-1234567890abcdefghijklmnopqrstuv"]


class ScrubberTests(unittest.TestCase):
    def test_the_drive_scrubber_hides_vendor_key_shapes(self):
        for key in VENDOR_KEYS:
            self.assertNotIn(key, de.scrub(f"error {key} while calling"), key)
        self.assertIn("[hidden]", de.scrub("bad key sk-" + "A1b2C3d4E5f6G7h8I9j0"))

    def test_vendor_keys_in_sdk_errors_never_reach_message_or_detail(self):
        for key in VENDOR_KEYS:
            class Boom(Exception):
                status_code = 401

            err = translate_sdk_error(Boom(f"Incorrect API key provided: {key}"))
            self.assertNotIn(key, err.message_for_user + err.detail)

    def test_drive_scrub_removes_token_shapes(self):
        for token in FAKE_TOKENS:
            cleaned = de.scrub(f"failure while calling the API: {token} please retry")
            value = token.split("=", 1)[-1].replace("Bearer ", "")
            self.assertNotIn(value, cleaned, f"scrub left {token!r}")

    def test_drive_classify_never_repeats_a_token_in_message_or_detail(self):
        for token in FAKE_TOKENS:
            for exc in (RuntimeError(f"boom {token}"), ConnectionError(f"reset {token}"), TimeoutError(f"timed out {token}")):
                err = de.classify(exc)
                self.assertIsInstance(err, SalesAgentError)
                value = token.split("=", 1)[-1].replace("Bearer ", "")
                self.assertNotIn(value, err.message_for_user)
                self.assertNotIn(value, err.detail, f"detail of {type(exc).__name__} keeps {token!r}")

    def test_image_provider_errors_keep_only_class_and_status(self):
        for token in FAKE_TOKENS:
            class AuthError(Exception):
                status_code = 401

            err = translate_sdk_error(AuthError(f"Incorrect API key provided: {token}"))
            self.assertNotIn(token, err.message_for_user + err.detail)

    def test_the_webhook_rejection_never_echoes_the_secret_or_the_signature(self):
        from reckon_sales_agent.webhooks import verify as wv

        body = b'{"event_id":"e1"}'
        with self.assertRaises(wv.WebhookRejected) as ctx:
            wv.verify(["topsecretvalue"], "t=1,v1=" + "0" * 64, body, now=1.0)
        text = ctx.exception.public_reason + ctx.exception.code
        self.assertNotIn("topsecretvalue", text)
        self.assertNotIn("0" * 64, text)


class ApiOutputTests(unittest.TestCase):
    def dump(self, value):
        return json.dumps(value, default=lambda o: getattr(o, "__dict__", str(o)))

    def test_media_api_responses_hold_no_drive_id_token_or_internal_field(self):
        with api(roles=USER, company="Acme") as (mod, svc, _):
            svc.add_asset("Acme", "A1")
            svc.jobs["J1"] = ("Acme", {"job_id": "J1", "status": "queued", "internal_token": "x"})
            for result in (mod.get_asset("A1"), mod.list_assets(), mod.get_job("J1")):
                text = self.dump(result)
                self.assertNotIn("DRIVEID-SECRET", text)
                self.assertNotIn("internal_token", text)
                self.assertNotRegex(text, r"ya29\.|refresh|X-Goog|webContentLink")

    def test_a_service_failure_reaches_the_browser_only_as_its_plain_message(self):
        with api(roles=USER, company="Acme") as (mod, svc, _):
            svc.fail = ProviderUnavailable("The image service is busy.", detail="Bearer ya29.LEAK 503 https://x/?sig=LEAK")
            with self.assertRaises(Exception) as ctx:
                mod.create_generation("A bright banner for cooking oil")
            self.assertNotIn("LEAK", str(ctx.exception))
            self.assertIn("busy", str(ctx.exception))

    def test_oauth_error_redirects_carry_no_provider_text(self):
        source = (APP / "api_v1_drive.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"quote\(str\(exc|quote\(exc[,)]|quote\(exc\.(detail|args)|quote\(error|quote\(str\(error")


class SourceHygieneTests(unittest.TestCase):
    def test_no_committed_secret_shapes_in_the_repo(self):
        patterns = [re.compile(p) for p in (r"AIza[0-9A-Za-z_\-]{35}", r"sk-(?:proj-)?[A-Za-z0-9]{32,}", r"ya29\.[A-Za-z0-9_\-]{30,}",
                                            r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", r"xox[bap]-[0-9A-Za-z\-]{20,}",
                                            r"ghp_[A-Za-z0-9]{36}", r"AKIA[0-9A-Z]{16}")]
        root = APP.parent
        bad = []
        for path in list(root.rglob("*.py")) + list(root.rglob("*.json")) + list(root.rglob("*.md")) + list(root.rglob("*.yml")) \
                + list(root.rglob("*.sh")) + list(root.rglob("*.js")):
            if any(part in (".git", "node_modules", "__pycache__", ".tmp-hub-preview") for part in path.parts):
                continue
            if path.name.startswith("test_security_secrets"):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pattern in patterns:
                if pattern.search(text):
                    bad.append(f"{path.relative_to(root)}: {pattern.pattern}")
        self.assertEqual(bad, [])


class StoredSecretsAreNeverReturnedTests(unittest.TestCase):
    """F-7: Password fields are masked by Frappe on every form and REST read; the only way to read one in clear is
    ``get_password`` on the server. No whitelisted function may hand that value to the browser."""

    @staticmethod
    def _tainted_names(func):
        names = set()
        for node in ast.walk(func):
            if isinstance(node, ast.Assign) and "get_password" in ast.unparse(node.value):
                names |= {t.id for t in node.targets if isinstance(t, ast.Name)}
        return names

    def test_no_whitelisted_function_returns_a_decrypted_password(self):
        bad = []
        for path, func, _deco in whitelisted_functions():
            tainted = self._tainted_names(func)
            for node in ast.walk(func):
                if not isinstance(node, ast.Return) or node.value is None:
                    continue
                text = ast.unparse(node.value)
                if "get_password" in text and "bool(" not in text and "==" not in text:
                    bad.append(f"{rel(path)}:{func.name} returns get_password(...)")
                for name in tainted:
                    if re.search(rf"(?<![\w.]){name}(?![\w(])", text) and f"bool({name}" not in text \
                            and f"not {name}" not in text and f"if {name}" not in text and "compare" not in text:
                        bad.append(f"{rel(path)}:{func.name} may return {name}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
