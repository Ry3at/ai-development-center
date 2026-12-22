"""CLI-owned immutable project plans, addressed by a fresh ID on each registration."""
import json
from pathlib import Path
import re
import uuid

from .config import Problem, resources
from .spec import validate
from .store import exclusive, Run, save
from .workspace import revision


def location(home, name):
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", name):
        raise Problem("Use a lowercase project name starting with a letter, up to 40 characters")
    return home / "projects" / (name + ".json")


def read(home, name):
    path = location(home, name)
    if path.is_symlink() or not path.is_file():
        raise Problem("Project is not registered")
    meta = json.loads(path.read_text())
    if meta["project"] != name or meta["mode"] != "run":
        raise Problem("Invalid project registration")
    validate(meta["spec"])
    return meta


def register(home, cfg, name, repo, manifest, isolate=False):
    path = location(home, name)
    repo = repo.expanduser().resolve()
    if home.is_relative_to(repo) or repo.is_relative_to(home):
        raise Problem("Use separate directories for the source and AIDC state")
    spec = json.loads(manifest.expanduser().read_text())
    validate(spec)
    meta = dict(project=name, registration=uuid.uuid4().hex, spec=spec, mode="run",
                source=str(repo), base=revision(repo), attempts=cfg["attempts"], model=cfg["model"],
                opencode=cfg["opencode"], isolate_checks=isolate, require_service=False)
    with exclusive(home):
        path.parent.mkdir(mode=0o700, exist_ok=True)
        if path.exists() or path.is_symlink():
            raise Problem("Project name already in use. Remove it explicitly or choose another name")
        save(path, json.dumps(meta).encode())
    return meta


def remove(home, name):
    with exclusive(home):
        read(home, name)
        location(home, name).unlink()


def verify(home, meta, cfg):
    saved = read(home, meta["project"])
    # A managed claim may increase the service requirement after submission.
    original = {k: v for k, v in meta.items() if k != "queued_ns"}
    original["require_service"] = False
    if original != saved:
        raise Problem("Project registration changed. Submit the reviewed plan again")
    if any(saved[k] != cfg[k] for k in ("opencode", "model")):
        raise Problem("Project worker configuration changed. Review the project before dispatch")
    source = Path(saved["source"])
    if source.resolve() != source or revision(source) != saved["base"]:
        raise Problem("Project checkout changed. Restore the registered revision")


def enqueue(home, cfg, meta):
    if resources(home)["disk"] < 1:
        raise Problem("Free at least 1 GiB on the state volume")
    verify(home, meta, cfg)
    run = Run.create(home, meta, queued=True, quiet=True)
    run.close()
    return run.path.name


def graph(spec, rows=None):
    nodes = []
    levels = {}
    for key, task in validate(spec).items():
        deps = task["depends_on"]
        levels[key] = 1 + max((levels[parent] for parent in deps), default=-1)
        nodes.append(dict(id=key, role=task.get("role", "build"), level=levels[key], depends=deps, files=task["files"],
                          checks=len(task["checks"]), tries=rows[key]["tries"] if rows else 0,
                          state=rows[key]["state"] if rows else "PLANNED"))
    return nodes


def catalog(home, allowed=None):
    items = []
    for path in sorted((home / "projects").glob("*.json")):
        try:
            meta = read(home, path.stem)
        except Problem:
            if not path.exists():
                continue
            raise
        items.append(dict(name=meta["project"], id=meta["registration"], title=meta["spec"]["title"],
                          base=meta["base"], model=meta["model"], attempts=meta["attempts"],
                          checks=len(meta["spec"]["checks"]), isolated=meta["isolate_checks"],
                          tasks=graph(meta["spec"]), enabled=meta["registration"] == allowed))
    return items


def cli(home, cfg, args):
    if args.operation == "add":
        meta = register(home, cfg, args.name, args.repo, args.manifest, args.isolate_checks)
        print("Registered", args.name, meta["base"], meta["model"])
    elif args.operation == "remove":
        remove(home, args.name)
        print("Removed registration", args.name)
    elif args.operation == "queue":
        print("Queued", enqueue(home, cfg, read(home, args.name)))
    else:
        items = catalog(home)
        print(len(items), "registered projects")
        for item in items:
            print(item["name"], item["base"][:12], item["model"], item["title"])
            for node in item["tasks"]:
                print("  Stage", node["level"] + 1, node["id"], "·", ", ".join(node["files"]))
    return 0
