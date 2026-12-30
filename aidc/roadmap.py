"""Ordered workspace milestones. A roadmap advances only through accepted deliveries."""
import asyncio
import json
import uuid

from . import missions, planner
from .config import load_config
from .spec import require


ACTIONS = ("save_roadmap", "propose_roadmap", "advance_roadmap", "release_roadmap")
MODES = ("step", "milestone", "automatic")
RETRY = {"REJECTED", "CANCELLED", "FAILED", "MISSING"}


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS project_roadmaps(
        project TEXT PRIMARY KEY, version INTEGER NOT NULL, mode TEXT NOT NULL,
        pending TEXT NOT NULL, completed TEXT NOT NULL, mission TEXT UNIQUE, successor TEXT)""")


def read(home, db, project):
    require(db.execute("SELECT 1 FROM workspaces WHERE name=?", (project,)).fetchone(),
            "Unknown workspace project")
    row = db.execute("SELECT * FROM project_roadmaps WHERE project=?", (project,)).fetchone()
    if not row:
        return dict(version=0, mode="step", pending=[], completed=[], active=None, successor=None)
    active = None
    if row["mission"]:
        plan = missions.latest(db, row["mission"])
        active = dict(mission=plan["name"], revision=plan["n"], job=plan["job"], state=missions.state(home, plan))
    return dict(version=row["version"], mode=row["mode"], pending=json.loads(row["pending"]),
                completed=json.loads(row["completed"]), active=active, successor=row["successor"])


def current(studio, db, project, version):
    board = read(studio.home, db, project)
    require(type(version) is int and version == board["version"] and not board["successor"],
            "Roadmap changed. Refresh and open the latest project")
    return board


def text(value, limit, multiline=False):
    require(isinstance(value, str) and value.strip() and len(value) <= limit and
            all(c.isprintable() or (multiline and c in "\t\r\n") for c in value),
            f"Use nonempty roadmap text up to {limit} characters")
    return value.strip()


def items(values):
    require(isinstance(values, list) and len(values) <= 24, "Plan up to 24 upcoming items")
    result = []
    for value in values:
        require(isinstance(value, dict) and set(value) == {"milestone", "request"}, "Invalid roadmap item")
        result.append(dict(milestone=text(value["milestone"], 80), request=text(value["request"], 2000, True)))
    return result


def propose(studio, body):
    cfg = load_config(studio.home)
    require(body["approved"] is True and body["model"] == studio.models[0] == cfg["model"],
            "Confirm the roadmap goal and configured model")
    prompt = (
        "Plan a development roadmap for the supplied goal. No tools. Return only a JSON array of 1 to 24 "
        'objects with exactly {"milestone":"short label","request":"standalone development request"}. '
        "Group consecutive items under the same milestone label, up to 80 characters. Order items by "
        "dependency. Each request must be a small independently testable increment of up to 12 editable "
        "files. Include concrete acceptance criteria, preserve earlier functionality and keep each request "
        "under 2000 characters. Use no commands, credentials or other fields.\n"
        + json.dumps(dict(goal=text(body["goal"], 4000, True)), ensure_ascii=False))
    result, _ = asyncio.run(planner.ask(studio.home, cfg, prompt))
    require(result, "Empty roadmap proposal")
    return dict(items=items(result))


def check_link(studio, db, project, version, request):
    board = current(studio, db, project, version)
    require(board["pending"] and not board["active"], "No available roadmap item")
    first = board["pending"][0]["request"]
    require(request == first or request.startswith(first + "\n"),
            "Keep the roadmap request intact. Add clarifications on a new line")


def link(db, project, mission):
    db.execute("UPDATE project_roadmaps SET mission=?, version=version+1 WHERE project=?", (mission, project))


def advance(studio, db, project, board):
    active = board["active"]
    require(active and active["state"] == "ACCEPTED" and not board["successor"]
            and studio.members[active["mission"]]["workspace"] == project, "Accept the tracked result first")
    child = "step-" + uuid.uuid4().hex[:12]
    origin = {k: active[k] for k in ("mission", "revision", "job")}
    first, *pending = board["pending"]
    completed = [*board["completed"], dict(first, project=project, **origin)]
    db.execute("UPDATE project_roadmaps SET successor=?, version=version+1 WHERE project=?", (child, project))
    db.execute("INSERT INTO project_roadmaps VALUES(?,1,?,?,?,NULL,NULL)",
               (child, board["mode"], json.dumps(pending), json.dumps(completed)))
    # Replay verifies the pinned checkout, accepted revision, job, patch digest and output limits.
    studio.new_project(db, dict(action="continue", project=child, **origin))
    return dict(project=child)


def after_accept(studio, db, mission):
    row = db.execute("SELECT project FROM project_roadmaps WHERE mission=? AND successor IS NULL",
                     (mission,)).fetchone()
    if not row:
        return None
    project = row["project"]
    board = read(studio.home, db, project)
    queue = board["pending"]
    boundary = len(queue) == 1 or queue[0]["milestone"] != queue[1]["milestone"]
    if board["mode"] == "step" or (board["mode"] == "milestone" and boundary):
        return dict(project=project, paused=True)
    return advance(studio, db, project, board)


def command(studio, db, body):
    action = body["action"]
    extra = {"save_roadmap": {"items", "mode"}, "propose_roadmap": {"approved", "model", "goal"},
             "advance_roadmap": {"mission", "revision", "job"}, "release_roadmap": {"mission", "revision", "job"}}
    require(set(body) == {"action", "project", "base", "version"} | extra[action], "Invalid roadmap fields")
    project = body["project"]
    _, row = studio.project(db, project)
    require(body["base"] == row["base"], "Stale project snapshot")
    board = current(studio, db, project, body["version"])
    active = board["active"]
    if action in ("propose_roadmap", "save_roadmap"):
        require(not active, "Finish or release the active item first")
        if action == "propose_roadmap":
            return propose(studio, body)
        require(body["mode"] in MODES, "Choose a roadmap checkpoint mode")
        pending = items(body["items"])
        db.execute("""INSERT INTO project_roadmaps VALUES(?,1,?,?,'[]',NULL,NULL)
                      ON CONFLICT(project) DO UPDATE SET version=version+1,mode=excluded.mode,pending=excluded.pending""",
                   (project, body["mode"], json.dumps(pending)))
    else:
        require(active and type(body["revision"]) is int and
                all(active[k] == body[k] for k in ("mission", "revision", "job")), "Stale roadmap mission")
        if action == "advance_roadmap":
            return advance(studio, db, project, board)
        require(active["state"] in RETRY, "Only unsuccessful missions can be unlinked")
        link(db, project, None)
    return read(studio.home, db, project)
