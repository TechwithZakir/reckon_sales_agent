"""CA1 QA: every ``perm.<key>`` the Conversations screens read must be a key ``rc.permissions()`` returns.

A typo (``perm.manage`` instead of ``perm.manager``) silently hid Merge, Block, Erase, the consent and export buttons for
everyone; nothing failed, the buttons were just never drawn.
"""
import re
import unittest
from pathlib import Path

JS = Path(__file__).parents[1] / "reckon_sales_agent" / "public" / "js" / "conv"


class PermissionKeys(unittest.TestCase):
    def test_screens_only_read_keys_that_exist(self):
        source = (JS / "conv_i18n.js").read_text(encoding="utf-8")
        body = re.search(r"rc\.permissions = function \(\) \{(.*?)\n\t\};", source, re.S).group(1)
        returned = set(re.findall(r"return \{([^}]*)\}", body)[0].replace("\n", " ").split(","))
        keys = {k.split(":")[0].strip() for k in returned if k.strip()}
        self.assertTrue({"admin", "manager", "reply"} <= keys)
        for path in sorted(JS.glob("conv_*.js")):
            for key in set(re.findall(r"\bperm\.([a-zA-Z_]+)", path.read_text(encoding="utf-8"))):
                self.assertIn(key, keys, f"{path.name} reads perm.{key}, which rc.permissions() does not return")


if __name__ == "__main__":
    unittest.main()
