"""Bounded Python runtime for accepted workspace apps. Only data files can persist."""
import asyncio
import base64
from io import BytesIO
import json
from pathlib import Path
import re
import tempfile
import zipfile

from . import functional, isolation, missions, process
from .config import Problem
from .spec import require

PACKAGES = Path(__file__).resolve().parents[1] / ".venv/aidc-runtime"
WORKER = Path(__file__).with_name("runtime_worker.py").resolve()
LIMIT = 4*1024**2


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS runtime_data(
               job TEXT PRIMARY KEY, version INTEGER, files TEXT)""")


def unpack(raw):
    try:
        data = json.loads(raw)
        require(isinstance(data, dict) and len(data) <= 16, "Invalid runtime data")
        files = {}
        for name, encoded in data.items():
            require(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_. -]{0,119}", name)
                    and isinstance(encoded, str), "Use simple data file names up to 120 characters")
            files[name] = base64.b64decode(encoded, validate=True)
        require(sum(map(len, files.values())) <= LIMIT, "Runtime data exceeds 4 MiB")
        return files
    except (ValueError, RecursionError):
        raise Problem("Invalid runtime data. Previous files preserved") from None


def state(db, job):
    row = db.execute("SELECT version,files FROM runtime_data WHERE job=?", (job,)).fetchone()
    return (row["version"], unpack(row["files"])) if row else (0, {})


def summary(version, files, names):
    modules = sorted(name for name in names if name.endswith(".py")
                     and not functional.SUITE.fullmatch(Path(name).name)
                     and all(part.isidentifier() for part in Path(name).with_suffix("").parts))
    return dict(version=version, angular="src/main.ts" in names, modules=modules,
                files=[dict(name=n, size=len(files[n]),
                sqlite=files[n].startswith(b"SQLite format 3\0")) for n in sorted(files)],
                pytest=(PACKAGES/"pytest").is_dir(), api=(PACKAGES/"fastapi").is_dir())


def inspect_data(studio, db, body):
    require(set(body) == {"action","mission","revision","job","version","file","table","offset"},
            "Choose a saved database and table")
    row = studio.current(db, body["mission"])
    require(type(body["revision"]) is int and row["n"] == body["revision"] and row["job"] == body["job"],
            "Stale mission revision or job")
    studio.accepted(db, row)
    version, files = state(db, row["job"])
    require(type(body["version"]) is int and version == body["version"], "Runtime data changed. Refresh first")
    return sqlite_page(studio.home, files, body["file"], body["table"], body["offset"])


def sqlite_page(home, files, name, table, offset):
    require(isinstance(name, str) and files.get(name, b"").startswith(b"SQLite format 3\0")
            and (table is None or isinstance(table, str) and len(table) <= 128)
            and type(offset) is int and 0 <= offset <= 1000000 and offset % 25 == 0,
            "Choose a saved SQLite file and a valid page")
    require(not files.get(name+"-wal") and not files.get(name+"-journal"),
            "Database has pending journal data. Close or checkpoint it before inspecting")
    wrapper = isolation.probe(home)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        root = Path(tmp)
        (root/"snapshot").write_bytes(files[name])
        result = root/"result"
        result.touch()
        reader = Path(__file__).with_name("sqlite_view.py").resolve()
        cmd = isolation.check_command(wrapper, root, ["/usr/bin/python3", "-I", "-S", "-B", "/reader.py",
                                                      json.dumps([table, offset])], readonly=True)
        pos = cmd.index("--")
        cmd[pos:pos] = ["--ro-bind", str(reader), "/reader.py", "--bind", str(result), "/result"]
        outcome = asyncio.run(process.execute(cmd, root, timeout=5))
        require(not outcome.reason and 0 < result.stat().st_size <= 2*1024**2,
                "Unable to inspect this table. Choose a regular table in a valid SQLite database")
        return json.loads(result.read_bytes())


def read(studio, mission, job, *, download=False):
    with missions.database(studio.home) as db:
        row = studio.current(db, mission)
        require(row["job"] == job and row["decision"] == "ACCEPTED", "Choose an accepted delivery")
        version, files = state(db, job)
        if not download:
            outputs, removed, _ = studio.accepted(db, row)
            _, project = studio.project(db, studio.members[mission]["workspace"])
            names = (set(json.loads(project["files"])) - removed) | outputs.keys()
            return summary(version, files, names)
    data = BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, contents in files.items():
            archive.writestr(name, contents)
    return data.getvalue()


def validate(mode, entry, options):
    if mode == "pytest":
        require(options == [] and functional.SUITE.fullmatch(entry.rsplit("/", 1)[-1]),
                "Choose a test_*.py file without arguments")
    elif mode in ("api", "web"):
        require(isinstance(options, dict) and set(options) == {"method", "path", "body"}
                and options["method"] in ("GET", "POST", "PUT", "DELETE", "PATCH")
                and isinstance(options["path"], str) and re.fullmatch(r"/(?!/)[^\s\\#]{0,1023}", options["path"])
                and len(json.dumps(options["body"])) <= 8192
                and all(part.isidentifier() for part in Path(entry).with_suffix("").parts),
                "Use a local API path, a supported method and up to 8 KiB of JSON")
    else:
        require(mode == "data" and isinstance(options, list) and len(options) <= 24 and all(
            isinstance(a, str) and a.isprintable() and len(a) <= 256 for a in options),
            "Use up to 24 literal arguments, each up to 256 characters")


def launch(home, root, entry, mode, options, files):
    return asyncio.run(launch_async(home, root, entry, mode, options, files, isolation.probe(home)))


class ExampleCapture(process.Capture):
    """Compare the complete console response locally. Never accept a truncated or scrubbed suffix."""
    def __init__(self):
        super().__init__(False)
        self.overflow = False

    def line(self, text, stderr):
        if len(self.tail) + len(text) + 1 > 4000:
            self.overflow = True
        super().line(text, stderr)

    def result(self, code, reason, start):
        outcome = super().result(code, reason, start)
        if not outcome.reason and (self.overflow or outcome.tail != self.tail):
            outcome.reason = "INCOMPLETE_OUTPUT"
        return outcome


async def launch_async(home, root, entry, mode, options, files, wrapper, *, pass_fds=(), timeout=12, audit=False, fingerprints=False):
    validate(mode, entry, options)
    require(wrapper, "Application checks require isolated verification")
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        seed, result = Path(tmp)/"seed", Path(tmp)/"result"
        seed.mkdir()
        result.touch()
        for name, content in files.items():
            (seed/name).write_bytes(content)
        extra = ["--ro-bind", str(WORKER), "/runner.py", "--setenv", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1"]
        if mode in ("pytest", "api", "web"):
            require((PACKAGES/("pytest" if mode == "pytest" else "fastapi")).is_dir(),
                    "Install the local Python runtime from requirements-runtime.txt")
            extra.extend(["--ro-bind", str(PACKAGES), "/packages"])
        writable = mode in ("data", "web") or (audit and mode == "api")
        if writable:
            extra.extend(["--ro-bind", str(seed), "/seed", "--size", str(16*1024**2), "--tmpfs", "/data",
                          "--bind", str(result), "/result"])
        worker_mode = {"pytest":"compare" if fingerprints else "audit", "api":"contract"}.get(mode, mode) if audit else mode
        cmd = isolation.check_command(wrapper, root, ["/usr/bin/python3", "-I", "-S", "-B", "/runner.py",
                                                      worker_mode,
                                                      entry, json.dumps(options)], readonly=True)
        pos = cmd.index("--")
        cmd[pos:pos] = extra
        tmpfs = cmd.index("--tmpfs")
        cmd[tmpfs:tmpfs] = ["--size", str(32*1024**2)]
        capture = ExampleCapture() if audit and mode == "data" else None
        outcome = await process.execute(cmd, root, timeout=min(timeout, 12), pass_fds=pass_fds, capture=capture)
        report = dict(code=outcome.code, output=outcome.tail, reason=outcome.reason, seconds=round(outcome.elapsed, 3))
        if writable and not outcome.reason and outcome.code == 0:
            require(0 < result.stat().st_size <= 6*1024**2, "No valid runtime data returned")
            if mode == "web":
                return web_response(report, result.read_bytes())
            return report, unpack(result.read_bytes())
        return report, None


def web_response(report, raw):
    """Only a successful HTTP response may replace saved files. Never relay headers or console logs."""
    try:
        result = json.loads(raw)
        require(isinstance(result, dict) and set(result) == {"status", "text", "files"}
                and type(result["status"]) is int and 200 <= result["status"] <= 599
                and isinstance(result["text"], str) and len(result["text"].encode()) <= 65536,
                "Invalid local response")
        files = unpack(json.dumps(result["files"]))
    except (ValueError, RecursionError):
        raise Problem("Invalid local response") from None
    status = result["status"]
    report.update(output="", response=dict(status=status, text=result["text"]))
    return report, files if status < 300 else None


def execute(db, home, root, entry, body, names):
    version, files = state(db, body["job"])
    require(type(body["version"]) is int and body["version"] == version, "Runtime data changed. Refresh first")
    mode = body["mode"]
    report, updated = launch(home, root, entry, mode, body["options"], files if mode in ("web","data") else {})
    if mode == "web":
        require("response" in report, "Local API could not complete the request. Check the module and response size")
    if updated is not None:
        version += 1
        files = updated
        raw = json.dumps({name:base64.b64encode(data).decode() for name, data in files.items()})
        db.execute("INSERT OR REPLACE INTO runtime_data VALUES(?,?,?)", (body["job"], version, raw))
    return dict(report, data=summary(version, files, names))
