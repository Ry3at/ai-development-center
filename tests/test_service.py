"""Offline manager and sandbox contracts. No host service or namespace required."""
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

from aidc import config, service, workspace
from aidc.__main__ import arguments
from aidc.demo import sample
from aidc.engine import Supervisor
from aidc.limits import constrained, missing_limits, GIB
from aidc.store import Run, exclusive


class Limits(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.member = self.root / "membership"
        self.member.write_text("0::/user.slice/job.scope\n")
        self.job = self.root / "user.slice/job.scope"
        self.job.mkdir(parents=True)
        self.host = dict(cpu=8, ram=16, available=8, disk=50)

    def effective(self):
        return constrained(self.host, self.member, self.root)

    def test_parent_and_leaf_ceilings(self):
        (self.job / "memory.max").write_text(str(12 * GIB))
        (self.job / "memory.current").write_text(str(2 * GIB))
        (self.job / "cpu.max").write_text("450000 100000")
        (self.job.parent / "memory.max").write_text(str(14 * GIB))
        (self.job.parent / "memory.current").write_text(str(11 * GIB))
        (self.job.parent / "cpu.max").write_text("200000 100000")
        values = self.effective()
        self.assertEqual((values["cpu"], values["ram"], values["available"]), (2, 12, 3))
        self.assertEqual(config.capacity(values), 1)
        self.assertEqual(self.host["ram"], 16)

    def test_task_pressure_and_unlimited_cpu(self):
        (self.job / "cpu.max").write_text("max 100000")
        (self.job / "pids.max").write_text("512")
        (self.job / "pids.current").write_text("385")
        self.assertEqual(self.effective()["tasks_free"], 127)
        self.assertEqual(config.capacity(self.effective()), 1)
        (self.job / "pids.current").write_text("384")
        self.assertEqual(config.capacity(self.effective()), 2)

    def test_no_delegation_or_malformed_files(self):
        (self.job / "cpu.max").write_text("4 0")
        (self.job / "memory.max").write_text("max")
        self.assertEqual(self.effective(), self.host)
        self.member.write_text("0::/../../outside\n")
        self.assertEqual(self.effective(), self.host)
        self.member.unlink()
        self.assertEqual(self.effective(), self.host)

    def test_managed_ceilings_require_evidence_for_all_controllers(self):
        policy = config.service_limits({})
        self.assertEqual(len(missing_limits(policy, self.member, self.root)), 3)
        (self.job / "memory.max").write_text(str(12 * GIB))
        (self.job / "cpu.max").write_text("400000 100000")
        (self.job.parent / "pids.max").write_text("256")
        self.assertEqual(missing_limits(policy, self.member, self.root), [])
        (self.job / "cpu.max").write_text("400001 100000")
        self.assertEqual(missing_limits(policy, self.member, self.root), ["CPUQuota"])

    def test_existing_profile_and_override_validation(self):
        cfg = config.load_config(self.root)
        self.assertNotIn("service_limits", cfg)
        self.assertIn("CPUQuota=400%", service.properties(cfg))
        profile = self.root / "config.json"
        for value in (None, {"tasks": True}, {"cpu_percent": 0}, {"memory_mib": -1}, {"extra": 1}):
            profile.write_text(json.dumps({**cfg, "service_limits": value}))
            with self.assertRaises(config.Problem):
                config.load_config(self.root)
        profile.write_text(json.dumps({**cfg, "service_limits": {"memory_mib": 4096}}))
        self.assertIn("MemoryMax=4096M", service.properties(config.load_config(self.root)))


class ManagedJobs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="aidc manager ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.home = self.folder / "state"
        self.home.mkdir()
        self.bin = self.folder / "bin"
        self.bin.mkdir()
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
                        OPENROUTER_API_KEY="dummy-private-value")
        self.tool("systemctl", "import sys; sys.exit(0)")

    def tool(self, name, script):
        path = self.bin / name
        path.write_text("#!" + sys.executable + "\n" + script + "\n")
        path.chmod(0o700)

    def cli(self, *argv, expected=0):
        p = subprocess.run([sys.executable, "-m", "aidc", "--home", str(self.home), *argv],
                           capture_output=True, text=True, timeout=20, env=self.env)
        self.assertEqual(p.returncode, expected, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def test_service_args_do_not_forward_secrets(self):
        with patch.object(service, "check_manager"), patch.dict(os.environ, self.env):
            args = arguments(["run", "repo $HOME", "tasks.json", "--live", "--service", "--isolate-checks"])
            argv, name = service.command(args, self.home)
            self.assertNotIn("OPENROUTER_API_KEY", service.manager_env())
        self.assertNotIn("dummy-private-value", repr(argv))
        self.assertIn("--user", argv)
        self.assertIn("--property=TasksMax=512", argv)
        self.assertIn("--property=Restart=no", argv)
        self.assertIn("--expand-environment=no", argv)
        self.assertIn("--unit=" + name, argv)
        self.assertIn(str(Path("repo $HOME").resolve()), argv)
        self.assertIn("--isolate-checks", argv)
        self.assertEqual(argv.count("--live"), 1)
        self.assertEqual(argv.count("--service"), 1)

    def test_unavailable_manager_and_invalid_options(self):
        self.tool("systemctl", "raise SystemExit(1)")
        self.tool("systemd-run", "raise SystemExit(99)")
        self.assertIn("Cannot reach", self.cli("demo", "--service", expected=2))
        self.assertIn("--live", self.cli("smoke", "--service", expected=2))
        self.cli("demo", "--background", "--service", expected=2)
        self.assertFalse((self.home / "jobs").exists())

    def test_no_false_ack_on_launcher_error(self):
        self.tool("systemd-run", "print('unit rejected'); raise SystemExit(1)")
        out = self.cli("demo", "--service", expected=1)
        self.assertIn("unit rejected", out)
        self.assertNotIn("supervisor ready", out)

    def test_manager_handshake_and_job_completion(self):
        # Manager double holds the pipe until the worker exits. The worker must
        # report admission while the runner is still alive and still owns it.
        self.tool("systemd-run", """import subprocess, sys, os
assert 'OPENROUTER_API_KEY' not in os.environ
args = sys.argv[sys.argv.index('--')+1:]
assert args[1:3] == ['-m','aidc.background']
bootstrap = 'from aidc import service; service.missing_limits=lambda policy: []; from aidc.__main__ import entry; entry(worker=True)'
raise SystemExit(subprocess.run([args[0], '-c', bootstrap, *args[3:]]).returncode)
""")
        out = self.cli("demo", "--service")
        self.assertIn("User service aidc-", out)
        key = re.search(r"^Job (\S+)$", out, re.M)[1]
        run = Run(self.home / "jobs" / key, quiet=True)
        self.addCleanup(run.close)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if run.state() == "PASSED":
                try:
                    with exclusive(self.home):
                        break
                except config.Problem:
                    pass
            time.sleep(.05)
        else:
            self.fail(f"Service job stopped at {run.state()}")
        self.assertTrue(run.meta()["require_service"])
        self.assertTrue((run.path / "result.patch").is_file())
        self.assertIn("JOB PASSED", (run.path / "supervisor.log").read_text())

    def test_missing_controllers_reject_service_before_creating_job(self):
        with patch.object(service, "missing_limits", return_value=["MemoryMax"]):
            with self.assertRaisesRegex(config.Problem, "MemoryMax"):
                service.verify(config.load_config(self.home))

    def test_cannot_drop_managed_mode_on_resume(self):
        run = Run.create(self.home, dict(spec={"tasks": [{"id": "test"}]}, mode="demo",
                         require_service=True), quiet=True)
        self.addCleanup(run.close)
        run.job("INTERRUPTED")
        self.assertIn("--service", self.cli("resume", run.path.name, expected=2))
        self.assertEqual(run.state(), "INTERRUPTED")
        self.assertEqual(run.rows()["test"]["tries"], 0)

    def test_bubblewrap_failure_prevents_dispatch(self):
        self.tool("bwrap", "raise SystemExit(1)")
        self.assertIn("No host fallback", self.cli("demo", "--isolate-checks", expected=2))
        self.assertFalse((self.home / "jobs").exists())
        self.assertFalse((self.home / "samples").exists())

    def test_isolation_policy_survives_resume(self):
        source, spec = sample(self.home, True)
        run = Run.create(self.home, dict(spec=spec, mode="demo", isolate_checks=True, attempts=2,
                         base=workspace.revision(source), source=str(source)), quiet=True)
        self.addCleanup(run.close)
        run.job("INTERRUPTED")
        with self.assertRaises(config.Problem):
            Supervisor(run, config.load_config(self.home))
        self.tool("bwrap", "raise SystemExit(1)")
        self.assertIn("No host fallback", self.cli("resume", run.path.name, expected=2))
        self.assertEqual(run.state(), "INTERRUPTED")
        self.assertEqual(run.rows()["addition"]["tries"], 0)

    def test_isolated_checks_cover_attempts_and_integration(self):
        # Observe argument vectors only. This double does not create namespaces.
        self.tool("bwrap", """from pathlib import Path
import os, sys
args = sys.argv[1:]
assert '--unshare-net' in args and '--clearenv' in args
assert 'OPENROUTER_API_KEY' not in os.environ
assert args[args.index('--bind')+1] == os.getcwd()
assert args[args.index('--bind')+2] == '/work'
assert '--share-net' not in args
cmd = args[args.index('--')+1:]
if '-c' in cmd:
    Path('probe').write_text('ok')
else:
    with Path(__file__).with_name('checks').open('a') as f:
        f.write(' '.join(cmd)+'\\n')
    os.execvp(cmd[0], cmd)
""")
        out = self.cli("demo", "--isolate-checks")
        self.assertIn("JOB PASSED", out)
        checks = (self.bin / "checks").read_text().splitlines()
        self.assertEqual(len(checks), 5)
        self.assertIn("discover", checks[-1])
        self.assertEqual(sum("test_multiply" in line for line in checks), 2)

    def test_git_does_not_inherit_provider_environment(self):
        with patch.dict(os.environ, self.env), patch("subprocess.run") as run:
            run.return_value.returncode = 0
            workspace.git(self.home, "status")
            self.assertNotIn("OPENROUTER_API_KEY", run.call_args.kwargs["env"])
