"""Every JS call to a content endpoint sends the arguments the Python function requires (a real browser run found
approve_item, suggest_hashtags and repurpose out of step with the API)."""

import ast
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reckon_sales_agent"


def signatures():
    out = {}
    for name in ("api_v1_content.py", "api_v1_content_ai.py"):
        for node in ast.parse((APP / name).read_text(encoding="utf-8")).body:
            if isinstance(node, ast.FunctionDef):
                names = [a.arg for a in node.args.args]
                required = names[: len(names) - len(node.args.defaults)]
                out[node.name] = (set(names), set(required))
    return out


def object_keys(text: str) -> set[str]:
    depth, part, keys = 0, "", set()
    for ch in text[1:-1] + ",":
        if ch in "{[(":
            depth += 1
        elif ch in "}])":
            depth -= 1
        if ch == "," and depth == 0:
            piece = part.strip()
            if piece and not piece.startswith("..."):
                keys.add(re.split(r"[:\s]", piece, maxsplit=1)[0])
            part = ""
        else:
            part += ch
    return keys


def balanced_object(src: str, start: int) -> str | None:
    if src[start] != "{":
        return None
    depth = 0
    for i in range(start, len(src)):
        depth += src[i] == "{"
        depth -= src[i] == "}"
        if depth == 0:
            return src[start:i + 1]
    return None


class ContentCallArguments(unittest.TestCase):
    def test_js_calls_send_every_required_argument_and_only_known_ones(self):
        sigs, problems, seen = signatures(), [], 0
        files = list((APP / "public/js/content").glob("*.js")) + list((APP / "reckon_sales_agent/page").glob("content_*/*.js"))
        for path in files:
            src = path.read_text(encoding="utf-8")
            for m in re.finditer(r'\bapi\("(\w+)"\s*,\s*(?=\{)', src):
                fn = m.group(1)
                obj = balanced_object(src, m.end())
                if fn not in sigs or obj is None or "..." in obj:
                    continue
                seen += 1
                allowed, required = sigs[fn]
                keys = object_keys(obj)
                if required - keys:
                    problems.append(f"{path.name}: {fn} does not send {sorted(required - keys)}")
                if keys - allowed:
                    problems.append(f"{path.name}: {fn} sends unknown {sorted(keys - allowed)}")
        self.assertGreater(seen, 10)
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
