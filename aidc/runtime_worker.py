"""Fixed entry point mounted read-only in a networkless Bubblewrap sandbox."""
import base64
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


def run_pytest(entry):
    import pytest
    status = pytest.main(["-q", "-p", "no:cacheprovider", "--disable-plugin-autoload", "-c", "/dev/null",
                          "--rootdir=/work", "--confcutdir=/work", "--tb=short", entry])
    sys.exit(int(status))


def request(entry, options):
    from fastapi.testclient import TestClient
    from importlib import import_module

    app = import_module(".".join(Path(entry).with_suffix("").parts)).app
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as client:
        response = client.request(options["method"], options["path"], json=options["body"])
        print("HTTP", response.status_code)
        print(response.text[:3500])
        if response.status_code >= 400:
            sys.exit(1)


def main():
    for key, limit in [(resource.RLIMIT_AS, 384*1024**2), (resource.RLIMIT_CPU, 6),
                       (resource.RLIMIT_NPROC, 12 if sys.argv[1] == "api" else 0),
                       (resource.RLIMIT_FSIZE, 6*1024**2), (resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 64)]:
        resource.setrlimit(key, (limit, limit))
    mode, entry, raw = sys.argv[1:]
    options = json.loads(raw)
    sys.path.extend(["/packages", "/work"])
    if mode == "pytest":
        run_pytest(entry)
    if mode == "api":
        request(entry, options)
        return
    os.chdir("/data")
    for item in Path("/seed").iterdir():
        Path(item.name).write_bytes(item.read_bytes())
    # Package detection and import always use the verified source tree.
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
    Path("/result").write_text(json.dumps(files))


if __name__ == "__main__":
    main()
