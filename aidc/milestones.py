"""One explicitly authorized, finite prefix of a workspace roadmap."""
import asyncio
import json
from queue import Queue
from threading import Thread
import time
from types import SimpleNamespace
import uuid

from . import development, missions, planner, report, roadmap, routing
from .config import Problem, load_config
from .dashboard import record
from .engine import Supervisor
from .spec import require
from .store import exclusive, SupervisorBusy


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS milestone_runs(
        id TEXT PRIMARY KEY, root TEXT, project TEXT, state TEXT, stopped INTEGER, summary TEXT)""")


def latest(home, db, project):
    row = db.execute("""SELECT * FROM milestone_runs WHERE root=? OR project=? OR EXISTS(
                        SELECT 1 FROM json_each(summary,'$.history')
                        WHERE json_extract(value,'$.project')=?)
                        ORDER BY rowid DESC LIMIT 1""", (project, project, project)).fetchone()
    if not row:
        return None
    status = json.loads(row["summary"])
    if row["state"] == "RUNNING":
        status["stopping"] = bool(row["stopped"])
        try:
            with exclusive(home):
                # A live runner owns this lock continuously, including between items.
                row = db.execute("SELECT * FROM milestone_runs WHERE id=?", (row["id"],)).fetchone()
                status = json.loads(row["summary"])
                if row["state"] == "RUNNING":
                    status.update(state="INTERRUPTED", reason="Supervisor exited. Inspect the last mission.")
        except SupervisorBusy:
            pass
        if status["state"] == "RUNNING" and status["phase"] == "Executing":
            with record(home, status["history"][-1]["job"]) as run:
                add_usage(status, run.total_usage())
    return status


def stop(home, body):
    require(set(body) == {"action", "id", "project"} and isinstance(body["id"], str)
            and isinstance(body["project"], str), "Specify a milestone run")
    with missions.database(home, write=True) as db:
        cursor = db.execute("""UPDATE milestone_runs SET stopped=1 WHERE id=? AND (root=? OR project=?)
                              AND state='RUNNING' AND stopped=0""", (body["id"], body["project"], body["project"]))
        require(cursor.rowcount == 1, "Milestone already stopped or changed")
    return dict(stopping=True)


def add_usage(status, meter):
    status["tokens"] += meter.input + meter.output
    if meter.steps:
        if meter.cost is None:
            status["unknown_cost"] = True
        else:
            status["cost"] += meter.cost


class Halt(Exception):
    """Only operator-facing messages, never model output or filesystem errors."""


class Runner:
    def __init__(self, studio, body):
        self.studio = studio
        self.home = studio.home
        self.body = body
        self.ready = Queue(maxsize=1)

    def authorize(self, db):
        b = self.body
        require(set(b) == {"action", "project", "base", "version", "items", "model", "approval",
                           "approved", "limits"} and b["approved"] is True, "Confirm milestone authorization")
        project = b["project"]
        _, snapshot = self.studio.project(db, project)
        board = roadmap.current(self.studio, db, project, b["version"])
        require(snapshot["base"] == b["base"] and not board["active"], "Select a current, unlinked roadmap")
        items = b["items"]
        require(isinstance(items, list) and 1 <= len(items) <= 6 and items == board["pending"][:len(items)]
                and all(i["milestone"] == items[0]["milestone"] for i in items),
                "Authorize up to six consecutive items from one milestone")
        require(b["approval"] == "milestone" or (b["approval"] == "review" and len(items) == 1),
                "Review mode runs only the next item")
        cfg = self.cfg = load_config(self.home)
        require(b["model"] == cfg["model"] == self.studio.models[0], "Check the configured model")
        limits = b["limits"]
        require(isinstance(limits, dict) and "token_limit" in limits and limits.get("mode") == "automatic",
                "Specify a token limit and bounded automatic repairs")
        development.execution_limits(limits, cfg)
        self.deadline = time.monotonic() + limits["seconds"]
        self.status = dict(id=uuid.uuid4().hex, project=project, root=project, started=time.time(),
                           base=b["base"], version=b["version"],
                           state="RUNNING", phase="Starting", history=[], approval=b["approval"],
                           limits=limits, model=b["model"], milestone=items[0]["milestone"], count=len(items),
                           tokens=0, cost=0., unknown_cost=False, accepted=0)
        # Consume this authorization even if the first planner fails or asks a question.
        db.execute("UPDATE project_roadmaps SET version=version+1 WHERE project=?", (project,))
        db.execute("INSERT INTO milestone_runs VALUES(?,?,?,'RUNNING',0,?)",
                   (self.status["id"], project, project, json.dumps(self.status)))

    def publish(self, phase):
        s = self.status
        s["phase"] = phase
        with missions.database(self.home, write=True) as db:
            db.execute("UPDATE milestone_runs SET state=?,project=?,summary=? WHERE id=?",
                       (s["state"], s["project"], json.dumps(s), s["id"]))

    def guard(self):
        s = self.status
        with missions.database(self.home) as db:
            stopped = db.execute("SELECT stopped FROM milestone_runs WHERE id=?", (s["id"],)).fetchone()[0]
        if stopped or getattr(self.studio, "stopping", lambda: False)():
            raise Halt("Stop requested")
        if time.monotonic() >= self.deadline:
            raise Halt("Time limit reached")
        if s["tokens"] >= s["limits"]["token_limit"]:
            raise Halt("Token limit reached")
        if "cost_limit_usd" in s["limits"]:
            if s["unknown_cost"]:
                raise Halt("Reported cost unavailable")
            if s["cost"] >= s["limits"]["cost_limit_usd"]:
                raise Halt("Cost limit reached")

    async def watch(self, coroutine, run=None):
        task = asyncio.create_task(coroutine)
        try:
            while not task.done():
                await asyncio.wait([task], timeout=.2)
                if not task.done():
                    self.guard()
                    if run and run.stop_requested():
                        raise Halt("Job stop requested")
            return await task
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    def plan(self, cfg, prompt, settings, loop):
        require(cfg == self.cfg, "Configuration changed")
        self.guard()

        def meter(usage):
            add_usage(self.status, usage)
            self.measured = bool(usage.steps)

        self.measured = False
        reply = asyncio.run(self.watch(planner.ask(self.home, cfg, prompt, meter=meter)))
        if not self.measured:
            raise Halt("Planner usage unavailable")
        self.guard()
        settings["token_limit"] -= self.status["tokens"]
        if "cost_limit_usd" in settings:
            settings["cost_limit_usd"] -= self.status["cost"]
        loop["seconds"] = max(1, int(self.deadline - time.monotonic()))
        return reply

    def execute(self, job):
        from .__main__ import prepare
        with record(self.home, job) as run:
            try:
                exe, sandbox = prepare(self.home, SimpleNamespace(live=True, service=False), self.cfg, run)
                self.guard()
                require(run.leave_queue(), "Job was cancelled")
                run.control(True)
                try:
                    worker = Supervisor(run, self.cfg, exe, sandbox=sandbox)
                    asyncio.run(self.watch(worker.execute(), run))
                finally:
                    run.control(False)
                    add_usage(self.status, run.total_usage())
            finally:
                if run.state() == "QUEUED":
                    run.leave_queue(cancel=True)
            missions.finished(self.home, run)
            report.write(run)
            if routing.budget_stop(run, run.meta()["policy"]) == "METER_UNAVAILABLE":
                raise Halt("Worker usage unavailable")
            self.guard()
            if run.state() != "PASSED":
                raise Halt("Job did not pass. Inspect the mission before retrying")

    def step(self, item):
        s = self.status
        project = s["project"]
        self.guard()
        self.publish("Planning")
        with missions.database(self.home, write=True) as db:
            board = roadmap.read(self.home, db, project)
            require(board["pending"] and board["pending"][0] == item, "Roadmap changed")
            _, snapshot = self.studio.project(db, project)
            thread = development.history(db, project)
            turn = thread["turns"][-1]["turn"] if thread["turns"] else 0
            request = dict(action="develop", project=project, base=snapshot["base"], turn=turn,
                           model=s["model"], context=False, roadmap=board["version"], request=item["request"],
                           team=dict(workers=s["limits"]["workers"]), loop=s["limits"])
            reply = development.develop(self.studio, db, request, supervision=self)
        name = reply["mission"]
        if not name:
            raise Halt("The planner needs clarification. Open the project conversation")
        entry = dict(project=project, mission=name, accepted=False)
        s["history"].append(entry)
        self.guard()
        with missions.database(self.home, write=True) as db:
            row = self.studio.current(db, name)
            missions.remember(db, name, 1, "MILESTONE", s["id"])
            job = missions.decide(self.home, db, self.cfg, row, "approve")
        entry["job"] = job
        self.publish("Executing")
        self.execute(job)
        if s["approval"] == "review":
            raise Halt("Passed. Review the result before acceptance")
        self.publish("Checking result")
        self.guard()
        with missions.database(self.home, write=True) as db:
            row = self.studio.current(db, name)
            # Serialize stop requests with the acceptance decision.
            db.execute("BEGIN IMMEDIATE")
            self.guard()
            missions.decide(self.home, db, self.cfg, row, "accept", job=job)
        entry["accepted"] = True
        s["accepted"] += 1
        self.publish("Preparing project")
        with missions.database(self.home, write=True) as db:
            child = roadmap.advance(self.studio, db, project, roadmap.read(self.home, db, project))
        s["project"] = child["project"]

    def run(self):
        acknowledged = False
        try:
            with exclusive(self.home):
                with missions.database(self.home, write=True) as db:
                    self.authorize(db)
                self.ready.put(dict(id=self.status["id"]))
                acknowledged = True
                try:
                    for item in self.body["items"]:
                        self.step(item)
                    self.status.update(state="COMPLETE", reason="Authorized items accepted")
                except Halt as exc:
                    self.status.update(state="PAUSED", reason=str(exc))
                except Problem:
                    self.status.update(state="PAUSED", reason="Could not complete "+self.status["phase"].lower()+
                                       ". Check the project, runtime and provider limits.")
                except Exception:
                    self.status.update(state="PAUSED", reason="Unable to finish. Inspect the current project and job")
                self.status["ended"] = time.time()
                self.publish("Finished")
        except Exception as exc:
            if not acknowledged:
                self.ready.put(exc)
            else:
                # The durable record remains available as interrupted after the lock is released.
                print("Milestone status update failed", self.status["id"], type(exc).__name__, flush=True)


def start(studio, body):
    runner = Runner(studio, body)
    Thread(target=runner.run, name="aidc-milestone", daemon=False).start()
    result = runner.ready.get()
    if isinstance(result, Exception):
        raise result
    return result
