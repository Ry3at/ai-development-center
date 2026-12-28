"""Private dashboard projects. Clients specify file contents, never host paths or commands."""
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import tempfile
import zipfile

from . import development, experiments, files, functional, missions, planner, preview, routing, runtime, workflows, workspace
from .config import Problem, load_config
from .dashboard import record
from .management import Management
from .spec import require
from .store import exclusive

MAX_TOTAL = 16 * 1024 * 1024
PREVIEW = 32768
CHECKS = ("text", "python", "json", "csv")
# The interpreter ignores the working directory and environment. Never import or execute a target.
VALIDATOR = r"""import csv, io, json, pathlib, sys
kind, name = sys.argv[1:]
path = pathlib.Path(name)
if path.is_symlink() or not path.is_file() or path.stat().st_size > 8388608:
    sys.exit('Expected a regular output up to 8 MiB')
text = path.read_text(encoding='utf-8')
if not text.strip() or '\0' in text:
    sys.exit('Expected nonempty UTF-8 text')
if kind == 'python':
    compile(text, name, 'exec')
elif kind == 'json':
    def invalid(value):
        raise ValueError('Non-JSON numeric constant')
    json.loads(text, parse_constant=invalid)
elif kind == 'csv':
    rows = csv.reader(io.StringIO(text), strict=True)
    width = len(next(rows))
    if not width or any(len(row) != width for row in rows):
        sys.exit('Expected consistent CSV column counts')
"""


def filename(value):
    require(isinstance(value, str) and value and len(value.encode()) <= 200 and value.isprintable()
            and "\\" not in value and ":" not in value, "Use a visible relative file path up to 200 bytes")
    parts = value.split("/")
    require(len(parts) <= 16 and all(piece and piece == piece.strip() and not piece.startswith((".", "-"))
            and piece.casefold() not in ("opencode.json", "opencode.jsonc", "agents.md", "claude.md")
            for piece in parts), "Use up to 16 visible path components without agent configuration")
    return value


def validate_tree(names):
    """Reject file/directory conflicts and inconsistent spelling before writing or planning."""
    entries = {}
    for name in names:
        parts = name.split("/")
        for depth in range(1, len(parts)+1):
            path = "/".join(parts[:depth])
            entry = (path, depth == len(parts))
            require(entries.setdefault(path.casefold(), entry) == entry,
                    "Use consistent capitalization and separate file and directory names")


def inputs(items):
    require(isinstance(items, list) and len(items) <= 64, "Choose up to 64 files")
    total = extracted = 0
    selected = {}
    seen = set()
    with tempfile.TemporaryDirectory() as tmp:
        for item in items:
            require(isinstance(item, dict) and set(item) == {"name", "data"}
                    and isinstance(item["data"], str), "Expected a file name and base64 data")
            name = filename(item["name"])
            require(name.casefold() not in seen, "Duplicate file name")
            seen.add(name.casefold())
            try:
                raw = base64.b64decode(item["data"], validate=True)
            except ValueError:
                raise Problem("Invalid base64 file") from None
            total += len(raw)
            require(len(raw) <= files.MAX_FILE and total <= MAX_TOTAL, "Limit files to 8 MiB each and 16 MiB total")
            # Extract each upload in its own empty directory before validating the converted tree.
            path = Path(tmp) / str(len(selected)) / Path(name).name
            path.parent.mkdir()
            path.write_bytes(raw)
            out, data = files.extract(path)
            out = str(Path(name).with_name(out))
            extracted += len(data)
            require(extracted <= MAX_TOTAL and filename(out).casefold() not in map(str.casefold, selected),
                    "Duplicate extracted name or more than 16 MiB of text")
            selected[out] = data
    validate_tree(selected)
    return selected


