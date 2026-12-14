"""The public privacy and terms pages for the Google (and Canva) app review: accurate to what the app does (no bench)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
WWW = ROOT / "reckon_sales_agent" / "www"
PRIVACY = (WWW / "privacy-policy.html").read_text(encoding="utf-8")
TERMS = (WWW / "terms-of-service.html").read_text(encoding="utf-8")
DOC = (ROOT / "docs" / "google-app-verification.md").read_text(encoding="utf-8")


class PrivacyPolicyTests(unittest.TestCase):
    def test_it_says_what_the_app_does_with_google_drive(self):
        for needle in ("your own Google Drive", "drive.file", "Google API Services User Data Policy", "Limited Use",
                       "When you disconnect", "stored encrypted", "does not keep a permanent copy", "Reckon Technologies Ltd.",
                       "info@reckon.tech"):
            self.assertIn(needle, PRIVACY, needle)

    def test_canva_and_ai_services_and_posting_are_described_as_explicit_actions(self):
        for needle in ("Edit in Canva", "Bring back", "only when someone on your team clicks", "AI service", "We do not sell",
                       "only after a manager approves"):
            self.assertIn(needle, PRIVACY, needle)

    def test_it_claims_nothing_the_app_does_not_do(self):
        low = PRIVACY.lower()
        for bad in ("gdpr compliant", "iso 27001", "soc 2", "hipaa", "we never", "100%", "guarantee", "military"):
            self.assertNotIn(bad, low, bad)
        self.assertNotRegex(PRIVACY, r"drive\.readonly|auth/drive\"|full access to your drive", "no wider Drive scope is claimed")

    def test_both_pages_cross_link_and_have_no_placeholders(self):
        self.assertIn('href="/terms-of-service"', PRIVACY)
        self.assertIn('href="/privacy-policy"', TERMS)
        self.assertIn('href="/privacy"', PRIVACY)    # the messaging notice stays where Meta expects it
        for page in (PRIVACY, TERMS):
            self.assertNotRegex(page, r"\[[^\]]{3,40}\]|TODO|lorem|xxx", re.I)
            self.assertIn("info@reckon.tech", page)
            self.assertIn("<title>", page)

    def test_the_terms_keep_people_in_charge(self):
        for needle in ("approves", "your own Google Drive", "Canva is optional", "expected cost", "Reckon Technologies Ltd."):
            self.assertIn(needle, TERMS, needle)


class VerificationDocTests(unittest.TestCase):
    def test_the_google_pages_are_covered_with_exact_values(self):
        for needle in ("Branding", "Data Access", "https://www.googleapis.com/auth/drive.file", "non-sensitive",
                       "Authorized domains", "Application home page", "/privacy-policy", "/terms-of-service",
                       "oauth_callback", "Publishing status", "In production", "Picker", "info@reckon.tech"):
            self.assertIn(needle, DOC, needle)

    def test_canva_is_covered_and_nothing_secret_is_written_down(self):
        self.assertIn("Canva", DOC)
        self.assertIn("Redirect URL", DOC)
        self.assertIsNone(re.search(r"(AIza[0-9A-Za-z_-]{10,}|GOCSPX-[\w-]+|sk-[A-Za-z0-9]{10,})", DOC))


if __name__ == "__main__":
    unittest.main()
