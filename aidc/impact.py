"""Read-only workspace plan analysis. No source text or prompts in the report."""
from collections import defaultdict
from pathlib import PurePosixPath

from . import code_map, functional
from .spec import ancestors, validate

CODE = {".py", ".ts", ".tsx", ".js", ".jsx"}


def test_key(path):
    file = PurePosixPath(path)
    if file.suffix.lower() not in CODE:
        return None
    stem = file.stem.lower()
    if stem.startswith("test_") or stem.endswith(("_test", ".test", ".spec")):
        return stem.removeprefix("test_").removesuffix("_test").removesuffix(".test").removesuffix(".spec")
    return None


def handoffs(tasks, owners, entries):
    """Suggest missing direct import edges only if the combined graph permits them."""
    edges = {key: set(task["depends_on"]) for key, task in tasks.items()}
    missing = {}
    for path, key in owners.items():
        for source in entries.get(path, {}).get("imports", []):
            parent = owners.get(source)
            if parent and parent != key and parent not in ancestors(tasks, key):
                edges[key].add(parent)
                missing.setdefault((key, parent), dict(task=key, needs=parent, path=path, source=source))

    for (key, parent), edge in missing.items():
        seen, todo = set(), [parent]
        while todo:
            current = todo.pop()
            if current not in seen:
                seen.add(current)
                todo.extend(edges[current])
        edge["conflict"] = key in seen
    return list(missing.values())


def analyze(meta, catalog):
    entries = {item["path"]: item for item in catalog["files"]}
    tasks = validate(meta["spec"])
    owners = {path: key for key, task in tasks.items() for path in task["files"]}
    behavior = meta.get("behavior", {})
    runners = {path: "pytest" for path in behavior.get("suites", [])}
    assigned = defaultdict(set)
    for check in meta["spec"]["checks"]:
        if functional.is_suite(check):
            suite, _, target = check[-3:]
            runners[suite] = "unittest"
            assigned[target].add(suite)
    tests = {name: stem for name in set(entries) | set(owners) if (stem := test_key(name)) is not None}
    examples = defaultdict(set)
    for kind, label in (("examples", "CLI example"), ("requests", "API request")):
        for example in behavior.get(kind, []):
            examples[example["entry"]].add(label)

    targets, outside, unplanned, gaps = [], set(), set(), []
    for path, key in owners.items():
        file = PurePosixPath(path)
        trails = code_map.downstream(path, entries) if path in entries else {}
        consumers = []
        for user, trail in trails.items():
            if user in tests:
                continue
            if user not in owners:
                outside.add(user)
            consumers.append(dict(path=user, via=trail[:-1], task=owners.get(user)))

        reasons = {}
        if file.suffix.lower() in CODE and path not in tests:
            reasons.update({name: "name" for name, stem in tests.items() if stem == file.stem.lower()
                            and (name.endswith(".py") == path.endswith(".py"))})
        reasons.update({name: "import" for name in trails if name in tests})
        reasons.update({name: "assigned" for name in assigned[path]})
        if path in tests:
            reasons[path] = "target"
        linked = []
        for name in sorted(reasons):
            if name not in runners:
                unplanned.add(name)
            linked.append(dict(path=name, reason=reasons[name], via=trails.get(name, [])[:-1],
                               runner=runners.get(name)))
        if file.suffix.lower() in CODE and not examples[path] and not any(t["runner"] for t in linked):
            gaps.append(path)
        targets.append(dict(path=path, task=key, operation="edit" if path in entries else "create",
                            consumers=consumers, tests=linked, examples=sorted(examples[path])))
    limits = [dict(path=path, reason=item.get("problem") or "Partial outline")
              for path, item in entries.items() if item.get("problem") or item["truncated"]]
    return dict(mission=meta["mission"], revision=meta["mission_revision"], base=meta["base"],
                targets=targets, outside=sorted(outside), unplanned=sorted(unplanned), gaps=gaps,
                limits=limits, handoffs=handoffs(tasks, owners, entries))
