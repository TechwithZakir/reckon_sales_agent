"""Combined UI test 2026-12-17: a refusal the server stores in English (a failed send's reason) is shown through __()
so it appears in Bangla, and the two WhatsApp refusals have Bangla rows."""
import csv
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1] / "reckon_sales_agent"
REFUSALS = ("Connect your WhatsApp number first.", "Your WhatsApp is not connected. Connect it again first.")


class RefusalsAreTranslated(unittest.TestCase):
    def test_both_whatsapp_refusals_have_bangla_rows(self):
        with open(ROOT / "translations" / "bn.csv", encoding="utf-8", newline="") as fh:
            rows = {r[0]: r[1] for r in csv.reader(fh) if len(r) >= 2}
        for text in REFUSALS:
            self.assertTrue(rows.get(text, "").strip(), text)
            self.assertNotEqual(rows[text], text)

    def test_the_failed_send_reason_goes_through_translation(self):
        thread = (ROOT / "public" / "js" / "conv" / "conv_thread.js").read_text(encoding="utf-8")
        self.assertIn("__(plain(m.delivery_error, 160))", thread)
        composer = (ROOT / "public" / "js" / "conv" / "conv_composer.js").read_text(encoding="utf-8")
        self.assertIn("__(plain(w.reason, 200))", composer)

    def test_the_template_refusal_for_a_company_without_a_number_uses_the_connect_sentence(self):
        src = (ROOT / "conversations" / "wa_templates.py").read_text(encoding="utf-8")
        self.assertIn('NO_ACCOUNT = "Connect your WhatsApp number first (Conversation settings, WhatsApp)."', src)
        self.assertNotIn("Integrations, WhatsApp", src)


if __name__ == "__main__":
    unittest.main()
