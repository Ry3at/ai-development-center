"""Networkless application runtime checks with disposable SQLite and package fixtures."""
import json
import sqlite3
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

    def test_isolated_table_reader(self):
        source = self.home/"fixture.db"
        db = sqlite3.connect(source)
        db.execute('CREATE TABLE "order details" ("user""name", price, note, payload)')
        db.executemany('INSERT INTO "order details" VALUES (?,?,?,?)',
                       [("x"*180, n, None, b"example") for n in range(26)])
        db.execute('CREATE VIEW hidden AS SELECT * FROM "order details"')
        db.commit()
        db.close()
        data = {"store.db":source.read_bytes()}
        page = runtime.sqlite_page(self.home, data, "store.db", None, 0)
        self.assertEqual(page["tables"], ["order details"])
        self.assertEqual(page["columns"][0], 'user"name')
        self.assertEqual(len(page["rows"]), 25)
        self.assertTrue(page["more"])
        last = runtime.sqlite_page(self.home, data, "store.db", "order details", 25)
        self.assertEqual(last["rows"], [["x"*159+"…", "25", None, "[7 bytes]"]])
        self.assertFalse(last["more"])
        for name, table, offset in (("../store.db", None, 0), ("store.db", 'x"; DELETE FROM t', 0),
                                     ("store.db", "hidden", 0), ("store.db", None, -25)):
            with self.assertRaises(Problem):
                runtime.sqlite_page(self.home, data, name, table, offset)
        self.assertEqual(source.read_bytes(), data["store.db"])
        data["store.db-wal"] = b"pending"
        with self.assertRaises(Problem):
            runtime.sqlite_page(self.home, data, "store.db", None, 0)

    @unittest.skipUnless((runtime.PACKAGES/"fastapi").exists(), "requires requirements-runtime.txt")
    def test_web_requests_share_data_and_rollback_on_error(self):
        (self.app/"api.py").write_text("""
from fastapi import FastAPI, HTTPException
from pathlib import Path
app = FastAPI()
@app.post("/save")
async def save(values:list[int]):
    p = Path("number")
    p.write_text(str((int(p.read_text()) if p.exists() else 0)+sum(values)))
    if not values: raise HTTPException(422, "Missing")
    return {"number":int(p.read_text())}
""")
        def send(files, values):
            return runtime.launch(self.home, self.app, "api.py", "web",
                                  dict(method="POST", path="/save", body=values), files)
        report, first = send({}, [3,4])
        self.assertEqual(first, {"number":b"7"}, report)
        report, updated = send(first, [])
        self.assertIsNone(updated)
        self.assertEqual(report["response"]["status"], 422)
        report, second = send(first, [2])
        self.assertEqual(second, {"number":b"9"})
        self.assertEqual(json.loads(report["response"]["text"]), {"number":9})
        self.assertFalse((self.app/"number").exists())

    def test_web_response_validation(self):
        for change in (dict(status=0), dict(text="x"*65537), dict(files={"../x":""}), dict(headers={})):
            payload = dict(status=200, text="ok", files={})
            payload.update(change)
            with self.assertRaises(Problem):
                runtime.web_response({}, json.dumps(payload))
