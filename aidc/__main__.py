"""CLI for running, resuming and inspecting local jobs."""
import argparse
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import sys

from . import __version__
from .config import Problem, doctor, live_executable, load_config, resources
from .demo import sample
from .engine import Supervisor
from .spec import validate
from .store import exclusive, Run
from . import background, experiments, isolation, missions, portfolio, projects, queue, quota, report, service, usage
from .diagnostics import check_runtime
from .workspace import revision


def default_home():
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg:
        return Path(xdg) / "aidc"
    user = Path.home() / ".local/state/aidc"
    local = Path(__file__).resolve().parents[1] / ".aidc/aidc"
    if not user.exists() and (local / "config.json").is_file():
        return local
    return user


def arguments(argv):
    parser = argparse.ArgumentParser(prog="python3 -m aidc", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--home", type=Path, default=default_home(), help="private state folder")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("init", help="create a laptop profile if missing")
    doctor_cmd = sub.add_parser("doctor", help="check resources and OpenCode CLI compatibility")
    doctor_cmd.add_argument("--runtime", action="store_true",
                            help="also check OpenCode storage, loopback and OpenRouter DNS without inference")
    render = sub.add_parser("render", help="convert Markdown or text into a new DOCX or PDF locally")
    render.add_argument("source", type=Path)
    render.add_argument("destination", type=Path)
    intake = sub.add_parser("intake", help="prepare a new local Git workspace from selected files")
    intake.add_argument("destination", type=Path)
    intake.add_argument("files", nargs="+", type=Path)
    deliver = sub.add_parser("deliver", help="export changed files from a passed job into a new directory")
    deliver.add_argument("job")
    deliver.add_argument("destination", type=Path)
    deliver.add_argument("--source", type=Path, help="another clean checkout at the exact recorded revision")
    compose = sub.add_parser("compose", help="combine reviewed workstreams into one dependency graph")
    compose.add_argument("workflow", type=Path)
    compose.add_argument("--output", type=Path, required=True)
    sub.add_parser("opencode", help="open the interactive OpenCode CLI in a fresh AIDC planning workspace")
    agents = sub.add_parser("agents", help="inspect and verify AIDC OpenCode profiles")
    agents.add_argument("--check", action="store_true", help="check agent discovery without inference")
    agents.add_argument("--isolated", action="store_true", help="check profiles in an offline Bubblewrap worker")
    agents.add_argument("--export", type=Path, help="create a fresh folder containing .opencode/agents")
    plan = sub.add_parser("plan", help="decompose a goal into a review-only task manifest")
    plan.add_argument("brief", type=Path)
    method = plan.add_mutually_exclusive_group(required=True)
    method.add_argument("--live", action="store_true", help="send goal and target names to OpenCode")
    method.add_argument("--from-opencode", type=Path, help="validate a saved proposal offline")
    method.add_argument("--print-request", action="store_true", help="show planner input locally for interactive use")
    plan.add_argument("--output", type=Path, help="also save a copy to a new file for editing")
    demo = sub.add_parser("demo", help="exercise the supervisor offline")
    smoke = sub.add_parser("smoke", help="test one throwaway task on OpenCode")
    run = sub.add_parser("run", help="run a trusted job on a local Git project")
    run.add_argument("repo", type=Path)
    run.add_argument("manifest", type=Path)
    for p in (demo, smoke, run):
        p.add_argument("--isolate-checks", action="store_true",
                       help="require Bubblewrap for verification, with no network or user home")
    for p in (smoke, run):
        p.add_argument("--live", action="store_true", required=True, help="permit a real provider call")
    sub.add_parser("usage", help="summarize recorded model usage for planners and workers")
    status = sub.add_parser("status", help="list recent jobs or inspect a job")
    status.add_argument("job", nargs="?")
    status.add_argument("--events", action="store_true", help="show last 50 transitions")
    resume = sub.add_parser("resume", help="resume an interrupted job")
    resume.add_argument("job")
    resume.add_argument("--live", action="store_true")
    panel = sub.add_parser("dashboard", help="start the local UI or export a demo snapshot")
    access = panel.add_mutually_exclusive_group()
    access.add_argument("--live-project", metavar="NAME", help="allow live controls for one registered plan")
    access.add_argument("--workspace", action="store_true", help="create and manage local dashboard projects")
    access.add_argument("--manage", metavar="MISSION", action="append",
                        help="manage this mission and derived drafts (repeatable)")
    panel.add_argument("--allow-model", action="append", default=[], metavar="PROVIDER/MODEL",
                       help="also allow this model for new drafts with --manage or --workspace (repeatable)")
    access.add_argument("--export", action="store_true", help="write a self-contained offline demo dashboard")
    panel.add_argument("--port", type=int, default=8765)
    experiments.arguments(sub)
    missions.arguments(sub)
    portfolio.arguments(sub)
    project = sub.add_parser("project", help="manage reviewed Git checkouts and task plans")
    ops = project.add_subparsers(dest="operation", required=True)
    ops.add_parser("list")
    add = ops.add_parser("add")
    add.add_argument("name")
    add.add_argument("repo", type=Path)
    add.add_argument("manifest", type=Path)
    add.add_argument("--isolate-checks", action="store_true")
    ops.add_parser("remove").add_argument("name")
    submit = ops.add_parser("queue")
    submit.add_argument("name")
    submit.add_argument("--live", action="store_true", required=True)
    dispatch = sub.add_parser("dispatch", help="claim one specific queued job by ID")
    dispatch.add_argument("job")
    dispatch.add_argument("--live", action="store_true")
    listing = sub.add_parser("queue", help="list waiting jobs in submission order")
    listing.add_argument("--report", action="store_true", help="export queue and recent outcomes as HTML")
    cancel = sub.add_parser("cancel", help="cancel a waiting job before dispatch")
    cancel.add_argument("job")
    work = sub.add_parser("work", help="process one snapshot of eligible queued jobs")
    work.add_argument("--live", action="store_true", help="also allow queued provider jobs")
    work.add_argument("--limit", type=int, help="maximum number of jobs to claim")
    work.add_argument("--pick", action="append", metavar="JOB", default=[],
                      help="run only selected jobs in this order (repeatable, prefix recovery IDs with recover:)")
    for p in (demo, run, smoke, resume, work, dispatch):
        modes = p.add_mutually_exclusive_group()
        if p in (demo, run, smoke):
            modes.add_argument("--enqueue", action="store_true", help="save a job for a later work batch")
        modes.add_argument("--background", action="store_true", help="run in a separate Linux session")
        modes.add_argument("--service", action="store_true", help="use a resource-limited systemd user service")
    stop = sub.add_parser("stop", help="request an orderly interruption of a running job")
    stop.add_argument("job")
    sub.add_parser("reconcile", help="mark abandoned jobs interrupted under the supervisor lock")
    args = parser.parse_args(argv)
    if args.action == "dashboard" and args.allow_model and not (args.manage or args.workspace):
        parser.error("--allow-model requires --manage or --workspace")
    if getattr(args, "limit", None) is not None and args.limit < 1:
        parser.error("--limit must be positive")
    return args


def open_run(home, key):
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}", key):
        raise Problem("Use a job ID shown by status")
    return Run(home / "jobs" / key)


