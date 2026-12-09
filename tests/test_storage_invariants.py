"""Storage invariants (ADR-004, ADR-009, contracts.md section 6): customer media lives only in the customer's Drive.

Static scan of the code base. Fails if code writes generated or reference media to Frappe ``File``, to a permanent
local folder, or to a Reckon-owned bucket; and if the Google SDK is imported outside ``storage/drive_client.py``.
"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1] / "reckon_sales_agent"
STORAGE = ROOT / "storage"

# Reads of File (importing user files, connector uploads) are fine; these patterns are WRITES of a File record.
FILE_WRITES = [
    re.compile(r"""["']doctype["']\s*:\s*["']File["']"""),
    re.compile(r"""new_doc\(\s*["']File["']"""),
    re.compile(r"""insert_doc\(\s*["']File["']"""),
    re.compile(r"""\bsave_file(_on_filesystem)?\s*\("""),
    re.compile(r"""\bsave_url\s*\("""),
    re.compile(r"""\bget_(private|public)_path\s*\("""),
    re.compile(r"""\bget_files_path\s*\("""),
    re.compile(r"""\bfrappe\.utils\.file_manager\b"""),
]
OBJECT_STORES = re.compile(r"\b(boto3|botocore|google\.cloud\s+import\s+storage|google\.cloud\.storage|azure\.storage|"
                           r"minio|s3fs|swiftclient|oss2)\b")
# Writing bytes to permanent local paths. The only allowed writer is the workspace manager (scratch root).
LOCAL_WRITES = [
    re.compile(r"""\bopen\([^)]*,\s*["'](?:wb|ab|xb|w\+b|wb\+)["']"""),
    re.compile(r"""\.write_bytes\("""),
    re.compile(r"""\bshutil\.(copy|copy2|copyfile|move|copyfileobj)\("""),
    re.compile(r"""\.save\(\s*(?:["']|f["']|os\.path|Path)"""),            # PIL Image.save(path)
]
GOOGLE_SDK = re.compile(r"^\s*(from|import)\s+(googleapiclient|google\.oauth2|google\.auth|google_auth_oauthlib|google_auth_httplib2)\b",
                        re.M)
MEDIA_FIELDS = {"Attach", "Attach Image", "Long Text", "Text Editor", "Markdown Editor", "HTML Editor", "Code", "Signature",
                "JSON", "Geolocation"}

# The owner decides the migration later (ADR-004 point 7): the social post image is user-supplied publishing material
# that Meta must fetch from a public URL, and is read from File here, not written. Every other module is scanned.
ALLOW_FILE = {"agents/social_agent.py"}
# Pre-existing code that is not media storage (CSV/XLSX exports and reports, source data). Media code must not join this list.
ALLOW_LOCAL: set[str] = set()


def python_files():
    for path in ROOT.rglob("*.py"):
        if "__pycache__" not in path.parts:
            yield path, path.relative_to(ROOT).as_posix()


def code_lines(path: Path):
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.lstrip().startswith("#"):
            yield number, line


class StorageInvariantTests(unittest.TestCase):
    def offenders(self, patterns, allow=frozenset(), skip=frozenset()):
        found = []
        for path, rel in python_files():
            if rel in allow or rel in skip:
                continue
            for number, line in code_lines(path):
                if any(p.search(line) for p in patterns):
                    found.append(f"{rel}:{number}: {line.strip()}")
        return found

    def test_nothing_writes_media_to_frappe_file(self):
        self.assertEqual(self.offenders(FILE_WRITES, allow=ALLOW_FILE), [],
                         "Persistent media goes to Google Drive only (ADR-004), never Frappe File or its folders.")

    def test_no_reckon_owned_object_storage(self):
        self.assertEqual(self.offenders([OBJECT_STORES]), [], "No Reckon-owned bucket may hold media (ADR-004).")

    def test_no_permanent_local_media_writes(self):
        self.assertEqual(self.offenders(LOCAL_WRITES, allow=ALLOW_LOCAL, skip={"storage/workspace.py"}), [],
                         "Local files are temporary and go through storage.workspace.WorkspaceManager only (ADR-009).")

    def test_storage_package_writes_only_through_the_workspace_manager(self):
        for path in STORAGE.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            if path.name != "workspace.py":
                self.assertNotRegex(text, r"""open\([^)]*["']w""", path.name)
                self.assertNotIn("write_bytes", text, path.name)

    def test_google_sdk_only_in_the_drive_client(self):
        offenders = [rel for path, rel in python_files()
                     if rel != "storage/drive_client.py" and GOOGLE_SDK.search(path.read_text(encoding="utf-8"))]
        self.assertEqual(offenders, [], "Provider SDKs live only inside adapters (here storage/drive_client.py).")

    def test_storage_package_never_logs_or_returns_tokens(self):
        for path in list(STORAGE.glob("*.py")) + [ROOT / "api_v1_drive.py"]:
            for number, line in code_lines(path):
                if re.search(r"(print|logger?\.\w+|frappe\.log_error|frappe\.logger)\(.*(token|secret|credentials)", line, re.I):
                    self.fail(f"{path.name}:{number} may log a secret: {line.strip()}")
        api = (ROOT / "api_v1_drive.py").read_text(encoding="utf-8")
        self.assertNotRegex(api, r"return\s*\{[^}]*(access_token|refresh_token)")

    def test_storage_doctypes_hold_metadata_only(self):
        for name in ("media_storage_connection", "media_drive_folder", "media_processing_job"):
            doc = json.loads((ROOT / "reckon_sales_agent" / "doctype" / name / f"{name}.json").read_text(encoding="utf-8"))
            for field in doc["fields"]:
                self.assertNotIn(field["fieldtype"], MEDIA_FIELDS, f"{name}.{field['fieldname']} could hold media or free content")
            company = next(f for f in doc["fields"] if f["fieldname"] == "company")
            self.assertEqual((company["fieldtype"], company["options"], company.get("reqd")), ("Link", "Company", 1))
            self.assertEqual(doc["module"], "Reckon Sales Agent")

    def test_token_fields_are_encrypted_and_privileged(self):
        doc = json.loads((ROOT / "reckon_sales_agent" / "doctype" / "media_storage_connection"
                          / "media_storage_connection.json").read_text(encoding="utf-8"))
        fields = {f["fieldname"]: f for f in doc["fields"]}
        for name in ("access_token", "refresh_token"):
            self.assertEqual(fields[name]["fieldtype"], "Password")
            self.assertEqual(fields[name].get("permlevel"), 1)
        self.assertEqual({p["role"] for p in doc["permissions"] if p.get("permlevel") == 1}, {"System Manager"})

    def test_requested_scope_is_the_minimum(self):
        from reckon_sales_agent.storage.schema import DRIVE_SCOPE
        self.assertEqual(DRIVE_SCOPE, "https://www.googleapis.com/auth/drive.file")
        for path, rel in python_files():
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"auth/drive(?!\.file)\b(?!\.)", rel)

    def test_scanner_would_catch_a_violation(self):
        self.assertTrue(any(p.search('frappe.get_doc({"doctype": "File", "content": data})') for p in FILE_WRITES))
        self.assertTrue(any(p.search('with open("/srv/media/x.png", "wb") as f:') for p in LOCAL_WRITES))
        self.assertTrue(OBJECT_STORES.search("import boto3"))
        self.assertTrue(GOOGLE_SDK.search("from googleapiclient.discovery import build"))


if __name__ == "__main__":
    unittest.main()
