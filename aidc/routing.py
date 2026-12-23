"""Trusted mission-specific OpenCode routing and resource admission."""
from .agents import PROFILES
from .config import valid_model
from .spec import require


def validate(policy, default):
    require(isinstance(policy, dict) and policy and
            policy.keys() <= {"models", "workers", "token_limit", "cost_limit_usd", "recover_abandoned"},
            "Invalid mission policy fields")
    models = policy.get("models", {})
    require(isinstance(models, dict) and models.keys() <= PROFILES.keys(),
            "Use OpenCode specialist names for model routes")
    for model in models.values():
        require(valid_model(model) and len(model) <= 256 and model.partition("/")[0] == default.partition("/")[0],
                "Model routes must use the configured provider")
    for key, maximum in (("workers", 2), ("token_limit", 10**12)):
        value = policy.get(key, 1)
        require(type(value) is int and 1 <= value <= maximum, f"Invalid mission {key}")
    amount = policy.get("cost_limit_usd", 1)
    require(type(amount) in (float, int) and 0 < amount <= 10**6, "Invalid mission cost_limit_usd")
    require(type(policy.get("recover_abandoned", False)) is bool, "recover_abandoned must be a boolean")
    return policy


def model_for(meta, role):
    if role == "gate" or meta.get("mode") == "demo":
        return ""
    return meta.get("policy", {}).get("models", {}).get(role, meta["model"])


def budget_stop(run, policy):
    """Stop admitting model calls once a threshold is reached or a completed attempt is unmetered."""
    tokens = policy.get("token_limit")
    dollars = policy.get("cost_limit_usd")
    if tokens is None and dollars is None:
        return ""
    meters = run.metering()
    roles = run.assignments()
    for task, n, reason in run.db.execute("SELECT task,n,reason FROM attempts WHERE end IS NOT NULL"):
        if roles.get((task, n)) == "gate":
            continue
        meter = meters.get((task, n))
        if reason == "interrupted" or not meter or not meter.steps or (dollars is not None and meter.cost is None):
            return "METER_UNAVAILABLE"
    if tokens is not None and sum(m.input + m.output for m in meters.values()) >= tokens:
        return "TOKEN_LIMIT"
    if dollars is not None and sum(m.cost or 0 for m in meters.values()) >= dollars:
        return "COST_LIMIT"
    return ""
