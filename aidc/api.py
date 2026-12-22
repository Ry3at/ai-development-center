"""Single-user, single-process local API. No arbitrary check, project or provider input."""
from collections import OrderedDict
import hmac
import re
import subprocess
import sys
import threading

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from .config import Problem, load_config, resources
from .dashboard import DIST, board, details, patch_view, record
from .demo import sample
from .spec import validate
from .store import Run
from .workspace import revision


def create_app(home, token, port):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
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
        if request.url.path in assets and request.method == "GET":
            name, mime = assets[request.url.path]
            response = Response((DIST / name).read_bytes(), media_type=mime)
        elif not hmac.compare_digest(headers.get("authorization", "").encode(), f"Bearer {token}".encode()):
            return Response(status_code=401)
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

    @app.get("/v1/jobs")
    def jobs():
        return board(home)

    @app.get("/v1/jobs/{key}")
    def job(key: str, after: int = 0):
        if not 0 <= after < 2**63:
            raise HTTPException(400, "Invalid event cursor")
        with record(home, key) as run:
            return details(run, after)

    @app.get("/v1/jobs/{key}/patch")
    def diff(key: str):
        with record(home, key) as run:
            return patch_view(run)

    @app.post("/v1/jobs", status_code=202)
    def submit(request: Request):
        nonce = request.headers.get("idempotency-key", "")
        if not re.fullmatch(r"[a-zA-Z0-9-]{16,64}", nonce):
            raise HTTPException(400, "Missing or invalid idempotency key")
        with lock:
            if nonce in submissions:
                return {"id": submissions[nonce]}
            if resources(home)["disk"] < 1:
                raise Problem("Free at least 1 GiB on the state volume")
            cfg = load_config(home)
            source, spec = sample(home)
            validate(spec)
            meta = dict(source=str(source), base=revision(source), spec=spec, mode="demo", attempts=2,
                        model=cfg["model"], isolate_checks=False, require_service=False)
            run = Run.create(home, meta, queued=True, quiet=True)
            run.close()
            submissions[nonce] = run.path.name
            if len(submissions) > 1024:
                submissions.popitem(last=False)
            return {"id": run.path.name}

    @app.post("/v1/work", status_code=202)
    def start_next():
        if not any(j["mode"] == "demo" and j["state"] == "QUEUED" for j in board(home)["jobs"]):
            raise Problem("No waiting demos")
        cmd = [sys.executable, "-m", "aidc", "--home", str(home), "work", "--limit", "1", "--background"]
        result = subprocess.run(cmd, capture_output=True, timeout=30)
        if result.returncode:
            raise Problem("Could not start a batch. Check for an active supervisor.")
        return {"accepted": True}

    @app.post("/v1/jobs/{key}/{action}", status_code=202)
    def control(key: str, action: str):
        with record(home, key) as run:
            if run.meta()["mode"] != "demo":
                raise HTTPException(403, "Use the CLI to control provider jobs")
            if action == "cancel":
                if not run.leave_queue(cancel=True):
                    raise Problem("Only waiting jobs can be cancelled")
            elif action == "stop":
                run.request_stop()
            else:
                raise HTTPException(404)
            return {"id": key}
    return app
