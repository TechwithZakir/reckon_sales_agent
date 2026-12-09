"""The runtime imports without a bench and without Frappe (RSA-201)."""
import ast
import importlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
RUNTIME = Path(__file__).parents[1] / "reckon_sales_agent" / "runtime"
PURE = ("__init__", "state", "graph", "nodes", "checkpointer", "execution")


class ImportTests(unittest.TestCase):
    def test_pure_modules_import_without_frappe(self):
        self.assertNotIn("frappe", sys.modules)
        for name in PURE:
            importlib.import_module(f"reckon_sales_agent.runtime.{name}" if name != "__init__" else "reckon_sales_agent.runtime")

    def test_langgraph_is_available(self):
        import langgraph  # noqa: F401
        from langgraph.graph import StateGraph  # noqa: F401
        from langgraph.types import Command, interrupt  # noqa: F401

    def test_only_ports_imports_frappe_at_module_level(self):
        for path in RUNTIME.glob("*.py"):
            top = [n for n in ast.parse(path.read_text(encoding="utf-8")).body if isinstance(n, (ast.Import, ast.ImportFrom))]
            names = {a.name.split(".")[0] for n in top for a in n.names} | {n.module.split(".")[0] for n in top
                                                                           if isinstance(n, ast.ImportFrom) and n.module}
            self.assertEqual("frappe" in names, path.name == "ports.py", path.name)

    def test_nodes_and_graph_never_commit(self):
        for name in ("nodes.py", "graph.py", "state.py", "checkpointer.py"):
            tree = ast.parse((RUNTIME / name).read_text(encoding="utf-8"))
            calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                     and n.func.attr in ("commit", "rollback")]
            self.assertEqual(calls, [], name)


if __name__ == "__main__":
    unittest.main()
