"""The live eval runner and the FAQ source loader against a fake local server (no real site, no AI, no cookie)."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import conv_rag_eval_live as ev  # noqa: E402
import conv_rag_sources_live as src  # noqa: E402

COOKIE = "sid=not-a-real-cookie-123"
QUESTIONS = json.loads((ROOT / "tests" / "data" / "conv_eval_questions.json").read_text(encoding="utf-8"))


class Fake(BaseHTTPRequestHandler):
    sources: dict = {}
    seen_cookie: list = []

    def log_message(self, *a):      # quiet
        pass

    def _send(self, message):
        body = json.dumps({"message": message}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _fields(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        return {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}

    def do_GET(self):
        Fake.seen_cookie.append(self.headers.get("Cookie"))
        if self.path.endswith("list_sources"):
            return self._send({"data": {"items": [{"id": k, "title": v["title"], "kind": "FAQ"} for k, v in Fake.sources.items()]}})
        self.send_error(404)

    def do_POST(self):
        Fake.seen_cookie.append(self.headers.get("Cookie"))
        f = self._fields()
        if self.path.endswith("playground"):
            q = f.get("question", "")
            hit = next((i for i in QUESTIONS["en"] + QUESTIONS["bn"] if i["q"] == q), None)
            if hit is None or hit.get("expect") == "handoff":
                return self._send({"data": {"outcome": "Would hand over", "sources": []}})
            return self._send({"data": {"outcome": "Would be sent", "sources": [{"title": hit["source"]}]}})
        if self.path.endswith("add_source"):
            data = json.loads(f["data"])
            name = f"SRC-{len(Fake.sources) + 1}"
            Fake.sources[name] = {"title": data["question"][:140]}
            return self._send({"data": {"id": name}})
        if self.path.endswith("delete_source"):
            Fake.sources.pop(f["id"], None)
            return self._send({"data": {"done": True}})
        self.send_error(404)


class Offline(unittest.TestCase):
    def setUp(self):
        Fake.sources, Fake.seen_cookie = {}, []
        self.server = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.tmp = tempfile.TemporaryDirectory()
        self.file = Path(self.tmp.name) / "ev.json"
        self.file.write_text(json.dumps([{"question": "Delivery times", "answer": "2 days in Dhaka."},
                                         {"title": "Opening hours", "text": "9 to 5."},
                                         {"q": "ডেলিভারি সময়", "a": "ঢাকায় ২ দিন।"}]), encoding="utf-8")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def run_main(self, module, argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"RSA_EVAL_COOKIE": COOKIE}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = module.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_eval_runs_against_the_fake_server_and_never_prints_the_cookie(self):
        code, out, err = self.run_main(ev, [self.url, "--limit", "5", "--pause", "0"])
        self.assertEqual(code, 0, err)
        self.assertIn("answered questions", out)
        self.assertNotIn(COOKIE, out + err)
        self.assertTrue(all(c == COOKIE for c in Fake.seen_cookie))
        self.assertIn("en", out)
        self.assertIn("bn", out)

    def test_plain_http_is_only_allowed_for_this_machine(self):
        self.assertEqual(ev.check_target("http://127.0.0.1:8000"), "http://127.0.0.1:8000")
        for bad in ("http://erpdev.example.tech", "http://10.0.0.5", "http://evil.localhost.example.com"):
            with self.assertRaises(ev.Refused):
                ev.check_target(bad)

    def test_load_then_remove_leaves_nothing_behind(self):
        code, out, _err = self.run_main(src, ["load", self.url, str(self.file)])
        self.assertEqual((code, json.loads(out)), (0, {"added": 3, "skipped": 0, "failed": 0}))
        self.assertEqual(len(Fake.sources), 3)
        code, out, _err = self.run_main(src, ["load", self.url, str(self.file)])      # a second load adds nothing
        self.assertEqual(json.loads(out), {"added": 0, "skipped": 3, "failed": 0})
        Fake.sources["OTHER"] = {"title": "Not ours"}
        code, out, _err = self.run_main(src, ["remove", self.url, str(self.file)])
        self.assertEqual((code, json.loads(out)), (0, {"removed": 3, "failed": 0}))
        self.assertEqual(list(Fake.sources), ["OTHER"])      # only the file's FAQ titles were removed

    def test_loader_refuses_bad_targets_and_missing_cookie(self):
        code, _o, err = self.run_main(src, ["load", "http://erpdev.example.tech", str(self.file)])
        self.assertEqual(code, 2)
        self.assertIn("non-HTTPS", err)
        with mock.patch.dict(os.environ, {"RSA_EVAL_COOKIE": ""}), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(src.main(["load", self.url, str(self.file)]), 2)

    def test_the_ready_file_has_nine_sources_with_languages(self):
        entries = src.read_entries(str(ROOT / "scripts" / "data" / "conv_rag_live_sources.json"))
        self.assertEqual(len(entries), 9)
        self.assertEqual({e["language"] for e in entries}, {"en", "bn"})
        self.assertIn("Refund policy", [e["question"] for e in entries])

    def test_entry_formats(self):
        self.file.write_text(json.dumps({"faqs": [{"question": "A?", "answer": "B"}, {"question": "", "answer": "x"}, 5]}),
                             encoding="utf-8")
        self.assertEqual(src.read_entries(str(self.file)), [{"question": "A?", "answer": "B"}])


if __name__ == "__main__":
    unittest.main()
