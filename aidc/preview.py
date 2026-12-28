"""Isolated application checks and builds on verified workspace deliveries."""
import asyncio
from io import BytesIO
import json
from pathlib import Path
import tempfile
import zipfile

from . import angular, functional, isolation, process, runtime, workspace
from .spec import require


LIMITS = """import resource
for key, limit in [(resource.RLIMIT_AS, 384*1024**2), (resource.RLIMIT_CPU, 5),
                   (resource.RLIMIT_NPROC, 0), (resource.RLIMIT_FSIZE, 4*1024**2),
                   (resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 64)]:
    resource.setrlimit(key, (limit, limit))
"""
SCRIPT = """import runpy, sys, pathlib
sys.argv = sys.argv[1:]
sys.path[:0] = [str(pathlib.Path(sys.argv[0]).resolve().parent), '/work']
runpy.run_path(sys.argv[0], run_name='__main__')
"""


def launch(home, root, entry, args, tests):
    wrapper = isolation.probe(home)
    if tests:
        argv = [LIMITS + functional.RUNNER, entry, "unittest", entry]
    else:
        argv = [LIMITS + SCRIPT, entry, *args]
    cmd = isolation.check_command(wrapper, root, ["/usr/bin/python3", "-I", "-S", "-B", "-c", *argv],
                                  readonly=True)
    outcome = asyncio.run(process.execute(cmd, root, timeout=10))
    counts = functional.summarize(outcome) if tests else None
    return dict(output=outcome.tail, code=outcome.code, reason=outcome.reason, tests=counts,
                seconds=round(outcome.elapsed, 3))


def run(studio, db, body):
    building = body["action"] in ("build_angular", "launch_angular")
    extended = body["action"] == "run_app"
    fields = {"action", "mission", "revision", "job"}
    if not building:
        fields.add("entry")
        fields.update({"version", "mode", "options"} if extended else {"args", "tests"})
    require(set(body) == fields, "Specify an accepted delivery and valid runtime options")
    if not building:
        entry = body["entry"]
        require(isinstance(entry, str) and entry.endswith(".py"), "Select a Python output")
        if extended:
            runtime.validate(body["mode"], entry, body["options"])
        else:
            args, tests = body["args"], body["tests"]
            require(type(tests) is bool, "Choose script or tests")
            runtime.validate("pytest" if tests else "data", entry, args)
    row = studio.current(db, body["mission"])
    require(type(body["revision"]) is int and body["revision"] == row["n"] and body["job"] == row["job"],
            "Stale mission revision or job")
    source, project = studio.project(db, studio.members[row["name"]]["workspace"])
    outputs, removed, _ = studio.accepted(db, row)
    names = (set(json.loads(project["files"])) - removed) | outputs.keys()
    if extended and body["mode"] == "web":
        require(entry in names and not functional.SUITE.fullmatch(Path(entry).name), "Choose a project API module")
    else:
        require(building or entry in outputs, "Choose a changed Python file in the accepted delivery")
    require(len(names) <= 64, "Preview supports up to 64 files")
    with tempfile.TemporaryDirectory(dir=studio.home) as tmp:
        root = Path(tmp)
        size = 0
        for name in names:
            data = outputs.get(name)
            if data is None:
                data = workspace.git(source, "cat-file", "blob", project["base"] + ":" + name)
            size += len(data)
            require(size <= 16*1024**2, "Preview supports up to 16 MiB")
            path = root / name
            require(path.resolve().is_relative_to(root.resolve()) and ".." not in path.parts,
                    "Invalid preview path")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        if building:
            bundle = angular.build(studio.home, root)
            if body["action"] == "launch_angular":
                with zipfile.ZipFile(BytesIO(bundle)) as archive:
                    return dict(script=archive.read("app.js").decode(), css=archive.read("styles.css").decode())
            return bundle
        if extended:
            return runtime.execute(db, studio.home, root, entry, body, names)
        return launch(studio.home, root, entry, args, tests)
