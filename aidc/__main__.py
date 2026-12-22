"""CLI for running, resuming and inspecting local jobs."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import signal
import sys

from . import __version__
from .config import Problem, doctor, live_executable, load_config, resources
from .demo import sample
from .engine import Supervisor
from .spec import validate
from .store import exclusive, Run
from . import report
from .workspace import revision


def arguments(argv):
    parser = argparse.ArgumentParser(prog="python3 -m aidc", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("XDG_STATE_HOME") or
                        Path.home() / ".local/state") / "aidc", help="private state folder")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("init", help="create a laptop profile if missing")
    sub.add_parser("doctor", help="check resources and OpenCode CLI compatibility")
    sub.add_parser("demo", help="exercise the supervisor offline")
    smoke = sub.add_parser("smoke", help="test one throwaway task on OpenCode")
    run = sub.add_parser("run", help="run a trusted job on a local Git project")
    run.add_argument("repo", type=Path)
    run.add_argument("manifest", type=Path)
    for p in (smoke, run):
        p.add_argument("--live", action="store_true", required=True, help="permit a real provider call")
    status = sub.add_parser("status", help="list recent jobs or inspect a job")
    status.add_argument("job", nargs="?")
    status.add_argument("--events", action="store_true", help="show last 50 transitions")
    resume = sub.add_parser("resume", help="resume an interrupted job")
    resume.add_argument("job")
    resume.add_argument("--live", action="store_true")
    return parser.parse_args(argv)


def open_run(home, key):
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}", key):
        raise Problem("Use a job ID shown by status")
    return Run(home / "jobs" / key)


async def launch(run, cfg, exe):
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    loop.add_signal_handler(signal.SIGTERM, task.cancel)
    try:
        return await Supervisor(run, cfg, exe).execute()
    finally:
        loop.remove_signal_handler(signal.SIGTERM)


def main(argv=None):
    os.umask(0o077)
    args = arguments(argv)
    home = args.home.expanduser().resolve()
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
        return 0 if doctor(home, cfg, probe=args.action == "doctor") else 2
    with exclusive(home):
        if resources(home)["disk"] < 1:
            raise Problem("Free at least 1 GiB on the state volume")
        exe = None
        if args.action == "resume":
            run = open_run(home, args.job)
            try:
                meta = run.meta()
                if run.state() in {"PASSED", "FAILED"}:
                    raise Problem("Job already finished. Submit a new job instead")
                if meta["mode"] != "demo":
                    if not args.live:
                        raise Problem("Add --live to resume a provider job")
                    exe = live_executable(cfg, home)
                if revision(Path(meta["source"])) != meta["base"]:
                    raise Problem("Source revision changed. Restore it before resuming")
            except Exception:
                run.close()
                raise
        else:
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
                        attempts=attempts)
            run = Run.create(home, meta)
        try:
            print("Source", run.meta()["source"], "at", run.meta()["base"], flush=True)
            if exe:
                print("Live OpenCode run with", run.meta()["model"],
                      "— use only trusted, non-sensitive projects", flush=True)
            ok = asyncio.run(launch(run, cfg, exe))
            run.status()
            print("Report", report.write(run))
            return 0 if ok else 1
        finally:
            run.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Problem, OSError, ValueError) as e:
        print("Error —", e, file=sys.stderr)
        sys.exit(2)
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("Interrupted. Inspect the job with status", file=sys.stderr)
        sys.exit(130)
