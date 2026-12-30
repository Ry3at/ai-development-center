"""Forecasts are advisory. Exercise the math without a host or provider."""
import unittest

from aidc import forecast
from aidc.usage import Usage


class ForecastTests(unittest.TestCase):
    def test_usage_medians_match_exact_route_and_require_complete_totals(self):
        meta = dict(model="local/one", attempts=3, policy=dict(models={"review": "local/two"}),
                    spec=dict(tasks=[dict(role=r) for r in ("software", "software", "gate", "review")]))
        history = {("software", "local/one"): [Usage(1, n, 10, cost=.01) for n in (10, 20, 999)],
                   ("review", "local/one"): [Usage(1, 1000, 1000, cost=10)]}
        result = forecast.estimate(meta, history)
        self.assertEqual((result["calls"], result["ceiling"]), (3, 9))
        self.assertIsNone(result["tokens"])
        history["review", "local/two"] = [Usage(1, 1, 1, cost=0), Usage(1, 3, 1)]
        result = forecast.estimate(meta, history)
        self.assertEqual(result["tokens"], 63)
        self.assertIsNone(result["cost"])
        history["review", "local/two"].pop()
        self.assertAlmostEqual(forecast.estimate(meta, history)["cost"], .02)

    def test_daily_mission_and_job_budgets_are_separate(self):
        cfg = dict(job_token_limit=100, daily_token_limit=200, daily_cost_limit_usd=1)
        today = dict(tokens=75, reported_cost=.1, unknown_cost=1)
        limits = forecast.budgets(cfg, dict(token_limit=80, cost_limit_usd=.01), today, dict(tokens=100, cost=.02))
        self.assertEqual([x["status"] for x in limits], ["at_limit", "at_limit", "at_limit", "below", "unknown"])
        self.assertIsNone(limits[-1]["remaining"])
        self.assertEqual(limits[-2]["remaining"], 125)
        exhausted = forecast.budgets(cfg, {}, dict(today, tokens=210), dict(tokens=None, cost=None))
        self.assertEqual(exhausted[1]["status"], "exhausted")

    def test_team_priority_and_safe_suggestions(self):
        def task(name, deps=()):
            return dict(id=name, role="software", files=[name], prompt="Work", checks=[["check"]], depends_on=list(deps))
        spec = dict(title="Forecast", tasks=[task("a"), task("b"), task("c"), task("d", ["c"])], checks=[["check"]])
        self.assertEqual(forecast.schedule(spec, False, 2), [["a", "b"], ["c"], ["d"]])
        self.assertEqual(forecast.schedule(spec, True, 2), [["c", "a"], ["b", "d"]])
        self.assertEqual(forecast.schedule(spec, True, 2, [dict(task="a", needs="d")]),
                         [["c", "b"], ["d"], ["a"]])
        self.assertEqual(spec["tasks"][0]["depends_on"], [])