async def launch(run, cfg, exe, sandbox=None):
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    loop.add_signal_handler(signal.SIGTERM, task.cancel)
    work = asyncio.create_task(Supervisor(run, cfg, exe, sandbox=sandbox).execute())
    try:
        while not work.done():
            await asyncio.wait([work], timeout=.2)
            if not work.done() and run.stop_requested():
                work.cancel()
                break
        return await work
    finally:
        if not work.done():
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)
        loop.remove_signal_handler(signal.SIGTERM)


def reconcile(home):
    # Only the lock owner can conclude that another job has lost its supervisor.
    with exclusive(home):
        count = 0
        for db in sorted((home / "jobs").glob("*/run.db")):
            run = open_run(home, db.parent.name)
            try:
                if run.state() in {"RUNNING", "VERIFYING", "PENDING"}:
                    print("Recovering", run.path.name)
                    run.interrupt()
                    count += 1
                if run.state() == "INTERRUPTED":
                    run.control(False)
            finally:
                run.close()
        print("Abandoned jobs marked interrupted", count)
    return 0


def submission(home, args, cfg):
    if args.action == "run":
        source = args.repo.expanduser().resolve()
        if home.is_relative_to(source) or source.is_relative_to(home):
            raise Problem("Use separate directories for the source and AIDC state")
        spec = json.loads(args.manifest.expanduser().read_text())
    else:
        source, spec = sample(home, args.action == "smoke")
    validate(spec)
    return dict(spec=spec, source=str(source), base=revision(source), mode=args.action,
                model=cfg["model"], isolate_checks=args.isolate_checks, require_service=args.service,
                attempts={"smoke": 1, "demo": 2}.get(args.action, cfg["attempts"]))


