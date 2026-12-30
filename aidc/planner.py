"""Plan in an empty directory. Only local policy supplies executable checks."""
import asyncio
import json
from pathlib import Path
import signal
import tempfile
import threading
import time
import uuid

from . import agents, isolation, quota, usage as meters
from .config import Problem, live_executable, resources
from .process import Capture, execute
from .spec import require, validate
from .store import save


def unique_fields(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate field in model output")
    return result


class Proposal(Capture):
    def __init__(self):
        super().__init__(True)
        self.reply = ""

    def assistant_text(self, msg):
        super().assistant_text(msg)
        self.reply += msg[:max(0, 65537 - len(self.reply))]

    def decode(self):
        require(not self.kinds.get("tool_use"), "Unexpected tool use by planner")
        require(len(self.reply) <= 65536, "Planner output too large")
        text = self.reply.strip()
        if text.startswith(("```json\n", "```\n")) and text.endswith("```"):
            text = text.split("\n", 1)[1][:-3]
        try:
            return json.loads(text, object_pairs_hook=unique_fields)
        except (ValueError, RecursionError):
            raise Problem("Planner did not return valid JSON") from None


def prompt(brief):
    require(isinstance(brief, dict) and set(brief) - {"roles"} == {"title", "goal", "targets", "checks"},
            "Brief requires title, goal, targets and checks")
    targets = brief["targets"]
    require(isinstance(targets, dict) and 1 <= len(targets) <= 32, "Provide 1 to 32 targets with checks")
    if "roles" in brief:
        roles = brief["roles"]
        require(isinstance(roles, dict) and set(roles) == set(targets)
                and all(isinstance(role, str) and role in agents.WORKERS for role in roles.values()),
                "Assign one known editing specialist per target")
    # Apply ordinary path, prompt and argv validation before any model traffic.
    validate(dict(title=brief["title"], checks=brief["checks"], tasks=[
        dict(id=f"target{i}", files=[name], depends_on=[], prompt=brief["goal"], checks=checks)
        for i, (name, checks) in enumerate(targets.items())]))
    data = dict(goal=brief["goal"], files=list(targets))
    if "roles" in brief:
        data["roles"] = brief["roles"]
    data = json.dumps(data, ensure_ascii=False)
    require(len(data.encode()) < 100000, "Brief too large")
    return ("Decompose this goal into small independent coding tasks for separate workers. "
            "Use no tools and do not implement anything. Return only a JSON array, no prose. "
            'Each object has exactly {"id":"short_name","files":["path"],"depends_on":[],'
            '"prompt":"standalone instructions for this worker"}. '
            "Use lowercase ASCII identifiers starting with a letter, at most 40 characters. "
            "Assign every listed path exactly once. Prefer one task per file. "
            "Use prerequisite task IDs in depends_on when importing other workers' results. "
            "Never group files with different roles. Do not output roles. No cycles, checks, shell commands or extra fields. Input follows.\n" + data)


def assemble(brief, items):
    require(isinstance(items, list) and 1 <= len(items) <= 32, "Expected a task array")
    tasks = []
    remaining = dict(brief["targets"])
    for item in items:
        require(isinstance(item, dict) and set(item) == {"id", "prompt", "files", "depends_on"},
                "Unexpected planner task fields")
        files = item["files"]
        require(isinstance(files, list) and 1 <= len(files) <= 32, "Expected task files")
        checks = []
        for name in files:
            require(isinstance(name, str) and name in remaining, "Unknown or repeated planner target")
            for check in remaining.pop(name):
                if check not in checks:
                    checks.append(check)
        task = dict(item, checks=checks)
        if "roles" in brief:
            roles = {brief["roles"][name] for name in files}
            require(len(roles) == 1, "Planner grouped files assigned to different specialists")
            task["role"] = roles.pop()
        tasks.append(task)
    require(not remaining, "Planner omitted a required target")
    spec = dict(title=brief["title"], tasks=tasks, checks=brief["checks"])
    spec["tasks"] = list(validate(spec).values())
    return spec


def handoff(args):
    """Import interactive OpenCode output through the same trust boundary as live planning."""
    brief = json.loads(args.brief.expanduser().read_text())
    request = prompt(brief)
    if args.print_request:
        require(not args.output, "Use --print-request without --output")
        print(request)
        return 0
    require(args.output, "Choose a new --output manifest for the imported proposal")
    spec = imported(brief, args.from_opencode)
    with args.output.expanduser().open("x", encoding="utf-8") as file:
        json.dump(spec, file, indent=2)
        file.write("\n")
    print("Review draft", args.output, "· no model calls or workers launched")
    return 0


def imported(brief, path):
    with path.expanduser().open(encoding="utf-8") as file:
        capture = Proposal()
        capture.assistant_text(file.read(65537))
    require(not capture.raw, "Refusing simulated tool calls in a proposal")
    return assemble(brief, capture.decode())


async def generate(home, cfg, brief, context=""):
    reply, folder = await ask(home, cfg, prompt(brief) + context, specialist="roles" in brief)
    return assemble(brief, reply), folder


async def ask(home, cfg, message, *, specialist=True, meter=None):
    """Run one metered, JSON-only planning turn from an empty directory."""
    require(len(message.encode()) < 128000 and "\0" not in message, "Planning request too large or invalid")
    if resources(home)["disk"] < 1:
        raise Problem("Free at least 1 GiB on the state volume")
    model = cfg["model"]
    meters.admit(home, cfg)
    quota.admit(home, model)
    isolated = cfg.get("isolate_workers", False)
    if isolated:
        isolation.probe_worker(home)
    profile = "aidc-planner" if specialist else "plan"
    cmd = [live_executable(cfg, home), "run", "--standalone", "--format", "json",
           "--model", model, "--agent", profile, message]
    folder = home / "plans" / uuid.uuid4().hex
    folder.mkdir(parents=True, mode=0o700)
    print("Planning with", model, "·", folder.name, flush=True)
    capture = Proposal()
    started = time.time()
    result = None
    usage = dict(model=model, started=started, complete=False, usage=vars(capture.usage), events=capture.kinds)
    save(folder / "usage.json", json.dumps(usage).encode())
    loop = asyncio.get_running_loop()
    # Dashboard planning runs in a worker thread. The web server owns its process signals.
    standalone = threading.current_thread() is threading.main_thread()
    if standalone:
        loop.add_signal_handler(signal.SIGTERM, asyncio.current_task().cancel)
    try:
        with tempfile.TemporaryDirectory(prefix="aidc-plan-") as tmp:
            work = Path(tmp)
            if specialist:
                agents.install(work, ["planner"])
                work = work / "workspace"
                work.mkdir()
            if isolated:
                profiles = Path(tmp) / ".opencode/agents" if specialist else None
                cmd = isolation.worker_command(work, cmd, profiles=profiles)
            result = await execute(cmd, work, cfg["task_seconds"], idle=cfg["idle_seconds"],
                                   live=not isolated, agent=True, capture=capture)
    finally:
        if standalone:
            loop.remove_signal_handler(signal.SIGTERM)
        usage["complete"] = result is not None
        save(folder / "usage.json", json.dumps(usage, indent=2).encode())
        if meter:
            meter(capture.usage)
        if capture.usage.steps:
            print("OpenCode", capture.usage.summary())
    if result.reason:
        if result.reason == "RATE_LIMIT" and result.retry_at:
            quota.remember(home, model, result.retry_at)
        raise Problem("Planner failed — " + result.reason)
    return capture.decode(), folder


async def propose(home, cfg, brief_path, output=None):
    brief = json.loads(brief_path.expanduser().read_text())
    if output and (output.exists() or output.is_symlink() or not output.parent.is_dir()):
        raise Problem("Choose a new output file in an existing directory")
    spec, folder = await generate(home, cfg, brief)
    data = (json.dumps(spec, indent=2) + "\n").encode()
    save(folder / "manifest.json", data)
    print("Review draft", folder / "manifest.json")
    if output:
        with output.open("xb") as stream:
            stream.write(data)
        print("Saved copy", output)
    print(len(spec["tasks"]), "tasks · no workers launched. Review prompts, dependencies and checks before registration.")
    return 0
