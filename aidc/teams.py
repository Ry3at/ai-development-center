"""Local specialist selection, dependency completion and dispatch for guided missions."""
from pathlib import PurePosixPath
import re

from .spec import ancestors, validate


def specialist(name):
    """Conservative path-based defaults. An explicit brief role map wins."""
    path = PurePosixPath(name.lower())
    if path.stem.startswith("test_") or path.stem.endswith(("_test", ".spec", ".test")) or "tests" in path.parts:
        return "qa"
    if path.stem in {"architecture", "design", "adr"}:
        return "architect"
    if path.suffix in {".md", ".rst", ".txt", ".adoc", ".tex"}:
        return "documents"
    if path.name in {"dockerfile", "makefile"} or path.suffix in {".yml", ".yaml", ".sh", ".tf"}:
        return "operations"
    if path.suffix in {".csv", ".tsv", ".json", ".jsonl", ".sql"}:
        return "data"
    if set(re.split("[^a-z]+", path.stem)) & {"model", "classifier", "infer", "train", "embedding", "evaluate"}:
        return "ai"
    return "software"


IMPLEMENTATION = {"software", "debug", "ai", "data", "operations"}


def owner(name, proposed):
    """Preserve specialized proposals, routing generic edits by file purpose."""
    path = PurePosixPath(name.lower())
    if path.match("test_*.py"):
        return "qa"
    if proposed != "software":
        return proposed
    if path.name in {"package.json", "tsconfig.json", "requirements.txt", "pyproject.toml"}:
        return "operations"
    return specialist(name)


def coordinate(spec, imports=None):
    """Fill omitted handoffs without changing explicit edges or introducing cycles."""
    tasks = validate(spec)
    for key, task in list(tasks.items()):
        if task["depends_on"] or task["role"] == "architect":
            continue
        available = {k: t for k, t in tasks.items() if k != key and key not in ancestors(tasks, k)}
        candidates = [k for k, t in available.items() if t["role"] == "architect"]
        if task["role"] in {"qa", "documents"}:
            candidates = [k for k, t in available.items() if t["role"] in IMPLEMENTATION] or candidates
        if task["role"] == "ai":
            candidates.extend(k for k, t in available.items() if t["role"] == "data"
                              and any(PurePosixPath(f).stem in {"dataset", "train", "features", "prepare_data"}
                                      for f in t["files"]))
        if task["role"] == "qa":
            stems = {PurePosixPath(f).stem.removeprefix("test_").removesuffix("_test")
                     .removesuffix(".spec").removesuffix(".test") for f in task["files"]}
            matches = [k for k in candidates if any(PurePosixPath(f).stem in stems for f in tasks[k]["files"])]
            candidates = matches or candidates
        if imports:
            inputs = {path for file in task["files"] for path in imports.get(file, [])}
            candidates.extend(k for k, t in available.items() if k not in candidates and inputs.intersection(t["files"]))
        if candidates:
            task["depends_on"] = candidates
            tasks = validate(spec)
    spec["tasks"] = list(tasks.values())


def priority(tasks):
    """Prefer the longest remaining dependency chain. Ties keep topological order."""
    depth = dict.fromkeys(tasks, 1)
    for key in reversed(tasks):
        for parent in tasks[key]["depends_on"]:
            depth[parent] = max(depth[parent], depth[key] + 1)
    return sorted(tasks, key=depth.get, reverse=True)


def overview(spec):
    tasks = {k: t for k, t in validate(spec).items() if t["files"]}
    levels = {}
    groups = []
    for key in priority(tasks):
        level = 1 + max((levels[parent] for parent in tasks[key]["depends_on"]), default=-1)
        levels[key] = level
        if level == len(groups):
            groups.append([])
        groups[level].append(key)
    return dict(levels=groups, roles=list(dict.fromkeys(t["role"] for t in tasks.values())))


def escalation(run, task, coordinated):
    """Return a recorded failure that authorizes a debugger within the same attempt limit."""
    role = task["role"]
    if coordinated and role in IMPLEMENTATION - {"debug"}:
        row = run.db.execute("""SELECT reason FROM attempts WHERE task=?
            AND reason IN ('CHECK_FAILED','NO_CHANGE') ORDER BY n DESC LIMIT 1""", (task["id"],)).fetchone()
        return row[0] if row else None
    if role in {"software", "ai"} and run.failed_check(task["id"]):
        return "CHECK_FAILED"
    return None