def prepare(home, args, cfg, run):
    meta = run.meta()
    if run.state() == "REPAIR_PENDING":
        raise Problem("Review the pending repairs in the dashboard before resuming")
    if run.state() == "QUEUED" and (reason := portfolio.hold(home, run.path.name)):
        raise Problem(reason)
    missions.verify(home, cfg, meta, run.path.name)
    if run.state() != "QUEUED" and meta.get("policy", {}).get("recover_abandoned"):
        # Check before changing job control state. The supervisor lock prevents competing starts.
        with run.worker_lease():
            pass
    if meta.get("require_service") and not args.service:
        raise Problem("Resume this managed job with --service")
    if "project" in meta:
        projects.verify(home, meta, cfg)
    exe = None
    if meta["mode"] != "demo":
        if not args.live:
            raise Problem("Add --live to run a provider job")
        usage.admit(home, cfg)
        quota.admit(home, meta["model"])
        if cfg.get("isolate_workers") or run.isolated_workers():
            isolation.probe_worker(home)
        exe = live_executable(cfg, home)
    sandbox = isolation.probe(home) if meta.get("isolate_checks") else None
    if "project" not in meta and revision(Path(meta["source"])) != meta["base"]:
        raise Problem("Source revision changed. Restore it before dispatch")
    return exe, sandbox


def execute(run, home, cfg, exe, sandbox, worker):
    meta = run.meta()
    print("Source", meta["source"], "at", meta["base"], flush=True)
    if exe:
        if meta.get("policy", {}).get("models"):
            print("Model overrides", json.dumps(meta["policy"]["models"]), flush=True)
        print("Live OpenCode run with", meta["model"],
              "— use only trusted, non-sensitive projects", flush=True)
    run.control(True)
    try:
        if worker:
            background.redirect(run.path / "supervisor.log", f"Job {run.path.name}")
        ok = asyncio.run(launch(run, cfg, exe, sandbox))
    finally:
        run.control(False)
    if "mission" in meta and run.state() != "REPAIR_PENDING":
        missions.finished(home, run)
    run.status()
    if exe and (cooldown := quota.active(home, meta["model"])):
        print(cooldown)
    print("Report", report.write(run), flush=True)
    return 2 if run.state() == "REPAIR_PENDING" else (0 if ok else 1)


