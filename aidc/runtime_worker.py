"""Fixed entry point mounted read-only in a networkless Bubblewrap sandbox."""
import base64
import hashlib
import json
import os
from pathlib import Path
import resource
import runpy
import sys


def command(entry, args):
    sys.argv = [entry, *args]
    path = Path("/work") / entry
    if path.parent != Path("/work") and (path.parent / "__init__.py").is_file():
        runpy.run_module(".".join(path.relative_to("/work").with_suffix("").parts), run_name="__main__", alter_sys=True)
    else:
        sys.path.insert(0, str(path.parent.resolve()))
        runpy.run_path(str(path.resolve()), run_name="__main__")


class Audit:
    """Report totals and a failure line, with optional per-case fingerprints."""
    total = passed = failures = skipped = line = 0

    def __init__(self, fingerprints=False):
        self.cases = {} if fingerprints else None

    def pytest_collection_finish(self, session):
        self.total = len(session.items)

    def pytest_runtest_logreport(self, report):
        if self.cases is not None and self.total <= 100 and (report.failed or report.when == "call"):
            key = hashlib.sha256(report.nodeid.encode()).hexdigest()[:32]
            self.cases[key] = "P" if report.passed else "F"
        if report.skipped or hasattr(report, "wasxfail"):
            self.skipped += 1
        elif report.failed:
            self.failures += 1
            if not self.line and report.location[1] is not None:
                self.line = report.location[1] + 1
        elif report.when == "call" and report.passed:
            self.passed += 1


def run_pytest(entry, audit, fingerprints=False):
    import pytest
    counts = Audit(fingerprints)
    status = pytest.main(["-q", "-p", "no:cacheprovider", "--disable-plugin-autoload", "-c", "/dev/null",
                          "--rootdir=/work", "--confcutdir=/work", "--tb=short", entry],
                         plugins=[counts] if audit else [])
    if audit:
        if fingerprints:
            print("\nAIDC_CASES", "".join(k + v for k, v in counts.cases.items()), end="")
        print("\nAIDC_AUDIT", counts.total, counts.passed, counts.failures, counts.skipped, counts.line, flush=True)
    sys.exit(int(status))


def request(entry, options, *, contract=False):
    from fastapi.testclient import TestClient
    from importlib import import_module

    app = import_module(".".join(Path(entry).with_suffix("").parts)).app
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as client:
        response = client.request(options["method"], options["path"], json=options["body"])
        if contract:
            return response.status_code, response.content
        print("HTTP", response.status_code)
        print(response.text[:3500])
        if response.status_code >= 400:
            sys.exit(1)


def main():
    for key, limit in [(resource.RLIMIT_AS, 384*1024**2), (resource.RLIMIT_CPU, 6),
                       (resource.RLIMIT_NPROC, 12 if sys.argv[1] in ("api", "contract", "web") else 0),
                       (resource.RLIMIT_FSIZE, 6*1024**2), (resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 64)]:
        resource.setrlimit(key, (limit, limit))
    mode, entry, raw = sys.argv[1:]
    options = json.loads(raw)
    sys.path.extend(["/packages", "/work"])
    if mode in ("pytest", "audit", "compare"):
        run_pytest(entry, mode != "pytest", mode == "compare")
    if mode == "api":
        request(entry, options)
        return
    os.chdir("/data")
    for item in Path("/seed").iterdir():
        Path(item.name).write_bytes(item.read_bytes())
    # Package detection and import always use the verified source tree.
    if mode == "web":
        status, content = request(entry, options, contract=True)
        if len(content) > 65536:
            sys.exit("Local response exceeds 64 KiB")
        text = content.decode("utf-8")
    elif mode == "contract":
        status, content = request(entry, options, contract=True)
        try:
            body = json.dumps(json.loads(content), sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (ValueError, RecursionError):
            body = "null" if not content and status == 204 else "INVALID"
        print("\nAIDC_HTTP", status, body if len(body) <= 2048 else "OVERSIZE", flush=True)
    else:
        try:
            command(entry, options)
        except SystemExit as exc:
            if exc.code not in (0, None):
                raise
    files, total = {}, 0
    for path in Path("/data").iterdir():
        if path.is_symlink() or not path.is_file() or len(files) >= 16:
            sys.exit("Use up to 16 regular data files without subdirectories")
        total += path.stat().st_size
        if total > 4*1024**2:
            sys.exit("Runtime data exceeds 4 MiB")
        files[path.name] = base64.b64encode(path.read_bytes()).decode()
    result = dict(status=status, text=text, files=files) if mode == "web" else files
    Path("/result").write_text(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
