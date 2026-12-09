"""Checkpoints: persist across a restart, scoped to one Company (RSA-206)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.runtime.checkpointer import (  # noqa: E402
    CheckpointAccessDenied,
    MemoryThreadStore,
    PersistentSaver,
)
from reckon_sales_agent.runtime.graph import build_graph  # noqa: E402
from reckon_sales_agent.runtime.nodes import Control, validate_plan  # noqa: E402
from reckon_sales_agent.runtime.state import initial_state  # noqa: E402

CFG = {"configurable": {"thread_id": "E1"}}


def state(plan):
    return initial_state(tenant_id="Acme", user_id="u", execution_id="E1", objective="x", trace_id="t", plan=plan)


class Killed(BaseException):
    pass


class CheckpointTests(unittest.TestCase):
    def test_a_new_saver_resumes_a_run_interrupted_mid_graph(self):
        store, calls = MemoryThreadStore(), []
        fail = {"on": True}

        def first(inp):
            calls.append("first")
            return {"output": {"n": 1}}

        def second(inp):
            calls.append("second")
            if fail["on"]:
                raise Killed()
            return {"output": {"n": 2}}

        control = Control("Acme", runners={"analyze_campaign": first, "generate_draft": second})
        plan = validate_plan([{"action": "analyze_campaign"}, {"action": "generate_draft", "input_data": {"campaign": "C"}}])
        saver = PersistentSaver("Acme", store)
        graph = build_graph(control, saver)
        with self.assertRaises(Killed):
            list(graph.stream(state(plan), CFG, stream_mode="updates"))
        saver.flush()  # the execution service flushes on the owning thread (LangGraph writes from worker threads)
        self.assertIn("E1", store.rows)  # progress was written before the "crash"
        fail["on"] = False
        restarted = build_graph(control, PersistentSaver("Acme", store))  # new process: nothing in memory
        list(restarted.stream(None, CFG, stream_mode="updates"))
        self.assertEqual(restarted.get_state(CFG).values["execution_status"], "completed")
        self.assertEqual(calls, ["first", "second", "second"])  # the finished step did not run again

    def test_checkpoints_hold_references_only(self):
        store = MemoryThreadStore()
        control = Control("Acme", runners={"analyze_campaign": lambda i: {"output": {"n": 1}}})
        saver = PersistentSaver("Acme", store)
        graph = build_graph(control, saver)
        list(graph.stream(state(validate_plan([{"action": "analyze_campaign"}])), CFG, stream_mode="updates"))
        saver.flush()
        payload = store.rows["E1"][1].lower()
        for word in ("password", "api_key", "access_token", "x-goog-signature"):
            self.assertNotIn(word, payload)

    def test_another_company_cannot_load_or_overwrite_a_thread(self):
        store = MemoryThreadStore()
        store.save("Acme", "E1", "{}")
        with self.assertRaises(CheckpointAccessDenied):
            PersistentSaver("Other", store).get_tuple(CFG)
        with self.assertRaises(CheckpointAccessDenied):
            store.save("Other", "E1", "{}")
        with self.assertRaises(CheckpointAccessDenied):
            PersistentSaver("Other", store).delete_thread("E1")
        self.assertIn("E1", store.rows)

    def test_a_saver_needs_a_company(self):
        with self.assertRaises(ValueError):
            PersistentSaver("", MemoryThreadStore())

    def test_deleting_a_thread_removes_it(self):
        store = MemoryThreadStore()
        saver = PersistentSaver("Acme", store)
        graph = build_graph(Control("Acme", runners={"analyze_campaign": lambda i: {"output": {}}}), saver)
        list(graph.stream(state(validate_plan([{"action": "analyze_campaign"}])), CFG, stream_mode="updates"))
        saver.flush()
        self.assertTrue(saver.has_checkpoint("E1"))
        saver.delete_thread("E1")
        self.assertNotIn("E1", store.rows)
        self.assertFalse(PersistentSaver("Acme", store).has_checkpoint("E1"))


if __name__ == "__main__":
    unittest.main()
