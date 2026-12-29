"""Finite schedules over approved mission jobs and immutable project registrations."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
import time
import uuid

from . import missions, projects, quota, usage
from .config import Problem, load_config, resources
from .dashboard import record
from .spec import require
from .store import exclusive, new_job_id, Run, SupervisorBusy


def arguments(sub):
    cmd = sub.add_parser("portfolio", help="plan and dispatch due work across approved missions and projects")
    ops = cmd.add_subparsers(dest="operation", required=True)
    ops.add_parser("list", help="preview schedules and decisions without running work")
    for action in ("schedule", "repeat"):
        op = ops.add_parser(action, help="schedule one approved mission job" if action == "schedule"
                            else "authorize a finite series for a registered project")
        op.add_argument("target", metavar="JOB" if action == "schedule" else "PROJECT")
        op.add_argument("--at", default="now", help="now or ISO 8601 date and time with UTC offset")
        op.add_argument("--priority", type=int, default=50, help="0 to 100, highest first")
        op.add_argument("--live", action="store_true", required=True)
        if action == "repeat":
            op.add_argument("--every-minutes", type=int, required=True)
            op.add_argument("--runs", type=int, required=True)
    for action in ("pause", "resume"):
        op = ops.add_parser(action)
        op.add_argument("id", help="schedule ID from portfolio list")
        if action == "resume":
            op.add_argument("--live", action="store_true", required=True)
    run = ops.add_parser("run", help="process only due schedules")
    run.add_argument("--live", action="store_true", required=True)
    run.add_argument("--limit", type=int, default=32, help="maximum selections per pass (1 to 32)")
    run.add_argument("--watch", type=int, metavar="SECONDS", help="poll in the foreground every 10 to 86400 seconds")


@contextmanager
def database(home, write=False):
    path = home / "portfolio.db"
    require(not path.is_symlink(), "Invalid portfolio database")
    if not write and not path.exists():
        yield None
        return
    with closing(sqlite3.connect(path if write else path.as_uri()+"?mode=ro", uri=not write)) as db:
        db.row_factory = sqlite3.Row
        if write:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS schedules(
                    id TEXT PRIMARY KEY, kind TEXT, name TEXT, binding TEXT, due INTEGER,
                    priority INTEGER, minutes INTEGER, runs INTEGER, paused INTEGER, version INTEGER);
                CREATE TABLE IF NOT EXISTS occurrences(
                    schedule TEXT, n INTEGER, job TEXT UNIQUE, due INTEGER, PRIMARY KEY(schedule,n));
            """)
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        with db:
            yield db


def utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def timestamp(value):
    if value == "now":
        return int(time.time())
    try:
        dt = datetime.fromisoformat(value)
        require(dt.tzinfo is not None, "Include a UTC offset or Z in --at")
        return int(dt.timestamp())
    except (ValueError, OverflowError, TypeError) as exc:
        raise Problem("Use an ISO date and time with UTC offset") from exc


def validate(due, priority):
    require(type(due) is int and 0 <= due <= 253402300799, "Invalid schedule timestamp")
    require(type(priority) is int and 0 <= priority <= 100, "Priority must be between 0 and 100")


def fingerprint(meta):
    return hashlib.sha256(json.dumps(meta, sort_keys=True).encode()).hexdigest()


def schedule(home, cfg, key, due, priority, *, expected=None, mission=None):
    """Caller owns the supervisor lock. An API edit must match the displayed version."""
    validate(due, priority)
    with record(home, key) as run:
        meta = run.meta()
        require(run.state() == "QUEUED" and meta.get("mission") and
                (mission is None or mission == meta["mission"]), "Select a waiting approved mission job")
        missions.verify(home, cfg, meta, key)
    with database(home, True) as db:
        old = db.execute("SELECT version FROM schedules WHERE id=?", (key,)).fetchone()
        version = old[0] if old else 0
        require(expected is None or (type(expected) is int and expected == version), "Schedule changed. Refresh first")
        if old:
            db.execute("UPDATE schedules SET due=?,priority=?,version=version+1 WHERE id=?", (due, priority, key))
            db.execute("UPDATE occurrences SET due=? WHERE job=?", (due, key))
        else:
            db.execute("INSERT INTO schedules VALUES(?,?,?,?,?,?,0,1,0,1)",
                       (key, "mission", meta["mission"], str(meta["mission_revision"]), due, priority))
            db.execute("INSERT INTO occurrences VALUES(?,1,?,?)", (key, key, due))
    return key


