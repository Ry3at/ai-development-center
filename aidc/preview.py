"""One short, explicitly requested Python invocation on an accepted workspace delivery."""
import asyncio
import json
from pathlib import Path
import tempfile

from . import functional, isolation, process, workspace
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
    require(set(body) == {"action", "mission", "revision", "job", "entry", "args", "tests"},
            "Specify an accepted delivery and Python entry point")
    entry, args, tests = body["entry"], body["args"], body["tests"]
    require(isinstance(entry, str) and entry.endswith(".py") and type(tests) is bool,
            "Select a Python output")
    require(isinstance(args, list) and len(args) <= 24 and all(
        isinstance(arg, str) and len(arg) <= 256 and arg.isprintable() for arg in args),
        "Use up to 24 literal arguments, each up to 256 characters")
    require(not tests or (not args and functional.SUITE.fullmatch(entry.rsplit("/", 1)[-1])),
            "Select a test_*.py output with no arguments")
    row = studio.current(db, body["mission"])
    require(type(body["revision"]) is int and body["revision"] == row["n"] and body["job"] == row["job"],
            "Stale mission revision or job")
    source, project = studio.project(db, studio.members[row["name"]]["workspace"])
    outputs, removed, _ = studio.accepted(db, row)
    require(entry in outputs, "Choose a changed Python file in the accepted delivery")
    names = (set(json.loads(project["files"])) - removed) | outputs.keys()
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
        return launch(studio.home, root, entry, args, tests)
