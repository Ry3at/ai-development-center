"""Session-scoped mission controls. Checkouts and executable checks come from trusted local policy."""
import hashlib
import json
import time

from . import acceptance, agents, missions, planner, portfolio, queue, quota, routing, teams, usage
from .config import Problem, load_config
from .dashboard import PATCH_LIMIT, record
from .spec import require
from .store import exclusive


def differences(previous, current):
    """Match stable task IDs. A rename is a removal and an addition."""
    changes = []
    before = {task["id"]: task for task in previous["tasks"]}
    after = {task["id"]: task for task in current["tasks"]}
    for key in dict.fromkeys([*before, *after]):
        if key not in before or key not in after:
            changes.append(dict(task=key, field="task", before=before.get(key), after=after.get(key)))
            continue
        for field in ("prompt", "role", "files", "depends_on", "checks"):
            left, right = before[key].get(field), after[key].get(field)
            if left != right:
                changes.append(dict(task=key, field=field, before=left, after=right))
    return changes


class Management:
    def __init__(self, home, name, extra_models=()):
        self.home = home
        names = [name] if isinstance(name, str) else name
        self.root = names[0] if names else ""
        self.options = {}
        self.members = {}
        with missions.database(home) as db:
            for key in names:
                template = missions.snapshot(db, missions.latest(db, key))
                self.members[key] = template
                choices = [template["model"], *template.get("policy", {}).get("models", {}).values(), *extra_models]
                for model in choices:
                    routing.validate({"models": {"review": model}}, template["model"])
                self.options[key] = list(dict.fromkeys(choices))

    def settings(self):
        members = self.members
        return dict(root=self.root, models=self.options.get(self.root, []), workers=agents.WORKERS,
                    model_options={k: self.options[k] for k in members},
                    members={k: v["mission_revision"] for k, v in members.items()})

    def batch(self, body):
        picks = body.get("picks")
        require(set(body) == {"action", "picks"} and isinstance(picks, list) and picks
                and all(isinstance(p, str) for p in picks), "Select approved mission jobs")
        cfg = load_config(self.home)
        usage.admit(self.home, cfg)
        args = ["work", "--live"]
        for item, pick in zip(queue.selection(self.home, picks, True), picks, strict=True):
            with record(self.home, item.key) as run:
                require(self.controls(run), "Job outside this management session")
                if run.state() == "QUEUED" and (reason := portfolio.hold(self.home, item.key)):
                    raise Problem(reason)
                meta = run.meta()
                require(not meta.get("require_service"), "Use the CLI with --service for this job")
                missions.verify(self.home, cfg, meta, item.key)
                quota.admit(self.home, meta["model"])
                args.extend(["--pick", pick])
        return args

    def current(self, db, name):
        require(isinstance(name, str) and name in self.members, "Mission outside this management session")
        row = missions.latest(db, name)
        require(missions.snapshot(db, row) == self.members[name],
                "Mission changed. Open a new management session for the latest revision")
        return row

    def inspect(self, name):
        with missions.database(self.home) as db:
            row = self.current(db, name)
            meta = self.members[name]
            state = missions.state(self.home, row)
            result = dict(name=name, revision=row["n"], state=state, job=row["job"], spec=meta["spec"],
                          base=meta["base"], model=meta["model"], attempts=meta["attempts"],
                          policy=meta.get("policy", {}), isolated=meta["isolate_checks"],
                          lesson_ids=[item["id"] for item in meta.get("lessons", [])])
            if meta.get("workspace") and meta.get("lessons"):
                result["project_notes"] = meta["lessons"]
            if meta.get("team"):
                result["team"] = teams.overview(meta["spec"])
            if "behavior" in meta:
                result.update(behavior=meta["behavior"], evidence=[])
                if "loop" in meta:
                    result["loop"] = dict(**meta["loop"], used=0, history=[])
                if row["job"] and state != "MISSING":
                    with record(self.home, row["job"]) as run:
                        result["evidence"] = run.behavior()
                        if "loop" in meta:
                            result["loop"] = run.loop_status()
            if state == "AWAITING_ACCEPTANCE":
                with record(self.home, row["job"]) as run:
                    path = run.path / "result.patch"
                    require(not path.is_symlink() and path.is_file(), "Missing or invalid mission patch")
                    with path.open("rb") as stream:
                        data = stream.read(PATCH_LIMIT + 1)
                    digest = hashlib.sha256(data).hexdigest()
                    # The job DB can report PASSED just before the supervisor records the
                    # digest in missions.db. Never return an unchecked patch during this gap.
                    evidence = missions.outcome(db, row)
                    for _ in range(5):
                        if evidence:
                            break
                        time.sleep(.025)
                        evidence = missions.outcome(db, row)
                    require(len(data) <= PATCH_LIMIT and digest == evidence.get("patch_sha256"),
                            "Patch incomplete or changed. Inspect the job locally")
                    result.update(patch=data.decode("utf-8"), digest=digest)
            return result

    def history(self, name, base=None):
        with missions.database(self.home) as db:
            db.execute("BEGIN")
            row = self.current(db, name)
            if base is None and row["n"] > 1:
                base = row["n"] - 1
            changes = []
            if base is not None:
                require(1 <= base < row["n"], "Select a previous revision of this mission")
                old = missions.latest(db, name, base)
                changes = differences(json.loads(old["spec"]), json.loads(row["spec"]))
            revisions = []
            for plan in db.execute("SELECT * FROM plans WHERE name=? ORDER BY n DESC", (name,)):
                events = [dict(entry) for entry in db.execute(
                    "SELECT ts,action FROM memory WHERE name=? AND n=? AND action IN "
                    "('DRAFT','APPROVED','RESULT','ACCEPTED','REJECT','SUPERSEDED') ORDER BY seq",
                    (name, plan["n"]))]
                result = missions.outcome(db, plan)
                revisions.append(dict(revision=plan["n"], state=missions.state(self.home, plan), job=plan["job"],
                                      events=events, attempts=result.get("attempts", []),
                                      budget_stop=result.get("budget_stop")))
            return dict(revision=row["n"], base=base, revisions=revisions, changes=changes)

    def revise(self, db, cfg, row, body):
        require(set(body) == {"action", "mission", "revision", "job", "mode", "updates"}
                and row["job"] == body["job"], "Invalid revision fields or stale job")
        name, mode, updates = row["name"], body["mode"], body["updates"]
        require(mode in ("offline", "live") and isinstance(updates, dict), "Invalid revision mode")
        brief, context = missions.prepare_revision(self.home, db, cfg, row, editing=mode=="offline")
        parent = self.members[name]
        if mode == "live":
            require(not updates, "Live replanning takes no browser task edits")
            spec, origin = missions.generated(self.home, cfg, parent, brief, context)
        else:
            workers = [t for t in parent["spec"]["tasks"] if t["files"]]
            require(set(updates) == {t["id"] for t in workers}, "Supply every editing task")
            items = []
            for task in workers:
                edit = updates[task["id"]]
                if parent.get("team") and isinstance(edit, dict) and "role" in edit:
                    edit = dict(edit)
                    role = edit.pop("role")
                    require(isinstance(role, str) and role in agents.WORKERS, "Choose an editing specialist")
                    for path in task["files"]:
                        require(not acceptance.suite(path) or role == "qa", "Python tests require QA ownership")
                        brief["roles"][path] = role
                require(isinstance(edit, dict) and set(edit) == {"prompt", "depends_on"},
                        "Only worker instructions and prerequisites can be edited")
                items.append(dict(edit, id=task["id"], files=task["files"]))
            spec = planner.assemble(brief, items)
            origin = "dashboard"
        missions.add_review(brief, spec)
        missions.save_draft(db, name, row["n"]+1, spec, origin)

    def controls(self, run):
        name = run.meta().get("mission")
        if not name or name not in self.members:
            return False
        with missions.database(self.home) as db:
            row = self.current(db, name)
            return row["job"] == run.path.name and not row["decision"]

    def submit(self, body):
        action = body.get("action")
        name = body.get("mission")
        cfg = load_config(self.home)
        with exclusive(self.home), missions.database(self.home, write=True) as db:
            row = self.current(db, name)
            require(type(body.get("revision")) is int and body["revision"] == row["n"], "Stale mission revision")
            if action in ("approve_repairs", "cancel_repairs"):
                require(set(body) == {"action", "mission", "revision", "job", "attempt"}
                        and row["job"] and body["job"] == row["job"] and not row["decision"],
                        "Invalid repair checkpoint or stale job")
                with record(self.home, row["job"]) as run:
                    meta = run.meta()
                    require(meta.get("loop", {}).get("mode") == "checkpoint", "No repair checkpoint")
                    if action == "approve_repairs":
                        missions.verify(self.home, cfg, meta, row["job"])
                    run.decide_repair(body["attempt"], action == "approve_repairs")
                missions.remember(db, name, row["n"], action.upper(), str(body["attempt"]))
                return dict(name=name, job=row["job"])
            if action in ("schedule", "pause_schedule", "resume_schedule"):
                fields = {"action", "mission", "revision", "job", "version"}
                if action == "schedule":
                    fields.update({"priority", "due"})
                require(set(body) == fields and type(body["version"]) is int and row["job"] == body["job"]
                        and missions.state(self.home, row) == "QUEUED", "Invalid schedule or stale job")
                if action == "schedule":
                    portfolio.schedule(self.home, cfg, row["job"], body["due"], body["priority"],
                                       expected=body["version"], mission=name)
                else:
                    portfolio.pause(self.home, row["job"], action == "pause_schedule",
                                    expected=body["version"], mission=name)
                return {"name": name, "job": row["job"]}
            if action in ("create", "revise"):
                if action == "create":
                    created = self.create(db, cfg, self.members[name], body)
                else:
                    self.revise(db, cfg, row, body)
                    created = name
                snapshot = missions.snapshot(db, missions.latest(db, created))
                db.commit()
                self.options[created] = self.options[name]
                self.members = {**self.members, created: snapshot}
                return {"name": created}
            fields = {"action", "mission", "revision", "job"}
            if action == "accept":
                fields.add("digest")
                require(isinstance(body.get("digest"), str)
                        and body["digest"] == missions.outcome(db, row).get("patch_sha256"),
                        "Inspect the verified patch before acceptance")
            if action == "reject":
                fields.add("reason")
            require(set(body) == fields and body["job"] == row["job"], "Invalid decision or stale job")
            job = missions.decide(self.home, db, cfg, row, action, job=row["job"], text=body.get("reason"))
            return dict(name=name, job=job)

    def create(self, db, cfg, parent, body):
        require(set(body) == {"action", "mission", "revision", "name", "title", "goal", "mode",
                              "assignments", "prompts", "policy"}, "Invalid draft fields")
        name = body["name"]
        missions.new_name(db, name)
        missions.check_policy(parent, cfg)
        settings = routing.validate(body["policy"], parent["model"])
        require(all(m in self.options[parent["mission"]] for m in settings.get("models", {}).values()), "Model outside the launch list")
        bounds = parent.get("policy", {})
        for key in ("workers", "token_limit", "cost_limit_usd"):
            if key in bounds:
                require(key in settings and settings[key] <= bounds[key], "Cannot raise or remove " + key)
        require(not settings.get("recover_abandoned") or bounds.get("recover_abandoned"),
                "Recovery was not enabled for this template")
        policy = {k: parent[k] for k in ("source", "base", "mode", "attempts", "model", "opencode",
                                         "isolate_checks", "require_service")}
        if "workspace" in parent:
            policy["workspace"] = parent["workspace"]
        if "behavior" in parent:
            policy["behavior"] = parent["behavior"]
        if "loop" in parent:
            policy["loop"] = parent["loop"]
        policy["policy"] = settings

        source = db.execute("SELECT brief FROM missions WHERE name=?", (parent["mission"],)).fetchone()
        brief = json.loads(source[0])
        editing = {t["id"]: t for t in parent["spec"]["tasks"] if t["files"]}
        roles = body["assignments"]
        require(isinstance(roles, dict) and roles.keys() == editing.keys(), "Assign every editing task")
        brief.update(title=body["title"], goal=body["goal"],
                     roles={path: roles[key] for key, t in editing.items() for path in t["files"]})
        planner.prompt(brief)
        prompts = body["prompts"]
        if body["mode"] == "offline":
            require(isinstance(prompts, dict) and prompts.keys() == editing.keys(), "Supply each worker prompt")
            items = [dict(id=key, files=t["files"], depends_on=t["depends_on"], prompt=prompts[key])
                     for key, t in editing.items()]
            spec = planner.assemble(brief, items)
            origin = "dashboard"
        elif body["mode"] == "live":
            require(prompts == {}, "Live planning takes the goal and assigned targets only")
            spec, origin = missions.generated(self.home, cfg, policy, brief)
        else:
            raise Problem("Choose offline or live planning")
        missions.add_review(brief, spec)
        db.execute("INSERT INTO missions VALUES(?,?,?)", (name, json.dumps(brief), json.dumps(policy)))
        missions.save_draft(db, name, 1, spec, origin)
        missions.remember(db, name, 1, "TEMPLATE", parent["mission"] + " r" + str(parent["mission_revision"]))
        return name
