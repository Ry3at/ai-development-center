import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aidc import preview
from aidc.config import Problem


class PythonPreviewTests(unittest.TestCase):
    def test_isolated_program_and_test_runner(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            root = home / "app"
            root.mkdir()
            (root / "helper.py").write_text("value = 7")
            (root / "main.py").write_text("""
import sys, os, socket, helper
assert 'AIDC_PREVIEW_MARKER' not in os.environ
assert not os.path.exists('.git')
try:
    open('helper.py','w')
except OSError:
    pass
else:
    raise Exception('writable source')
assert socket.if_nameindex() == [(1, 'lo')]
print(helper.value, sys.argv[1])
""")
            with patch.dict(os.environ, {"AIDC_PREVIEW_MARKER": "private"}):
                result = preview.launch(home, root, "main.py", ["$(echo literal)"], False)
            self.assertEqual(result["code"], 0, result)
            self.assertEqual(result["output"].strip(), "7 $(echo literal)")
            suite = root / "test_helper.py"
            suite.write_text("import unittest, helper\nclass Test(unittest.TestCase):\n"
                             " def test_value(self): self.assertEqual(helper.value, 7)\n")
            result = preview.launch(home, root, suite.name, [], True)
            self.assertTrue(result["tests"]["passed"], result)
            suite.write_text("pass")
            self.assertFalse(preview.launch(home, root, suite.name, [], True)["tests"]["passed"])
            with patch("aidc.preview.isolation.probe", side_effect=Problem("missing")):
                with self.assertRaises(Problem):
                    preview.launch(home, root, "main.py", [], False)
