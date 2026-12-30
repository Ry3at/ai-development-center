"""Bounded local outlines and import relationships for a pinned workspace."""
from collections import deque
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import subprocess
import sys

from . import teams, workspace
from .spec import require

LANGUAGES = {".py": "Python", ".md": "Markdown", ".csv": "CSV", ".json": "JSON",
             ".ts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript", ".jsx": "JavaScript"}
HERE = Path(__file__).resolve().parent


def parse(buffers, javascript):
    if not buffers:
        return {}
    command = (["node", "--max-old-space-size=192", HERE.parent / "dashboard/outline.mjs"] if javascript
               else [sys.executable, "-I", "-S", HERE / "outline_worker.py"])
    try:
        proc = subprocess.run(command, input=json.dumps(buffers).encode(), capture_output=True,
                              cwd=HERE, timeout=8, check=True,
                              env={"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C.UTF-8"})
        return json.loads(proc.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def resolve(path, module, paths):
    folder = posixpath.dirname(path)
    if path.lower().endswith(".py"):
        dots = len(module) - len(module.lstrip("."))
        name = module[dots:].replace(".", "/")
        if dots:
            parents = PurePosixPath(folder).parts
            if dots > len(parents) + 1:
                return None
            roots = ["/".join((*parents[:len(parents)+1-dots], name))]
        else:
            roots = [name, "src/" + name]
        candidates = [root + suffix for root in roots for suffix in (".py", "/__init__.py")]
    else:
        if not module.startswith(("./", "../")):
            return None
        name = posixpath.normpath(posixpath.join(folder, module))
        candidates = [name]
        if name.endswith((".js", ".jsx")):
            name = posixpath.splitext(name)[0]
        candidates.extend(root + suffix for root in (name, name + "/index")
                          for suffix in (".ts", ".tsx", ".js", ".jsx"))
    return next((p for p in candidates if p in paths and p != path), None)


def downstream(path, entries):
    """Shortest reverse-import trail to each consumer, excluding the starting file."""
    trails = {path: []}
    todo = deque([path])
    while todo:
        current = todo.popleft()
        for user in sorted(entries[current]["used_by"]):
            if user not in trails:
                trails[user] = [*trails[current], user]
                todo.append(user)
    del trails[path]
    return trails


@lru_cache(maxsize=8)
def index(source, project, base, paths):
    entries, general, javascript = {}, {}, {}
    for path in paths:
        language = LANGUAGES.get(PurePosixPath(path).suffix.lower())
        item = entries[path] = dict(path=path, language=language or "Other", symbols=[], truncated=False,
                                    imports=[], used_by=[])
        if not language:
            item["problem"] = "Unsupported format"
            continue
        data = workspace.git(source, "cat-file", "blob", base + ":" + path)
        if len(data) > 128 * 1024:
            item["problem"] = "Over 128 KiB"
            continue
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = None
        if text is None or "\0" in text:
            item["problem"] = "Requires UTF-8 text"
        elif language in ("TypeScript", "JavaScript"):
            javascript[path] = text
        else:
            general[path] = [language, text]

    parsed = {**parse(general, False), **parse(javascript, True)}
    for path, item in entries.items():
        if "problem" in item:
            continue
        if not parsed.get(path):
            item["problem"] = "Cannot parse file" if path in parsed else "Parser unavailable"
            continue
        symbols, imports, partial = parsed[path]
        for kind, name, line in symbols[:40]:
            if name.strip() and name.isprintable() and len(name) <= 96:
                item["symbols"].append(dict(kind=kind, name=name, line=line))
        item["truncated"] = partial or len(symbols) != len(item["symbols"])
        item["imports"] = sorted({target for module in imports if (target := resolve(path, module, entries))})
        for target in item["imports"]:
            entries[target]["used_by"].append(path)
        if item["symbols"] or item["imports"]:
            lines = [path + " (" + item["language"] + ")"]
            for symbol in item["symbols"]:
                location = f' · line {symbol["line"]}' if symbol["line"] else ""
                lines.append(symbol["kind"] + " " + symbol["name"] + location)
            lines.extend("imports " + target for target in item["imports"])
            if item["truncated"]:
                lines.append("(partial outline)")
            item["outline"] = "\n".join(lines)
            payload = json.dumps([project, base, item["outline"]])
            item["digest"] = hashlib.sha256(payload.encode()).hexdigest()
    for path, item in entries.items():
        item["tests"] = sorted(p for p in downstream(path, entries) if teams.specialist(p) == "qa")
    return dict(base=base, files=list(entries.values()))


def catalog(source, row):
    return index(source, row["name"], row["base"], tuple(json.loads(row["files"])))


def select(source, row, approval):
    require(isinstance(approval, dict) and set(approval) == {"approved", "files"} and approval["approved"] is True
            and isinstance(approval["files"], list) and 1 <= len(approval["files"]) <= 6,
            "Approve one to six file outlines")
    available = {item["path"]: item for item in catalog(source, row)["files"] if "outline" in item}
    selected = []
    for ref in approval["files"]:
        require(isinstance(ref, dict) and set(ref) == {"path", "digest"} and isinstance(ref["path"], str)
                and ref["path"] in available and available[ref["path"]]["digest"] == ref["digest"],
                "Review the current file outlines and select each once")
        selected.append(available.pop(ref["path"]))
    encoded = json.dumps([entry["outline"] for entry in selected], ensure_ascii=False, separators=(",", ":"))
    require(len(encoded.encode()) <= 8192, "Choose at most 8 KiB of outlines")
    return selected
