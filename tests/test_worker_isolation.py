"""Use synthetic OpenCode storage only. No provider request or real profile required."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from aidc import config, isolation
from aidc.dashboard import record
from aidc.demo import sample


class WorkerIsolation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="aidc private ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "state"
        self.cfg = self.home / "config.json"
        self.exe = self.root / "fixture"
        self.exe.write_text("""#!/usr/bin/python3
import json, os, sys
from pathlib import Path
if '--help' in sys.argv:
    print('--model --agent --format --standalone')
    sys.exit(0)
assert os.getcwd() == '/project/work'
assert os.environ['HOME'] == '/home/worker'
assert 'OPENROUTER_API_KEY' not in os.environ and 'OPENCODE_CONFIG' not in os.environ
assert not Path(OUTSIDE).exists()
agent = sys.argv[-2]
assert Path('/project/.opencode/agents', agent+'.md').is_file()
auth = Path.home()/'.local/share/opencode/auth.json'
assert auth.read_text() == 'synthetic'
try:
    auth.open('a').close()
except OSError:
    pass
else:
    raise AssertionError('Writable profile')
if agent == 'aidc-planner':
    assert not list(Path.cwd().iterdir())
    reply = json.dumps([dict(id='addition', files=['add.py'], depends_on=[], prompt='Add inputs')])
elif agent == 'aidc-software':
    Path('add.py').write_text('def add(a,b): return a+b')
    reply = 'Done'
else:
    assert agent == 'aidc-review' and not list(Path.cwd().iterdir())
    reply = json.dumps(dict(verdict='approve', reason='Addition verified'))
print(json.dumps(dict(type='text', part=dict(text=reply))))
print(json.dumps(dict(type='step_finish', part=dict(tokens=dict(input=100, output=30), cost=0.01))))
""".replace("OUTSIDE", repr(str(self.cfg))))
        self.exe.chmod(0o700)
        self.settings = dict(config.load_config(self.home), opencode=str(self.exe), model="test/local",
                             isolate_workers=True, daily_token_limit=260)
        self.cfg.write_text(json.dumps(self.settings))
        self.auth = self.root / "data/opencode/auth.json"
        self.auth.parent.mkdir(parents=True)
        self.auth.write_text("synthetic")
        self.env = dict(PATH="/usr/bin:/bin", HOME=str(self.root), XDG_DATA_HOME=str(self.root / "data"),
                        OPENROUTER_API_KEY="dummy", OPENCODE_CONFIG="dummy")

    def cli(self, *args, expected=0):
        proc = subprocess.run([sys.executable, "-m", "aidc", "--home", self.home, *args],
                              env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return proc.stdout + proc.stderr

    def test_isolation_policy_and_mounts(self):
        for bad in [None, "true", 1, []]:
            self.cfg.write_text(json.dumps(dict(self.settings, isolate_workers=bad)))
            self.assertRaises(config.Problem, config.load_config, self.home)
        with patch.dict(os.environ, self.env, clear=True), patch("shutil.which", return_value="/usr/bin/bwrap"):
            command = isolation.worker_command(self.home, [str(self.exe), "run"])
            self.assertIn("--clearenv", command)
            self.assertIn("--share-net", command)
            self.assertNotIn("dummy", " ".join(command))
            self.assertEqual(command[command.index(str(self.auth))-1], "--ro-bind")
            self.assertNotIn(str(self.root), command)
            offline = isolation.worker_command(self.home, [str(self.exe), "run"], offline=True)
            self.assertNotIn(str(self.auth), offline)
            self.assertIn("--unshare-net", offline)
            self.auth.unlink()
            self.auth.symlink_to(self.cfg)
            self.assertRaises(config.Problem, isolation.worker_command, self.home, [str(self.exe), "run"])

    def test_unavailable_namespace_keeps_job_queued(self):
        fake = self.root / "bwrap"
        fake.write_text("#!/bin/sh\nexit 1\n")
        fake.chmod(0o700)
        self.env["PATH"] = str(self.root) + ":" + self.env["PATH"]
        key = self.cli("smoke", "--live", "--enqueue").split()[1]
        self.assertIn("No host fallback", self.cli("dispatch", key, "--live", expected=2))
        with record(self.home, key) as run:
            self.assertEqual(run.state(), "QUEUED")
            self.assertEqual(run.rows()["addition"]["tries"], 0)

    def test_real_namespaces_plan_edit_gate_and_resume_review(self):
        try:
            isolation.probe_worker(self.home)
        except config.Problem as exc:
            self.skipTest(str(exc))
        repo, spec = sample(self.root, True)
        brief = self.root / "brief"
        brief.write_text(json.dumps(dict(title="Math", goal="Implement add", targets={"add.py":spec["checks"]},
                                         checks=spec["checks"])))
        self.cli("mission", "create", "math", repo, brief, "--live", "--isolate-checks")
        key = self.cli("mission", "approve", "math", "1", "--live").split()[-1]
        self.assertIn("Daily token limit", self.cli("dispatch", key, "--live", expected=2))
        with record(self.home, key) as run:
            self.assertTrue(run.isolated_workers())
            self.assertEqual(run.state(), "INTERRUPTED")
            self.assertEqual(run.rows()["mission-check"]["state"], "PASSED")
        self.cfg.write_text(json.dumps(dict(self.settings, isolate_workers=False, daily_token_limit=500)))
        self.assertIn("JOB PASSED", self.cli("resume", key, "--live"))
        with record(self.home, key) as run:
            self.assertEqual(run.rows()["addition"]["tries"], 1)
            self.assertIn("return a+b", (run.path / "result.patch").read_text())
        self.assertEqual(self.auth.read_text(), "synthetic")
        self.assertNotIn("return a+b", (repo / "add.py").read_text())
