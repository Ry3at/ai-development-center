import json
from pathlib import Path
import shutil
import uuid

from .workspace import git

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def sample(home, smoke=False):
    path = home / "samples" / uuid.uuid4().hex[:12]
    path.mkdir(parents=True)
    for file in (EXAMPLES / "arithmetic").glob("*.py"):
        shutil.copyfile(file, path / file.name)
    git(path, "init", "-q", "-b", "main")
    git(path, "add", ".")
    git(path, "commit", "-qm", "Sample project")
    spec = json.loads((EXAMPLES / "job.json").read_text())
    if smoke:
        spec["title"] = "Live OpenCode smoke test"
        spec["tasks"] = spec["tasks"][:1]
        spec["checks"] = spec["tasks"][0]["checks"]
    return path, spec
