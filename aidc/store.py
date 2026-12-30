"""One private job directory per run. SQLite is the single source of truth."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import time
import tempfile
import uuid

from .config import Problem
from .usage import Usage
from .routing import model_for
from .diagnostics import HINTS, event_summary


class SupervisorBusy(Problem):
    """The state directory is already in use by another supervisor."""


@contextmanager
def exclusive(home):
    with (home / "supervisor.lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise SupervisorBusy("Another job is active in this state directory. Use status") from e
        yield


def save(path, data):
    tmp = path.with_suffix(".tmp")
    with tmp.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def new_job_id():
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]


class Run:
    def __init__(self, path, *, create=False, quiet=False):
        self.path = path
        self.quiet = quiet
        file = path / "run.db"
        if not create and not file.is_file():
            raise Problem(f"Unknown job {path.name}")
        self.db = sqlite3.connect(file)
        self.db.row_factory = sqlite3.Row
        if create:
            self.db.executescript("""
            CREATE TABLE job (meta TEXT NOT NULL, state TEXT NOT NULL);
            CREATE TABLE tasks (id TEXT PRIMARY KEY, state TEXT NOT NULL, tries INTEGER DEFAULT 0,
                               feedback TEXT DEFAULT '', patch BLOB);
            CREATE TABLE attempts (task TEXT, n INTEGER, start REAL, end REAL, reason TEXT, event_count INTEGER DEFAULT 0,
                                   last_activity REAL,
                                   PRIMARY KEY(task,n));
            CREATE TABLE events (seq INTEGER PRIMARY KEY, ts REAL, task TEXT, state TEXT, note TEXT);
            """)

    @classmethod
    def create(cls, home, meta, quiet=False, *, queued=False, job_id=None):
        job_id = job_id or new_job_id()
        path = home / "jobs" / job_id
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        state = "QUEUED" if queued else "PENDING"
        # Readers must never see a partially populated run, even while another
        # supervisor owns the execution lock. Publish the entire directory once.
        with tempfile.TemporaryDirectory(dir=home, prefix=".new-job-") as tmp:
            stage = Path(tmp) / job_id
            stage.mkdir(mode=0o700)
            run = cls(stage, create=True, quiet=True)
            try:
                if queued:
                    meta = dict(meta, queued_ns=time.time_ns())
                with run.db:
                    run.db.execute("INSERT INTO job VALUES(?, ?)", (json.dumps(meta), state))
                    for t in meta["spec"]["tasks"]:
                        run.db.execute("INSERT INTO tasks(id,state) VALUES(?, 'PENDING')", (t["id"],))
                    run.event(None, state, job_id)
            finally:
                run.close()
            stage.rename(path)
        if not quiet:
            print(time.strftime("%H:%M:%S"), "JOB", state, job_id, flush=True)
        return cls(path, quiet=quiet)

    def leave_queue(self, *, cancel=False, managed=False):
        # Claim and cancellation race on one SQLite record. Only the winner
        # can move a queued job or change its execution requirements.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.state() != "QUEUED":
                return False
            if cancel:
                self.db.execute("UPDATE job SET state='CANCELLED'")
                self.db.execute("UPDATE tasks SET state='CANCELLED'")
                self.event(None, "CANCELLED", "Cancelled before dispatch")
            else:
                meta = self.meta()
                if managed:
                    meta["require_service"] = True
                self.db.execute("UPDATE job SET state='PENDING',meta=?", (json.dumps(meta),))
                self.event(None, "PENDING", "Claimed by queue worker")
            return True

    @contextmanager
    def worker_lease(self):
        """A child retaining this descriptor keeps a replacement supervisor out after a crash."""
        if not self.meta().get("policy", {}).get("recover_abandoned"):
            yield ()
            return
        fd = os.open(self.path / "workers.lock", os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise Problem("Previous worker still holds the job lock") from exc
            yield (fd,)
        finally:
            # Close without LOCK_UN. A surviving child must retain the inherited lock.
            os.close(fd)

    def reclaim(self, managed=False):
        """Called only by a live batch under the supervisor lock after policy verification."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            meta = self.meta()
            if (not meta.get("mission") or not meta.get("policy", {}).get("recover_abandoned")
                    or self.state() not in {"PENDING", "RUNNING", "VERIFYING"}):
                return False
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='control'").fetchone():
                if self.stop_requested():
                    raise Problem("Stop requested. Reconcile this job before manual resume")
                self.db.execute("DELETE FROM control")
            if managed:
                meta["require_service"] = True
                self.db.execute("UPDATE job SET meta=?", (json.dumps(meta),))
            self.event(None, "RECOVERING", "Reclaimed abandoned mission within its remaining attempt budget")
            return True

    def close(self):
        self.db.close()

    def meta(self):
        row = self.db.execute("SELECT meta FROM job").fetchone()
        if row is None:
            raise Problem(f"Incomplete job record in {self.path}")
        return json.loads(row[0])

    def state(self):
        row = self.db.execute("SELECT state FROM job").fetchone()
        if row is None:
            raise Problem(f"Incomplete job record in {self.path}")
        return row[0]

    def rows(self):
        return {r["id"]: r for r in self.db.execute("SELECT id,state,tries,feedback FROM tasks")}

    def patch(self, key):
        return self.db.execute("SELECT patch FROM tasks WHERE id=?", (key,)).fetchone()[0]

    def reopen(self, gate, issues, limit):
        """Invalidate the gate and all identified owners atomically or spend no repair attempts."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            rows = self.rows()
            loop = self.meta().get("loop")
            rounds = self.repair_rounds()
            if loop and len(rounds) >= loop["rounds"]:
                return False
            if (not issues or rows[gate]["state"] != "VERIFYING" or rows[gate]["tries"] >= limit
                    or any(rows[k]["state"] != "PASSED" or rows[k]["tries"] >= limit for k in issues)):
                return False
            self.db.execute("CREATE TABLE IF NOT EXISTS repairs(task TEXT PRIMARY KEY, patch BLOB, issue TEXT)")
            for key, feedback in issues.items():
                self.db.execute("INSERT OR REPLACE INTO repairs VALUES(?,?,?)", (key, self.patch(key), feedback))
                self.db.execute("UPDATE tasks SET state='RETRY',patch=NULL,feedback='' WHERE id=?", (key,))
                self.event(key, "RETRY", "Debugger requested by " + gate)
            self.db.execute("UPDATE attempts SET end=?,reason='BEHAVIOR_FAILED' WHERE task=? AND end IS NULL",
                            (time.time(), gate))
            self.db.execute("UPDATE tasks SET state='RETRY',patch=NULL,feedback='' WHERE id=?", (gate,))
            self.event(gate, "RETRY", "Recheck after repairs to " + ", ".join(issues))
            if loop:
                paused = loop["mode"] == "checkpoint"
                self.db.execute("""CREATE TABLE IF NOT EXISTS repair_rounds(
                    attempt INTEGER PRIMARY KEY, owners TEXT, decision TEXT)""")
                self.db.execute("INSERT INTO repair_rounds VALUES(?,?,?)",
                                (rows[gate]["tries"], json.dumps(list(issues)), "pending" if paused else "automatic"))
                if paused:
                    self.db.execute("UPDATE job SET state='REPAIR_PENDING'")
                    self.event(None, "REPAIR_PENDING", "Review the proposed repairs before continuing")
        return True

    def repair_rounds(self):
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='repair_rounds'").fetchone():
            return []
        return [dict(attempt=n, owners=json.loads(owners), decision=decision) for n, owners, decision in
                self.db.execute("SELECT attempt,owners,decision FROM repair_rounds ORDER BY attempt")]

    def decide_repair(self, attempt, approve):
        """Bind authorization to one failed gate attempt, even across a supervisor restart."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if (self.state() != "REPAIR_PENDING" or type(attempt) is not int
                    or not self.db.execute("UPDATE repair_rounds SET decision=? WHERE attempt=? AND decision='pending'",
                                           ("approved" if approve else "cancelled", attempt)).rowcount):
                raise Problem("Stale or missing repair checkpoint")
            state = "INTERRUPTED" if approve else "CANCELLED"
            self.db.execute("UPDATE job SET state=?", (state,))
            self.event(None, state, "Repairs approved. Resume within the remaining budget" if approve else
                       "Repairs declined. Original project unchanged")

    def execution_seconds(self):
        """Count running intervals only. Neither queue time nor waiting for a decision consumes time."""
        used, start = 0.0, None
        for ts, state in self.db.execute("SELECT ts,state FROM events WHERE task IS NULL ORDER BY seq"):
            if start is None and state == "RUNNING":
                start = ts
            elif start is not None and state in {"REPAIR_PENDING", "INTERRUPTED", "FAILED", "PASSED", "CANCELLED"}:
                used += max(0, ts-start)
                start = None
        return used + (max(0, time.time()-start) if start is not None else 0)

    def loop_status(self):
        options = self.meta().get("loop")
        if not options:
            return None
        return dict(**options, used=round(self.execution_seconds(), 2), history=self.repair_rounds())

    def expire(self):
        with self.db:
            self.db.execute("UPDATE attempts SET end=?,reason='TIME_LIMIT' WHERE end IS NULL", (time.time(),))
            self.db.execute("UPDATE tasks SET state='BLOCKED' WHERE state NOT IN ('PASSED','FAILED')")
            self.db.execute("UPDATE job SET state='FAILED'")
            self.event(None, "FAILED", "TIME_LIMIT")

    def repair(self, key):
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='repairs'").fetchone():
            return self.db.execute("SELECT patch,issue FROM repairs WHERE task=?", (key,)).fetchone()

    def behavior(self):
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='behavior'").fetchone():
            return []
        rows = [dict(row) for row in self.db.execute("SELECT * FROM behavior ORDER BY attempt, step")]
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='regressions'").fetchone():
            counts = {(a, s): json.loads(data) for a, s, data in self.db.execute("SELECT * FROM regressions")}
            for row in rows:
                if (row["attempt"], row["step"]) in counts:
                    row["comparison"] = counts[row["attempt"], row["step"]]
        return rows

    def event(self, key, state, note):
        now = time.time()
        self.db.execute("INSERT INTO events(ts,task,state,note) VALUES(?,?,?,?)", (now, key, state, note))
        if not self.quiet:
            print(time.strftime("%H:%M:%S"), key or "JOB", state, note, flush=True)

    def job(self, state, note=""):
        with self.db:
            self.db.execute("UPDATE job SET state=?", (state,))
            self.event(None, state, note)

    def start(self, key, role=None):
        with self.db:
            n = self.rows()[key]["tries"] + 1
            self.db.execute("UPDATE tasks SET state='RUNNING',tries=? WHERE id=?", (n, key))
            self.db.execute("INSERT INTO attempts(task,n,start) VALUES(?,?,?)", (key, n, time.time()))
            if role:
                self.db.execute("CREATE TABLE IF NOT EXISTS assignments (task TEXT, n INTEGER, role TEXT, "
                                "PRIMARY KEY(task,n))")
                self.db.execute("INSERT INTO assignments VALUES(?,?,?)", (key, n, role))
            self.event(key, "RUNNING", f"attempt {n}" + (" · " + role if role else ""))
        return n

    def isolated_workers(self):
        return bool(self.db.execute("SELECT 1 FROM events WHERE task IS NULL AND state='WORKER_ISOLATION' "
                                    "LIMIT 1").fetchone())

    def pin_worker_isolation(self):
        if not self.isolated_workers():
            with self.db:
                self.event(None, "WORKER_ISOLATION", "Bubblewrap required for this job and all resumes")

    def assignments(self):
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='assignments'").fetchone():
            return {}
        return {(key, n): role for key, n, role in self.db.execute("SELECT task,n,role FROM assignments")}

    def failed_check(self, key):
        return bool(self.db.execute("SELECT 1 FROM attempts WHERE task=? AND reason='CHECK_FAILED'",
                                    (key,)).fetchone())

    def metering(self):
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage'").fetchone():
            return {}
        return {(key, n): Usage(**json.loads(data)) for key, n, data in
                self.db.execute("SELECT task,n,metrics FROM usage")}

    def total_usage(self):
        total = Usage()
        for item in self.metering().values():
            total.add(item)
        return total

    def progress(self, key, n, count, quiet_for, usage=None):
        with self.db:
            self.db.execute("UPDATE attempts SET event_count=?,last_activity=? WHERE task=? AND n=?",
                            (count, time.time() - quiet_for, key, n))
            if usage and usage.steps:
                self.db.execute("CREATE TABLE IF NOT EXISTS usage (task TEXT, n INTEGER, metrics TEXT, "
                                "PRIMARY KEY(task,n))")
                self.db.execute("INSERT OR REPLACE INTO usage VALUES(?,?,?)",
                                (key, n, json.dumps(vars(usage))))

    def task(self, key, state, reason="", feedback="", patch=None):
        with self.db:
            if state != "VERIFYING":
                self.db.execute("UPDATE attempts SET end=?,reason=? WHERE task=? AND end IS NULL",
                                (time.time(), reason or state, key))
            self.db.execute("UPDATE tasks SET state=?,feedback=?,patch=? WHERE id=?",
                            (state, feedback, patch, key))
            self.event(key, state, reason)

    def control(self, active):
        # Added lazily so old jobs can still be opened and resumed.
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS control (stop INTEGER NOT NULL)")
            self.db.execute("DELETE FROM control")
            if active:
                self.db.execute("INSERT INTO control VALUES(0)")

    def request_stop(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.state() in {"PASSED", "FAILED"} or not self.db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='control'").fetchone():
                raise Problem("No active supervisor for this job")
            if not self.db.execute("UPDATE control SET stop=1").rowcount:
                raise Problem("No active supervisor for this job")
            self.event(None, "STOP_REQUESTED", "Waiting for supervisor cleanup")

    def stop_requested(self):
        return bool(self.db.execute("SELECT 1 FROM control WHERE stop=1").fetchone())

    def interrupt(self):
        # Commit all interrupted attempts and the job transition together.
        with self.db:
            if self.state() == "REPAIR_PENDING":
                return
            for key, row in self.rows().items():
                if row["state"] in ("RUNNING", "VERIFYING"):
                    self.db.execute("UPDATE attempts SET end=?,reason='interrupted' "
                                    "WHERE task=? AND end IS NULL", (time.time(), key))
                    self.db.execute("UPDATE tasks SET state='PENDING',feedback=?,patch=NULL WHERE id=?",
                                    ("Previous attempt interrupted. Start from the clean baseline.", key))
                    self.event(key, "PENDING", "interrupted")
            self.db.execute("UPDATE job SET state='INTERRUPTED'")
            self.event(None, "INTERRUPTED", "Use resume to continue within the remaining attempt budget")

    def status(self, tail=0):
        meta = self.meta()
        print(self.path.name, self.state(), meta["spec"]["title"], f"({meta['mode']})")
        if meta.get("require_service"):
            print("  Managed job requires --service")
        if meta.get("isolate_checks"):
            print("  Verification requires Bubblewrap")
        assigned = self.assignments()
        roles = {t["id"]: t.get("role") for t in meta["spec"]["tasks"]}
        for r in self.db.execute("""SELECT t.id,t.state,t.tries,a.reason,a.event_count,a.last_activity,
                                coalesce(a.end,?) - a.start AS seconds FROM tasks t
                                LEFT JOIN attempts a ON t.id=a.task AND t.tries=a.n""", (time.time(),)):
            activity = ""
            role = assigned.get((r["id"], r["tries"]), roles.get(r["id"]))
            label = r["id"] + (" [" + role + "]" if role else "")
            if meta.get("policy", {}).get("models") and role != "gate":
                label += " " + model_for(meta, role)
            if r["state"] == "RUNNING" and r["last_activity"]:
                activity = f"  {r['event_count']} events, quiet {max(0,time.time()-r['last_activity']):.0f}s"
            print(f"  {label:<20} {r['state']:<11} attempts {r['tries']}  "
                  f"{(r['seconds'] or 0):.2f}s  {r['reason'] or ''}{activity}")
            if r["state"] == "FAILED" and r["reason"] in HINTS:
                print("   ", HINTS[r["reason"]])
        for item in self.behavior():
            print(f"  Check {item['attempt']}.{item['step']} {item['kind']} {item['entry']}  "
                  f"{item['status']} ({item['passed']}/{item['total']})")
        usage = self.total_usage()
        if usage.steps:
            print("  OpenCode", usage.summary())
        if tail:
            attempts = self.db.execute("SELECT task,n FROM attempts ORDER BY start DESC LIMIT ?", (tail,))
            for attempt in reversed(list(attempts)):
                key, n = attempt
                summary = event_summary(self.path / key / str(n) / "agent.json")
                if summary:
                    print(f"  {key} attempt {n}  {summary}")
            for e in reversed(list(self.db.execute("SELECT * FROM events ORDER BY seq DESC LIMIT ?", (tail,)))):
                print(" ", time.strftime("%H:%M:%S", time.localtime(e["ts"])), e["task"] or "JOB", e["state"], e["note"])
        print("Artifacts", self.path)
