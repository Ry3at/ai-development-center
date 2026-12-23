"""One transient systemd user unit per explicit service submission."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from .config import Problem, load_config, service_limits
from .limits import missing_limits


def properties(cfg):
    policy = service_limits(cfg)
    return ["UMask=0077", "NoNewPrivileges=yes", "KillMode=mixed", "TimeoutStopSec=30s",
            "Restart=no", "OOMPolicy=kill", f"CPUQuota={policy['cpu_percent']}%",
            f"MemoryMax={policy['memory_mib']}M", f"TasksMax={policy['tasks']}"]


def verify(cfg):
    missing = missing_limits(service_limits(cfg))
    if missing:
        raise Problem("Cannot confirm requested cgroup limits — " + ", ".join(missing))


def check_manager():
    if not shutil.which("systemd-run") or not shutil.which("systemctl"):
        raise Problem("Service mode requires systemd-run and systemctl")
    try:
        check = subprocess.run(["systemctl", "--user", "--no-pager", "show", "--property=Version"],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=5, env=manager_env())
    except subprocess.TimeoutExpired as e:
        raise Problem("The systemd user manager did not respond") from e
    if check.returncode:
        raise Problem("Cannot reach the systemd user manager. Use --background for an unmanaged job.")


def command(args, home):
    cfg = load_config(home)
    policy = properties(cfg)
    check_manager()
    unit = "aidc-" + uuid.uuid4().hex + ".service"
    # Pass only the original task selection. The user's service manager supplies its
    # environment. No prompts, API keys or shell startup scripts enter unit arguments.
    child = [sys.executable, "-m", "aidc.background", "--home", str(home), args.action]
    if args.action == "run":
        child.extend([str(args.repo.expanduser().resolve()), str(args.manifest.expanduser().resolve())])
    if args.action == "work" and args.limit is not None:
        child.extend(["--limit", str(args.limit)])
    if args.action == "work":
        for key in args.pick:
            child.extend(["--pick", key])
    if args.action in {"resume", "dispatch"}:
        child.append(args.job)
    if getattr(args, "isolate_checks", False):
        child.append("--isolate-checks")
    if getattr(args, "live", False):
        child.append("--live")
    child.append("--service")
    root = Path(__file__).resolve().parents[1]
    command = ["systemd-run", "--user", "--pipe", "--wait", "--collect", "--quiet",
               "--no-ask-password", "--service-type=exec", "--expand-environment=no",
               f"--unit={unit}", f"--working-directory={root}"]
    command.extend(f"--property={item}" for item in policy)
    return [*command, "--", *child], unit


def manager_env():
    keys = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "XDG_RUNTIME_DIR",
            "DBUS_SESSION_BUS_ADDRESS")
    return {k: os.environ[k] for k in keys if k in os.environ}
