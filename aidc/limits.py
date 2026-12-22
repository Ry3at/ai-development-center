"""Read the current Linux cgroup v2 hierarchy without requiring a systemd connection."""
from pathlib import Path

GIB = 1024**3


def _read(path):
    try:
        return path.read_text().strip()
    except (OSError, UnicodeError):
        return ""


def _number(path):
    value = _read(path)
    return int(value) if value.isascii() and value.isdigit() and len(value) < 24 else None


def _groups(membership, root):
    line = next((s for s in _read(membership).splitlines() if s.startswith("0::/")), None)
    if line is None:
        return
    relative = Path(line[4:])
    if relative.is_absolute() or ".." in relative.parts:
        return
    group = root / relative
    while True:
        yield group
        if group == root:
            break
        group = group.parent


def _cpu(group):
    fields = _read(group / "cpu.max").split()
    if len(fields) == 2 and all(s.isascii() and s.isdigit() and len(s) < 24 for s in fields):
        quota, period = map(int, fields)
        if quota and period:
            return quota / period
    return None


def missing_limits(policy, membership=Path("/proc/self/cgroup"), root=Path("/sys/fs/cgroup")):
    """Every requested hard ceiling must be visible here or in an ancestor."""
    missing = {"CPUQuota", "MemoryMax", "TasksMax"}
    for group in _groups(membership, root):
        cpu = _cpu(group)
        memory = _number(group / "memory.max")
        tasks = _number(group / "pids.max")
        if cpu is not None and cpu <= policy["cpu_percent"] / 100:
            missing.discard("CPUQuota")
        if memory is not None and memory <= policy["memory_mib"] * 1024**2:
            missing.discard("MemoryMax")
        if tasks is not None and tasks <= policy["tasks"]:
            missing.discard("TasksMax")
    return sorted(missing)


def constrained(host, membership=Path("/proc/self/cgroup"), root=Path("/sys/fs/cgroup")):
    """Combine host measurements with each visible parent limit and its current use."""
    result = dict(host)
    for group in _groups(membership, root):
        cpu = _cpu(group)
        if cpu is not None:
            result["cpu"] = min(result["cpu"], max(1, int(cpu)))
        limit = _number(group / "memory.max")
        if limit is not None:
            result["ram"] = min(result["ram"], limit / GIB)
            used = _number(group / "memory.current")
            free = max(0, limit - used) if used is not None else 0
            result["available"] = min(result["available"], free / GIB)
        tasks = _number(group / "pids.max")
        if tasks is not None:
            used = _number(group / "pids.current")
            remaining = max(0, tasks - used) if used is not None else 0
            result["tasks_free"] = min(result.get("tasks_free", remaining), remaining)
    return result
