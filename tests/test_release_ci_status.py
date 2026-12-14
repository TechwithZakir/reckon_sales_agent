"""scripts/ci_status.py: disk cache, ETag revalidation, rate-limit handling. Offline: urlopen is a fake."""
import importlib.util
import io
import json
import os
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "ci_status.py"


def load():
    spec = importlib.util.spec_from_file_location("ci_status_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeResponse:
    def __init__(self, body, headers=None):
        self._data = json.dumps(body).encode()
        self.headers = headers or {}

    def read(self, *a):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(code, headers=None):
    return urllib.error.HTTPError("https://api.github.com/x", code, "x", headers or {}, io.BytesIO(b"{}"))


class CiStatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = {k: os.environ.get(k) for k in ("CI_STATUS_CACHE_DIR", "GITHUB_TOKEN", "HOME", "USERPROFILE")}
        os.environ["CI_STATUS_CACHE_DIR"] = self.tmp.name
        os.environ.pop("GITHUB_TOKEN", None)
        os.environ["HOME"] = os.environ["USERPROFILE"] = self.tmp.name  # no real ~/.reckon_ci_token
        self.addCleanup(self.restore)
        self.mod = load()
        self.clock = [1_000_000.0]
        self.mod._now = lambda: self.clock[0]
        self.mod._sleep = lambda s: self.clock.__setitem__(0, self.clock[0] + s)
        self.calls = []
        self.script = []  # queue of responses or exceptions
        self.mod._urlopen = self.fake_urlopen

    def restore(self):
        for key, value in self.env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def fake_urlopen(self, request, timeout=None):
        self.calls.append((request.full_url, dict(request.header_items())))
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = self.mod.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_fresh_answer_is_shared_without_a_second_request(self):
        self.script = [FakeResponse({"a": 1}, {"ETag": '"e1"'})]
        self.assertEqual(self.mod._get("/p"), {"a": 1})
        self.clock[0] += 60
        self.assertEqual(self.mod._get("/p"), {"a": 1})
        self.assertEqual(len(self.calls), 1)

    def test_old_answer_is_revalidated_with_etag_and_304_keeps_the_body(self):
        self.script = [FakeResponse({"a": 1}, {"ETag": '"e1"'}), http_error(304)]
        self.mod._get("/p")
        self.clock[0] += 200
        self.assertEqual(self.mod._get("/p"), {"a": 1})
        self.assertEqual(self.calls[1][1].get("If-none-match"), '"e1"')
        self.clock[0] += 10  # the 304 refreshed the entry, so no third request
        self.mod._get("/p")
        self.assertEqual(len(self.calls), 2)

    def test_jobs_are_fetched_only_for_failed_runs(self):
        runs = {"workflow_runs": [
            {"id": 1, "run_number": 5, "name": "CI", "conclusion": "success", "status": "completed"},
            {"id": 2, "run_number": 6, "name": "CI", "conclusion": "failure", "status": "completed"},
        ]}
        jobs = {"jobs": [{"name": "unit", "conclusion": "failure", "html_url": "u",
                          "steps": [{"name": "Lint", "conclusion": "failure"}]}]}
        self.script = [FakeResponse(runs), FakeResponse(jobs)]
        code, out, _ = self.run_main(["abc1234"])
        self.assertEqual(code, 1)
        self.assertIn("failed at: Lint", out)
        self.assertEqual(len(self.calls), 2)
        self.assertIn("/actions/runs/2/jobs", self.calls[1][0])

    def test_green_run_makes_one_call_and_exits_zero(self):
        self.script = [FakeResponse({"workflow_runs": [
            {"id": 1, "run_number": 5, "name": "CI", "conclusion": "success", "status": "completed"}]})]
        code, _, _ = self.run_main(["abc1234"])
        self.assertEqual(code, 0)
        self.assertEqual(len(self.calls), 1)

    def test_running_exits_two(self):
        self.script = [FakeResponse({"workflow_runs": [
            {"id": 1, "run_number": 5, "name": "CI", "conclusion": None, "status": "in_progress"}]})]
        self.assertEqual(self.run_main(["abc1234"])[0], 2)

    def test_rate_limit_prints_reset_time_exits_three_and_blocks_further_calls(self):
        reset = self.clock[0] + 1800
        self.script = [http_error(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(reset))})]
        code, out, _ = self.run_main(["abc1234"])
        self.assertEqual(code, 3)
        self.assertIn("rate limited until", out)
        self.assertRegex(out, r"\d\d:\d\d")
        code, out, _ = self.run_main(["abc1234"])  # nobody calls again before the reset
        self.assertEqual(code, 3)
        self.assertEqual(len(self.calls), 1)
        self.clock[0] += 1801  # after the reset the next call goes out again
        self.script = [FakeResponse({"workflow_runs": []})]
        self.assertEqual(self.run_main(["abc1234"])[0], 2)
        self.assertEqual(len(self.calls), 2)

    def test_rate_limited_with_a_cached_answer_shows_it_marked_stale(self):
        self.script = [FakeResponse({"a": 1}, {"ETag": '"e"'}),
                       http_error(429, {"retry-after": "600"})]
        self.mod._get("/p")
        self.clock[0] += 500
        self.assertEqual(self.mod._get("/p"), {"a": 1})
        self.assertIsNotNone(self.mod._limited_until())

    def test_other_http_errors_are_not_swallowed(self):
        self.script = [http_error(500)]
        with self.assertRaises(urllib.error.HTTPError):
            self.mod._get("/p")

    def test_token_is_sent_but_never_cached_or_printed(self):
        os.environ["GITHUB_TOKEN"] = "ghp_testtoken_not_real"
        self.script = [FakeResponse({"workflow_runs": []})]
        code, out, err = self.run_main(["abc1234"])
        self.assertEqual(self.calls[0][1].get("Authorization"), "Bearer ghp_testtoken_not_real")
        self.assertNotIn("ghp_testtoken", out + err)
        for name in os.listdir(self.tmp.name):
            self.assertNotIn("ghp_testtoken", (Path(self.tmp.name) / name).read_text(encoding="utf-8"))

    def test_token_file_is_used_when_no_env_token(self):
        (Path(self.tmp.name) / ".reckon_ci_token").write_text("filetoken\n", encoding="utf-8")
        self.script = [FakeResponse({"workflow_runs": []})]
        self.run_main(["abc1234"])
        self.assertEqual(self.calls[0][1].get("Authorization"), "Bearer filetoken")

    def test_wait_polls_until_the_run_finishes(self):
        running = {"workflow_runs": [{"id": 1, "run_number": 5, "name": "CI", "conclusion": None, "status": "in_progress"}]}
        done = {"workflow_runs": [{"id": 1, "run_number": 5, "name": "CI", "conclusion": "success", "status": "completed"}]}
        self.script = [FakeResponse(running), FakeResponse(done)]
        code, _, _ = self.run_main(["abc1234", "--wait"])
        self.assertEqual(code, 0)
        self.assertEqual(len(self.calls), 2)


if __name__ == "__main__":
    unittest.main()
