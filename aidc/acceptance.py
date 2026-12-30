"""Approved, offline behavior checks for guided Python development missions."""
import json
from pathlib import PurePosixPath
import re

from . import angular, functional, regression, runtime
from .config import Problem
from .spec import require

RECEIPT = re.compile(r"\nAIDC_AUDIT (\d{1,8}) (\d{1,8}) (\d{1,8}) (\d{1,8}) (\d{1,8})\s*\Z")


def suite(name):
    return bool(functional.SUITE.fullmatch(PurePosixPath(name).name))


def canonical(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (ValueError, RecursionError):
        raise Problem("Use finite JSON values for API checks") from None


def api_options(item):
    return {k: item[k] for k in ("method", "path", "body")}


def plan(files, outputs, examples, requests=()):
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
    result = dict(suites=suites, examples=examples, grouped=True)
    require(isinstance(requests, (list, tuple)) and len(requests) <= 6, "Use up to six API requests")
    for item in requests:
        require(isinstance(item, dict) and set(item) == {"entry","method","path","body","status","expect"}
                and isinstance(item["entry"], str) and item["entry"] in python and not suite(item["entry"])
                and item["entry"] == requests[0]["entry"] and type(item["status"]) is int
                and 200 <= item["status"] <= 599 and len(canonical(item["expect"])) <= 2048
                and len(canonical(item["body"])) <= 2048, "Use a proposed FastAPI entry, status and bounded JSON")
        runtime.validate("api", item["entry"], api_options(item))
    if requests:
        result["requests"] = requests
    names = {o["name"] for o in outputs}
    if "src/main.ts" in names.union(files) and any(n.startswith("src/") for n in names):
        result["angular"] = True
    return result


def target(tasks, path):
    """Only reopen an unambiguous single-file implementation. Test writers never repair failures."""
    if path.endswith(".ts"):
        return next((k for k, t in tasks.items() if t["role"] in {"software", "debug"}
                     and t["files"] == [path]), None)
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


def record(run, attempt, step, kind, entry, status, total=0, passed=0, line=0, comparison=None):
    with run.db:
        run.db.execute("""CREATE TABLE IF NOT EXISTS behavior(
            attempt INTEGER, step INTEGER, kind TEXT, entry TEXT, status TEXT, total INTEGER,
            passed INTEGER, line INTEGER, PRIMARY KEY(attempt,step))""")
        run.db.execute("INSERT INTO behavior VALUES(?,?,?,?,?,?,?,?)",
                       (attempt, step, kind, entry, status, total, passed, line))
        if comparison is not None:
            run.db.execute("""CREATE TABLE IF NOT EXISTS regressions(
                attempt INTEGER, step INTEGER, counts TEXT, PRIMARY KEY(attempt,step))""")
            run.db.execute("INSERT INTO regressions VALUES(?,?,?)", (attempt, step, json.dumps(comparison)))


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
        before = supervisor.meta.get("baseline", {}).get(entry) if kind == "pytest" else None
        comparison = None
        try:
            result, files = await runtime.launch_async(
                run.path, path, entry, "data" if example else "pytest",
                example["args"] if example else [], data if example else {}, supervisor.sandbox,
                pass_fds=supervisor.worker_fds, timeout=supervisor.cfg["check_seconds"], audit=True,
                fingerprints=bool(before))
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
            if before:
                after = regression.cases(result)
                if after is None:
                    status, repairable = "Incomplete regression comparison", False
                else:
                    comparison = regression.compare(before, after)
                    if comparison["missing"]:
                        status, repairable = "Baseline tests missing", False
                    elif comparison["regressed"]:
                        status = "Regression detected"
            feedback = f"Read {entry}. A test failed near line {line}. Preserve all tests."
        record(run, attempt, step, kind, entry, status, total, passed, line, comparison)
        if status != "Passed":
            owner = target(supervisor.tasks, entry) if repairable else None
            if not owner:
                return "BEHAVIOR_FAILED", feedback, None
            issues.setdefault(owner, []).append(feedback)
            if not checks.get("grouped"):
                break
            if example:
                data = None
    step = len(steps)
    data = {}
    for request in checks.get("requests", []):
        step += 1
        entry = request["entry"]
        if data is None:
            record(run, attempt, step, "FastAPI", entry, "Blocked by earlier API failure")
            continue
        try:
            result, data = await runtime.launch_async(
                run.path, path, entry, "api", api_options(request), data, supervisor.sandbox,
                pass_fds=supervisor.worker_fds, timeout=supervisor.cfg["check_seconds"], audit=True)
        except Problem:
            record(run, attempt, step, "FastAPI", entry, "Runtime unavailable or invalid data")
            return "RUNTIME_ERROR", "", None
        match = re.search(r"\nAIDC_HTTP (\d{3}) ([^\n]+)\s*\Z", result["output"])
        ok = (data is not None and match and int(match[1]) == request["status"]
              and match[2] == canonical(request["expect"]))
        status = "Passed" if ok else ("HTTP " + match[1] + " · response mismatch" if match else "Request failed")
        record(run, attempt, step, "FastAPI", entry, status, 1, int(bool(ok)))
        if not ok:
            owner = target(supervisor.tasks, entry)
            if not owner or result["reason"] not in ("", "EXIT_ERROR"):
                return "BEHAVIOR_FAILED", status, None
            issues.setdefault(owner, []).append(status + ". Expected FastAPI behavior: " + canonical(request))
            data = None
    if checks.get("angular"):
        step += 1
        try:
            await angular.build_async(run.path, path, supervisor.sandbox, pass_fds=supervisor.worker_fds,
                                      timeout=supervisor.cfg["check_seconds"])
        except angular.CompilationError as error:
            entry, line, code = error.locations[0] if error.locations else ("src/main.ts", "0", "")
            owner = target(supervisor.tasks, entry) if code else None
            record(run, attempt, step, "Angular", entry if owner else "src/main.ts", "Build failed " + code,
                   1, 0, int(line))
            if not owner:
                return "BEHAVIOR_FAILED", "Angular build failed", None
            issues.setdefault(owner, []).append(f"Angular compilation error {code} at {entry} line {line}.")
        except Problem:
            record(run, attempt, step, "Angular", "src/main.ts", "Build unavailable")
            return "RUNTIME_ERROR", "", None
        else:
            record(run, attempt, step, "Angular", "src/main.ts", "Passed", 1, 1)
    if issues:
        return "BEHAVIOR_FAILED", "Application checks failed", {k: "\n".join(v) for k, v in issues.items()}
    return "", "", None
