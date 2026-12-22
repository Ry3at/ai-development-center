import asyncio
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from aidc import config
from aidc.config import Problem
from aidc.demo import sample
from aidc.process import Capture, execute, scrub
from aidc.spec import validate, ancestors
from aidc.store import exclusive
from aidc import workspace as ws


class Local(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="aidc test ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def test_resource_limits(self):
        r = dict(cpu=8, ram=16, available=6, disk=20)
        self.assertEqual(config.capacity(r), 2)
        for key, value in dict(cpu=2, ram=8, available=3, disk=3).items():
            self.assertEqual(config.capacity({**r, key: value}), 1)

    def test_init_preserves_custom_settings(self):
        with contextlib.redirect_stdout(io.StringIO()):
            cfg = config.load_config(self.home, True)
            cfg["workers"] = 1
            cfg["model"] = "mock/custom"
            f = self.home / "config.json"
            f.write_text(json.dumps(cfg))
            self.assertEqual(config.load_config(self.home, True), cfg)
            f.write_text(json.dumps({**cfg, "attempts": True}))
            with self.assertRaises(Problem):
                config.load_config(self.home)

    def test_reject_incompatible_opencode(self):
        cfg = config.load_config(self.home)
        cfg["opencode"] = "/bin/echo"
        with self.assertRaisesRegex(Problem, "Incompatible"):
            config.live_executable(cfg, self.home)

    def test_lock(self):
        with exclusive(self.home), self.assertRaises(Problem), exclusive(self.home):
            pass

    def test_graph(self):
        _, spec = sample(self.home)
        spec["tasks"].reverse()
        tasks = validate(spec)
        self.assertEqual(ancestors(tasks, "total"), ["multiplication", "addition"])
        for update in (dict(id="addition"), dict(depends_on=["total"]), dict(depends_on=["missing"]),
                       dict(files=["./a"]), dict(files=[".git/config"]), dict(files=[".env"]),
                       dict(files=["a/../b"]), dict(files=["/a"]), dict(files=["add.py"]),
                       dict(checks=[]), dict(checks=["echo yes"]), dict(files=[False])):
            bad = {**spec, "tasks": [{**spec["tasks"][0], **update}, *spec["tasks"][1:]]}
            with self.subTest(update=update), self.assertRaises(Problem):
                validate(bad)

    def test_dirty_source(self):
        repo, _ = sample(self.home)
        (repo / "notes").write_text("pending")
        with self.assertRaisesRegex(Problem, "Commit"):
            ws.revision(repo)

    def test_candidate_scope_and_git_history(self):
        repo, _ = sample(self.home)
        base = ws.revision(repo)
        snapshot = ws.snapshot(self.home, repo, base)
        with ws.tree(snapshot, base) as path:
            sha = ws.baseline(path)
            (path / "add.py").write_text("x=1")
            with self.assertRaises(ws.ScopeViolation):
                ws.candidate(path, sha, ["multiply.py"])
            ws.git(path, "commit", "-qm", "unexpected")
            with self.assertRaises(ws.ScopeViolation):
                ws.candidate(path, sha, ["add.py"])
        with ws.tree(snapshot, base) as path:
            (path / "add.py").unlink()
            (path / "add.py").symlink_to("total.py")
            with self.assertRaises(ws.ScopeViolation):
                ws.candidate(path, sha, ["add.py"])
        self.assertEqual(ws.revision(repo), base)

    def test_assistant_artifact_not_native_tool_result(self):
        c = Capture(True)
        c.line(json.dumps({"type": "tool_use", "part": {"text": "<tool_call>"}}), False)
        self.assertFalse(c.raw)
        for chunk in ("<tool_", "call>"):
            c.line(json.dumps({"type": "text", "part": {"text": chunk}}), False)
        self.assertTrue(c.raw)

    def test_partial_redaction(self):
        s = scrub("Bearer abc123\nOPENROUTER_API_KEY=veryprivate\nsk-or-v1-testsecret")
        for token in ("abc123", "veryprivate", "testsecret"):
            self.assertNotIn(token, s)


class Processes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    async def call(self, script, timeout=4, **kwargs):
        return await execute([sys.executable, "-c", script], self.home, timeout, **kwargs)

    async def test_deadline_even_when_chatty(self):
        out = await self.call('import time\nwhile True:\n print(\'{"type":"text"}\')\n time.sleep(.02)',
                              timeout=.4, agent=True, idle=.3)
        self.assertEqual(out.reason, "DEADLINE")
        self.assertTrue(out.events)

    async def test_silent_agent_and_children_are_stopped(self):
        code = ("import subprocess,sys,time\n"
                "subprocess.Popen([sys.executable,'-c',"
                "\"import time,signal;signal.signal(signal.SIGTERM,signal.SIG_IGN);"
                "time.sleep(1.2);open('orphan','w').close()\"])\n"
                "time.sleep(60)")
        out = await self.call(code, agent=True, idle=.4)
        self.assertEqual(out.reason, "IDLE_TIMEOUT")
        await asyncio.sleep(.8)
        self.assertFalse((self.home / "orphan").exists())

    async def test_agent_failures(self):
        for text, reason in (('{"type":"error","message":"429 too many requests"}', "RATE_LIMIT"),
                            ('{"type":"error","message":"invalid API key"}', "AUTH_OR_PERMISSION"),
                            ("Done", "NO_EVENTS"), ("<tool_call>", "RAW_TOOL_TEXT")):
            with self.subTest(reason=reason):
                out = await self.call(f"print({text!r})", agent=True)
                self.assertEqual(out.reason, reason)
        out = await self.call('print(\'{"type":"text"}\'); raise SystemExit(4)', agent=True)
        self.assertEqual((out.code, out.reason), (4, "EXIT_ERROR"))

    async def test_no_secret_env_in_checks_and_limited_logs(self):
        with patch.dict(os.environ, OPENROUTER_API_KEY="secretSample"):
            out = await self.call("import os; print('A'*1000000); print(os.getenv('OPENROUTER_API_KEY'))")
        self.assertFalse(out.reason)
        self.assertLessEqual(len(out.tail), 4000)
        self.assertIn("None", out.tail)
        self.assertNotIn("secretSample", out.tail)

    async def test_missing_check(self):
        out = await execute(["this-command-does-not-exist-aidc"], self.home, 1)
        self.assertEqual(out.reason, "LAUNCH_ERROR")
