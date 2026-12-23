"""Only accept numeric metrics from OpenCode step_finish parts."""
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import re
import time

from .config import Problem


@dataclass
class Usage:
    steps: int = 0
    input: int = 0
    output: int = 0
    reasoning: int = 0
    cache_read: int = 0
    cache_write: int = 0
    cost: float | None = None

    def observe(self, part):
        if not isinstance(part, dict):
            return
        tokens = part.get("tokens")
        if not isinstance(tokens, dict):
            return

        def valid(n):
            return type(n) is int and 0 <= n <= 10**10

        if not all(valid(tokens.get(k)) for k in ("input", "output")):
            return
        cache = tokens.get("cache")
        cache = cache if isinstance(cache, dict) else {}
        for key, value in (("input", tokens["input"]), ("output", tokens["output"]),
                           ("reasoning", tokens.get("reasoning")),
                           ("cache_read", cache.get("read")), ("cache_write", cache.get("write"))):
            if valid(value):
                setattr(self, key, getattr(self, key) + value)
        cost = part.get("cost")
        if (self.steps == 0 or self.cost is not None) and type(cost) in (float, int) and 0 <= cost <= 10**6:
            self.cost = (self.cost or 0) + cost
        else:
            self.cost = None
        self.steps += 1

    def add(self, other):
        if not other.steps:
            return
        if not self.steps:
            self.cost = other.cost
        elif self.cost is None or other.cost is None:
            self.cost = None
        else:
            self.cost += other.cost
        for key in ("steps", "input", "output", "reasoning", "cache_read", "cache_write"):
            setattr(self, key, getattr(self, key) + getattr(other, key))

    def summary(self):
        cost = f"${self.cost:.6f}" if self.cost is not None else "unavailable"
        return (f"{self.steps} metered steps, {self.input} input, {self.output} output, "
                f"{self.reasoning} reasoning, cache {self.cache_read} read / {self.cache_write} write, "
                f"reported cost {cost}")


class DailyStop(Problem):
    """Pause live admission without spending another attempt."""


def invocations(home, since=0):
    """Use one latest snapshot per invocation. Keep local verification out of model totals."""
    from .dashboard import JOB, record
    from .routing import model_for

    for path in (home / "jobs").glob("*/run.db"):
        key = path.parent.name
        if not JOB.fullmatch(key):
            continue
        with record(home, key) as run:
            run.db.execute("BEGIN")
            meta = run.meta()
            if meta["mode"] == "demo":
                continue
            rows = run.db.execute("SELECT task,n,start,end,reason FROM attempts WHERE start>=?", (since,)).fetchall()
            if not rows:
                continue
            assigned = run.assignments()
            roles = {t["id"]: t.get("role", "build") for t in meta["spec"]["tasks"]}
            meters = run.metering()
            for task, n, start, end, reason in rows:
                role = assigned.get((task, n), roles[task])
                if role != "gate":
                    yield (model_for(meta, role), "worker" if role == "build" else role,
                           meters.get((task, n), Usage()), end is not None and reason != "interrupted", start)
    for path in (home / "plans").glob("*/usage.json"):
        if not re.fullmatch("[a-f0-9]{32}", path.parent.name) or path.parent.is_symlink() or path.is_symlink():
            continue
        data = json.loads(path.read_text())
        start = data.get("started", path.stat().st_mtime)
        if start >= since:
            yield data["model"], "planner", Usage(**data["usage"]), data.get("complete", True), start


def daily(home, cfg, now=None):
    """UTC start day. Unfinished and interrupted calls cannot prove final usage."""
    now = time.time() if now is None else now
    midnight = int(now // 86400) * 86400
    tokens, dollars = cfg.get("daily_token_limit"), cfg.get("daily_cost_limit_usd")
    groups = {}
    costs = []
    incomplete = unknown_cost = total = 0
    for model, role, meter, complete, start in invocations(home, midnight):
        if start >= midnight + 86400:
            continue
        group = groups.setdefault((role, model), dict(role=role, model=model, calls=0, tokens=0))
        group["calls"] += 1
        group["tokens"] += meter.input + meter.output
        total += meter.input + meter.output
        incomplete += int(not complete or not meter.steps)
        unknown_cost += int(meter.cost is None)
        if meter.cost is not None:
            costs.append(meter.cost)
    cost = math.fsum(costs)
    stop = ""
    if (tokens or dollars) and (incomplete or (dollars and unknown_cost)):
        stop = "Daily usage incomplete"
    elif tokens and total >= tokens:
        stop = "Daily token limit reached"
    elif dollars and cost >= dollars:
        stop = "Daily reported cost limit reached"
    return dict(day=datetime.fromtimestamp(midnight, timezone.utc).date().isoformat(),
                tokens=total, token_limit=tokens, reported_cost=cost, cost_limit=dollars,
                incomplete=incomplete, unknown_cost=unknown_cost, stop=stop,
                agents=sorted(groups.values(), key=lambda g: (-g["tokens"], g["role"], g["model"])))


def admission(home, cfg):
    if cfg.get("daily_token_limit") or cfg.get("daily_cost_limit_usd"):
        return daily(home, cfg)["stop"]
    return ""


def admit(home, cfg):
    if reason := admission(home, cfg):
        raise DailyStop(reason + ". Check usage before retrying. Daily limits reset at 00:00 UTC")


def show(home):
    """Sum current snapshots, retaining the number of unmetered invocations."""
    from .config import load_config

    today = daily(home, load_config(home))
    print(today["day"], "UTC ·", today["tokens"], "input + output tokens ·",
          f"${today['reported_cost']:.6f} reported ·", today["unknown_cost"], "missing costs ·",
          today["incomplete"], "incomplete meters")
    if today["stop"]:
        print(today["stop"])
    groups = {}
    for model, role, usage, _, _ in invocations(home):
        key = (model, role)
        count, metered, total = groups.get(key, (0, 0, Usage()))
        total.add(usage)
        groups[key] = count + 1, metered + int(usage.steps > 0), total

    print("OpenCode usage in retained history · excludes offline demos")
    for (model, role), (count, metered, total) in sorted(groups.items()):
        print(model, role, f"· {metered}/{count} invocations with usage")
        print(" ", total.summary() if metered else "No usage reported")
    if not groups:
        print("No provider invocations recorded")
