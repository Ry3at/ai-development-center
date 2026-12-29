"""Cross-mission monitoring. Never expose source paths, prompts, checks or raw events."""
from . import missions, portfolio, quota, usage
from .config import Problem, load_config
from .dashboard import JOB, record

ACTIVE = {"PENDING", "RUNNING", "VERIFYING"}


def snapshot(home, manager=None, approved=None):
    cfg = load_config(home)
    today = usage.daily(home, cfg)
    schedules = portfolio.catalog(home, approved=approved)
    decisions = [item for item in missions.catalog(home)
                 if item["state"] in {"DRAFT", "AWAITING_ACCEPTANCE", "REPAIR_PENDING"}]
    project = None
    if approved:
        project = dict(id=approved["registration"], name=approved["project"], base=approved["base"],
                       model=approved["model"], attempts=approved["attempts"])
    jobs = []
    roles = {}
    for path in (home / "jobs").glob("*/run.db"):
        key = path.parent.name
        if not JOB.fullmatch(key):
            continue
        with record(home, key) as run:
            run.db.execute("BEGIN")
            state = run.state()
            if state not in ACTIVE | {"QUEUED", "INTERRUPTED", "REPAIR_PENDING"}:
                continue
            meta = run.meta()
            rows = run.rows()
            assigned = run.assignments()
            for task in meta["spec"]["tasks"]:
                name = task["id"]
                row = rows[name]
                if row["state"] in {"PASSED", "BLOCKED", "FAILED"}:
                    continue
                role = task.get("role", "build")
                if row["state"] in {"RUNNING", "VERIFYING"}:
                    role = assigned.get((name, row["tries"]), role)
                    bucket = "active"
                else:
                    if meta.get("mission") and (run.repair(name) or
                                                (role in {"software", "ai"} and run.failed_check(name))):
                        role = "debug"
                    bucket = "ready" if all(rows[d]["state"] == "PASSED" for d in task["depends_on"]) else "waiting"
                    if state in {"INTERRUPTED", "REPAIR_PENDING"}:
                        bucket = "paused"
                if meta["mode"] == "demo":
                    role = "demo"
                group = roles.setdefault(role, dict(role=role, ready=0, waiting=0, active=0, paused=0))
                group[bucket] += 1
            managed = False
            if manager and meta.get("mission"):
                try:
                    managed = manager.controls(run)
                except Problem:
                    pass  # A newer revision invalidates this session's controls.
            recovery = bool(meta.get("mission") and meta.get("policy", {}).get("recover_abandoned"))
            hold = ""
            if meta["mode"] != "demo":
                hold = today["stop"] or quota.active(home, meta["model"])
            if state == "QUEUED":
                hold = portfolio.hold(home, key) or hold
            if meta.get("require_service"):
                hold = "Requires --service"
            pick = None
            if managed and not hold:
                if state == "QUEUED":
                    pick = key
                elif state in ACTIVE and recovery:
                    pick = "recover:" + key
            jobs.append(dict(id=key, managed=managed, title=meta["spec"]["title"], state=state,
                             mission=meta.get("mission"), revision=meta.get("mission_revision"),
                             recovery=recovery, pick=pick, hold=hold, isolated=bool(meta.get("isolate_checks")),
                             isolated_worker=bool(meta["mode"] != "demo" and
                                                  (run.isolated_workers() or cfg.get("isolate_workers"))),
                             order=meta.get("queued_ns", 0)))
    jobs.sort(key=lambda j: (j["order"], j["id"]))
    for job in jobs:
        del job["order"]
    return dict(today=today, jobs=jobs, schedules=schedules, decisions=decisions, project=project,
                isolated_workers=cfg.get("isolate_workers", False),
                roles=sorted(roles.values(), key=lambda r: r["role"]))
