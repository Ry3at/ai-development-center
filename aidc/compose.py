"""Compile a graph of smaller manifests into one ordinary, reviewable AIDC job."""
import json
import re
from pathlib import Path

from .spec import require, validate


def leaves(tasks):
    parents = {p for task in tasks for p in task["depends_on"]}
    return [task["id"] for task in tasks if task["id"] not in parents]


def compose(path):
    path = path.expanduser()
    data = json.loads(path.read_text())
    require(isinstance(data, dict) and set(data) - {"review"} == {"title", "streams", "checks"},
            "Expected title, streams, checks and optional review criteria")
    streams = data["streams"]
    require(isinstance(streams, list) and 1 <= len(streams) <= 16, "Supply 1 to 16 streams")
    names = set()
    tasks = []
    for stream in streams:
        require(isinstance(stream, dict) and set(stream) == {"id", "manifest", "depends_on"},
                "A stream needs id, manifest and depends_on")
        name, manifest, deps = stream["id"], stream["manifest"], stream["depends_on"]
        require(isinstance(name, str) and re.fullmatch("[a-z][a-z0-9_]{0,15}", name) and name not in names,
                "Use unique lowercase stream names up to 16 letters, digits and underscores")
        names.add(name)
        require(isinstance(deps, list) and all(isinstance(k, str) for k in deps)
                and len(set(deps)) == len(deps), "Invalid stream dependencies")
        require(isinstance(manifest, str) and manifest and not Path(manifest).is_absolute(),
                "Use a relative path to a reviewed stream manifest")
        spec = json.loads((path.parent / manifest).read_text())
        group = []
        for key, task in validate(spec).items():
            parents = [name + "-" + p for p in task["depends_on"]] or ["gate-" + p for p in deps]
            group.append(dict(task, id=name + "-" + key, depends_on=parents))
        tasks.extend(group)
        tasks.append(dict(id="gate-" + name, role="gate", files=[], depends_on=leaves(group),
                          prompt="Run the integration checks for " + name, checks=spec["checks"]))
    for stream in streams:
        require(set(stream["depends_on"]) <= names, "Unknown stream dependency")
    if "review" in data:
        tasks.append(dict(id="final-review", role="review", files=[], depends_on=leaves(tasks),
                          prompt=data["review"], checks=data["checks"]))
    spec = dict(title=data["title"], tasks=tasks, checks=data["checks"])
    spec["tasks"] = list(validate(spec).values())
    return spec


def write(path, output):
    spec = compose(path)
    with output.expanduser().open("x", encoding="utf-8") as file:
        json.dump(spec, file, indent=2)
        file.write("\n")
    for task in spec["tasks"]:
        print(task["id"], "·", task.get("role", "build"), "· after", ", ".join(task["depends_on"]) or "start")
    print("Review", output, "before registration. No jobs submitted.")
    return 0
