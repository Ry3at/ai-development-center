"""Runtime checks and provider limits. The suite never contacts a provider."""
from datetime import datetime, timezone
from email.utils import format_datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from aidc import config, diagnostics, quota
from aidc.process import Capture
from aidc.store import Run


class DiagnosticsTests(unittest.TestCase):
    def test_runtime_independent_failures(self):
        with patch.dict(os.environ, {}, clear=True), \
             patch.object(diagnostics, "_writable", return_value=False), \
             patch("socket.socket", side_effect=PermissionError), \
             patch("subprocess.run", side_effect=subprocess.TimeoutExpired("DNS", 5)):
            results = list(diagnostics.runtime_checks(config.MODEL))
        self.assertEqual(len(results), 6)
        self.assertTrue(all(ok is False for _, ok, _ in results))

    def test_proxy_skips_direct_dns(self):
        with patch.dict(os.environ, HTTPS_PROXY="http://user:fakepassword@localhost"), \
             patch.object(diagnostics, "_writable", return_value=True), \
             patch("socket.socket"), patch("subprocess.run") as lookup:
            results = list(diagnostics.runtime_checks(config.MODEL))
            lookup.assert_not_called()
        self.assertIsNone(results[-1][1])
        self.assertNotIn("fakepassword", repr(results))

    def test_only_openrouter_uses_dns(self):
        with patch.dict(os.environ, {}, clear=True), patch("socket.socket"), \
             patch.object(diagnostics, "_writable", return_value=True), \
             patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)) as lookup:
            self.assertTrue(all(ok for _, ok, _ in diagnostics.runtime_checks("mock/test")))
            lookup.assert_not_called()
            self.assertTrue(all(ok for _, ok, _ in diagnostics.runtime_checks(config.MODEL)))
            lookup.assert_called_once()

    def test_installed_cli_error_shape_and_redaction(self):
        cases = [
            ("EROFS: read-only file system, open '/private/log'", True, "PROFILE_READ_ONLY"),
            ("Standalone server exited before reporting readiness", False, "STANDALONE_FAILED"),
            ("getaddrinfo EAI_AGAIN example.org", False, "NETWORK_UNAVAILABLE"),
            ("other", False, "PROVIDER_ERROR"),
        ]
        for message, stderr, expected in cases:
            with self.subTest(message=message):
                cap = Capture(True)
                cap.line(json.dumps({"type": "secret-event-key"}), False)
                cap.line(message if stderr else json.dumps({
                    "type": "error", "timestamp": 403, "sessionID": "429",
                    "error": {"type": "unknown", "message": message,
                              "headers": {"private": "invalid API key"}}
                }), stderr)
                outcome = cap.result(1, "", time.monotonic())
                self.assertEqual(outcome.reason, expected)
                self.assertNotIn("private", outcome.tail)
                self.assertNotIn("secret", outcome.tail)
                self.assertEqual(json.loads(outcome.tail)["other"], 1)

    def test_heartbeat_does_not_count_as_first_activity(self):
        cap = Capture(True)
        cap.line('{"type":"heartbeat"}', False)
        result = cap.result(0, "", time.monotonic())
        self.assertIsNone(result.first_activity_seconds)
        self.assertEqual(result.reason, "NO_EVENTS")
        with patch("time.monotonic", side_effect=[11.5, 12.5, 13]):
            cap.line('{"type":"tool_use"}', False)
            cap.line('{"type":"step_finish"}', False)
            result = cap.result(0, "", 10)
        self.assertEqual(result.first_activity_seconds, 1.5)
        self.assertEqual(result.elapsed, 3)

    def test_event_summary_filters_unknown_fields_and_handles_old_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "agent.json"
            self.assertEqual(diagnostics.event_summary(path), "")
            path.write_text("invalid")
            self.assertEqual(diagnostics.event_summary(path), "")
            path.write_text(json.dumps({"tail": json.dumps({"text": 2, "private-key": 1,
                                                          "error": "secret"})}))
            self.assertEqual(diagnostics.event_summary(path), "text=2")

    def test_successful_output_does_not_trigger_limits(self):
        cap = Capture(True)
        cap.line(json.dumps({"type": "text", "part": {"text": "429 rate limited"}}), False)
        cap.line("Test fixture EROFS", True)
        outcome = cap.result(0, "", time.monotonic())
        self.assertEqual(outcome.reason, "")
        self.assertEqual(outcome.retry_at, 0)


class CooldownTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="aidc cooldown ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def cli(self, *args, expected=0):
        proc = subprocess.run([sys.executable, "-m", "aidc", "--home", str(self.home), *args],
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return proc.stdout + proc.stderr

    def test_header_variants(self):
        now = 1800000000
        stamp = format_datetime(datetime.fromtimestamp(now + 20, timezone.utc), usegmt=True)
        for value, expected in [(12, now+12), (" 10 ", now+10), (stamp, now+20), ("-2", 0),
                                (True, 0), (None, 0), ("bad", 0), ([], 0), (0, 0)]:
            with self.subTest(value=value):
                self.assertEqual(quota.retry_deadline({"rEtRy-AfTeR": value}, now), expected)
        self.assertEqual(quota.retry_deadline({"Retry-After": stamp}, now+21), 0)

    def test_multiple_limits_never_shorten_wait(self):
        now = 1800000000
        with patch("time.time", return_value=now):
            quota.remember(self.home, "one/model", now+20)
            quota.remember(self.home, "one/other", now+5)
            quota.admit(self.home, "two/model")
        with patch("time.time", return_value=now+10), self.assertRaises(config.Problem):
            quota.admit(self.home, "one/model")
        with patch("time.time", return_value=now+20):
            quota.admit(self.home, "one/model")

    def test_429_without_header_does_not_invent_delay(self):
        cap = Capture(True)
        cap.line(json.dumps({"type": "error", "error": {"statusCode": 429}}), False)
        result = cap.result(1, "", time.monotonic())
        self.assertEqual((result.reason, result.retry_at), ("RATE_LIMIT", 0))

    def test_live_resume_checks_pinned_provider_before_launch(self):
        run = Run.create(self.home, dict(spec={"tasks": [{"id": "test"}]}, mode="run",
                         model="original/route", attempts=2), quiet=True)
        self.addCleanup(run.close)
        run.job("INTERRUPTED")
        cfg = dict(config.load_config(self.home), model="new/route", opencode="/not-used")
        (self.home / "config.json").write_text(json.dumps(cfg))
        quota.remember(self.home, "original/route", time.time() + 120)
        output = self.cli("resume", run.path.name, "--live", expected=2)
        self.assertIn("original rate limit active", output)
        self.assertEqual(run.state(), "INTERRUPTED")
        self.assertEqual(run.rows()["test"]["tries"], 0)

    def test_cooldown_survives_cli_restart_and_allows_offline_demo(self):
        fake = self.home / "fake cli"
        fake.write_text("""#!/usr/bin/env python3
import sys,json
from pathlib import Path
if '--help' in sys.argv:
    print('--model --agent --format --standalone')
    sys.exit(0)
with Path(__file__).with_name('calls').open('a') as f:
    f.write('x')
print(json.dumps({'type':'error','error':{'name':'APIError','data':{
    'statusCode':429,'responseHeaders':{'Retry-After':'120','sensitive':'do-not-persist'}}}}))
""")
        fake.chmod(0o700)
        cfg = dict(config.load_config(self.home), model="mock/test", opencode=str(fake))
        (self.home / "config.json").write_text(json.dumps(cfg))
        output = self.cli("smoke", "--live", expected=1)
        self.assertIn("RATE_LIMIT", output)
        self.assertIn("mock rate limit active until", output)
        self.assertNotIn("do-not-persist", output)
        first = next((self.home / "jobs").iterdir())
        events = self.cli("status", first.name, "--events")
        self.assertIn("first activity", events)
        self.assertIn("error=1", events)
        self.assertNotIn("do-not-persist", events)
        self.assertIn("provider quota", (first / "report.html").read_text())
        self.assertNotIn("do-not-persist", (first / "addition/1/agent.json").read_text())
        self.assertNotIn("do-not-persist", (self.home / "cooldowns.json").read_text())
        self.assertIn("rate limit active", self.cli("doctor", expected=2))
        self.assertIn("rate limit active", self.cli("smoke", "--live", "--background", expected=2))
        self.assertEqual(list((self.home / "jobs").iterdir()), [first])
        self.assertIn("JOB PASSED", self.cli("demo"))
        self.assertEqual((self.home / "calls").read_text(), "x")
