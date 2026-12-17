"""Every sentence the Conversations services and API modules show is translated where the response is built (never at
import time), and every one has a Bangla row. A constant returned without translation fails here."""
import csv
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))

import conv_ca1_support as S  # noqa: E402
import conv_i18n_scan as scan  # noqa: E402

# Messages for software that calls our public API (a developer reads them), not for the screen.
DEVELOPER_ONLY = {"external_id is required: 1 to 120 letters, digits or - _ . : @ /", "sender.email does not look like an email address.",
                  "sender.id is required.", "text is required.", "too large", "The request body is not valid JSON.",
                  "The request body must be a JSON object.", "The email has no id.", "The message has no id.",
                  "The message is missing its identifiers.", "This is not a channel adapter."}


class Scan(unittest.TestCase):
    def test_every_shown_sentence_has_a_bangla_row(self):
        good, _bad = scan.raised_sentences()
        rows = scan.bangla_rows()
        missing = sorted({t for _p, _l, t in good if t not in rows and t not in DEVELOPER_ONLY})
        self.assertEqual(missing, [], "add these to translations/conv_ca1_bn.csv")

    def test_a_sentence_with_a_value_is_a_Msg_not_an_f_string(self):
        _good, bad = scan.raised_sentences()
        self.assertEqual(bad, [], "raise Msg('... {0} ...', value) so one Bangla row fits any value")

    def test_every_response_builder_translates_the_error_it_returns(self):
        for name in ("api_v1_conversations.py", "api_v1_conversations_ai.py", "api_v1_conversations_data.py",
                     "api_v1_conversations_help.py"):
            src = (scan.ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn('"error": exc.message_for_user', src, name)
            self.assertNotIn('"error": permissions.DENIED', src, name)
            self.assertNotIn('"error": str(exc)', src, name)
            self.assertGreaterEqual(src.count('"error": i18n.shown('), 4, name)
        public = (scan.ROOT / "api_v1_conversations_public.py").read_text(encoding="utf-8")
        self.assertIn('i18n.shown(error or "Something went wrong.")', public)

    def test_nothing_translates_at_import_time(self):
        # a module-level frappe._(...) / _("...") call would fix the language when the server starts
        import ast
        for p in scan.files():
            for node in ast.parse(pathlib.Path(p).read_text(encoding="utf-8")).body:
                if isinstance(node, (ast.Assign, ast.Expr)):
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Call) and (getattr(sub.func, "id", None) == "_"
                                                          or (getattr(sub.func, "attr", None) == "_")):
                            self.fail(f"{p}:{node.lineno} translates at import time")

    def test_the_bangla_files_have_two_columns_and_keep_placeholders(self):
        for name in ("conv_ca1_bn.csv",):
            with open(scan.ROOT / "translations" / name, encoding="utf-8", newline="") as fh:
                for row in csv.reader(fh):
                    self.assertEqual(len(row), 2, row)
                    for token in ("{0}", "{1}", "{2}"):
                        self.assertEqual(token in row[0], token in row[1], row)


def respond_of(module_file):
    """The ``respond`` function of an API module, run with the fake frappe (importing the module needs a real one)."""
    import ast

    from reckon_sales_agent.contracts.errors import PermissionDenied, SalesAgentError
    from reckon_sales_agent.conversations import i18n, permissions
    src = (scan.ROOT / module_file).read_text(encoding="utf-8")
    node = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "respond")
    import frappe
    ns = {"frappe": frappe, "i18n": i18n, "permissions": permissions, "PermissionDenied": PermissionDenied,
          "SalesAgentError": SalesAgentError}
    exec(compile(ast.Module([node], []), module_file, "exec"), ns)
    return ns["respond"]


class Runtime(unittest.TestCase):
    def setUp(self):
        self.w = S.World().standard_site().install()
        self.addCleanup(self.w.uninstall)
        import frappe
        self.frappe = frappe
        self.seen = []
        bangla = {"This inbox is turned off.": "এই ইনবক্স বন্ধ করা আছে।",
                  "Keep the message under {0} characters.": "মেসেজ {0} অক্ষরের মধ্যে রাখুন।",
                  "The reply window has closed.": "রিপ্লাইয়ের সময় শেষ।",
                  "Send an approved template instead.": "এর বদলে অনুমোদিত টেমপ্লেট পাঠান।"}

        def translate(text, *a, **k):
            self.seen.append(text)
            return bangla.get(text, text)
        frappe._ = translate
        frappe.local = getattr(frappe, "local", None) or type("L", (), {})()
        frappe.local.response = {}

    def test_a_constant_is_translated_when_the_response_is_built(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed

        def boom():
            raise ValidationFailed("This inbox is turned off.")
        out = respond_of("api_v1_conversations.py")(boom)
        self.assertEqual(out, {"ok": False, "error": "এই ইনবক্স বন্ধ করা আছে।"})
        self.assertIn("This inbox is turned off.", self.seen)

    def test_one_row_fits_any_value(self):
        from reckon_sales_agent.contracts.errors import ValidationFailed
        from reckon_sales_agent.conversations.i18n import Msg

        def boom():
            raise ValidationFailed(Msg("Keep the message under {0} characters.", 5000))
        self.assertEqual(respond_of("api_v1_conversations_data.py")(boom)["error"], "মেসেজ 5000 অক্ষরের মধ্যে রাখুন।")
        self.assertEqual(str(Msg("Keep the message under {0} characters.", 5000)), "Keep the message under 5000 characters.")

    def test_joined_parts_are_translated_one_by_one(self):
        from reckon_sales_agent.conversations import i18n
        text = i18n.Msg.join("The reply window has closed.", "Send an approved template instead.")
        self.assertEqual(i18n.shown(text), "রিপ্লাইয়ের সময় শেষ। এর বদলে অনুমোদিত টেমপ্লেট পাঠান।")

    def test_the_stored_english_is_not_changed(self):
        from reckon_sales_agent.conversations import i18n
        reason = "The reply window has closed."
        i18n.shown(reason)
        self.assertEqual(reason, "The reply window has closed.")

    def test_no_translator_means_the_english_stands(self):
        from reckon_sales_agent.conversations import i18n

        def broken(*a, **k):
            raise RuntimeError("no request")
        self.frappe._ = broken
        self.assertEqual(i18n.shown("This inbox is turned off."), "This inbox is turned off.")


if __name__ == "__main__":
    unittest.main()
