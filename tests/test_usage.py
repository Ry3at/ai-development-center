from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from aidc import config, dashboard
from aidc.demo import sample
from aidc.process import Capture
from aidc.store import Run
from aidc.usage import Usage, show


class Metering(unittest.TestCase):
    def test_only_numeric_step_metrics(self):
        cap = Capture(True)
        part = dict(tokens=dict(input=4, output=7, cache=dict(read=8, write=2), reasoning=3),
                    cost=0.03, text="PRIVATE")
        for kind in ("text", "step_start", "step_finish", "step_finish"):
            cap.line(json.dumps(dict(type=kind, part=part)), False)
        self.assertEqual(cap.usage, Usage(2, 8, 14, 6, 16, 4, .06))
        self.assertNotIn("PRIVATE", cap.usage.summary())
        for n in (False, None, "4", -1, 10**20, 1.5):
            cap.usage.observe(dict(tokens=dict(input=n, output=2)))
        self.assertEqual(cap.usage.steps, 2)
        cap.usage.observe(dict(tokens=dict(input=1, output=2), cost=float("inf")))
        self.assertIsNone(cap.usage.cost)

    def test_persistent_snapshots_across_attempts(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            _, spec = sample(home, True)
            run = Run.create(home, dict(spec=spec, mode="run", base="abc", model="test/model"), quiet=True)
            self.assertEqual(run.metering(), {})
            for n in (1, 2):
                run.start("addition")
                for count in (1, 2):
                    run.progress("addition", n, count, 0, Usage(count, 7*count, 2, cost=0))
                run.task("addition", "RETRY")
            run.close()
            with dashboard.record(home, run.path.name) as reopened:
                data = dashboard.details(reopened)
                self.assertEqual(data["usage"]["input"], 28)
                self.assertEqual(data["usage"]["cost"], 0)
                self.assertEqual(data["attempts"][1]["usage"]["output"], 2)

    def test_limit_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            cfg = config.load_config(home)
            for value in (0, True, 1.2, 10**14):
                (home/"config.json").write_text(json.dumps(dict(cfg, job_token_limit=value)))
                with self.assertRaises(config.Problem):
                    config.load_config(home)

    def test_usage_distinguishes_unmetered_history_and_excludes_demo(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            _, spec = sample(home, True)
            for mode in ("demo", "run", "smoke"):
                run = Run.create(home, dict(spec=spec, mode=mode, model="test/model"), quiet=True)
                run.start("addition")
                if mode != "smoke":
                    run.progress("addition", 1, 1, 0, Usage(1, 12, 4))
                run.close()
            output = io.StringIO()
            with redirect_stdout(output):
                show(home)
            self.assertIn("worker · 1/2", output.getvalue())
            self.assertIn("12 input", output.getvalue())
            self.assertIn("cost unavailable", output.getvalue())

    def test_daily_meters_utc_boundary_unknown_cost_and_recovery(self):
        from aidc.usage import daily, admit, DailyStop
        import time

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            _, spec = sample(home, True)
            run = Run.create(home, dict(spec=spec, mode="run", model="test/model"), quiet=True)
            self.addCleanup(run.close)
            run.start("addition", "debug")
            run.progress("addition", 1, 1, 0, Usage(1, 12, 4))
            self.assertRaises(DailyStop, admit, home, dict(daily_token_limit=100))
            run.task("addition", "PASSED", "verified")
            admit(home, dict(daily_token_limit=17))
            self.assertRaises(DailyStop, admit, home, dict(daily_cost_limit_usd=1))
            self.assertRaises(DailyStop, admit, home, dict(daily_token_limit=16))
            run.start("addition", "gate")
            run.task("addition", "PASSED", "verified")
            today = daily(home, {})
            self.assertEqual(today["agents"], [dict(role="debug", model="test/model", calls=1, tokens=16)])
            self.assertEqual(today["unknown_cost"], 1)
            run.start("addition", "debug")
            run.progress("addition", 3, 1, 0, Usage(1, 1, 1, cost=.02))
            run.interrupt()
            self.assertRaises(DailyStop, admit, home, dict(daily_token_limit=100))
            self.assertEqual(daily(home, {}, time.time()+86400)["tokens"], 0)

    def test_daily_limits_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            cfg = config.load_config(home)
            for key, bad in [("daily_token_limit", [False, 1.1, 0, 10**13]),
                             ("daily_cost_limit_usd", [True, float("nan"), 0, -1, "1"])]:
                for value in bad:
                    (home/"config.json").write_text(json.dumps(dict(cfg, **{key:value})))
                    with self.assertRaises(config.Problem):
                        config.load_config(home)
