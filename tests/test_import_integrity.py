"""A broken import fails CI, not the autopilot at runtime (no bench needed).

Most of the app imports inside functions, so a name that was moved or renamed only breaks when that code runs
(the "Find emails for approved leads" step failed that way on `_robots_allow`). This walks every
`from reckon_sales_agent.x import name` in the app and checks that `x` exists and defines `name`.
"""
import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
APP = ROOT / "reckon_sales_agent"
sys.path.insert(0, str(ROOT))

_cache: dict[Path, set[str] | None] = {}


def module_file(dotted: str) -> Path | None:
    base = ROOT.joinpath(*dotted.split("."))
    if (base / "__init__.py").exists():
        return base / "__init__.py"
    return base.with_suffix(".py") if base.with_suffix(".py").exists() else None


def defined_names(path: Path) -> set[str] | None:
    """Top-level names a module defines (None: it builds names dynamically, so skip it)."""
    if path in _cache:
        return _cache[path]
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    dynamic = False

    def walk(body):
        nonlocal dynamic
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
                if node.name == "__getattr__":
                    dynamic = True
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    for sub in ast.walk(target):
                        if isinstance(sub, ast.Name):
                            names.add(sub.id)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    if alias.name == "*":
                        dynamic = True
                    names.add((alias.asname or alias.name).split(".")[0])
            elif isinstance(node, (ast.If, ast.Try, ast.With)):
                for part in ("body", "orelse", "finalbody"):
                    walk(getattr(node, part, []))
                for handler in getattr(node, "handlers", []):
                    walk(handler.body)

    walk(tree.body)
    _cache[path] = None if dynamic else names
    return _cache[path]


def broken_imports() -> list[str]:
    problems = []
    for path in sorted(APP.rglob("*.py")):
        if "node_modules" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or node.level or not (node.module or "").startswith("reckon_sales_agent"):
                continue
            where = f"{path.relative_to(ROOT).as_posix()}:{node.lineno}"
            target = module_file(node.module)
            if target is None:
                problems.append(f"{where}: module {node.module} does not exist")
                continue
            names = defined_names(target)
            for alias in node.names:
                if alias.name == "*" or names is None or alias.name in names:
                    continue
                if module_file(f"{node.module}.{alias.name}") is not None:
                    continue  # a submodule
                problems.append(f"{where}: cannot import name {alias.name!r} from {node.module}")
    return problems


class ImportIntegrityTests(unittest.TestCase):
    def test_every_cross_module_import_resolves(self):
        self.assertEqual(broken_imports(), [])

    def test_the_checker_catches_a_missing_name(self):
        names = defined_names(APP / "research" / "runner.py")
        self.assertNotIn("_robots_allow", names)
        self.assertIn("robots_allow", defined_names(APP / "research" / "politeness.py"))


if __name__ == "__main__":
    unittest.main()
