"""Linux host profiling and validation. No keys are stored by this module."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from .limits import GIB, constrained

BUNDLED_CLI = "/usr/share/opencode/opencode-cli"
MODEL = "openrouter/nvidia/nemotron-3.5-super-vl:free"


class Problem(Exception):
    """Expected, actionable failure."""


DEFAULT_LIMITS = {"cpu_percent": 400, "memory_mib": 12288, "tasks": 512}


def service_limits(cfg):
    values = cfg.get("service_limits", {})
    if not isinstance(values, dict) or values.keys() - DEFAULT_LIMITS.keys():
        raise Problem("service_limits accepts cpu_percent, memory_mib and tasks")
    policy = DEFAULT_LIMITS | values
    for name, low, high in (("cpu_percent", 10, 65536), ("memory_mib", 512, 1048576),
                            ("tasks", 32, 1048576)):
        if type(policy[name]) is not int or not low <= policy[name] <= high:
            raise Problem(f"service_limits.{name} must be an integer from {low} to {high}")
    return policy


def resources(home):
    mem = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, rest = line.split(":", 1)
            if key in {"MemTotal", "MemAvailable"}:
                mem[key] = int(rest.split()[0]) * 1024
    except (OSError, ValueError):
        pass
    host = dict(cpu=len(os.sched_getaffinity(0)), ram=mem.get("MemTotal", 0) / GIB,
                available=mem.get("MemAvailable", 0) / GIB, disk=shutil.disk_usage(home).free / GIB)
    return constrained(host)


def capacity(r):
    # This is an upper bound for remote inference, not an estimate of GPU capacity.
    return 2 if (r["cpu"] >= 4 and r["ram"] >= 11 and
                 r["available"] >= 5 and r["disk"] >= 5 and r.get("tasks_free", 128) >= 128) else 1


def defaults(r):
    return dict(model=MODEL, opencode="opencode", workers=capacity(r),
                attempts=2, idle_seconds=300, task_seconds=1800, check_seconds=180)


def valid_model(model):
    return isinstance(model, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]*\/[a-zA-Z0-9._:/-]+", model) is not None


def load_config(home, create=False):
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = home / "config.json"
    default = defaults(resources(home))
    if create and not file.exists():
        with file.open("x", encoding="utf-8") as f:
            json.dump(default, f, indent=2)
            f.write("\n")
        print("Created", file)
    cfg = json.loads(file.read_text()) if file.exists() else default
    optional = {"service_limits", "job_token_limit", "daily_token_limit", "daily_cost_limit_usd", "isolate_workers"}
    if not isinstance(cfg, dict) or set(cfg) - optional != set(default):
        raise Problem(f"Expected these fields in {file} — {', '.join(default)}")
    if type(cfg.get("isolate_workers", False)) is not bool:
        raise Problem("isolate_workers must be a boolean")
    for key in ("job_token_limit", "daily_token_limit"):
        limit = cfg.get(key, 1)
        if type(limit) is not int or not 1 <= limit <= 10**12:
            raise Problem(f"{key} must be an integer from 1 to 1000000000000")
    cost = cfg.get("daily_cost_limit_usd", 1)
    if type(cost) not in (int, float) or not 0 < cost <= 10**6:
        raise Problem("daily_cost_limit_usd must be positive and at most 1000000")
    if "service_limits" in cfg:
        service_limits(cfg)
    if not valid_model(cfg["model"]):
        raise Problem("Use a provider/model identifier in config.json")
    if not isinstance(cfg["opencode"], str) or not cfg["opencode"].strip():
        raise Problem("opencode must be an executable name or absolute path")
    if "/" in cfg["opencode"] and not Path(cfg["opencode"]).is_absolute():
        raise Problem("Use an absolute path for the OpenCode executable")
    for key, upper in dict(workers=2, attempts=4, idle_seconds=7200, task_seconds=14400,
                           check_seconds=3600).items():
        if type(cfg[key]) is not int or not 1 <= cfg[key] <= upper:
            raise Problem(f"{key} must be an integer from 1 to {upper}")
    if cfg["idle_seconds"] > cfg["task_seconds"]:
        raise Problem("idle_seconds cannot exceed task_seconds")
    return cfg


def _probe(executable, home):
    # Help can initialize logs and a database. Keep those out of the user's profile.
    with tempfile.TemporaryDirectory(dir=home, prefix="probe-") as tmp:
        env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
        env.update(HOME=tmp, OPENCODE_DISABLE_AUTOUPDATE="true", NO_COLOR="1")
        try:
            return subprocess.run([executable, "run", "--help"], cwd=tmp, env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL, timeout=15)
        except subprocess.TimeoutExpired as e:
            raise Problem("OpenCode help timed out") from e


def live_executable(cfg, home):
    name = cfg["opencode"]
    executable = shutil.which(name)
    if not executable:
        raise Problem("OpenCode was not found. Check PATH or set opencode in config.json")
    executable = os.path.abspath(executable)
    p = _probe(executable, home)
    # Ubuntu's desktop package ships a Rune launcher and a separate CLI.
    if name == "opencode" and b"Rune tooling" in p.stdout and shutil.which(BUNDLED_CLI):
        executable = BUNDLED_CLI
        p = _probe(executable, home)
    required = ("--standalone", "--model", "--format", "--agent")
    missing = [s for s in required if s.encode() not in p.stdout]
    if p.returncode or missing:
        raise Problem("Incompatible OpenCode run interface. Check opencode run --help. "
                      "Required flags " + ", ".join(required))
    return executable


def doctor(home, cfg, probe=True):
    r = resources(home)
    print(f"Python {sys.version.split()[0]}   Git {shutil.which('git') or 'MISSING'}")
    print(f"Effective CPU slots {r['cpu']}   RAM {r['ram']:.1f} GiB   Available {r['available']:.1f} GiB"
          f"   Disk free {r['disk']:.1f} GiB")
    if "tasks_free" in r:
        print(f"Available cgroup task slots {r['tasks_free']}")
    print(f"State {home}\nModel {cfg['model']}")
    print(f"Workers configured {cfg['workers']}   Effective now {min(cfg['workers'],capacity(r))}")
    if not shutil.which("git"):
        raise Problem("Install Git before running jobs")
    if r["disk"] < 1:
        raise Problem("Free at least 1 GiB on the state volume")
    if probe:
        try:
            print("OpenCode CLI compatible", live_executable(cfg, home))
            print("Provider authentication and model availability are untested. Use smoke --live.")
        except Problem as e:
            print("Offline mode ready. Live mode unavailable.", e)
            return False
    return True