class Studio(Management):
    def __init__(self, home, extra_models):
        cfg = load_config(home)
        self.models = list(dict.fromkeys([cfg["model"], *extra_models]))
        for model in extra_models:
            routing.validate({"models": {"review": model}}, cfg["model"])
        self.folder = home.with_name(home.name + "-workspaces")
        require(not self.folder.is_symlink(), "Invalid workspace directory")
        self.folder.mkdir(mode=0o700, exist_ok=True)
        names = []
        with missions.database(home, write=True) as db:
            workflows.initialize(db)
            experiments.initialize(db)
            runtime.initialize(db)
            development.initialize(db)
            db.execute("CREATE TABLE IF NOT EXISTS workspaces(name TEXT PRIMARY KEY, base TEXT, files TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS workspace_parents(project TEXT PRIMARY KEY, "
                       "parent TEXT, mission TEXT, revision INTEGER, job TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS workspace_edits(project TEXT PRIMARY KEY, parent TEXT, file TEXT)")
            projects = dict(db.execute("SELECT name,base FROM workspaces"))
            for name, saved in db.execute("SELECT name,policy FROM missions"):
                policy = json.loads(saved)
                project = policy.get("workspace")
                if project in projects and policy["source"] == str(self.folder / project) and policy["base"] == projects[project]:
                    names.append(name)
        super().__init__(home, names, extra_models)

    def settings(self):
        return dict(super().settings(), workspace=True, models=self.models, root="")

    def catalog(self):
        members = self.members
        with missions.database(self.home) as db:
            parents = {r["project"]: dict(r) for r in db.execute("SELECT * FROM workspace_parents")}
            edits = {r["project"]: dict(r) for r in db.execute("SELECT * FROM workspace_edits")}
            return [dict(name=name, base=base, files=json.loads(saved), origin=parents.get(name), edit=edits.get(name),
                         missions=[k for k, v in members.items() if v["workspace"] == name])
                    for name, base, saved in db.execute("SELECT * FROM workspaces ORDER BY rowid DESC")]

    def conversation(self, name):
        with missions.database(self.home) as db:
            return development.history(db, name)

    def templates(self):
        with missions.database(self.home) as db:
            return workflows.catalog(db)

    def template(self, key, version):
        with missions.database(self.home) as db:
            return workflows.read(db, key, version)

    def project(self, db, name):
        require(isinstance(name, str), "Choose a workspace project")
        row = db.execute("SELECT * FROM workspaces WHERE name=?", (name,)).fetchone()
        require(row, "Unknown workspace project")
        source = self.folder / name
        require(source.resolve() == source and workspace.revision(source) == row["base"],
                "Restore the original project snapshot")
        return source, row

    def inspect(self, name):
        result = super().inspect(name)
        project = self.members[name]["workspace"]
        with missions.database(self.home) as db:
            row = db.execute("SELECT files FROM workspaces WHERE name=?", (project,)).fetchone()
            result.update(project=project, inputs=json.loads(row["files"]))
            origin = db.execute("SELECT detail FROM memory WHERE name=? AND n=1 AND action='WORKFLOW'", (name,)).fetchone()
            if origin:
                result["workflow"] = json.loads(origin[0])
        return result

    @staticmethod
    def file_preview(source, project, names, index, outputs):
        require(0 <= index < len(names), "Unknown project file")
        path = names[index]
        data = outputs.get(path)
        if data is None:
            data = workspace.git(source, "cat-file", "blob", project["base"] + ":" + path)
        text = data[:PREVIEW].decode("utf-8", errors="ignore")
        return dict(text=text, truncated=len(data) > PREVIEW, editable="\0" not in text and text.encode() == data)

    def preview(self, name, index):
        with missions.database(self.home) as db:
            source, row = self.project(db, name)
            return self.file_preview(source, row, json.loads(row["files"]), index, {})

    def delivery_source(self, name, revision, job, index=None):
        with missions.database(self.home) as db:
            _, source, project, (outputs, removed, _) = self.delivery_tree(db, name, revision, job)
            names = sorted((set(json.loads(project["files"])) - removed) | outputs.keys())
            if index is None:
                return dict(files=names, changed=sorted(outputs))
            return self.file_preview(source, project, names, index, outputs)

    def new_project(self, db, body):
        name = body.get("project")
        require(isinstance(name, str)
                and re.fullmatch("[a-z][a-z0-9_-]{0,39}", name), "Use a lowercase project ID up to 40 characters")
        dest = self.folder / name
        require(self.folder.resolve() == self.folder and not dest.exists() and not dest.is_symlink()
                and not db.execute("SELECT 1 FROM workspaces WHERE name=?", (name,)).fetchone(),
                "Project already exists or workspace unavailable")
        with tempfile.TemporaryDirectory(dir=self.folder) as tmp:
            root = Path(tmp) / "project"
            if body["action"] == "import":
                require(set(body) == {"action", "project", "files"}, "Invalid import fields")
                selected = inputs(body["files"])
                base = files.initialize(root, selected)
                names = list(selected)
            elif body["action"] == "edit_file":
                base, names = self.edit_copy(db, body, root)
            else:
                base, names = self.continue_project(db, body, root)
            db.execute("INSERT INTO workspaces VALUES(?,?,?)", (name, base, json.dumps(names)))
            root.rename(dest)
        return dict(project=name)

    def command(self, body):
        if body.get("action") in ("validate_experiment", "run_experiment"):
            return experiments.command(self, body)
        with exclusive(self.home), missions.database(self.home, write=True) as db:
            if body.get("action") == "inspect_data":
                return runtime.inspect_data(self, db, body)
            if body.get("action") in ("preview_python", "run_app", "build_angular", "launch_angular"):
                return preview.run(self, db, body)
            if body.get("action") == "develop":
                return development.develop(self, db, body)
            if body.get("action") in ("import", "continue", "edit_file"):
                return self.new_project(db, body)
            shared = {"action", "project", "base", "outputs", "policy"}
            saving = body.get("action") == "save_template"
            reference = None
            if saving:
                require(set(body) == shared | {"id", "description", "version"}, "Invalid workflow fields")
            else:
                fields = shared | {"title", "goal", "mode", "name"}
                require(body.get("action") == "plan" and set(body) in (fields, fields | {"workflow"}),
                        "Invalid workspace command")
                name = body["name"]
                missions.new_name(db, name)
                if "workflow" in body:
                    reference = body["workflow"]
                    require(isinstance(reference, dict) and set(reference) == {"id", "version"},
                            "Invalid workflow reference")
                    workflows.read(db, reference["id"], reference["version"])
            source, row = self.project(db, body["project"])
            require(row["base"] == body["base"], "Stale project revision")
            cfg = load_config(self.home)
            settings = routing.validate(body["policy"], cfg["model"])
            require(cfg["model"] == self.models[0] and not settings.get("recover_abandoned")
                    and all(m in self.models for m in settings.get("models", {}).values()),
                    "Use the configured model list and manual recovery")
            if saving:
                sample = dict(body, mode="offline", goal="Review the objective", title="Workflow")
                brief, items = self.brief(sample, json.loads(row["files"]))
                planner.assemble(brief, items)
                return workflows.save(db, body)
            policy = self.policy(cfg, row, settings, source)
            brief, items = self.brief(body, json.loads(row["files"]))
            if body["mode"] == "live":
                spec, origin = missions.generated(self.home, cfg, policy, brief)
            else:
                spec, origin = planner.assemble(brief, items), "workspace"
            missions.add_review(brief, spec)
            self.insert_draft(db, name, brief, policy, spec, origin)
            if reference:
                missions.remember(db, name, 1, "WORKFLOW", json.dumps(reference))
            self.publish_draft(db, name)
            return dict(name=name)

    @staticmethod
    def policy(cfg, row, settings, source):
        return dict(source=str(source), base=row["base"], mode="run", attempts=cfg["attempts"],
                    model=cfg["model"], opencode=cfg["opencode"], isolate_checks=True, require_service=False,
                    workspace=row["name"], policy=settings)

    @staticmethod
    def insert_draft(db, name, brief, policy, spec, origin):
        db.execute("INSERT INTO missions VALUES(?,?,?)", (name, json.dumps(brief), json.dumps(policy)))
        missions.save_draft(db, name, 1, spec, origin)

    def publish_draft(self, db, name):
        snapshot = missions.snapshot(db, missions.latest(db, name))
        db.commit()
        self.options[name] = self.models
        self.members = {**self.members, name: snapshot}

    @staticmethod
    def brief(body, imports):
        outputs = body["outputs"]
        require(body["mode"] in ("offline", "live") and isinstance(outputs, list) and 1 <= len(outputs) <= 12,
                "Choose a planning mode and 1 to 12 outputs")
        require(isinstance(body["goal"], str) and 0 < len(body["goal"]) <= 16000, "Invalid objective")
        targets, roles, items, checks = {}, {}, [], []
        existing = {n.casefold(): n for n in imports}
        suites = set()
        for i, out in enumerate(outputs, 1):
            fields = {"name", "role", "check", "prompt"}
            if isinstance(out, dict) and "depends_on" in out:
                fields.add("depends_on")
            require(isinstance(out, dict) and (set(out) == fields and out["check"] in CHECKS or
                    set(out) == fields | {"suite"} and out["check"] == "unittest"),
                    "Choose a built-in check for each output")
            path = filename(out["name"])
            require(existing.get(path.casefold(), path) == path and path.casefold() not in map(str.casefold, targets),
                    "Use distinct outputs and match the original capitalization")
            if out["check"] == "unittest":
                check = functional.command(out["suite"], path, imports)
                suites.add(out["suite"])
            else:
                check = ["/usr/bin/python3", "-I", "-S", "-c", VALIDATOR, out["check"], path]
            targets[path] = [check]
            checks.append(check)
            roles[path] = out["role"]
            require(isinstance(out["prompt"], str) and (body["mode"] == "offline" or out["prompt"] == ""),
                    "Live planning takes the objective and assignments only")
            deps = out.get("depends_on", [])
            previous = {item["id"] for item in items}
            require(isinstance(deps, list) and len(deps) < i
                    and all(isinstance(d, str) and d in previous for d in deps)
                    and len(set(deps)) == len(deps) and (body["mode"] == "offline" or not deps),
                    "Select distinct earlier outputs as offline prerequisites")
            instructions = out["prompt"]
            if instructions:
                require(len(instructions) <= 16000 and instructions.count("{{objective}}") <= 1,
                        "Use up to 16000 characters and one objective placeholder per instruction")
                instructions = instructions.replace("{{objective}}", body["goal"])
            items.append(dict(id=f"task{i}", files=[path], depends_on=deps, prompt=instructions or body["goal"]))
        validate_tree([*imports, *targets])
        require(suites.isdisjoint(targets), "A trusted test suite cannot be an editable output")
        brief = dict(title=body["title"], goal=body["goal"], targets=targets, roles=roles, checks=checks)
        planner.prompt(brief)
        return brief, items

    def accepted(self, db, row):
        require(row["decision"] == "ACCEPTED", "Accept this mission before using its result")
        with record(self.home, row["job"]) as run:
            missions.verify(self.home, None, run.meta(), row["job"], delivery=True)
            outputs, removed, patch = files.verified_files(run)
            require(hashlib.sha256(patch).hexdigest() == missions.outcome(db, row).get("patch_sha256"),
                    "Replayed patch does not match the accepted result")
            return outputs, removed, patch

    @staticmethod
    def clone(source, project, root):
        # Keep the actual commit ancestry without sharing objects or retaining a remote.
        workspace.git(root.parent, "clone", "--no-local", "--single-branch", "--no-tags",
                      "--quiet", source.as_uri(), str(root))
        root.chmod(0o700)
        workspace.git(root, "remote", "remove", "origin")
        require(workspace.revision(root) == project["base"], "Project changed during replay")

    def edit_copy(self, db, body, root):
        require(set(body) == {"action", "project", "parent", "base", "file", "text"}, "Invalid edit fields")
        source, project = self.project(db, body["parent"])
        require(body["base"] == project["base"], "Stale edit. Reopen the file")
        names = json.loads(project["files"])
        self.clone(source, project, root)
        return self.commit_edit(db, body, root, project["name"], names)

    @staticmethod
    def commit_edit(db, body, root, parent, names):
        name, text = filename(body["file"]), body["text"]
        require(name in names and isinstance(text, str) and text.strip() and "\0" not in text
                and len(text.encode()) <= PREVIEW, "Edit an existing nonempty UTF-8 file up to 32 KiB")
        old = workspace.git(root, "cat-file", "blob", "HEAD:" + name)
        require(len(old) <= PREVIEW and b"\0" not in old and old.decode(errors="ignore").encode() == old
                and old != text.encode(), "Change a file with a complete UTF-8 preview")
        target = root / name
        require(target.is_file() and target.resolve() == target, "Invalid source file")
        target.write_bytes(text.encode())
        require(sum((root / n).stat().st_size for n in names) <= MAX_TOTAL, "Limit the project to 16 MiB")
        workspace.git(root, "add", "--", name)
        workspace.git(root, "commit", "-qm", "Local edit of " + name)
        db.execute("INSERT INTO workspace_edits VALUES(?,?,?)", (body["project"], parent, name))
        return workspace.revision(root), names

    def delivery_tree(self, db, name, revision, job):
        row = self.current(db, name)
        require(type(revision) is int and revision == row["n"] and job == row["job"],
                "Stale mission revision or job")
        source, project = self.project(db, self.members[name]["workspace"])
        return row, source, project, self.accepted(db, row)

    def continue_project(self, db, body, root):
        fields = {"action", "project", "mission", "revision", "job"}
        require(set(body) in (fields, fields | {"file", "text"}),
                "Specify the accepted mission, revision and job")
        row, source, project, (_, _, patch) = self.delivery_tree(db, body["mission"], body["revision"], body["job"])
        self.clone(source, project, root)
        workspace.git(root, "apply", "--index", "-", data=patch)
        require(workspace.difference(root) == patch, "Follow-up differs from the accepted result")
        names = [filename(n.decode()) for n in workspace.git(root, "ls-files", "-z").split(b"\0") if n]
        require(len(names) <= 64 and sum((root / n).stat().st_size for n in names) <= MAX_TOTAL,
                "Follow-up exceeds 64 files or 16 MiB. Download the ZIP and select fewer inputs")
        workspace.git(root, "commit", "-qm", f"Accepted {row['name']} r{row['n']} job {row['job']}")
        db.execute("INSERT INTO workspace_parents VALUES(?,?,?,?,?)",
                   (body["project"], project["name"], row["name"], row["n"], row["job"]))
        if "file" in body:
            return self.commit_edit(db, body, root, project["name"], names)
        return workspace.revision(root), names

    def archive(self, name):
        with missions.database(self.home) as db:
            outputs, _, patch = self.accepted(db, self.current(db, name))
        data = BytesIO()
        with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path, contents in outputs.items():
                archive.writestr("outputs/" + filename(path), contents)
            archive.writestr("result.patch", patch)
        return data.getvalue()
