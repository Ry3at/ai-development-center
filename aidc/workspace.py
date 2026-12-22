"""Discardable Git snapshots. No commands write to the source repository."""
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import uuid

from .config import Problem

MAX_PATCH = 4 * 1024 * 1024


def git(cwd, *args, data=b""):
    # Local Git never needs model credentials, proxy credentials or application tokens.
    env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "USER", "LOGNAME") if k in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               GIT_OPTIONAL_LOCKS="0", LC_ALL="C")
    cmd = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=Local AIDC",
           "-c", "user.email=aidc@localhost", "-c", "core.fsmonitor=false", *args]
    try:
        p = subprocess.run(cmd, input=data, capture_output=True, cwd=cwd, env=env, timeout=120)
    except subprocess.TimeoutExpired as e:
        raise Problem(f"Git {args[0]} timed out") from e
    if p.returncode:
        # Keep Git's diagnostic local and short. Do not copy it to a model.
        raise Problem(f"Git {args[0]} failed. " + p.stderr.decode(errors="replace").strip()[-350:])
    return p.stdout


def revision(source):
    if not source.is_dir() or git(source, "rev-parse", "--show-toplevel").decode().strip() != str(source):
        raise Problem("Use the root of a local Git checkout with at least one commit")
    if git(source, "status", "--porcelain", "--untracked-files=normal"):
        raise Problem("Commit or set aside local changes first. Only the committed HEAD is used")
    return git(source, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()


def snapshot(root, source, expected):
    target = root / "snapshot.git"
    git(root, "clone", "--bare", "--no-tags", "--no-local", "--depth=1", "--single-branch",
        "--quiet", source.as_uri(), str(target))
    git(target, "remote", "remove", "origin")
    if git(target, "rev-parse", "HEAD").decode().strip() != expected:
        raise Problem("The source HEAD changed. Restore the original revision or start a new job")
    return target


@contextmanager
def tree(repo, base, patches=()):
    path = repo.parent / ("work-" + uuid.uuid4().hex)
    git(repo, "worktree", "add", "--quiet", "--detach", str(path), base)
    try:
        for patch in patches:
            git(path, "apply", "--index", "--whitespace=nowarn", "-", data=patch)
        yield path
    finally:
        git(repo, "worktree", "remove", "--force", "--force", str(path))


def baseline(path):
    # A private commit captures exactly the prerequisites. It never reaches the user repo.
    if git(path, "diff", "--cached", "--name-only", "-z"):
        git(path, "commit", "--quiet", "-m", "Verified prerequisites")
    return git(path, "rev-parse", "HEAD").strip()


def difference(path):
    return git(path, "diff", "--binary", "--full-index", "--no-renames", "--cached", "HEAD", "--")


class ScopeViolation(Problem):
    pass


def candidate(path, expected, files):
    if git(path, "rev-parse", "HEAD").strip() != expected:
        raise ScopeViolation("The worker changed Git history")
    git(path, "add", "-A", "--", ".")
    changed = set(git(path, "diff", "--cached", "--name-only", "-z", "--no-renames", "HEAD").split(b"\0"))
    changed.discard(b"")
    if not changed:
        return b""
    if not changed.issubset({os.fsencode(f) for f in files}):
        raise ScopeViolation("Changes outside the declared file list")
    records = git(path, "ls-files", "-s", "-z").split(b"\0")
    for record in filter(None, records):
        meta, name = record.split(b"\t", 1)
        if name in changed and meta.split()[0] not in {b"100644", b"100755"}:
            raise ScopeViolation("Symlinks and submodules cannot be submitted")
    patch = difference(path)
    if len(patch) > MAX_PATCH:
        raise ScopeViolation("Candidate exceeds the 4 MiB patch limit")
    return patch
