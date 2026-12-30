"""Opt-in pytest baselines on a pinned workspace revision. No test names or output in the API."""
import asyncio
import json
from pathlib import Path
import re
import tempfile

from . import isolation, missions, runtime, workspace
from .spec import require

CASES = re.compile(r"\nAIDC_CASES ((?:[0-9a-f]{32}[PF]){1,100})\nAIDC_AUDIT (\d{1,8}) (\d{1,8}) (\d{1,8}) (\d{1,8}) \d{1,8}\s*\Z")


def cases(result):
    match = CASES.search(result["output"])
    if not match or result["code"] not in (0, 1) or result["reason"] not in ("", "EXIT_ERROR"):
        return None
    raw = match[1]
    observed = {raw[i:i+32]: raw[i+32] for i in range(0, len(raw), 33)}
    passed = sum(outcome == "P" for outcome in observed.values())
    failed = len(observed) - passed
    if (len(observed) * 33 != len(raw) or tuple(map(int, match.groups()[1:])) != (len(observed), passed, failed, 0)
            or result["code"] != int(bool(failed))):
        return None
    return observed


def compare(before, after):
    return dict(preserved=sum(before[k] == after[k] == "P" for k in before.keys() & after.keys()),
                fixed=sum(before[k] == "F" and after.get(k) == "P" for k in before),
                regressed=sum(before[k] == "P" and after.get(k) == "F" for k in before),
                unresolved=sum(before[k] == "F" and after.get(k) == "F" for k in before),
                missing=len(before.keys() - after.keys()), added=len(after.keys() - before.keys()))


def summary(baseline):
    return [dict(entry=entry, total=len(tests), passed=list(tests.values()).count("P"))
            for entry, tests in baseline.items()]


def capture(studio, db, body):
    require(set(body) == {"action", "mission", "revision", "base", "approved"} and body["approved"] is True,
            "Confirm offline execution of the saved Python suites")
    name = body["mission"]
    row = studio.current(db, name)
    meta = studio.members[name]
    require(type(body["revision"]) is int and body["revision"] == row["n"] and body["base"] == meta["base"]
            and missions.state(studio.home, row) == "DRAFT" and "baseline" not in meta,
            "Choose a current draft without a saved baseline")
    source, project = studio.project(db, meta["workspace"])
    require(project["base"] == meta["base"] and str(source) == meta["source"], "Project snapshot changed")
    files = json.loads(project["files"])
    editable = {f for task in meta["spec"]["tasks"] for f in task["files"]}
    suites = [s for s in meta.get("behavior", {}).get("suites", []) if s in files and s not in editable]
    require(suites and meta["isolate_checks"], "No existing protected pytest suites in this draft")
    wrapper = isolation.probe(studio.home)
    baseline = {}
    with tempfile.TemporaryDirectory(dir=studio.home) as tmp:
        root = Path(tmp)
        for path in files:
            dest = root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(workspace.git(source, "cat-file", "blob", meta["base"] + ":" + path))
        for entry in suites:
            result, _ = asyncio.run(runtime.launch_async(studio.home, root, entry, "pytest", [], {}, wrapper,
                                                         audit=True, fingerprints=True))
            tests = cases(result)
            require(tests, f"Could not baseline {entry}. Check collection, skips, runtime and the 100-test limit.")
            baseline[entry] = tests
    require(workspace.revision(source) == meta["base"], "Project changed during baseline")
    missions.remember(db, name, row["n"], "BASELINE", json.dumps(baseline))
    studio.publish_draft(db, name)
    return dict(baseline=summary(baseline))


def propose(outputs, catalog, request):
    """Fill obvious Python test gaps in an opted-in draft, without touching saved tests."""
    from . import functional
    files = {f["path"]: f for f in catalog["files"]}
    paths = set(files).union(o["name"] for o in outputs)
    roots = {p.split("/")[0].casefold() for p in paths}
    suites = {p for p in paths if functional.SUITE.fullmatch(Path(p).name)}
    protected = {Path(p).name.casefold() for p in suites}
    plans = []
    for index, output in enumerate(outputs, 1):
        if len(outputs) + len(plans) >= 12 or len(suites) + len(plans) >= 12 or len(paths) + len(plans) >= 64:
            break
        name = output["name"]
        module = Path(name)
        if (module.suffix != ".py" or module.stem in ("__init__", "conftest") or name in suites
                or output["role"] == "qa" or not module.stem.isidentifier()):
            continue
        target = "test_" + module.stem + ".py"
        if (not functional.SUITE.fullmatch(target) or len(target.encode()) > 200 or target.casefold() in roots
                or target.casefold() in protected or suites.intersection(files.get(name, {}).get("tests", []))):
            continue
        owner = f"task{index}"
        if any(o["name"] in suites and owner in o["depends_on"] for o in outputs):
            continue
        prompt = (f"Write independent pytest regression tests for {json.dumps(name)} in {target}. "
                  "Assert the requested behavior, one boundary and one invalid input where applicable. "
                  "Use synthetic local data only. Keep the implementation and existing tests unchanged.\n"
                  f"Requested behavior\n{request}")
        plans.append(dict(name=target, role="qa", check="python", prompt=prompt, depends_on=[owner]))
        roots.add(target.casefold())
    return plans