def repeat(home, cfg, name, due, priority, minutes, runs):
    validate(due, priority)
    require(type(minutes) is int and 1 <= minutes <= 525600, "Use a 1 to 525600 minute interval")
    require(type(runs) is int and 1 <= runs <= 100, "Authorize between 1 and 100 runs")
    require(due + minutes*60*runs <= 253402300799, "Schedule exceeds the supported date range")
    meta = projects.read(home, name)
    projects.verify(home, meta, cfg)
    for item in catalog(home):
        if item["kind"] == "project" and item["name"] == name:
            require(item["state"] in {"COMPLETE", "STALE", "CANCELLED", "FAILED"},
                    "Project already has an unfinished schedule")
    key = uuid.uuid4().hex
    with database(home, True) as db:
        db.execute("INSERT INTO schedules VALUES(?,?,?,?,?,?,?,?,0,1)",
                   (key, "project", name, fingerprint(meta), due, priority, minutes, runs))
    return key


def pause(home, key, paused, *, expected=None, mission=None, project=None):
    with database(home, True) as db:
        row = db.execute("SELECT * FROM schedules WHERE id=?", (key,)).fetchone()
        require(row and (mission is None or (row["kind"] == "mission" and row["name"] == mission)),
                "Unknown schedule")
        require(project is None or (row["kind"] == "project" and row["binding"] == fingerprint(project)),
                "Schedule outside this registration")
        require(expected is None or (type(expected) is int and expected == row["version"]),
                "Schedule changed. Refresh first")
        require(bool(row["paused"]) != paused, "Schedule already in requested state")
        db.execute("UPDATE schedules SET paused=?,version=version+1 WHERE id=?", (int(paused), key))


def hold(home, job):
    """Enforced again under lock even for targeted dispatch and ordinary queue batches."""
    with database(home) as db:
        if db is None:
            return ""
        row = db.execute("SELECT s.paused,o.due FROM occurrences o JOIN schedules s ON s.id=o.schedule "
                         "WHERE o.job=?", (job,)).fetchone()
        if row:
            if row["paused"]:
                return "Schedule paused"
            if row["due"] > time.time():
                return "Scheduled for " + utc(row["due"])
    return ""


def registration(home, item):
    meta = projects.read(home, item["name"])
    require(fingerprint(meta) == item["binding"], "Project registration changed. Review a new schedule")
    return meta


def catalog(home, now=None, *, approved=None):
    now = time.time() if now is None else now
    entries = []
    with database(home) as db:
        if db is None:
            return entries
        for row in db.execute("SELECT * FROM schedules ORDER BY priority DESC,due,id"):
            prior = db.execute("SELECT * FROM occurrences WHERE schedule=? ORDER BY n DESC LIMIT 1",
                               (row["id"],)).fetchone()
            count = prior["n"] if prior else 0
            job = prior["job"] if prior else None
            state = ""
            due = row["due"]
            if job:
                try:
                    with record(home, job) as run:
                        state = run.state()
                except Problem:
                    state = "MISSING"
                if state != "PASSED" or count >= row["runs"]:
                    due = prior["due"]
            if row["kind"] == "project" and (count < row["runs"] or state == "QUEUED"):
                try:
                    registration(home, row)
                except (Problem, OSError, ValueError):
                    state = "STALE"
            if state == "PASSED" and count == row["runs"]:
                state = "COMPLETE"
            elif state in ("", "QUEUED", "PASSED"):
                state = "PAUSED" if row["paused"] else "DUE" if due <= now else "SCHEDULED"
            entries.append(dict(id=row["id"], kind=row["kind"], name=row["name"], due=due,
                                priority=row["priority"], minutes=row["minutes"], runs=row["runs"],
                                version=row["version"], count=count, job=job, state=state,
                                paused=bool(row["paused"]), editable=bool(approved and row["kind"] == "project"
                                and row["binding"] == fingerprint(approved) and state != "STALE")))
    return sorted(entries, key=lambda x: (-x["priority"], x["due"], x["id"]))


