"""Public CLI integration tests. No network traffic or real provider credentials."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from aidc import config
from aidc.__main__ import default_home
from aidc.demo import sample
from aidc.store import Run, exclusive
from aidc.workspace import revision


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="aidc state ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "state"
        self.home.mkdir()

    def cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-m", "aidc", "--home", str(self.home), *args],
                                text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def wait_for(self, run, state):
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

    def launch(self, *args):
        output = self.cli(*args, "--background")
        key = re.search(r"^Job (\S+)$", output, re.M)[1]
        run = Run(self.home / "jobs" / key, quiet=True)
        self.addCleanup(run.close)
        return run

    def test_profile_precedence(self):
        project = self.home.parent / "project"
        local = project / ".aidc/aidc"
        local.mkdir(parents=True)
        (local / "config.json").write_text("{}")
        with patch("aidc.__main__.__file__", str(project / "aidc/__main__.py")), \
             patch.object(Path, "home", return_value=self.home), \
             patch.dict(os.environ, XDG_STATE_HOME=""):
            self.assertEqual(default_home(), local)
            user = self.home / ".local/state/aidc"
            user.mkdir(parents=True)
            self.assertEqual(default_home(), user)
            os.environ["XDG_STATE_HOME"] = str(project / "other")
            self.assertEqual(default_home(), project / "other/aidc")

    def test_detach_then_complete(self):
        run = self.launch("demo")
        self.wait_for(run, "PASSED")
        log = run.path / "supervisor.log"
        self.assertIn("JOB PASSED", log.read_text())
        self.assertEqual(log.stat().st_mode & 0o077, 0)
        self.assertTrue((run.path / "report.html").is_file())
        self.assertTrue((run.path / "result.patch").is_file())
        self.assertIn("No active", self.cli("stop", run.path.name, expected=2))
        self.assertIn("already finished", self.cli("resume", run.path.name, "--background", expected=2))

    def test_lock_and_live_consent(self):
        with exclusive(self.home):
            self.assertIn("Another job", self.cli("demo", "--background", expected=2))
            self.assertIn("Another job", self.cli("reconcile", expected=2))
        self.assertIn("--live", self.cli("smoke", "--background", expected=2))
        self.assertFalse((self.home / "jobs").exists())

    def test_stop_cleanup_and_resume(self):
        # The first fake worker waits until cancelled. The second completes.
        repo, spec = sample(self.home.parent, True)
        manifest = self.home / "job.json"
        manifest.write_text(json.dumps(spec))
        marker = self.home / "attempt-started"
        exe = self.home / "mock CLI"
        exe.write_text(f"""#!/usr/bin/env python3
from pathlib import Path
import sys, time
if '--help' in sys.argv:
    print('--standalone --agent --format --model')
    sys.exit(0)
print('{{"type":"step_start"}}', flush=True)
marker = Path({str(marker)!r})
if not marker.exists():
    marker.touch()
    time.sleep(20)
Path('add.py').write_text('def add(a,b): return a+b')
""")
        exe.chmod(0o700)
        cfg = dict(config.load_config(self.home), opencode=str(exe), model="mock/test")
        (self.home / "config.json").write_text(json.dumps(cfg))
        run = self.launch("run", str(repo), str(manifest), "--live")
        key = run.path.name
        deadline = time.monotonic() + 8
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(.05)
        self.assertTrue(marker.exists())
        self.assertIn("RUNNING", self.cli("status", key))
        self.assertIn("STOP_REQUESTED", self.cli("stop", key))
        self.wait_for(run, "INTERRUPTED")
        self.assertFalse((run.path / "result.patch").exists())
        self.assertFalse(list(run.path.glob("scratch-*")))
        self.assertIn("--live", self.cli("resume", key, "--background", expected=2))
        self.launch("resume", key, "--live")
        self.wait_for(run, "PASSED")
        self.assertEqual(run.rows()["addition"]["tries"], 2)

    def test_reconcile_legacy_and_resume(self):
        repo, spec = sample(self.home.parent, True)
        run = Run.create(self.home, dict(spec=spec, mode="demo", source=str(repo),
                         base=revision(repo), attempts=2, model="mock/local"), quiet=True)
        self.addCleanup(run.close)
        run.job("RUNNING")
        run.start("addition")
        self.assertIn("interrupted 1", self.cli("reconcile"))
        self.assertIn("interrupted 0", self.cli("reconcile"))
        self.assertEqual(run.state(), "INTERRUPTED")
        self.assertEqual(run.rows()["addition"]["tries"], 1)
        self.assertIn("PASSED", self.cli("resume", run.path.name))
        self.assertEqual(run.rows()["addition"]["tries"], 2)

    def test_ubuntu_rune_fallback_and_isolated_probe(self):
        desktop = self.home / "opencode"
        desktop.write_text("#!/bin/sh\necho 'Rune tooling flag usage'\n")
        cli = self.home / "bundled"
        cli.write_text("#!/bin/sh\nset -e\ntest -z \"$OPENROUTER_API_KEY\"\n"
                       "test \"$HOME\" = \"$PWD\"\necho '--model --standalone --agent --format'\n")
        for path in (desktop, cli):
            path.chmod(0o700)
        with patch.dict(os.environ, PATH=str(self.home), OPENROUTER_API_KEY="dummy"), \
             patch.object(config, "BUNDLED_CLI", str(cli)):
            cfg = config.load_config(self.home)
            self.assertEqual(config.live_executable(cfg, self.home), str(cli))
            self.assertFalse(list(self.home.glob("probe-*")))
            cfg["opencode"] = str(desktop)
            with self.assertRaises(config.Problem):
                config.live_executable(cfg, self.home)
