"""Public queue commands with disposable Git repos and a local OpenCode substitute."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from aidc import config, service, workspace
from aidc.__main__ import arguments
from aidc.demo import sample
from aidc.store import Run, exclusive


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="queue test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "state"
        self.home.mkdir()
        self.calls = self.root / "calls"
        self.fake = self.root / "local cli"
        self.profile = self.home / "config.json"
        self.stub()

    def stub(self, code="Path('add.py').write_text('def add(a,b): return a+b')"):
        self.fake.write_text("""#!/usr/bin/env python3
from pathlib import Path
import json, sys
with Path(__file__).with_name('calls').open('a') as log:
    if '--help' in sys.argv:
        print('help', file=log)
        print('--model --agent --format --standalone')
        sys.exit(0)
    print(sys.argv[sys.argv.index('--model')+1], file=log)
print(json.dumps({'type':'step_start'}),flush=True)
""" + code + "\n")
        self.fake.chmod(0o700)
        cfg = dict(config.load_config(self.home), model="mock/test", opencode=str(self.fake))
        self.profile.write_text(json.dumps(cfg))

    def cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-m", "aidc", "--home", str(self.home), *args],
                                text=True, capture_output=True, timeout=25)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def submit(self, *args):
        output = self.cli(*(args or ["demo"]), "--enqueue")
        key = re.search(r"^Queued (\S+)", output, re.M)[1]
        run = Run(self.home / "jobs" / key, quiet=True)
        self.addCleanup(run.close)
        return run

    def wait(self, run, state):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if run.state() == state:
                try:
                    with exclusive(self.home):
                        return
                except config.Problem:
                    pass
            time.sleep(.05)
        self.fail(f"Expected {state}, got {run.state()}")

    def test_fifo_limit_and_cancel_under_lock(self):
        with exclusive(self.home):
            a, b, c = self.submit(), self.submit(), self.submit()
            self.assertIn("Another job", self.cli("work", expected=2))
            self.cli("cancel", c.path.name)
        self.assertEqual(c.state(), "CANCELLED")
        self.assertFalse(c.leave_queue())
        self.assertEqual({r["tries"] for r in c.rows().values()}, {0})
        self.cli("resume", c.path.name, expected=2)
        self.cli("resume", a.path.name, expected=2)
        self.cli("work", "--limit", "0", expected=2)
        self.cli("reconcile")
        listing = self.cli("queue")
        self.assertLess(listing.index(a.path.name), listing.index(b.path.name))
        self.assertNotIn(c.path.name, listing)
        self.cli("work", "--limit", "1")
        self.assertEqual((a.state(), b.state()), ("PASSED", "QUEUED"))
        self.cli("cancel", a.path.name, expected=2)
        self.assertIn("Queue wait", (a.path / "report.html").read_text())
        self.cli("queue", "--report")
        html = (self.home / "queue.html").read_text()
        self.assertIn(f'jobs/{a.path.name}/report.html', html)
        self.assertNotIn(f'jobs/{c.path.name}/report.html', html)

    def test_snapshot_excludes_late_submissions(self):
        a = self.submit()
        output = self.cli("work", "--background")
        b = self.submit()
        self.wait(a, "PASSED")
        self.assertEqual(b.state(), "QUEUED")
        log = Path(re.search(r"^Log (.+)$", output, re.M)[1]).read_text()
        self.assertIn(f"Dispatch {a.path.name}", log)
        self.assertNotIn(b.path.name, log)

    def test_stop_active_job_ends_batch_and_cancel_removes_waiting_job(self):
        self.stub("import time; time.sleep(15)")
        a, b, c = self.submit("smoke", "--live"), self.submit(), self.submit()
        self.cli("work", "--live", "--background")
        deadline = time.monotonic() + 10
        while a.rows()["addition"]["tries"] == 0:
            if time.monotonic() > deadline:
                self.fail("worker did not start")
            time.sleep(.05)
        self.cli("cancel", b.path.name)
        self.cli("stop", a.path.name)
        self.wait(a, "INTERRUPTED")
        self.assertEqual((b.state(), c.state()), ("CANCELLED", "QUEUED"))
        self.assertEqual(a.rows()["addition"]["tries"], 1)
        self.assertEqual(c.rows()["addition"]["tries"], 0)

    def test_recover_only_claimed_jobs_and_preserve_budget(self):
        a, b = self.submit(), self.submit("smoke", "--live")
        self.assertTrue(a.leave_queue())
        self.assertFalse(a.leave_queue(cancel=True))
        a.job("RUNNING")
        a.start("addition")
        self.cli("reconcile")
        self.cli("work", expected=2)
        self.assertEqual((a.state(), b.state()), ("INTERRUPTED", "QUEUED"))
        self.cli("resume", a.path.name)
        self.assertEqual(a.state(), "PASSED")
        self.assertEqual(a.rows()["addition"]["tries"], 2)

    def test_opt_in_and_model_pinning(self):
        live, demo = self.submit("smoke", "--live"), self.submit()
        cfg = dict(config.load_config(self.home), model="changed/model")
        self.profile.write_text(json.dumps(cfg))
        output = self.cli("work", "--limit", "1", expected=2)
        self.assertIn("requires --live", output)
        self.assertFalse(self.calls.exists())
        self.assertEqual((live.state(), demo.state()), ("QUEUED", "PASSED"))
        self.assertEqual(live.rows()["addition"]["tries"], 0)
        self.cli("work", "--live")
        self.assertEqual(live.state(), "PASSED")
        self.assertEqual(self.calls.read_text().splitlines(), ["help", "mock/test"])

    def test_report_and_immutable_submission(self):
        repo, spec = sample(self.root, True)
        spec["title"] = "<script>alert(1)</script>"
        spec["tasks"][0]["prompt"] = "PRIVATE_PROMPT"
        manifest = self.root / "job.json"
        manifest.write_text(json.dumps(spec))
        run = self.submit("run", repo, manifest, "--live")
        manifest.write_text("invalid")
        self.cli("queue", "--report")
        html = (self.home / "queue.html").read_text()
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn("PRIVATE_PROMPT", html)
        workspace.git(repo, "commit", "--allow-empty", "-qm", "move head")
        self.assertIn("revision changed", self.cli("work", "--live", expected=2))
        self.assertEqual(run.state(), "QUEUED")
        self.assertEqual(run.rows()["addition"]["tries"], 0)
        workspace.git(repo, "checkout", "--detach", "-q", run.meta()["base"])
        self.cli("work", "--live")
        self.assertEqual(run.state(), "PASSED")

    def test_provider_failure_pauses_only_matching_jobs(self):
        self.stub("print(json.dumps({'type':'error','error':{'name':'APIError','data':{'statusCode':429}}}))")
        a, b, demo = self.submit("smoke", "--live"), self.submit("smoke", "--live"), self.submit()
        output = self.cli("work", "--live", expected=1)
        self.assertIn("provider stopped for this batch", output)
        self.assertEqual((a.state(), b.state(), demo.state()), ("FAILED", "QUEUED", "PASSED"))
        self.assertEqual(self.calls.read_text().splitlines(), ["help", "mock/test"])

    def test_service_policy_and_arguments(self):
        with patch.object(service, "check_manager"):
            argv, _ = service.command(arguments(["work", "--limit", "2", "--live", "--service"]), self.home)
        self.assertEqual(argv[-5:], ["work", "--limit", "2", "--live", "--service"])
        job = self.submit("demo", "--isolate-checks")
        self.assertTrue(job.meta()["isolate_checks"])
        self.assertTrue(job.leave_queue(managed=True))
        self.cli("reconcile")
        self.assertIn("with --service", self.cli("resume", job.path.name, expected=2))

    def test_selected_queue_order_and_stale_ids(self):
        a, b, c = self.submit(), self.submit(), self.submit()
        picks = ["--pick", c.path.name, "--pick", b.path.name]
        self.cli("work", *picks, "--pick", "invalid", expected=2)
        self.cli("work", *picks, "--pick", c.path.name, expected=2)
        self.assertEqual([x.state() for x in (a, b, c)], ["QUEUED"]*3)
        with patch.object(service, "check_manager"):
            argv, _ = service.command(arguments(["work", *picks, "--service"]), self.home)
        self.assertEqual(argv[-5:], [*picks, "--service"])
        output = self.cli("work", *picks)
        self.assertLess(output.index(c.path.name), output.index(b.path.name))
        self.assertEqual([x.state() for x in (a, b, c)], ["QUEUED", "PASSED", "PASSED"])
        self.cli("work", "--pick", a.path.name, *picks, expected=2)
        self.assertEqual(a.state(), "QUEUED")
