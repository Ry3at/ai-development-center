"""CLI for running, resuming and inspecting local jobs."""
import argparse
import asyncio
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
from . import background, isolation, quota, report, service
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
    status = sub.add_parser("status", help="list recent jobs or inspect a job")
    status.add_argument("job", nargs="?")
    status.add_argument("--events", action="store_true", help="show last 50 transitions")
    resume = sub.add_parser("resume", help="resume an interrupted job")
    resume.add_argument("job")
    resume.add_argument("--live", action="store_true")
    for p in (demo, run, smoke, resume):
        modes = p.add_mutually_exclusive_group()
        modes.add_argument("--background", action="store_true", help="run in a separate Linux session")
        modes.add_argument("--service", action="store_true", help="use a resource-limited systemd user service")
    stop = sub.add_parser("stop", help="request an orderly interruption of a running job")
    stop.add_argument("job")
    sub.add_parser("reconcile", help="mark abandoned jobs interrupted under the supervisor lock")
    return parser.parse_args(argv)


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
    if args.service:
        service.verify(cfg)
    with exclusive(home):
        if resources(home)["disk"] < 1:
            raise Problem("Free at least 1 GiB on the state volume")
        exe = None
        sandbox = None
        if args.action == "resume":
            run = open_run(home, args.job)
            try:
                meta = run.meta()
                if run.state() in {"PASSED", "FAILED"}:
                    raise Problem("Job already finished. Submit a new job instead")
                if meta.get("require_service") and not args.service:
                    raise Problem("Resume this managed job with --service")
                if meta["mode"] != "demo":
                    if not args.live:
                        raise Problem("Add --live to resume a provider job")
                    quota.admit(home, meta["model"])
                    exe = live_executable(cfg, home)
                if meta.get("isolate_checks"):
                    sandbox = isolation.probe(home)
                if revision(Path(meta["source"])) != meta["base"]:
                    raise Problem("Source revision changed. Restore it before resuming")
            except Exception:
                run.close()
                raise
        else:
            if args.action in {"run", "smoke"}:
                quota.admit(home, cfg["model"])
            if args.isolate_checks:
                sandbox = isolation.probe(home)
            if args.action == "run":
                source = args.repo.expanduser().resolve()
                if home.is_relative_to(source) or source.is_relative_to(home):
                    raise Problem("Use separate directories for the source and AIDC state")
                spec = json.loads(args.manifest.expanduser().read_text())
                validate(spec)
                base = revision(source)
                exe = live_executable(cfg, home)
            else:
                if args.action == "smoke":
                    exe = live_executable(cfg, home)
                source, spec = sample(home, args.action == "smoke")
                validate(spec)
                base = revision(source)
            attempts = {"smoke": 1, "demo": 2}.get(args.action, cfg["attempts"])
            meta = dict(spec=spec, source=str(source), base=base, mode=args.action, model=cfg["model"],
                        attempts=attempts, isolate_checks=args.isolate_checks, require_service=args.service)
            run = Run.create(home, meta)
        try:
            print("Source", run.meta()["source"], "at", run.meta()["base"], flush=True)
            if exe:
                print("Live OpenCode run with", run.meta()["model"],
                      "— use only trusted, non-sensitive projects", flush=True)
            run.control(True)
            try:
                if worker:
                    background.redirect(run)
                ok = asyncio.run(launch(run, cfg, exe, sandbox))
            finally:
                run.control(False)
            run.status()
            if exe and (cooldown := quota.active(home, run.meta()["model"])):
                print(cooldown)
            print("Report", report.write(run))
            return 0 if ok else 1
        finally:
            run.close()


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
