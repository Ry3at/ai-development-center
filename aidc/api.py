"""Single-user, single-process local API. No arbitrary check, project or provider input."""
from collections import OrderedDict
import asyncio
import base64
import hashlib
import hmac
import json
import re
import subprocess
import sys
import threading
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response, StreamingResponse

from . import agents, experiments, missions, operations, planner, portfolio, projects, runtime
from .management import Management
from .studio import Studio
from .config import Problem, capacity, load_config, resources
from .dashboard import DIST, board, details, patch_view, record
from .demo import sample
from .spec import validate
from .store import Run
from .workspace import revision


def create_app(home, token, port, *, live_project=None, manage=None, allow_models=(), workspace=False):
    if sum(map(bool, (manage, live_project, workspace))) > 1 or (allow_models and not (manage or workspace)):
        raise Problem("Choose one dashboard authorization mode")
    manager = Management(home, manage, allow_models) if manage else None
    if workspace:
        manager = Studio(home, allow_models)
    approved = projects.read(home, live_project) if live_project else None
    allowed = approved["registration"] if approved else None
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.stopping = lambda: False
    if workspace:
        manager.stopping = lambda: app.state.stopping()
    host = f"127.0.0.1:{port}"
    assets = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
              "/styles.css": ("styles.css", "text/css")}
    submissions = OrderedDict()
    lock = threading.Lock()

    @app.middleware("http")
    async def authorize(request: Request, call_next):
        headers = request.headers
        if headers.get("host") != host or headers.get("origin", "http://" + host) != "http://" + host:
            return Response(status_code=403)
        if workspace and request.url.path == "/app-frame" and request.method == "GET":
            # Public bootloader only. The accepted bundle arrives over a private MessageChannel.
            script = (DIST / "frame.js").read_bytes()
            digest = base64.b64encode(hashlib.sha256(script).digest()).decode()
            return Response(b'<!doctype html><meta charset="utf-8"><title>Application preview</title>'
                            b'<body><app-root></app-root><script>' + script + b'</script>',
                            media_type="text/html", headers={
                "Cache-Control":"no-store", "X-Content-Type-Options":"nosniff", "Referrer-Policy":"no-referrer",
                "Permissions-Policy":"camera=(), microphone=(), geolocation=(), display-capture=()",
                "Content-Security-Policy": "sandbox allow-scripts; default-src 'none'; frame-ancestors 'self'; "
                    f"script-src 'sha256-{digest}' blob:; style-src 'unsafe-inline'; img-src data:; "
                    "connect-src 'none'; worker-src 'none'; form-action 'none'; base-uri 'none'"})
        if request.url.path in assets and request.method == "GET":
            name, mime = assets[request.url.path]
            response = Response((DIST / name).read_bytes(), media_type=mime)
        elif not hmac.compare_digest(headers.get("authorization", "").encode(), f"Bearer {token}".encode()):
            return Response(status_code=401)
        elif request.method == "POST" and (
                ((manager or approved) and request.url.path == "/v1/management")
                or (workspace and request.url.path == "/v1/workspace")):
            limit = 24 * 1024 * 1024 if request.url.path == "/v1/workspace" else 524288
            size = headers.get("content-length", "")
            if (request.url.query or "transfer-encoding" in headers or not re.fullmatch("[0-9]{1,8}", size)
                    or not 1 <= int(size) <= limit or headers.get("content-type") != "application/json"):
                return JSONResponse({"detail": f"Expected a JSON command up to {limit // 1024} KiB"}, status_code=400)
            response = await call_next(request)
        elif request.method == "POST" and (headers.get("content-length", "0") != "0"
                                           or "transfer-encoding" in headers or request.url.query):
            return JSONResponse({"detail": "This command takes no input"}, status_code=400)
        else:
            response = await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                       "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"})
        return response

    @app.exception_handler(Problem)
    async def problem(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.get("/v1/management")
    def management():
        return manager.settings() if manager else None

    @app.get("/v1/management/{name}")
    def inspect_mission(name: str):
        if not manager or name not in manager.members:
            raise HTTPException(403, "Mission is read-only")
        return manager.inspect(name)

    @app.get("/v1/management/{name}/history")
    def revision_history(name: str, base: int | None = None):
        if not manager or name not in manager.members:
            raise HTTPException(403, "Mission is read-only")
        return manager.history(name, base)

    async def command_body(request):
        try:
            raw = await request.body()
            if len(raw) != int(request.headers["content-length"]):
                raise ValueError()
            body = json.loads(raw.decode(), object_pairs_hook=planner.unique_fields)
            if not isinstance(body, dict):
                raise ValueError()
            json.dumps(body, ensure_ascii=False).encode()
        except (ValueError, RecursionError, Problem):
            raise HTTPException(400, "Invalid JSON command") from None
        return body

    def studio():
        if not workspace:
            raise HTTPException(403, "Workspace mode required")
        return manager

    @app.get("/v1/workspace")
    def workspace_projects():
        return studio().catalog()

    @app.get("/v1/workspace/templates")
    def workflow_catalog():
        return studio().templates()

    @app.get("/v1/workspace/templates/{key}/revisions/{version}")
    def workflow_template(key: str, version: int):
        return studio().template(key, version)

    @app.get("/v1/experiments/{project}")
    def experiments_for(project: str):
        return experiments.catalog(studio().home, project)

    @app.get("/v1/experiments/{project}/{name}")
    def experiment(project: str, name: str):
        return experiments.read(studio().home, project, name)

    @app.get("/v1/experiments/{project}/{name}/bundle")
    def experiment_download(project: str, name: str):
        data = experiments.read(studio().home, project, name, download=True)
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{name}-evaluation.zip"'})

    @app.get("/v1/workspace/{name}/conversation")
    def conversation(name: str):
        return studio().conversation(name)

    @app.get("/v1/workspace/{name}/map")
    def project_map(name: str):
        return studio().code_map(name)

    @app.get("/v1/workspace/{name}/impact/{revision}")
    def plan_impact(name: str, revision: int):
        return studio().impact(name, revision)

    @app.get("/v1/workspace/{name}/forecast/{revision}")
    def execution_forecast(name: str, revision: int):
        return studio().impact(name, revision, estimate=True)

    @app.get("/v1/workspace/{name}/memory")
    def project_memory(name: str):
        return studio().memory(name)

    @app.get("/v1/workspace/{name}/roadmap")
    def project_roadmap(name: str):
        return studio().roadmap(name)

    @app.get("/v1/workspace/{name}/files/{index}")
    def workspace_preview(name: str, index: int):
        return studio().preview(name, index)

    @app.get("/v1/workspace/{name}/source/{revision}/{job}")
    @app.get("/v1/workspace/{name}/source/{revision}/{job}/{index}")
    def delivery_source(name: str, revision: int, job: str, index: int | None = None):
        return studio().delivery_source(name, revision, job, index)

    @app.get("/v1/workspace/{name}/runtime/{job}")
    def runtime_info(name: str, job: str):
        return runtime.read(studio(), name, job)

    @app.get("/v1/workspace/{name}/runtime/{job}/download")
    def runtime_files(name: str, job: str):
        data = runtime.read(studio(), name, job, download=True)
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="runtime-data.zip"'})

    @app.get("/v1/workspace/{name}/delivery")
    def delivery(name: str):
        return Response(studio().archive(name), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{name}.zip"'})

    @app.post("/v1/workspace")
    async def workspace_command(request: Request):
        result = await run_in_threadpool(studio().command, await command_body(request))
        if isinstance(result, bytes):
            return Response(result, media_type="application/zip",
                            headers={"Content-Disposition": 'attachment; filename="angular-app.zip"'})
        return result

    @app.post("/v1/management")
    async def manage_mission(request: Request):
        if not manager and not approved:
            raise HTTPException(403, "Read-only session")
        body = await command_body(request)
        if approved:
            if body.get("registration") != allowed:
                raise HTTPException(403, "Project outside this session")
            if body.get("action") == "series":
                return await run_in_threadpool(once, request, lambda: portfolio.project_command(home, approved, body))
            key = await run_in_threadpool(portfolio.project_command, home, approved, body)
            return {"id": key}
        if body.get("action") == "batch":
            args = await run_in_threadpool(manager.batch, body)
            await run_in_threadpool(launch, *args)
            return {"accepted": True}
        if not isinstance(body.get("mission"), str) or body["mission"] not in manager.members:
            raise HTTPException(403, "Mission is read-only")
        return await run_in_threadpool(manager.submit, body)

    @app.get("/v1/agents")
    def agent_roles():
        return {"build": "Use the existing OpenCode build agent and its configured permissions.",
                **agents.WORKERS, "review": agents.READ_ONLY["review"],
                "gate": "Run the local checks against verified prerequisites. No model invocation."}

    @app.get("/v1/missions")
    def mission_plans():
        return missions.catalog(home, graphs=True)

    @app.get("/v1/projects")
    def plans():
        return projects.catalog(home, allowed)

    @app.get("/v1/jobs")
    def jobs():
        return board(home)

    @app.get("/v1/operations")
    def overview():
        return operations.snapshot(home, manager, approved)

    @app.get("/v1/resources")
    def profile():
        cfg = load_config(home)
        host = resources(home)
        slots = min(cfg["workers"], capacity(host)) if host["disk"] >= 1 else 0
        return dict(**host, configured=cfg["workers"], slots=slots, token_limit=cfg.get("job_token_limit"))

    def read_events(key, cursor):
        # Release the SQLite read transaction before yielding to a slow client.
        with record(home, key) as run:
            run.db.execute("BEGIN")
            rows = run.db.execute("SELECT seq,ts,task,state,note FROM events "
                                  "WHERE seq>? ORDER BY seq LIMIT 500", (cursor,))
            return run.state(), [dict(row) for row in rows]

    @app.get("/v1/jobs/{key}/events")
    async def stream(key: str, request: Request, after: int = 0):
        last = request.headers.get("last-event-id", str(after))
        if not re.fullmatch(r"[0-9]{1,19}", last) or int(last) >= 2**63:
            raise HTTPException(400, "Invalid event cursor")
        start = int(last)
        initial = await run_in_threadpool(read_events, key, start)

        async def frames():
            state, rows = initial
            cursor = start
            heartbeat = time.monotonic()
            while not app.state.stopping():
                for event in rows:
                    cursor = event["seq"]
                    yield f"id: {cursor}\ndata: {json.dumps(event)}\n\n"
                if len(rows) < 500:
                    if state in {"PASSED", "FAILED", "CANCELLED", "INTERRUPTED", "REPAIR_PENDING"}:
                        return
                    if time.monotonic() - heartbeat >= 10:
                        yield ": keepalive\n\n"
                        heartbeat = time.monotonic()
                    await asyncio.sleep(.35)
                state, rows = await run_in_threadpool(read_events, key, cursor)
        return StreamingResponse(frames(), media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no"})

    @app.get("/v1/jobs/{key}")
    def job(key: str, after: int = 0):
        if not 0 <= after < 2**63:
            raise HTTPException(400, "Invalid event cursor")
        with record(home, key) as run:
            data = details(run, after)
            if data["state"] == "RUNNING" and data["mode"] != "demo":
                data["idle_seconds"] = load_config(home)["idle_seconds"]
            if data["state"] == "QUEUED":
                data["hold"] = portfolio.hold(home, key)
            return data

    @app.get("/v1/jobs/{key}/patch")
    def diff(key: str):
        with record(home, key) as run:
            return patch_view(run)

    def once(request, create):
        # Scope the key to a single operation so a demo key cannot select a real job.
        nonce = request.headers.get("idempotency-key", "")
        if not re.fullmatch(r"[a-zA-Z0-9-]{16,64}", nonce):
            raise HTTPException(400, "Missing or invalid idempotency key")
        nonce = (request.url.path, nonce)
        with lock:
            if nonce in submissions:
                return {"id": submissions[nonce]}
            key = create()
            submissions[nonce] = key
            if len(submissions) > 1024:
                submissions.popitem(last=False)
            return {"id": key}

    @app.post("/v1/projects/{registration}/jobs", status_code=202)
    def queue_plan(registration: str, request: Request):
        if not approved or registration != allowed:
            raise HTTPException(403, "Start the dashboard with --live-project for this registration")
        return once(request, lambda: projects.enqueue(home, load_config(home), approved))

    def demo():
        if resources(home)["disk"] < 1:
            raise Problem("Free at least 1 GiB on the state volume")
        cfg = load_config(home)
        source, spec = sample(home)
        validate(spec)
        meta = dict(source=str(source), base=revision(source), spec=spec, mode="demo", attempts=2,
                    model=cfg["model"], isolate_checks=False, require_service=False)
        run = Run.create(home, meta, queued=True, quiet=True)
        run.close()
        return run.path.name

    @app.post("/v1/jobs", status_code=202)
    def submit(request: Request):
        return once(request, demo)

    def launch(*args):
        cmd = [sys.executable, "-m", "aidc", "--home", str(home), *args, "--background"]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=30)
        except subprocess.TimeoutExpired as exc:
            raise Problem("Launch timed out. Check job status before retrying.") from exc
        if result.returncode:
            raise Problem("Launch failed. Check the supervisor lock, source, isolation and worker readiness.")

    @app.post("/v1/work", status_code=202)
    def start_next():
        if not any(j["mode"] == "demo" and j["state"] == "QUEUED" for j in board(home)["jobs"]):
            raise Problem("No waiting demos")
        launch("work", "--limit", "1")
        return {"accepted": True}

    @app.post("/v1/jobs/{key}/{action}", status_code=202)
    def control(key: str, action: str):
        with record(home, key) as run:
            meta = run.meta()
            registered = bool(approved and meta.get("registration") == allowed)
            managed = manager and manager.controls(run)
            if meta["mode"] != "demo" and not (registered or managed):
                raise HTTPException(403, "This job is read-only in this dashboard session")
            if action in {"start", "resume"}:
                if not managed and (not registered or action == "resume"):
                    raise HTTPException(403, "Live execution not authorized for this job")
                if run.state() != ("QUEUED" if action == "start" else "INTERRUPTED"):
                    raise Problem("Job is no longer eligible for this command")
                if action == "start" and (reason := portfolio.hold(home, key)):
                    raise Problem(reason)
                if managed:
                    if meta.get("require_service"):
                        raise Problem("Use the CLI with --service to resume this managed job")
                    missions.verify(home, load_config(home), meta, key)
                else:
                    projects.verify(home, meta, load_config(home))
                launch("dispatch" if action == "start" else "resume", key, "--live")
            elif action == "cancel":
                if not run.leave_queue(cancel=True):
                    raise Problem("Only waiting jobs can be cancelled")
            elif action == "stop":
                run.request_stop()
            else:
                raise HTTPException(404)
            return {"id": key}
    return app
