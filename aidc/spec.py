"""Validate trusted, user-supplied job manifests before launching anything."""
from pathlib import PurePosixPath
import re

from .config import Problem
from .agents import ROLES


def require(condition, reason):
    if not condition:
        raise Problem(reason)


def validate(spec):
    require(isinstance(spec, dict) and set(spec) == {"title", "tasks", "checks"},
            "Manifest requires exactly title, tasks and checks")
    require(isinstance(spec["title"], str) and 0 < len(spec["title"]) <= 150 and
            spec["title"].isprintable(), "Invalid title")
    items = spec["tasks"]
    require(isinstance(items, list) and 1 <= len(items) <= 32, "Provide 1 to 32 tasks")
    by_id, owned = {}, set()
    for task in items:
        require(isinstance(task, dict) and set(task) - {"role"} == {"id", "prompt", "depends_on", "files", "checks"},
                "Each task needs id, prompt, depends_on, files and checks")
        role = task.get("role", "build")
        require(isinstance(role, str) and role in ROLES, "Unknown AIDC task role")
        key = task["id"]
        require(isinstance(key, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", key)
                and key not in by_id, "Invalid or duplicate task id")
        by_id[key] = task
        prompt = task["prompt"]
        require(isinstance(prompt, str) and 0 < len(prompt.strip()) <= 16000 and "\0" not in prompt,
                f"Invalid prompt in {key}")
        deps = task["depends_on"]
        require(isinstance(deps, list) and all(isinstance(d, str) for d in deps)
                and len(set(deps)) == len(deps), f"Invalid dependencies in {key}")
        files = task["files"]
        if role in {"gate", "review"}:
            require(files == [] and deps, f"{role} requires prerequisites and no editable files")
            continue
        require(isinstance(files, list) and 1 <= len(files) <= 64, f"Declare target files in {key}")
        for path in files:
            require(isinstance(path, str) and path and len(path) <= 256 and path.isprintable()
                    and "\\" not in path, "Invalid target path")
            parts = path.split("/")
            require(not any(p in {"", ".", ".."} or p.lower() == ".git" or
                            p.lower().startswith(".env") for p in parts), "Unsafe target path")
            p = PurePosixPath(path)
            require(p not in owned and all(p not in x.parents and x not in p.parents for x in owned),
                    "Target paths must be disjoint")
            owned.add(p)
    for entry in [*items, spec]:
        checks = entry["checks"]
        require(isinstance(checks, list) and 1 <= len(checks) <= 12, "Require 1 to 12 checks per stage")
        for argv in checks:
            require(isinstance(argv, list) and 1 <= len(argv) <= 64 and
                    all(isinstance(s, str) and 0 < len(s) <= 2048 and "\0" not in s for s in argv),
                    "Checks must be nonempty arrays of arguments")
    order = []
    remaining = list(by_id)
    while remaining:
        ready = [k for k in remaining if set(by_id[k]["depends_on"]).issubset(order)]
        require(ready, "Unknown dependency or cyclic graph")
        order.extend(ready)
        remaining = [k for k in remaining if k not in ready]
    return {k: by_id[k] for k in order}


def ancestors(tasks, key):
    needed = set(tasks[key]["depends_on"])
    for k in reversed(tasks):
        if k in needed:
            needed.update(tasks[k]["depends_on"])
    return [k for k in tasks if k in needed]