def project_command(home, approved, body):
    """The launch registration authorizes its own finite series only."""
    with exclusive(home):
        name = approved["project"]
        require(projects.read(home, name) == approved, "Project registration changed")
        action = body.get("action")
        fields = {"action", "registration"}
        if action == "series":
            require(set(body) == fields | {"due", "priority", "minutes", "runs"}, "Invalid series fields")
            return repeat(home, load_config(home), name, body["due"], body["priority"], body["minutes"], body["runs"])
        require(action in ("pause_series", "resume_series") and set(body) == fields | {"id", "version"}
                and type(body["version"]) is int and isinstance(body["id"], str), "Invalid schedule action")
        pause(home, body["id"], action == "pause_series", expected=body["version"], project=approved)
        return body["id"]


def materialize(home, cfg, item, now):
    """Reserve one ID before publishing. A missing reserved job blocks replay after a crash."""
    if item["job"]:
        with record(home, item["job"]) as run:
            if run.state() == "QUEUED":
                return item["job"]
            require(run.state() == "PASSED", "Prior job needs attention")
    require(item["kind"] == "project" and item["count"] < item["runs"], "No remaining occurrences")
    with database(home, True) as db:
        row = db.execute("SELECT * FROM schedules WHERE id=?", (item["id"],)).fetchone()
        require(row and not row["paused"] and row["version"] == item["version"] and row["due"] <= now,
                "Schedule changed")
        meta = registration(home, row)
        projects.verify(home, meta, cfg)
        usage.admit(home, cfg)
        quota.admit(home, meta["model"])
        require(resources(home)["disk"] >= 1, "Free at least 1 GiB before queueing")
        job = new_job_id()
        db.execute("INSERT INTO occurrences VALUES(?,?,?,?)", (item["id"], item["count"]+1, job, row["due"]))
        db.execute("UPDATE schedules SET due=?,version=version+1 WHERE id=?",
                   (now + row["minutes"]*60, item["id"]))
    with closing(Run.create(home, meta, queued=True, quiet=True, job_id=job)):
        return job


def tick(home, cfg, args, drain, prepare, execute):
    """Consume only a bounded due snapshot. An empty selection must never become a FIFO batch."""
    now = int(time.time())
    picks = []
    deferred = False
    for item in catalog(home, now):
        if item["state"] != "DUE":
            continue
        try:
            picks.append(materialize(home, cfg, item, now))
        except Problem as exc:
            print("Deferred", item["name"], exc, flush=True)
            deferred = True
        if len(picks) >= args.limit:
            break
    if not picks:
        print("No runnable schedules", flush=True)
        return 2 if deferred else 0
    args.pick, args.service = picks, False
    result = drain(home, args, cfg, False, prepare, execute)
    return result or (2 if deferred else 0)


def cli(home, args, drain, prepare, execute):
    action = args.operation
    if action == "list":
        for item in catalog(home):
            print(item["id"], item["state"], item["kind"], item["name"], "priority", item["priority"],
                  utc(item["due"]), f"{item['count']}/{item['runs']} jobs", item["job"] or "")
        for mission in missions.catalog(home):
            if mission["state"] in {"DRAFT", "AWAITING_ACCEPTANCE", "REPAIR_PENDING"}:
                print("Decision", mission["name"], "r"+str(mission["revision"]), mission["state"])
        return 0
    if action == "run":
        require(1 <= args.limit <= 32, "Select 1 to 32 schedules per pass")
        require(args.watch is None or 10 <= args.watch <= 86400, "Use a watch interval of 10 to 86400 seconds")
        while True:
            try:
                with exclusive(home):
                    result = tick(home, load_config(home), args, drain, prepare, execute)
            except SupervisorBusy:
                if args.watch is None:
                    raise
                print("Supervisor busy. Waiting for next pass", flush=True)
            if args.watch is None:
                return result
            time.sleep(args.watch)
    with exclusive(home):
        if action == "schedule":
            print("Scheduled", schedule(home, load_config(home), args.target, timestamp(args.at), args.priority))
        elif action == "repeat":
            print("Scheduled", repeat(home, load_config(home), args.target, timestamp(args.at),
                                      args.priority, args.every_minutes, args.runs))
        else:
            pause(home, args.id, action == "pause")
            print("Schedule", args.id, "paused" if action == "pause" else "enabled")
    return 0
