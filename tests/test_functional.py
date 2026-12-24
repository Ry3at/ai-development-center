"""Verification must fail closed even when a test process returns success without running tests."""
import tempfile
from pathlib import Path
import unittest

from aidc import engine, functional, isolation
from aidc.config import Problem


class FunctionalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.check = functional.command("test_add.py", "add.py", ["test_add.py"])
        self.work = self.root / "work"
        self.work.mkdir()
        (self.work / "add.py").write_text("def add(a,b): return a+b\n")

    async def test_no_host_fallback(self):
        with self.assertRaisesRegex(Problem, "isolated verification"):
            await engine.verify([self.check], self.work, 5, self.root)

    async def test_no_tests_skips_early_exit_and_readonly(self):
        sandbox = isolation.probe(self.root)
        for text, passed in [
            ("import unittest", False),
            ("import sys; sys.exit(0)", False),
            ("raise ValueError('PRIVATE')", False),
            ("import unittest\nclass T(unittest.TestCase):\n @unittest.skip('later')\n def test_x(self): pass", False),
            ("import unittest\nclass T(unittest.TestCase):\n def test_x(self):\n"
             "  with self.assertRaises(OSError): open('add.py', 'w')\n  print('PRIVATE')", True),
        ]:
            with self.subTest(text=text):
                (self.work / "test_add.py").write_text(text)
                reason, detail = await engine.verify([self.check], self.work, 5, self.root, sandbox)
                self.assertEqual(not reason, passed, detail)
                self.assertNotIn("PRIVATE", detail)
                self.assertNotIn("PRIVATE", (self.root / "check-1.json").read_text())
                self.assertEqual(functional.evidence(self.root, [self.check])[0]["passed"], passed)