def main(argv=None, *, worker=False):
    os.umask(0o077)
    argv = sys.argv[1:] if argv is None else argv
    args = arguments(argv)
    if getattr(args, "background", False) and not worker:
        return background.start(argv)
    home = args.home.expanduser().resolve()
    if getattr(args, "service", False) and not worker:
        command, unit = service.command(args, home)
        return background.start(argv, command=command, unit=unit, env=service.manager_env())
    if args.action == "dashboard":
        from .dashboard import launch_panel
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        return launch_panel(home, args)
    if args.action == "experiment":
        return experiments.cli(home, args)
    if args.action == "render":
        from .files import render
        return render(args.source, args.destination)
    if args.action == "intake":
        from .files import intake
        return intake(home, args.destination, args.files)
    if args.action == "deliver":
        from .files import deliver
        with closing(open_run(home, args.job)) as run:
            missions.verify(home, None, run.meta(), run.path.name, delivery=True)
            return deliver(run, args.destination, args.source)
    if args.action == "queue":
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        queue.show(home, args.report)
        return 0
    if args.action == "cancel":
        with closing(open_run(home, args.job)) as run:
            if not run.leave_queue(cancel=True):
                raise Problem("Only queued jobs can be cancelled. Use stop for an active job")
        return 0
    if args.action == "stop":
        run = open_run(home, args.job)
        try:
            run.request_stop()
        finally:
            run.close()
        return 0
    if args.action == "reconcile":
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        return reconcile(home)
    if args.action == "usage":
        from .usage import show
        show(home)
        return 0
    if args.action == "status":
        keys = [args.job] if args.job else sorted((p.parent.name for p in
                    (home / "jobs").glob("*/run.db")), reverse=True)[:10]
        if not keys:
            print("No recorded jobs. Try python3 -m aidc demo")
        for key in keys:
            run = open_run(home, key)
            try:
                run.status(50 if args.events else 0)
            finally:
                run.close()
        return 0
    cfg = load_config(home, create=args.action == "init")
    if args.action == "compose":
        from .compose import write
        return write(args.workflow, args.output)
    if args.action == "opencode":
        from .agents import interactive
        return interactive(home, cfg)
    if args.action == "agents":
        from . import agents
        return agents.cli(home, cfg, args)
    if args.action == "plan":
        from . import planner
        if args.print_request or args.from_opencode:
            return planner.handoff(args)
        with exclusive(home):
            return asyncio.run(planner.propose(home, cfg, args.brief, args.output))
    if args.action == "portfolio":
        return portfolio.cli(home, args, queue.drain, prepare, execute)
    if args.action == "mission":
        return missions.cli(home, cfg, args)
    if args.action == "project":
        return projects.cli(home, cfg, args)
    if args.action in {"init", "doctor"}:
        ready = doctor(home, cfg, probe=args.action == "doctor")
        if args.action == "doctor":
            if args.runtime:
                ready = check_runtime(cfg["model"]) and ready
            cooldown = quota.active(home, cfg["model"])
            if cooldown:
                print(cooldown)
                ready = False
        return 0 if ready else 2
    if getattr(args, "enqueue", False):
        if resources(home)["disk"] < 1:
            raise Problem("Free at least 1 GiB on the state volume")
        with closing(Run.create(home, submission(home, args, cfg), queued=True, quiet=True)) as run:
            print("Queued", run.path.name, run.meta()["spec"]["title"])
        return 0
    if args.service:
        service.verify(cfg)
    with exclusive(home):
        if args.action == "work":
            return queue.drain(home, args, cfg, worker, prepare, execute)
        if resources(home)["disk"] < 1:
            raise Problem("Free at least 1 GiB on the state volume")
        if args.action == "dispatch":
            with closing(open_run(home, args.job)) as run:
                if run.state() != "QUEUED":
                    raise Problem("Only a waiting job can be dispatched")
                exe, sandbox = prepare(home, args, cfg, run)
                if not run.leave_queue(managed=args.service):
                    raise Problem("Job left the queue before dispatch")
                return execute(run, home, cfg, exe, sandbox, worker)
        if args.action == "resume":
            with closing(open_run(home, args.job)) as run:
                if run.state() == "QUEUED":
                    raise Problem("Use work to dispatch a queued job")
                if run.state() in {"PASSED", "FAILED", "CANCELLED"}:
                    raise Problem("Job already finished. Submit a new job instead")
                exe, sandbox = prepare(home, args, cfg, run)
                return execute(run, home, cfg, exe, sandbox, worker)
        exe = None
        if args.action in {"run", "smoke"}:
            usage.admit(home, cfg)
            quota.admit(home, cfg["model"])
            if cfg.get("isolate_workers"):
                isolation.probe_worker(home)
        sandbox = isolation.probe(home) if args.isolate_checks else None
        meta = submission(home, args, cfg) if args.action == "run" else None
        if args.action in {"run", "smoke"}:
            exe = live_executable(cfg, home)
        with closing(Run.create(home, meta or submission(home, args, cfg))) as run:
            return execute(run, home, cfg, exe, sandbox, worker)


def entry(*, worker=False):
    try:
        sys.exit(main(worker=worker))
    except (Problem, OSError, ValueError, sqlite3.Error) as e:
        print("Error —", e, file=sys.stderr)
        sys.exit(2)
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("Interrupted. Inspect the job with status", file=sys.stderr)
        sys.exit(130)


if __name__ == "__main__":
    entry()
