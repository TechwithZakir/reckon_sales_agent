"""The Inbox's AI help must send the argument names the server takes."""

import ast
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
CALLS = {"aiSuggest": "suggest_reply", "aiSummarize": "summarize", "aiLabels": "suggest_labels"}


class AiHelpArgumentTests(unittest.TestCase):
    def test_every_call_names_arguments_the_server_has(self):
        tree = ast.parse((APP / "api_v1_conversations_ai.py").read_text(encoding="utf-8"))
        takes = {f.name: {a.arg for a in f.args.args} for f in tree.body if isinstance(f, ast.FunctionDef)}
        seen = 0
        for path in (APP / "public" / "js" / "conv").glob("*.js"):
            for key, body in re.findall(r'call\("(ai\w+)", \{([^}]*)\}', path.read_text(encoding="utf-8")):
                if key in CALLS:
                    sent = {part.split(":")[0].strip() for part in body.split(",") if part.strip()}
                    self.assertIn("conversation", sent, f"{path.name} {key}")
                    self.assertLessEqual(sent, takes[CALLS[key]], f"{path.name} {key}")
                    seen += 1
        self.assertGreaterEqual(seen, 5)


if __name__ == "__main__":
    unittest.main()
