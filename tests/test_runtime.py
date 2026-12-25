"""Networkless application runtime checks with disposable SQLite and package fixtures."""
import json
from pathlib import Path
import tempfile
import unittest

from aidc import runtime
from aidc.config import Problem


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.app = self.home/"app"
        self.app.mkdir()
        (self.app/"tracker").mkdir()
        (self.app/"tracker/__init__.py").write_text("value = 7")
        (self.app/"tracker/cli.py").write_text("""
import sys, sqlite3, pathlib
from . import value
c = sqlite3.connect("demo.sqlite")
c.execute("create table if not exists t(n integer)")
c.execute("insert into t values(?)", (value,))
c.commit()
print(c.execute("select sum(n) from t").fetchone()[0])
pathlib.Path("export.csv").write_text("x\\n7\\n")
if 'fail' in sys.argv: sys.exit(1)
if 'bad' in sys.argv: pathlib.Path("link").symlink_to("/etc/passwd")
""")

    def test_persistent_sqlite_package_and_failed_run(self):
        def run(args, files):
            return runtime.launch(self.home, self.app, "tracker/cli.py", "data", args, files)
        result, first = run([], {})
        self.assertEqual(result["code"], 0, result)
        self.assertEqual(result["output"].strip(), "7")
        self.assertEqual(first["export.csv"], b"x\n7\n")
        self.assertTrue(first["demo.sqlite"].startswith(b"SQLite format 3"))
        for flag in ("fail", "bad"):
            result, updated = run([flag], first)
            self.assertNotEqual(result["code"], 0)
            self.assertIsNone(updated)
        result, _ = run([], first)
        self.assertEqual(result["output"].strip(), "14")
        self.assertFalse((self.app/"demo.sqlite").exists())

    @unittest.skipUnless((runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    def test_pytest(self):
        entry = "test_tracker.py"
        for code, expected in (("from tracker import value\ndef test_ok(): assert value == 7", 0),
                               ("def test_fail(): assert 1 == 2", 1), ("pass", 5)):
            (self.app/entry).write_text(code)
            result, files = runtime.launch(self.home, self.app, entry, "pytest", [], {})
            self.assertEqual(result["code"], expected, result)
            self.assertIsNone(files)

    @unittest.skipUnless((runtime.PACKAGES/"fastapi").exists(), "requires requirements-runtime.txt")
    def test_fastapi(self):
        (self.app/"main.py").write_text("""
from fastapi import FastAPI
app=FastAPI()
@app.post('/sum')
def total(numbers:list[int]):
    return {'total':sum(numbers)}
""")
        result, _ = runtime.launch(self.home, self.app, "main.py", "api",
                                   dict(method="POST", path="/sum", body=[4,5]), {})
        self.assertEqual(result["code"], 0, result)
        self.assertIn('{"total":9}', result["output"])

    def test_validate(self):
        for path in ("//host", "https://example.com", "/x\ny", "/a#b"):
            with self.assertRaises(Problem):
                runtime.validate("api", "main.py", dict(method="GET", path=path, body=None))
        for bad in ({"../x":""}, {".git":""}, {"a":"$"}, {"x":12}, []):
            with self.assertRaises(Problem):
                runtime.unpack(json.dumps(bad))
