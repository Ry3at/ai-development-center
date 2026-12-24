"""Finite clock-driven portfolio passes with real CLI dispatch and synthetic model usage."""
from argparse import Namespace
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from aidc import config, portfolio, projects
from aidc.dashboard import record
from aidc.demo import sample
from aidc.store import exclusive


class Portfolio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "state"
        self.repo, spec = sample(self.root, True)
        exe = self.root / "stand-in"
        exe.write_bytes(Path(__file__).with_name("fixtures").joinpath("management_worker.py").read_bytes())
        exe.chmod(0o700)
        self.cfg = dict(config.load_config(self.home), model="test/local", opencode=str(exe), workers=1, attempts=1)
        self.profile = self.home / "config.json"
        self.profile.write_text(json.dumps(self.cfg))
        self.brief = self.root / "brief"
        self.brief.write_text(json.dumps(dict(title="Project", goal="Implement add", targets={"add.py":spec["checks"]},
                                              checks=spec["checks"])))
        self.raw = self.root / "proposal"
        self.raw.write_text(json.dumps([{k:v for k,v in spec["tasks"][0].items() if k != "checks"}]))
        spec["tasks"][0]["role"] = "software"
        self.manifest = self.root / "manifest"
        self.manifest.write_text(json.dumps(spec))
        self.project = projects.register(self.home, self.cfg, "sample", self.repo, self.manifest)
        self.repeat = ["portfolio", "repeat", "sample", "--every-minutes", "60", "--runs", "2"]

    def cli(self, *args, expected=0):
        proc = subprocess.run([sys.executable, "-m", "aidc", "--home", self.home, *args],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return proc.stdout + proc.stderr

    def mission(self, name):
        self.cli("mission", "create", name, self.repo, self.brief, "--from-opencode", self.raw)
        return self.cli("mission", "approve", name, "1", "--live").split()[-1]

    def test_priority_and_empty_due_list_never_widen_scope(self):
        first, second = self.mission("low"), self.mission("high")
        other = projects.enqueue(self.home, self.cfg, self.project)
        self.cli("portfolio", "run", "--live")
        for key, priority in [(first, "5"), (second, "88")]:
            self.cli("portfolio", "schedule", key, "--priority", priority, "--live")
        self.cli("portfolio", "run", expected=2)
        self.cli("portfolio", "run", "--live", "--limit", "1")
        with record(self.home, second) as run:
            self.assertEqual(run.state(), "PASSED")
        with record(self.home, first) as run:
            self.assertEqual(run.state(), "QUEUED")
        self.assertIn("Decision high r1 AWAITING_ACCEPTANCE", self.cli("portfolio", "list"))
        self.cli("portfolio", "run", "--live")
        self.assertIn("No runnable schedules", self.cli("portfolio", "run", "--live"))
        with record(self.home, other) as run:
            self.assertEqual(run.state(), "QUEUED")

    def test_future_and_paused_missions_block_all_queue_paths(self):
        job = self.mission("math")
        schedule = ["portfolio", "schedule", job, "--live"]
        self.cli(*schedule, "--at", "2099-01-01T04:30:00+04:30")
        self.assertIn("2099-01-01T00:00:00+00:00", self.cli("portfolio", "list"))
        self.assertIn("Scheduled for", self.cli("dispatch", job, "--live", expected=2))
        self.assertIn("Scheduled for", self.cli("work", "--live", expected=2))
        self.assertIn("Scheduled for", self.cli("work", "--live", "--pick", job, expected=2))
        self.cli("portfolio", "pause", job)
        self.cli(*schedule)
        self.assertIn("Schedule paused", self.cli("dispatch", job, "--live", expected=2))
        self.cli("portfolio", "resume", job, expected=2)
        with record(self.home, job) as run:
            self.assertEqual(run.state(), "QUEUED")
        self.cli("portfolio", "resume", job, "--live")
        self.cli("portfolio", "run", "--live")
        self.assertEqual(portfolio.catalog(self.home)[0]["state"], "COMPLETE")

    def test_recurring_project_is_bounded_and_skips_missed_intervals(self):
        self.cli(*self.repeat, expected=2)
        self.cli(*self.repeat, "--at", "2000-01-01T00:00:00Z", "--live")
        self.cli(*self.repeat, "--live", expected=2)
        self.cli("portfolio", "run", "--live")
        item, = portfolio.catalog(self.home)
        self.assertEqual((item["count"], item["state"]), (1, "SCHEDULED"))
        self.assertGreater(item["due"], time.time()+3400)
        self.cli("portfolio", "run", "--live")
        self.assertEqual(len(list((self.home / "jobs").iterdir())), 1)
        with portfolio.database(self.home, True) as db:
            db.execute("UPDATE schedules SET due=0")
        self.cli("portfolio", "run", "--live")
        self.cli("portfolio", "run", "--live")
        latest, = portfolio.catalog(self.home)
        self.assertNotEqual(item["job"], latest["job"])
        self.assertEqual((latest["count"], latest["state"]), (2, "COMPLETE"))
        self.assertEqual(len(list((self.home / "jobs").iterdir())), 2)

    def test_replacement_and_dirty_checkout_cannot_inherit_authority(self):
        self.cli(*self.repeat, "--live")
        dirty = self.repo / "changed"
        dirty.touch()
        self.assertIn("Deferred", self.cli("portfolio", "run", "--live", expected=2))
        dirty.unlink()
        projects.remove(self.home, "sample")
        projects.register(self.home, self.cfg, "sample", self.repo, self.manifest)
        self.assertIn("STALE", self.cli("portfolio", "list"))
        self.cli("portfolio", "run", "--live")
        self.assertFalse((self.home / "jobs").exists())

    def test_shared_daily_limit_and_missing_reservation_never_replay(self):
        self.profile.write_text(json.dumps(dict(self.cfg, daily_token_limit=1)))
        job = self.mission("math")
        self.cli("dispatch", job, "--live", expected=2)
        self.cli(*self.repeat, "--live")
        self.assertIn("Daily token limit", self.cli("portfolio", "run", "--live", expected=2))
        item, = portfolio.catalog(self.home)
        self.assertEqual(item["count"], 0)
        with patch("aidc.portfolio.Run.create", side_effect=OSError("power loss")):
            self.assertRaises(OSError, portfolio.materialize, self.home, self.cfg, item, int(time.time()))
        self.assertEqual(portfolio.catalog(self.home)[0]["state"], "MISSING")
        self.cli("portfolio", "run", "--live")
        self.assertEqual(len(list((self.home / "jobs").iterdir())), 1)

    def test_invalid_controls_and_busy_watch(self):
        for flag, value in [("--priority", "101"), ("--at", "2026-01-01"), ("--runs", "0"),
                            ("--every-minutes", "0"), ("--runs", "101")]:
            self.cli(*self.repeat, "--live", flag, value, expected=2)
        self.cli("portfolio", "run", "--live", "--watch", "0", expected=2)
        self.assertEqual(portfolio.catalog(self.home), [])
        with exclusive(self.home), patch("aidc.portfolio.time.sleep", side_effect=KeyboardInterrupt) as sleep:
            args = Namespace(operation="run", watch=15, live=True, limit=1)
            self.assertRaises(KeyboardInterrupt, portfolio.cli, self.home, args, None, None, None)
            sleep.assert_called_once_with(15)

    def test_failed_series_never_creates_a_fresh_attempt_budget(self):
        worker = Path(self.cfg["opencode"])
        worker.write_text("#!/usr/bin/python3\nimport sys\nif '--help' in sys.argv:\n"
                          "    print('--model --agent --format --standalone')\nelse:\n    sys.exit(1)\n")
        self.cli(*self.repeat, "--live")
        self.cli("portfolio", "run", "--live", expected=1)
        item, = portfolio.catalog(self.home, now=time.time()+86400)
        self.assertEqual((item["count"], item["state"]), (1, "FAILED"))
        self.assertEqual(len(list((self.home / "jobs").iterdir())), 1)

    def test_watch_releases_lock_and_rechecks_clock(self):
        self.cli(*self.repeat, "--at", "2099-01-01T00:00:00Z", "--live")
        def stop_after_pass(seconds):
            with exclusive(self.home):
                self.assertEqual(seconds, 10)
            raise KeyboardInterrupt
        with patch("aidc.portfolio.time.sleep", side_effect=stop_after_pass):
            args = Namespace(operation="run", watch=10, live=True, limit=1)
            self.assertRaises(KeyboardInterrupt, portfolio.cli, self.home, args, None, None, None)
        self.assertEqual(portfolio.catalog(self.home)[0]["count"], 0)
