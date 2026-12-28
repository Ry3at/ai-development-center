"""Approved, offline behavior checks for guided Python development missions."""
import json
from pathlib import PurePosixPath
import re

from . import functional, runtime
from .config import Problem
from .spec import require

RECEIPT = re.compile(r"\nAIDC_AUDIT (\d{1,8}) (\d{1,8}) (\d{1,8}) (\d{1,8}) (\d{1,8})\s*\Z")


def suite(name):
    return bool(functional.SUITE.fullmatch(PurePosixPath(name).name))


def plan(files, outputs, examples):
    """Freeze test paths and literal examples before approval. Never accept executable commands."""
    python = {o["name"] for o in outputs if o["name"].endswith(".py")}
    suites = sorted(name for name in python.union(files) if PurePosixPath(name).match("test_*.py")) if python else []
    require(all(map(suite, suites)), "Use letters, digits and underscores after test_ in Python suite names")
    require(len(suites) <= 12, "Use up to 12 Python suites in a guided project")
    require(isinstance(examples, list) and len(examples) <= 6, "Use up to six CLI examples")
    for item in examples:
        require(isinstance(item, dict) and set(item) == {"entry", "args", "expect"}
                and isinstance(item["entry"], str) and item["entry"] in python and not suite(item["entry"])
                and isinstance(item["expect"], str) and len(item["expect"]) <= 512
                and all(c.isprintable() or c in "\n\t" for c in item["expect"]),
                "Each CLI example needs a proposed Python entry, literal arguments and expected output")
        runtime.validate("data", item["entry"], item["args"])
    return dict(suites=suites, examples=examples, grouped=True)


def target(tasks, path):
    """Only reopen an unambiguous single-file implementation. Test writers never repair failures."""
    candidates = {key: t["files"][0] for key, t in tasks.items()
                  if t["role"] in {"software", "ai", "data", "debug"} and len(t["files"]) == 1
                  and t["files"][0].endswith(".py") and not suite(t["files"][0])
                  and PurePosixPath(t["files"][0]).name not in {"__init__.py", "conftest.py"}}
    if not suite(path):
        return next((k for k, name in candidates.items() if name == path), None)
    if len(candidates) == 1:
        return next(iter(candidates))
    deps = next((t["depends_on"] for t in tasks.values() if path in t["files"]), [])
    direct = candidates.keys() & set(deps)
    return next(iter(direct)) if len(direct) == 1 else None


def record(run, attempt, step, kind, entry, status, total=0, passed=0, line=0):
    with run.db:
        run.db.execute("""CREATE TABLE IF NOT EXISTS behavior(
            attempt INTEGER, step INTEGER, kind TEXT, entry TEXT, status TEXT, total INTEGER,
            passed INTEGER, line INTEGER, PRIMARY KEY(attempt,step))""")
        run.db.execute("INSERT INTO behavior VALUES(?,?,?,?,?,?,?,?)",
                       (attempt, step, kind, entry, status, total, passed, line))


async def verify(supervisor, path, attempt):
    """Collect independent failures, with fresh temporary data for each pass."""
    checks = supervisor.meta["behavior"]
    run = supervisor.run
    data = {}
    issues = {}
    steps = [("CLI", e["entry"], e) for e in checks["examples"]]
    steps.extend(("pytest", name, None) for name in checks["suites"])
    for step, (kind, entry, example) in enumerate(steps, 1):
        if example and data is None:
            record(run, attempt, step, kind, entry, "Blocked by earlier CLI failure")
            continue
        try:
            result, files = await runtime.launch_async(
                run.path, path, entry, "data" if example else "pytest",
                example["args"] if example else [], data if example else {}, supervisor.sandbox,
                pass_fds=supervisor.worker_fds, timeout=supervisor.cfg["check_seconds"], audit=True)
        except Problem:
            record(run, attempt, step, kind, entry, "Runtime unavailable or invalid data")
            return "RUNTIME_ERROR", "", None
        total = passed = line = 0
        repairable = False
        if example:
            ok = files is not None and result["output"].strip() == example["expect"].strip()
            data = files
            total, passed = 1, int(ok)
            status = "Passed" if ok else ("Output mismatch" if files is not None else "Execution failed")
            if result["reason"] == "INCOMPLETE_OUTPUT":
                status = "Output truncated or redacted"
            repairable = files is not None or result["reason"] == "EXIT_ERROR"
            feedback = "CLI example failed. Expected exit zero. Approved sequence: " + json.dumps(
                checks["examples"][:step], ensure_ascii=False)
        else:
            match = RECEIPT.search(result["output"])
            status = "Incomplete test run"
            if match:
                total, passed, failed, skipped, line = map(int, match.groups())
                if not total:
                    status = "No tests collected"
                elif skipped:
                    status = "Skipped or expected failure"
                elif failed:
                    status, repairable = "Test failure", result["code"] == 1
                elif total == passed and result["code"] == 0 and not result["reason"]:
                    status = "Passed"
            feedback = f"Read {entry}. A test failed near line {line}. Preserve all tests."
        record(run, attempt, step, kind, entry, status, total, passed, line)
        if status != "Passed":
            owner = target(supervisor.tasks, entry) if repairable else None
            if not owner:
                return "BEHAVIOR_FAILED", feedback, None
            issues.setdefault(owner, []).append(feedback)
            if not checks.get("grouped"):
                break
            if example:
                data = None
    if issues:
        return "BEHAVIOR_FAILED", "Application checks failed", {k: "\n".join(v) for k, v in issues.items()}
    return "", "", None
