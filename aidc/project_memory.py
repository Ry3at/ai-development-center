"""Local notes on a project snapshot. Only explicitly selected versions leave the workspace."""
import json
import time

from .spec import require


KINDS = ("Goal", "Decision", "Convention", "Issue", "Implementation")


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS project_notes(
        id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL, version INTEGER NOT NULL,
        kind TEXT NOT NULL, text TEXT NOT NULL, updated REAL NOT NULL, inherited TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS notes_by_project ON project_notes(project)")


def inherit(db, parent, project):
    """Fork notes with fresh identities alongside a local edit or an accepted follow-up."""
    db.execute("""INSERT INTO project_notes(project,version,kind,text,updated,inherited)
                  SELECT ?,1,kind,text,updated,project FROM project_notes WHERE project=? ORDER BY id""",
               (project, parent))


def lineage(db, project):
    """Describe only changes leading to this snapshot, excluding sibling results and source bodies."""
    history = []
    seen = set()
    while project not in seen and len(history) < 12:
        seen.add(project)
        edit = db.execute("SELECT parent,file FROM workspace_edits WHERE project=?", (project,)).fetchone()
        delivery = db.execute("""SELECT w.parent,w.mission,w.revision,p.spec FROM workspace_parents w
            JOIN plans p ON p.name=w.mission AND p.n=w.revision AND p.job=w.job
            WHERE w.project=? AND p.decision='ACCEPTED'""", (project,)).fetchone()
        if not (edit or delivery):
            break
        item = dict(project=project, parent=(delivery or edit)["parent"])
        if delivery:
            spec = json.loads(delivery["spec"])
            item.update(mission=delivery["mission"], revision=delivery["revision"], title=spec["title"],
                        targets=[f for task in spec["tasks"] for f in task["files"]])
        if edit:
            item["edited"] = edit["file"]
        history.append(item)
        project = item["parent"]
    return history


def read(db, project):
    require(db.execute("SELECT 1 FROM workspaces WHERE name=?", (project,)).fetchone(),
            "Unknown workspace project")
    rows = db.execute("""SELECT id,version,kind,text,updated,inherited FROM project_notes
                         WHERE project=? ORDER BY updated DESC,id DESC""", (project,))
    return dict(notes=[dict(row) for row in rows], history=lineage(db, project))


def identity(item):
    require(all(type(item[k]) is int and 0 < item[k] < 2**63 for k in ("id", "version")),
            "Invalid note reference")
    return item["id"], item["version"]


def update(studio, db, body):
    action = body["action"]
    fields = {"action", "project", "base"}
    if action != "add_note":
        fields.update(("id", "version"))
    if action != "delete_note":
        fields.update(("kind", "text"))
    require(set(body) == fields, "Invalid project note fields")
    _, row = studio.project(db, body["project"])
    project = row["name"]
    require(body["base"] == row["base"], "Stale project snapshot")
    if action != "delete_note":
        kind, text = body["kind"], body["text"]
        require(kind in KINDS and isinstance(text, str) and 0 < len(text.strip()) <= 2000
                and all(c.isprintable() or c in "\n\r\t" for c in text),
                "Choose a note category and enter up to 2,000 characters")
        values = (kind, text.strip(), time.time(), project)
    if action == "add_note":
        count = db.execute("SELECT count(*) FROM project_notes WHERE project=?", (project,)).fetchone()[0]
        require(count < 64, "Keep up to 64 notes per project")
        db.execute("INSERT INTO project_notes(kind,text,updated,project,version) VALUES(?,?,?,?,1)", values)
    else:
        key = identity(body)
        if action == "delete_note":
            cursor = db.execute("DELETE FROM project_notes WHERE project=? AND id=? AND version=?", (project, *key))
        else:
            cursor = db.execute("""UPDATE project_notes SET kind=?,text=?,updated=?,version=version+1,inherited=NULL
                                   WHERE project=? AND id=? AND version=?""", (*values, *key))
        require(cursor.rowcount == 1, "Note changed or missing. Refresh project memory")
    return read(db, project)


def selected(db, project, selection):
    require(isinstance(selection, dict) and set(selection) == {"approved", "notes"}
            and selection["approved"] is True and isinstance(selection["notes"], list)
            and 1 <= len(selection["notes"]) <= 8, "Confirm one to eight project notes")
    notes = []
    seen = set()
    for ref in selection["notes"]:
        require(isinstance(ref, dict) and set(ref) == {"id", "version"}, "Invalid note reference")
        key = identity(ref)
        row = db.execute("SELECT kind,text FROM project_notes WHERE project=? AND id=? AND version=?",
                         (project, *key)).fetchone()
        require(row and key[0] not in seen, "Note changed, missing or repeated. Refresh project memory")
        seen.add(key[0])
        notes.append(dict(ref, text=row["kind"] + " · " + row["text"]))
    encoded = json.dumps(notes, ensure_ascii=False, separators=(",", ":")).encode()
    require(len(encoded) <= 8192, "Select up to 8 KiB of project notes")
    return notes
