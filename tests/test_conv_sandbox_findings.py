"""Defects found on the sandbox (2026-12-14): the inbox list collapsed when the icon rail was folded, and the inbox audit
line passed a name where an object was needed."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1] / "reckon_sales_agent"


class Findings(unittest.TestCase):
    def test_wide_screen_panes_have_their_own_grid_column(self):
        css = (ROOT / "public" / "css" / "conv.css").read_text(encoding="utf-8")
        block = re.search(r"@media \(min-width: 1100px\) \{([^}]*\}[^}]*\}[^}]*\}[^}]*\})", css)
        self.assertIsNotNone(block, "the wide-screen column pinning is missing")
        for n, pane in enumerate(("rail", "list", "thread", "details"), start=1):
            self.assertIn(f".cv > .cv-{pane} {{ grid-column: {n}; }}", block.group(1))

    def test_the_inbox_audit_line_passes_an_object_with_doctype_and_name(self):
        src = (ROOT / "api_v1_conversations_inboxes.py").read_text(encoding="utf-8")
        self.assertIn('SimpleNamespace(doctype="Conv Inbox", name=inbox)', src)



class ServerShapeAdapter(unittest.TestCase):
    """The server answers `id`, `number`, `type`, `sender`, `delivery`, `at`; the screens read `name`, `display_id`, ..."""

    def test_the_api_layer_maps_the_server_names_to_the_screen_names(self):
        import json
        import shutil
        import subprocess

        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        script = (
            "global.window={};global.frappe={};global.__=(x)=>x;"
            f"const m=require({json.dumps(str(ROOT / 'public' / 'js' / 'conv' / 'conv_api.js'))});"
            "const d={rows:[{id:'A',number:3}],messages:[{id:'M',type:'Incoming',sender:'Contact',text:'hi',at:'t',"
            "delivery:'Sent'}]};m.adapt(d,0);console.log(JSON.stringify(d));"
        )
        out = json.loads(subprocess.run([node, "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual((out["rows"][0]["name"], out["rows"][0]["display_id"]), ("A", 3))
        msg = out["messages"][0]
        self.assertEqual((msg["name"], msg["message_type"], msg["sender_type"], msg["delivery_status"], msg["sent_at"]),
                         ("M", "Incoming", "Contact", "Sent", "t"))


if __name__ == "__main__":
    unittest.main()
