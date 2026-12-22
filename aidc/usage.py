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
