"""Only accept numeric metrics from OpenCode step_finish parts."""
from dataclasses import dataclass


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


def show(home):
    """Sum current snapshots, retaining the number of unmetered invocations."""
    import json
    import re
    from .dashboard import JOB, record
    from .routing import model_for

    groups = {}

    def include(model, role, usage):
        key = (model, role)
        count, metered, total = groups.get(key, (0, 0, Usage()))
        total.add(usage)
        groups[key] = count + 1, metered + int(usage.steps > 0), total

    for path in (home / "jobs").glob("*/run.db"):
        key = path.parent.name
        if not JOB.fullmatch(key):
            continue
        with record(home, key) as run:
            run.db.execute("BEGIN")
            meta = run.meta()
            if meta["mode"] == "demo":
                continue
            assigned = run.assignments()
            roles = {t["id"]: t.get("role", "build") for t in meta["spec"]["tasks"]}
            meters = run.metering()
            for task, n in run.db.execute("SELECT task,n FROM attempts"):
                role = assigned.get((task, n), roles[task])
                if role != "gate":
                    include(model_for(meta, role), "worker" if role == "build" else role, meters.get((task, n), Usage()))
    for path in (home / "plans").glob("*/usage.json"):
        if not re.fullmatch("[a-f0-9]{32}", path.parent.name) or path.parent.is_symlink() or path.is_symlink():
            continue
        data = json.loads(path.read_text())
        include(data["model"], "planner", Usage(**data["usage"]))
    print("OpenCode usage in retained history · excludes offline demos")
    for (model, role), (count, metered, total) in sorted(groups.items()):
        print(model, role, f"· {metered}/{count} invocations with usage")
        print(" ", total.summary() if metered else "No usage reported")
    if not groups:
        print("No provider invocations recorded")
