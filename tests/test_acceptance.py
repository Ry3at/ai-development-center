"""Offline behavior checks, routing, and interruption safety."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from aidc import acceptance, isolation, runtime
from aidc.config import Problem
from aidc.store import Run


class BehaviorChecks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.root = home/"app"
        self.root.mkdir()
        self.tasks = dict(code=dict(files=["main.py"], role="software", depends_on=[]),
                          qa=dict(files=["test_main.py"], role="qa", depends_on=["code"]),
                          gate=dict(files=[], role="gate", depends_on=["qa"]))
        spec = dict(tasks=[dict(t, id=k) for k, t in self.tasks.items()])
        self.run = Run.create(home, dict(spec=spec), quiet=True)
        self.addCleanup(self.run.close)
        self.checks = dict(examples=[], suites=[])
        self.supervisor = SimpleNamespace(tasks=self.tasks, meta=dict(behavior=self.checks),
                                          run=self.run, worker_fds=(), cfg=dict(check_seconds=20))

    def test_examples_are_literal_and_bound_to_proposed_implementations(self):
        outputs = [dict(name="main.py"), dict(name="test_main.py")]
        item = dict(entry="main.py", args=["-1", "3"], expect="2")
        plan = acceptance.plan(["tests/test_old.py"], outputs, [item])
        self.assertEqual(plan["suites"], ["test_main.py", "tests/test_old.py"])
        for bad in ([dict(item, entry="test_main.py")], [dict(item, entry="../main.py")],
                    [dict(item, command="true")], [item]*7, [dict(item, expect=3)],
                    [dict(item, args=["a\nb"])], [dict(item, args="echo")], None):
            with self.assertRaises(Problem):
                acceptance.plan([], outputs, bad)

    def test_no_guessing_or_test_rewrites(self):
        self.tasks["other"] = dict(files=["other.py"], role="ai", depends_on=[])
        self.assertEqual(acceptance.target(self.tasks, "test_main.py"), "code")
        self.tasks["qa"]["depends_on"].append("other")
        self.assertIsNone(acceptance.target(self.tasks, "test_main.py"))
        self.assertIsNone(acceptance.target(self.tasks, "test_imported.py"))
        self.assertEqual(acceptance.target(self.tasks, "other.py"), "other")

    def test_repair_survives_interruption_without_resetting_budget(self):
        self.run.start("code", "software")
        self.run.task("code", "PASSED", patch=b"first")
        self.run.start("gate", "gate")
        self.run.task("gate", "VERIFYING")
        self.assertFalse(self.run.reopen("gate", {"code":"failure"}, 1))
        self.assertFalse(self.run.reopen("gate", {"code":"failure", "qa":"pending"}, 3))
        self.assertEqual(self.run.patch("code"), b"first")
        self.assertTrue(self.run.reopen("gate", {"code":"failure"}, 3))
        self.assertIsNone(self.run.patch("code"))
        self.run.start("code", "debug")
        self.run.interrupt()
        with Run(self.run.path, quiet=True).db as db:
            self.assertEqual(tuple(db.execute("SELECT patch,issue FROM repairs").fetchone()), (b"first", "failure"))
        db.close()
        self.assertEqual(self.run.rows()["code"]["tries"], 2)
        self.assertEqual(self.run.rows()["gate"]["state"], "RETRY")

    async def test_cli_examples_share_only_synthetic_data_and_recheck_from_empty(self):
        self.supervisor.sandbox = isolation.probe(self.root.parent)
        (self.root/"main.py").write_text("""from pathlib import Path
import sys
p=Path("data")
p.write_text((p.read_text() if p.exists() else "")+sys.argv[1])
print(p.read_text())
""")
        self.checks["examples"] = [dict(entry="main.py", args=["$HOME"], expect="$HOME"),
                                   dict(entry="main.py", args=["!"], expect="wrong")]
        reason, _, owner = await acceptance.verify(self.supervisor, self.root, 1)
        self.assertEqual((reason, list(owner)), ("BEHAVIOR_FAILED", ["code"]))
        self.checks["examples"][1]["expect"] = "$HOME!"
        self.assertEqual(await acceptance.verify(self.supervisor, self.root, 2), ("", "", None))
        self.assertEqual([r["passed"] for r in self.run.behavior()], [1, 0, 1, 1])
        self.assertFalse((self.root/"data").exists())

    async def test_truncated_output_cannot_match_expected_suffix(self):
        self.supervisor.sandbox = isolation.probe(self.root.parent)
        (self.root/"main.py").write_text("print('wrong' + ' '*5000 + 'ok')")
        self.checks["examples"] = [dict(entry="main.py", args=[], expect="ok")]
        reason, _, owner = await acceptance.verify(self.supervisor, self.root, 1)
        self.assertEqual(reason, "BEHAVIOR_FAILED")
        self.assertIsNone(owner)
        self.assertEqual(self.run.behavior()[0]["status"], "Output truncated or redacted")

    @unittest.skipUnless((runtime.PACKAGES/"pytest").exists(), "requires requirements-runtime.txt")
    async def test_no_success_for_skipped_empty_or_incomplete_suite(self):
        self.supervisor.sandbox = isolation.probe(self.root.parent)
        self.checks["suites"] = ["test_main.py"]
        for n, body in enumerate(("pass", "import pytest\ndef test_a(): pytest.skip()",
                                  "import os\nos._exit(0)", "import bad_module"), 1):
            (self.root/"test_main.py").write_text(body)
            reason, _, owner = await acceptance.verify(self.supervisor, self.root, n)
            self.assertEqual(reason, "BEHAVIOR_FAILED")
            self.assertIsNone(owner)
