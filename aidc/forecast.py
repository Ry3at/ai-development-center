"""Local, read-only estimates for a workspace draft. Never used for admission."""
from collections import defaultdict
import json
import math
from pathlib import PurePosixPath
from statistics import median

from . import config, project_memory, quota, routing, teams, usage
from .dashboard import record
from .spec import validate


def schedule(spec, coordinated, slots, additions=()):
    """Simulate equal-duration edits using the supervisor's ready-task ordering."""
    tasks = validate(spec)
    order = teams.priority(tasks) if coordinated else list(tasks)
    pending = {key: set(tasks[key]["depends_on"]) for key in order if tasks[key]["files"]}
    for edge in additions:
        pending[edge["task"]].add(edge["needs"])
    # Adding prerequisites may change both topological order and team priority.
    if additions:
        revised = [dict(t, depends_on=sorted(pending[k])) if k in pending else t for k, t in tasks.items()]
        return schedule(dict(spec, tasks=revised), coordinated, slots)
    done, groups = set(), []
    while pending:
        ready = [key for key, parents in pending.items() if parents <= done][:slots]
        if not ready:
            raise config.Problem("No ready editing task in this plan")
        groups.append(ready)
        for key in ready:
            pending.pop(key)
            done.add(key)
    return groups


def measurements(home, db, project):
    """Use only accepted jobs here and the specific deliveries behind this copy."""
    jobs = list(db.execute("""SELECT p.job,p.name,p.n FROM plans p JOIN missions m ON m.name=p.name
        WHERE p.decision='ACCEPTED' AND json_extract(m.policy,'$.workspace')=?
        ORDER BY p.job DESC LIMIT 20""", (project,)))
    for parent in project_memory.lineage(db, project):
        if "mission" in parent:
            jobs.extend(db.execute("""SELECT job,name,n FROM plans WHERE name=? AND n=? AND decision='ACCEPTED'""",
                                   (parent["mission"], parent["revision"])))
    samples = defaultdict(list)
    for job, name, revision in jobs:
        if not job or not (home / "jobs" / job / "run.db").is_file():
            continue
        with record(home, job) as run:
            meta = run.meta()
            if (run.state() != "PASSED" or meta.get("mode") != "run" or meta.get("mission") != name
                    or meta.get("mission_revision") != revision):
                continue
            meters = run.metering()
            roles = run.assignments()
            for key, attempt in run.db.execute("SELECT task,n FROM attempts WHERE end IS NOT NULL AND reason='verified'"):
                role = roles.get((key, attempt))
                meter = meters.get((key, attempt))
                if role and role != "gate" and meter and meter.steps:
                    samples[role, routing.model_for(meta, role)].append(meter)
    return samples


def estimate(meta, samples):
    counts = defaultdict(int)
    for task in meta["spec"]["tasks"]:
        if task["role"] != "gate":
            counts[task["role"]] += 1
    routes = []
    for role, calls in counts.items():
        model = routing.model_for(meta, role)
        history = samples.get((role, model), [])
        tokens = median(m.input + m.output for m in history) if history else None
        costs = [m.cost for m in history if m.cost is not None]
        cost = median(costs) if costs and len(costs) == len(history) else None
        routes.append(dict(role=role, model=model, calls=calls, samples=len(history), tokens=tokens, cost=cost))

    def total(field):
        if all(r[field] is not None for r in routes):
            return math.fsum(r["calls"] * r[field] for r in routes)
        return None

    calls = sum(counts.values())
    return dict(calls=calls, ceiling=calls * meta["attempts"], routes=routes, tokens=total("tokens"), cost=total("cost"))


