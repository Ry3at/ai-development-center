"""Small projections shared by the private API and the offline Angular export."""
from contextlib import contextmanager
import json
from pathlib import Path
import re
import secrets
import socket
import time

from . import __version__, functional, projects
from .config import Problem
from .diagnostics import HINTS
from .store import Run, save
from .routing import model_for

DIST = Path(__file__).resolve().parents[1] / "dashboard/dist"
JOB = re.compile(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}")
PATCH_LIMIT = 256 * 1024


@contextmanager
def record(home, key):
    path = home / "jobs" / key
    if not JOB.fullmatch(key) or path.is_symlink() or (path / "run.db").is_symlink():
        raise Problem("Unknown job")
    run = Run(path, quiet=True)
    try:
        yield run
    finally:
        run.close()


def summary(run):
    meta = run.meta()
    rows = run.rows()
    created, started, last = run.db.execute(
        "SELECT min(ts), min(CASE WHEN state='PENDING' AND task IS NULL THEN ts END), max(ts) FROM events"
    ).fetchone()
    state = run.state()
    active = state in {"PENDING", "RUNNING", "VERIFYING"}
    return dict(id=run.path.name, project=meta.get("project"), title=meta["spec"]["title"], mode=meta["mode"], state=state,
                created=created, elapsed=round(max(0, (time.time() if active else last) - started), 2)
                if started else 0, passed=sum(t["state"] == "PASSED" for t in rows.values()),
                total=len(rows), tries=sum(t["tries"] for t in rows.values()))


def board(home, *, demos=False):
    jobs = []
    for path in (home / "jobs").glob("*/run.db"):
        if not JOB.fullmatch(path.parent.name):
            continue
        with record(home, path.parent.name) as run:
            run.db.execute("BEGIN")
            row = summary(run)
            if not demos or row["mode"] == "demo":
                jobs.append(row)
    jobs.sort(key=lambda j: (j["created"], j["id"]), reverse=True)
    return dict(jobs=jobs, version=__version__, generated=time.time())


def details(run, after=0):
    run.db.execute("BEGIN")
    meta = run.meta()
    tasks = run.rows()
    attempts = [dict(row) for row in run.db.execute(
        "SELECT task,n,start,end,reason,event_count,last_activity FROM attempts ORDER BY start")]
    metering = run.metering()
    assignments = run.assignments()
    stages = {t["id"]: t for t in meta["spec"]["tasks"]}
    behavior = run.behavior() if "behavior" in meta else []
    for item in attempts:
        item["role"] = assignments.get((item["task"], item["n"]), stages[item["task"]].get("role"))
        item["model"] = model_for(meta, item["role"])
        if meta.get("workspace"):
            folder = run.path / item["task"] / str(item["n"])
            item["tests"] = functional.evidence(folder, stages[item["task"]]["checks"])
            if item["task"] == "mission-check" and behavior:
                item["behavior"] = [{k: row[k] for k in ("kind", "step", "total", "passed", "status")}
                                    for row in behavior if row["attempt"] == item["n"]]
        usage = metering.get((item["task"], item["n"]))
        item["usage"] = vars(usage) if usage else None
        item["hint"] = HINTS.get(item["reason"], "")
    events = [dict(row) for row in run.db.execute(
        "SELECT seq,ts,task,state,note FROM events WHERE seq>? ORDER BY seq LIMIT 500", (after,))]
    integration = functional.evidence(run.path, meta["spec"]["checks"]) if meta.get("workspace") else []
    return dict(**summary(run), integration=integration, base=meta["base"], model=meta["model"] if meta["mode"] != "demo" else "",
                tasks=projects.graph(meta["spec"], tasks), registration=meta.get("registration"),
                budget=meta.get("attempts", 0), policy=meta.get("policy", {}), loop=run.loop_status(),
                attempts=attempts, usage=vars(run.total_usage()), events=events)


def patch_view(run):
    path = run.path / "result.patch"
    if run.state() != "PASSED" or path.is_symlink() or not path.is_file():
        raise Problem("No verified patch")
    with path.open("rb") as stream:
        data = stream.read(PATCH_LIMIT + 1)
    return dict(text=data[:PATCH_LIMIT].decode("utf-8", "replace"), truncated=len(data) > PATCH_LIMIT)


def export(home):
    # Only the bundled arithmetic fixture is eligible for embedding.
    data = board(home, demos=True)
    data["jobs"] = data["jobs"][:30]
    data["details"] = {}
    for item in data["jobs"]:
        with record(home, item["id"]) as run:
            detail = details(run)
            if detail["mode"] != "demo":
                raise Problem("Expected offline demo")
            if detail["state"] == "PASSED":
                detail["patch"] = patch_view(run)
            data["details"][item["id"]] = detail
    template = (DIST / "index.html").read_text()
    styles = (DIST / "styles.css").read_text()
    script = (DIST / "app.js").read_text().replace("</script", r"<\/script")
    payload = json.dumps(data).replace("<", r"\u003c")
    html = template.replace('<link rel="stylesheet" href="/styles.css">', f"<style>{styles}</style>")
    html = html.replace('<script src="/app.js" defer></script>',
                        f'<script id="snapshot" type="application/json">{payload}</script><script>{script}</script>')
    html = html.replace("<head>", """<head><meta http-equiv="Content-Security-Policy"
        content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'">""")
    target = home / "dashboard.html"
    save(target, html.encode())
    return target


def launch_panel(home, args):
    if not all((DIST / f).is_file() for f in ("index.html", "styles.css", "app.js")):
        raise Problem("Build the UI with cd dashboard && npm ci && npm run build")
    if args.export:
        print("Offline dashboard", export(home))
        return 0
    if not 1024 <= args.port <= 65535:
        raise Problem("Use a port between 1024 and 65535")
    try:
        import uvicorn
        from .api import create_app
    except ImportError as exc:
        raise Problem("Install requirements-dashboard.txt in .venv to serve the dashboard") from exc
    token = secrets.token_urlsafe(32)
    addr = "127.0.0.1"
    app = create_app(home, token, args.port, live_project=args.live_project,
                     manage=args.manage, allow_models=args.allow_model, workspace=args.workspace)
    try:
        listener = socket.socket()
        # Permit a prompt restart after the previous session left connections in TIME_WAIT.
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((addr, args.port))
        listener.listen()
    except OSError as exc:
        raise Problem(f"Cannot bind local dashboard ({exc}). Try ./local dashboard --export") from exc
    with listener:
        print(f"Private dashboard URL  http://{addr}:{args.port}/#{token}", flush=True)
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, proxy_headers=False))
        # Uvicorn waits for active responses before invoking lifespan shutdown.
        app.state.stopping = lambda: server.should_exit
        server.run(sockets=[listener])
        return 0 if server.started else 2
