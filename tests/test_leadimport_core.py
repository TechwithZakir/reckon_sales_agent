"""Lead import v2: the mapper, row cleaning, classification, Google Sheets links and the error file (pure)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.connectors.base import DiscoveryQuery  # noqa: E402
from reckon_sales_agent.connectors.csv_import import CSVImportConnector  # noqa: E402
from reckon_sales_agent.leadimport import classify as rules  # noqa: E402
from reckon_sales_agent.leadimport import clean, errors, mapper, sheets  # noqa: E402

SHEET_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"


class MapperTests(unittest.TestCase):
    def test_guess_covers_lead_columns_once(self):
        headers = ["Company", "Contact", "E-mail", "Mobile", "Web", "Street Address", "Town", "Country", "Sector", "Labels", "Notes"]
        self.assertEqual(mapper.suggest_mapping(headers), ["business_name", "contact_name", "email", "phone", "website",
                                                           "address", "city", "country", "industry", "tags", ""])
        self.assertEqual(mapper.suggest_mapping(["email", "Email Address"]), ["email", ""])

    def test_semicolon_and_tab_files_and_bom(self):
        for sep in (";", "\t", ","):
            text = "﻿" + sep.join(["name", "email"]) + "\n" + sep.join(["Acme", "a@acme.com"]) + "\n"
            headers, rows = mapper.parse_table(text)
            self.assertEqual((headers, rows), (["name", "email"], [["Acme", "a@acme.com"]]))

    def test_header_only_file_is_refused_in_plain_words(self):
        with self.assertRaises(ValueError) as ctx:
            mapper.parse_table("name,email\n")
        self.assertIn("header row", str(ctx.exception))

    def test_validate(self):
        self.assertIn("name", mapper.validate_mapping(["email", "phone"]))
        self.assertIn("email, the phone", mapper.validate_mapping(["business_name", "city"]))
        self.assertIn("one column", mapper.validate_mapping(["business_name", "email", "email"]))
        self.assertEqual(mapper.validate_mapping(["business_name", "website"]), "")
        self.assertEqual(mapper.clean_mapping(["email", "bogus"], 3), ["email", "", ""])


class CleanTests(unittest.TestCase):
    MAP = ["business_name", "email", "phone", "website", "city"]

    def row(self, *cells):
        return clean.clean_row(list(cells), self.MAP, 2)

    def test_good_row(self):
        lead = self.row("Acme Ltd", "SALES@Acme.com ", "01711-123456", "www.acme.com/about", "Dhaka")
        self.assertEqual((lead.email, lead.phone, lead.error, lead.warnings), ("sales@acme.com", "+8801711123456", "", []))
        self.assertEqual(lead.website, "https://acme.com")
        self.assertEqual(lead.domain, "acme.com")

    def test_invalid_values_are_dropped_with_a_warning_when_another_channel_remains(self):
        lead = self.row("Acme", "not-an-email", "12", "acme.com", "")
        self.assertEqual(lead.error, "")
        self.assertEqual(lead.warnings, [clean.BAD_EMAIL, clean.BAD_PHONE])
        self.assertEqual((lead.email, lead.phone), ("", ""))

    def test_row_with_only_a_bad_value_names_it(self):
        self.assertEqual(self.row("Acme", "nope", "", "", "").error, clean.BAD_EMAIL)
        self.assertEqual(self.row("Acme", "", "", "", "Dhaka").error, clean.NO_CONTACT)
        self.assertEqual(self.row("", "a@b.co", "", "", "").error, clean.NO_NAME)

    def test_person_name_stands_in_for_company(self):
        lead = clean.clean_row(["Rahim", "Uddin", "r@x.co"], ["first_name", "last_name", "email"], 5)
        self.assertEqual((lead.business_name, lead.contact_name), ("Rahim Uddin", "Rahim Uddin"))

    def test_country_decides_how_a_local_number_is_read(self):
        lead = clean.clean_row(["Acme", "9876543210"], ["business_name", "phone"], 2, "India")
        self.assertEqual(lead.phone, "+919876543210")

    def test_bangla_text_survives(self):
        self.assertEqual(self.row("আকাশ ট্রেডার্স", "", "01711123456", "", "ঢাকা").business_name, "আকাশ ট্রেডার্স")


class ClassifyTests(unittest.TestCase):
    def lead(self, name="Acme", email="a@acme.com", phone="", website="", city="", row=2):
        return clean.Lead(row=row, business_name=name, email=email, phone=phone, website=website, city=city)

    def test_order_and_reasons(self):
        known = rules.Known(prospect_keys={("e", "dup@x.com")}, crm_keys={("p", "+8801711111111")},
                            suppressed_keys={("e", "stop@x.com"), ("d", "blocked.com")})
        seen: set = set()
        cases = [
            (clean.Lead(row=2, error=clean.NO_NAME), rules.REJECTED),
            (self.lead(email="stop@x.com"), rules.SUPPRESSED),
            (self.lead(email="who@blocked.com"), rules.SUPPRESSED),
            (self.lead(email="dup@x.com"), rules.PROSPECT),
            (self.lead(email="", phone="+8801711111111"), rules.CRM),
            (self.lead(email="new@x.com"), rules.IMPORT),
            (self.lead(email="new@x.com"), rules.REPEAT),
        ]
        for lead, expected in cases:
            self.assertEqual(rules.classify(lead, known, seen), expected, lead)

    def test_same_name_in_same_city_is_a_prospect_duplicate(self):
        known = rules.Known(prospect_name_city={("acme", "dhaka")})
        self.assertEqual(rules.classify(self.lead(email="n@x.com", city="Dhaka"), known), rules.PROSPECT)
        self.assertEqual(rules.classify(self.lead(email="n@x.com", city="Khulna"), known), rules.IMPORT)

    def test_summary_counts_and_examples(self):
        summary = rules.Summary()
        bad = self.lead(email="")
        bad.warnings = [clean.BAD_EMAIL]
        summary.add(bad, rules.IMPORT)
        summary.add(clean.Lead(row=3, business_name="X", error=clean.NO_CONTACT), rules.REJECTED)
        summary.add(self.lead(row=4), rules.SUPPRESSED)
        data = summary.as_dict()
        self.assertEqual((data["total"], data["importable"], data["rejected"], data["suppressed"], data["invalid_email"]),
                         (3, 1, 1, 1, 1))
        self.assertEqual(data["examples"][rules.REJECTED][0]["reason"], clean.NO_CONTACT)


class SheetTests(unittest.TestCase):
    URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit?usp=sharing#gid=77"

    def test_link_parsing(self):
        self.assertEqual(sheets.parse_link(self.URL), (SHEET_ID, "77"))
        self.assertEqual(sheets.parse_link(f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit"), (SHEET_ID, "0"))
        for bad in ("", "http://docs.google.com/spreadsheets/d/" + SHEET_ID, "https://evil.test/spreadsheets/d/" + SHEET_ID,
                    "https://docs.google.com/document/d/" + SHEET_ID, "https://docs.google.com.evil.test/spreadsheets/d/" + SHEET_ID):
            with self.assertRaises(ValueError, msg=bad):
                sheets.parse_link(bad)

    def test_only_google_hosts_are_called(self):
        self.assertTrue(sheets.host_allowed("https://doc-0c-9c-sheets.googleusercontent.com/export/x"))
        for bad in ("http://docs.google.com/x", "https://169.254.169.254/x", "https://googleusercontent.com.evil.test/x",
                    "https://evil.test/docs.google.com"):
            self.assertFalse(sheets.host_allowed(bad), bad)

    def test_fetch_follows_a_redirect_to_google_and_returns_text(self):
        calls = []

        class Reply:
            def __init__(self, status, headers, text=""):
                self.status_code, self.headers, self.text = status, headers, text

        def get(url):
            calls.append(url)
            if len(calls) == 1:
                return Reply(307, {"Location": "https://doc-0c-sheets.googleusercontent.com/export/abc"})
            return Reply(200, {"Content-Type": "text/csv; charset=utf-8"}, "name,email\nAcme,a@acme.com\n")

        self.assertIn("Acme", sheets.fetch_csv(self.URL, get))
        self.assertIn("gid=77", calls[0])

    def test_private_sheet_and_foreign_redirect_are_explained(self):
        class Reply:
            def __init__(self, status, headers, text=""):
                self.status_code, self.headers, self.text = status, headers, text

        html = lambda url: Reply(200, {"Content-Type": "text/html"}, "<html>Sign in</html>")  # noqa: E731
        with self.assertRaises(ValueError) as ctx:
            sheets.fetch_csv(self.URL, html)
        self.assertIn("Anyone with the link", str(ctx.exception))
        away = lambda url: Reply(302, {"Location": "http://169.254.169.254/latest"})  # noqa: E731
        with self.assertRaises(ValueError):
            sheets.fetch_csv(self.URL, away)


class ErrorFileTests(unittest.TestCase):
    def test_error_file_keeps_original_cells_in_row_order_and_defuses_formulas(self):
        problems = [errors.problem(5, "Repeated in this file", ["Beta", "b@x.co"]),
                    errors.problem(3, "Invalid email address", ["=HYPERLINK(\"x\")", "nope"])]
        text = errors.error_csv(["Company", "Email"], problems)
        lines = text.strip().splitlines()
        self.assertEqual(lines[0], "Row in your file,Why it was left out,Company,Email")
        self.assertTrue(lines[1].startswith("3,Invalid email address,\"'=HYPERLINK"))
        self.assertTrue(lines[2].startswith("5,Repeated in this file,Beta,b@x.co"))


class ConnectorUsesTheSharedMapperTests(unittest.TestCase):
    def test_friendly_headers_and_semicolons_work(self):
        content = "Company;Web;Town\nAcme Pharma;acme.com;Dhaka\nBeta;beta.com;Khulna\n"
        rows = list(CSVImportConnector(content).discover(DiscoveryQuery("", "dhaka", "q", 10)))
        self.assertEqual([r.fields["business_name"] for r in rows], ["Acme Pharma"])
        self.assertEqual(rows[0].fields["website"], "acme.com")

    def test_header_only_file_finds_nothing(self):
        self.assertEqual(list(CSVImportConnector("business_name\n").discover(DiscoveryQuery("", "", "q", 10))), [])


class SharedPhoneTests(unittest.TestCase):
    """One phone can serve different businesses (switchboard): the phone alone is not a duplicate."""

    PHONE = "+8801711000000"

    def known(self, *names):
        return rules.Known(prospect_phone_names={self.PHONE: set(names)})

    def lead(self, name, phone=PHONE, email=""):
        return clean.Lead(row=2, business_name=name, phone=phone, email=email)

    def test_same_phone_different_business_is_imported(self):
        self.assertEqual(rules.classify(self.lead("Rahim Pharmacy"), self.known("Karim Garments Ltd")), rules.IMPORT)

    def test_same_phone_same_business_is_a_duplicate(self):
        self.assertEqual(rules.classify(self.lead("Karim Garments Limited"), self.known("Karim Garments Ltd")), rules.PROSPECT)

    def test_same_phone_and_no_name_is_a_duplicate(self):
        self.assertEqual(rules.classify(self.lead(""), self.known("Karim Garments Ltd")), rules.PROSPECT)

    def test_same_email_still_duplicates_whatever_the_name(self):
        known = rules.Known(prospect_keys={("e", "a@x.com")})
        self.assertEqual(rules.classify(self.lead("Totally Different", email="a@x.com"), known), rules.PROSPECT)

    def test_repeat_in_file_needs_same_phone_and_same_name(self):
        seen: set = set()
        known = rules.Known()
        self.assertEqual(rules.classify(self.lead("Karim Garments Ltd"), known, seen), rules.IMPORT)
        self.assertEqual(rules.classify(self.lead("Rahim Pharmacy"), known, seen), rules.IMPORT)
        self.assertEqual(rules.classify(self.lead("Karim Garments Ltd"), known, seen), rules.REPEAT)

    def test_do_not_contact_phone_still_blocks_every_name(self):
        known = rules.Known(suppressed_keys={("p", self.PHONE)})
        self.assertEqual(rules.classify(self.lead("Anyone At All"), known), rules.SUPPRESSED)


if __name__ == "__main__":
    unittest.main()