def budgets(cfg, policy, today, prediction):
    result = []
    for label, unit, threshold, spent, missing in (
        ("Mission", "tokens", policy.get("token_limit"), 0, False),
        ("Job", "tokens", cfg.get("job_token_limit"), 0, False),
        ("Mission", "cost", policy.get("cost_limit_usd"), 0, False),
        ("Daily", "tokens", cfg.get("daily_token_limit"), today.get("tokens"), today.get("incomplete")),
        ("Daily", "cost", cfg.get("daily_cost_limit_usd"), today.get("reported_cost"),
         today.get("incomplete") or today.get("unknown_cost")),
    ):
        if threshold is None:
            continue
        remaining = None if missing else max(0, threshold - spent)
        expected = prediction[unit]
        status = "unknown"
        if remaining == 0:
            status = "exhausted"
        elif remaining is not None and expected is not None:
            status = "at_limit" if expected >= remaining else "below"
        result.append(dict(scope=label, unit=unit, remaining=remaining, status=status))
    return result


def recommendations(report, tasks):
    """Offer editable acceptance criteria, without inventing runnable checks."""
    result = []
    for item in report["targets"]:
        path, key = item["path"], item["task"]
        suffix = PurePosixPath(path).suffix.lower()
        reason = None
        if tasks[key]["role"] == "qa":
            reason = "Regression coverage"
            text = "Include a boundary case and a failing input with explicit assertions for the expected behavior."
        elif tasks[key]["role"] == "ai":
            reason = "AI evaluation"
            text = "Check that evaluation inputs are held out and the metric and random seed are reproducible."
        elif path in report["gaps"]:
            reason = "No linked behavior check"
            if suffix == ".py":
                text = "Check a concrete input against its expected output and verify the invalid-input path."
            else:
                text = "Check a normal interaction and verify the observable result for an empty or invalid input."
        elif suffix in {".json", ".csv", ".sql"}:
            reason = "Data compatibility"
            text = "Check the schema, types and units against the supplied inputs, including missing or invalid fields."
        elif tasks[key]["role"] == "documents":
            reason = "Documentation accuracy"
            text = "Check instructions against the available files and flag any example you cannot verify."
        elif any(c["task"] is None for c in item["consumers"]):
            reason = "Downstream compatibility"
            text = "Preserve the interface used by existing callers and describe a compatibility regression case."
        elif any(t["reason"] == "name" for t in item["tests"]):
            reason = "Filename match"
            text = "Check whether the related test exercises the changed behavior and describe any gap."
        else:
            continue
        instruction = f"Verification for {json.dumps(path, ensure_ascii=False)}. {text} Stay within the assigned files."
        if instruction not in tasks[key]["prompt"]:
            result.append(dict(task=key, path=path, reason=reason, instruction=instruction))
    return result


def preview(home, db, meta, report):
    cfg = config.load_config(home)
    host = config.resources(home)
    policy = meta["policy"]
    limit = policy.get("workers", 2)
    capacity = config.capacity(host) if host["disk"] >= 1 else 0
    slots = min(limit, cfg["workers"], capacity)
    today = usage.daily(home, cfg) if cfg.get("daily_token_limit") or cfg.get("daily_cost_limit_usd") else {}
    warnings = [today.get("stop"), quota.active(home, meta["model"])]
    if not capacity:
        warnings.append("Free at least 1 GiB of disk space before dispatch.")
    if any(cfg[k] != meta[k] for k in ("opencode", "model", "attempts")):
        warnings.append("The configured model, executable or attempt limit changed. Check the pinned policy.")
    prediction = estimate(meta, measurements(home, db, meta["workspace"]))
    extra = [h for h in report["handoffs"] if not h["conflict"]]
    spec, coordinated = meta["spec"], meta.get("team", False)
    return dict(mission=meta["mission"], revision=meta["mission_revision"], base=meta["base"],
                configured=cfg["workers"], limit=limit, capacity=capacity, slots=slots,
                warnings=list(filter(None, warnings)), usage=prediction,
                budgets=budgets(cfg, policy, today, prediction),
                serial=schedule(spec, coordinated, 1), parallel=schedule(spec, coordinated, 2),
                suggested=schedule(spec, coordinated, 2, extra) if extra else None,
                conflicts=any(h["conflict"] for h in report["handoffs"]),
                recommendations=recommendations(report, validate(spec)))
