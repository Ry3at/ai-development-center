"""Integration tests use local Git, ordinary processes and a fake OpenCode CLI."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from aidc import config
from aidc.demo import sample
from aidc.engine import Supervisor
from aidc.store import Run
from aidc.workspace import git, revision


class Jobs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="aidc job ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.repo, self.spec = sample(self.home, True)
        self.cfg = config.load_config(self.home)
        self.cfg["workers"] = 1
        self.cfg["model"] = "mock/local"
        self.base = revision(self.repo)

    def job(self, mode="demo", attempts=2):
        run = Run.create(self.home, dict(spec=self.spec, base=self.base, mode=mode, attempts=attempts,
                         source=str(self.repo), model=self.cfg["model"]), quiet=True)
        self.addCleanup(run.close)
        return run

    def fake(self, code):
        exe = self.home / "fake opencode"
        exe.write_text("#!/usr/bin/env python3\nimport json,sys,time\nfrom pathlib import Path\n"
                       "if sys.argv[1:] == ['run','--help']:\n"
                       "    print('--model --format --agent --standalone')\n    sys.exit(0)\n"
                       "assert sys.argv[1:-1] == ['run','--standalone','--format','json',"
                       "'--model','mock/local','--agent','build']\n"
                       "assert 'add.py' in sys.argv[-1]\n"
                       "print(json.dumps({'type':'step_start'}),flush=True)\n" + code + "\n")
        exe.chmod(0o700)
        self.cfg["opencode"] = str(exe)
        return config.live_executable(self.cfg, self.home)

    def execute(self, run, exe=None):
        return asyncio.run(Supervisor(run, self.cfg, exe).execute())

    def test_two_parallel_branches_retry_then_join(self):
        self.repo, self.spec = sample(self.home)
        self.base = revision(self.repo)
        run = self.job()
        self.cfg["workers"] = 2
        with patch("aidc.engine.capacity", return_value=2):
            self.assertTrue(self.execute(run))
        db = run.db
        rows = list(db.execute("SELECT * FROM attempts ORDER BY start"))
        self.assertEqual(len(rows), 5)
        self.assertTrue(rows[0]["start"] < rows[1]["start"] < rows[0]["end"])
        self.assertEqual(rows[-1]["task"], "total")
        self.assertGreaterEqual(rows[-1]["start"], max(r["end"] for r in rows[:-1]))
        self.assertEqual({r["reason"] for r in rows}, {"verified", "RAW_TOOL_TEXT", "CHECK_FAILED"})
        self.assertFalse(any(run.path.glob("scratch-*")))
        patch_file = run.path / "result.patch"
        git(self.repo, "apply", "--check", str(patch_file))
        self.assertEqual(revision(self.repo), self.base)
        git(self.repo, "apply", str(patch_file))
        p = subprocess.run([sys.executable, "-m", "unittest", "discover"], cwd=self.repo, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_exhausted_dependency_blocks_join(self):
        self.repo, self.spec = sample(self.home)
        self.base = revision(self.repo)
        run = self.job(attempts=1)
        self.assertFalse(self.execute(run))
        self.assertEqual(run.rows()["total"]["state"], "BLOCKED")
        self.assertEqual(run.rows()["total"]["tries"], 0)
        self.assertFalse((run.path / "result.patch").exists())

    def test_adapter_checks_and_source_untouched(self):
        exe = self.fake("Path('add.py').write_text('def add(a,b): return a+b')\n"
                        "print(json.dumps({'type':'text','part':{'text':'Done'}}))")
        run = self.job("smoke", 1)
        self.assertTrue(self.execute(run, exe))
        self.assertEqual(revision(self.repo), self.base)
        self.assertIn(b"return a+b", run.patch("addition"))

    def test_no_op_cannot_pass(self):
        run = self.job("smoke", 1)
        self.assertFalse(self.execute(run, self.fake("print('{\"type\":\"text\"}')")))
        self.assertEqual(run.db.execute("SELECT reason FROM attempts").fetchone()[0], "NO_CHANGE")

    def test_rate_limit_stops_dispatch(self):
        self.repo, self.spec = sample(self.home)
        self.base = revision(self.repo)
        run = self.job("run", 3)
        exe = self.fake("print(json.dumps({'type':'error','message':'429 Too Many Requests'}))")
        self.assertFalse(self.execute(run, exe))
        self.assertEqual(run.db.execute("SELECT count(*) FROM attempts").fetchone()[0], 1)
        self.assertEqual(run.rows()["multiplication"]["state"], "BLOCKED")

    def test_startup_failure_stops_new_work_without_retry(self):
        self.repo, self.spec = sample(self.home)
        self.base = revision(self.repo)
        run = self.job("run", 3)
        exe = self.fake("print(json.dumps({'type':'error','error':{'type':'unknown',"
                        "'message':'Standalone server exited before reporting readiness'}}))")
        self.assertFalse(self.execute(run, exe))
        self.assertEqual(run.rows()["addition"]["tries"], 1)
        self.assertEqual(run.rows()["multiplication"]["state"], "BLOCKED")
        self.assertEqual(run.rows()["total"]["tries"], 0)
        self.assertFalse((run.path / "result.patch").exists())

    def test_unrelated_edit_fails_closed(self):
        run = self.job("run")
        exe = self.fake("Path('test_mathops.py').write_text('')")
        self.assertFalse(self.execute(run, exe))
        self.assertEqual(run.db.execute("SELECT reason FROM attempts").fetchone()[0], "SCOPE_VIOLATION")
        self.assertEqual(run.rows()["addition"]["tries"], 1)
        self.assertEqual(revision(self.repo), self.base)

    def test_checks_in_fresh_tree(self):
        (self.repo / ".gitignore").write_text("trick\n")
        git(self.repo, "add", ".gitignore")
        git(self.repo, "commit", "-qm", "Ignore temporary file")
        self.base = revision(self.repo)
        self.spec["tasks"][0]["checks"] = [[sys.executable, "-c",
              "from pathlib import Path; assert not Path('trick').exists()"]]
        run = self.job("run", 1)
        exe = self.fake("Path('trick').touch()\nPath('add.py').write_text('def add(a,b): return a+b')")
        self.assertTrue(self.execute(run, exe))

    def test_integration_can_veto_passing_task(self):
        self.spec["checks"] = [[sys.executable, "-c", "raise SystemExit(1)"]]
        run = self.job()
        self.assertFalse(self.execute(run))
        self.assertEqual(run.rows()["addition"]["state"], "PASSED")
        self.assertEqual(run.state(), "FAILED")
        self.assertFalse((run.path / "result.patch").exists())

    def test_cancel_and_resume_fresh_session(self):
        run = self.job("run")
        exe = self.fake("time.sleep(30)")

        async def cancel():
            future = asyncio.create_task(Supervisor(run, self.cfg, exe).execute())
            await asyncio.sleep(.35)
            future.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await future
        asyncio.run(cancel())
        self.assertEqual(run.state(), "INTERRUPTED")
        run2 = Run(run.path, quiet=True)
        self.addCleanup(run2.close)
        exe = self.fake("Path('add.py').write_text('def add(a,b): return a+b')")
        self.assertTrue(self.execute(run2, exe))
        self.assertEqual(run2.rows()["addition"]["tries"], 2)

    def test_execution_deadline_includes_previous_attempts_and_stops_worker(self):
        run = self.job("run")
        meta = dict(run.meta(), loop=dict(mode="automatic", seconds=60, rounds=1))
        with run.db:
            run.db.execute("UPDATE job SET meta=?, state='INTERRUPTED'", (json.dumps(meta),))
            run.db.execute("INSERT INTO events(ts,state) VALUES(10,'RUNNING'),(69.25,'INTERRUPTED')")
        exe = self.fake("time.sleep(30)")
        self.assertFalse(self.execute(run, exe))
        self.assertEqual(run.state(), "FAILED")
        self.assertEqual(run.rows()["addition"]["tries"], 1)
        self.assertEqual(run.db.execute("SELECT note FROM events ORDER BY seq DESC").fetchone()[0], "TIME_LIMIT")
        self.assertFalse((run.path / "result.patch").exists())
        self.assertEqual(revision(self.repo), self.base)

    def test_resume_reuses_verified_patch(self):
        run = self.job()
        self.assertTrue(self.execute(run))
        first = (run.path / "result.patch").read_bytes()
        (run.path / "result.patch").unlink()
        run.job("VERIFYING", "simulated interrupted integration")
        self.assertTrue(self.execute(run))
        self.assertEqual((run.path / "result.patch").read_bytes(), first)
        self.assertEqual(run.rows()["addition"]["tries"], 2)

    def test_cli_live_path_with_stub(self):
        self.fake("Path('add.py').write_text('def add(a,b): return a+b')")
        state = self.home / "state"
        state.mkdir()
        (state / "config.json").write_text(json.dumps(self.cfg))
        f = self.home / "manifest.json"
        f.write_text(json.dumps(self.spec))
        cmd = [sys.executable, "-m", "aidc", "--home", str(state), "run", str(self.repo), str(f)]
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)
        p = subprocess.run(cmd + ["--live"], capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(b"PASSED", p.stdout)
        self.assertEqual(revision(self.repo), self.base)

    def test_idle_recovered_by_clean_retry(self):
        run = self.job("run", 2)
        self.cfg["idle_seconds"] = .4
        exe = self.fake(
            "if 'IDLE_TIMEOUT' not in sys.argv[-1]:\n"
            "    Path('unverified').touch()\n"
            "    time.sleep(20)\n"
            "assert not Path('unverified').exists()\n"
            "Path('add.py').write_text('def add(a,b): return a+b')")
        self.assertTrue(self.execute(run, exe))
        rows = list(run.db.execute("SELECT * FROM attempts ORDER BY n"))
        self.assertEqual([r["reason"] for r in rows], ["IDLE_TIMEOUT", "verified"])
        self.assertEqual([r["event_count"] for r in rows], [1, 1])

    def test_retry_respects_budget_after_crash(self):
        run = self.job("run", 1)
        run.job("RUNNING")
        run.start("addition")
        exe = self.fake("raise AssertionError('must never be dispatched')")
        self.assertFalse(self.execute(run, exe))
        self.assertEqual(run.rows()["addition"]["tries"], 1)
        self.assertEqual(run.rows()["addition"]["state"], "FAILED")

    def test_meter_stops_retries_without_spending_an_attempt(self):
        self.cfg["job_token_limit"] = 20
        run = self.job("run", 2)
        exe = self.fake("print(json.dumps(dict(type='step_finish',part=dict(tokens=dict(input=12,output=8)))))")
        for _ in range(2):
            with self.assertRaisesRegex(config.Problem, "token limit"):
                self.execute(run, exe)
            self.assertEqual(run.state(), "INTERRUPTED")
            self.assertEqual(run.rows()["addition"]["tries"], 1)
        self.cfg["job_token_limit"] = 21
        exe = self.fake("Path('add.py').write_text('def add(a,b): return a+b')")
        self.assertTrue(self.execute(run, exe))

    def test_disk_pressure_before_dispatch(self):
        run = self.job()
        with patch("aidc.engine.resources", return_value={"disk":.5}), patch("aidc.engine.capacity", return_value=1):
            with self.assertRaisesRegex(config.Problem, "1 GiB"):
                self.execute(run)
        self.assertEqual(run.rows()["addition"]["tries"], 0)
        self.assertEqual(run.state(), "INTERRUPTED")
