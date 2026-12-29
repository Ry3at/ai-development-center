"""Finite FIFO batches over durable per-job records. No resident daemon."""
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape
from pathlib import Path
import re
import tempfile
import uuid

from . import background, report
from .config import Problem, resources
from .engine import FATAL
from .store import Run
from .usage import DailyStop


@dataclass(frozen=True)
class Item:
    key: str
    queued_ns: int
    title: str
    mode: str
    state: str
    model: str
    completed: int
    total: int
    recover: bool = False


def inventory(home):
    items = []
    for path in (home / "jobs").glob("*/run.db"):
        key = path.parent.name
        if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}", key):
            continue
        run = Run(path.parent, quiet=True)
        try:
            run.db.execute("BEGIN")
            meta = run.meta()
            if "queued_ns" not in meta:
                continue
            rows = run.rows()
            items.append(Item(key, meta["queued_ns"], meta["spec"]["title"], meta["mode"],
                              run.state(), meta["model"],
                              sum(row["state"] == "PASSED" for row in rows.values()), len(rows),
                              bool(meta.get("mission") and meta.get("policy", {}).get("recover_abandoned")
                                   and run.state() in {"PENDING", "RUNNING", "VERIFYING"})))
        finally:
            run.close()
    return sorted(items, key=lambda item: (item.queued_ns, item.key))


def show(home, export=False):
    items = inventory(home)
    waiting = [i for i in items if i.state == "QUEUED"]
    print(f"{len(waiting)} waiting · {len(items)} total queue submissions")
    for pos, item in enumerate(waiting, 1):
        route = f" · {item.model}" if item.mode != "demo" else ""
        print(f"{pos:>3}  {item.key}  {item.mode}{route}  {item.title}")
    for item in items:
        if item.recover:
            print("Recovery enabled", item.key, item.state, item.title)
    if export:
        print("Snapshot", snapshot(home, items))


def snapshot(home, items):
    """Render a static view without copying manifests, worker text or credentials."""
    now = datetime.now(timezone.utc).strftime("%d %b %Y · %H:%M:%S UTC")
    waiting = [i for i in items if i.state == "QUEUED"]
    paused = {"INTERRUPTED", "REPAIR_PENDING"}
    active = [i for i in items if i.state in {"PENDING", "RUNNING", "VERIFYING"} | paused]
    history = [i for i in reversed(items) if i.state in {"PASSED", "FAILED", "CANCELLED"}]
    stats = [("Waiting", len(waiting)), ("In progress", sum(i.state not in paused for i in active)),
             ("Paused", sum(i.state in paused for i in active)),
             ("Passed", sum(i.state == "PASSED" for i in history))]
    html = [f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>AIDC · Job queue</title><style>{report.STYLE}
a{{color:#106a65}}td{{overflow-wrap:anywhere}}.mono{{white-space:nowrap}}.title{{min-width:175px}}
</style></head><body><header><div class="eyebrow">AI Development Center · Local snapshot</div>
<h1>Job queue</h1><p>{now} · {len(items)} submissions</p></header><dl class="summary">"""]
    for title, count in stats:
        html.append(f"<div><dt>{title}</dt><dd>{count}</dd></div>")
    html.append("</dl>")
    for title, group in (("Waiting in submission order", waiting), ("Active and interrupted", active),
                         ("Recent outcomes", history[:20])):
        html.append(f"<section><h2>{title}</h2>")
        if not group:
            html.append("<p>No jobs in this group.</p></section>")
            continue
        html.append('<div class="scroll"><table><thead><tr><th>Job</th><th>Mode</th>'
                    '<th>Status</th><th>Tasks passed</th><th>Submitted (UTC)</th></tr></thead><tbody>')
        for item in group:
            href = f"jobs/{item.key}/report.html"
            label = escape(item.title)
            if (home / href).is_file():
                label = f'<a href="{href}">{label}</a>'
            when = datetime.fromtimestamp(item.queued_ns / 1e9, timezone.utc).strftime("%d %b %H:%M:%S")
            route = "Offline demo" if item.mode == "demo" else f"{item.mode} · {item.model}"
            html.append(f'<tr><td class="title">{label}<br><span class="mono">{item.key}</span></td>'
                        f'<td>{escape(route)}</td><td class="{report.color(item.state)}">{escape(item.state)}</td>'
                        f'<td>{item.completed} / {item.total}</td><td>{when}</td></tr>')
        html.append("</tbody></table></div></section>")
    html.append("<footer>Queued submissions only. Run <code>./local queue --report</code> to refresh. "
                "Live dispatch requires explicit opt-in.</footer></body></html>")
    target = home / "queue.html"
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        path = Path(tmp) / target.name
        path.write_text("".join(html), encoding="utf-8")
        path.replace(target)
    return target


def selection(home, picks, live):
    """Select exact jobs before acknowledging a background batch. Never widen a stale selection."""
    batch = [i for i in inventory(home) if i.state == "QUEUED" or (live and i.recover)]
    if not picks:
        return batch
    index = {("recover:" if i.recover else "") + i.key: i for i in batch}
    if len(picks) > 32 or len(set(picks)) != len(picks) or any(key not in index for key in picks):
        raise Problem("Select up to 32 distinct waiting jobs or eligible recovery jobs")
    return [index[key] for key in picks]


def drain(home, args, cfg, worker, prepare, execute):
    """Called under the supervisor lock. Later submissions wait for a new batch."""
    batch = selection(home, args.pick, args.live)
    if worker:
        folder = home / "batches" / uuid.uuid4().hex
        folder.mkdir(parents=True, mode=0o700)
        background.redirect(folder / "supervisor.log", f"Queue batch {folder.name}")
    print("Queue snapshot", len(batch), "waiting", flush=True)
    claimed = failed = deferred = 0
    blocked = set()
    for item in batch:
        if args.limit is not None and claimed >= args.limit:
            break
        live = item.mode != "demo"
        provider = item.model.partition("/")[0].lower()
        run = Run(home / "jobs" / item.key)
        try:
            if run.state() != item.state:
                continue
            if live and (not args.live or provider in blocked):
                reason = "requires --live" if not args.live else "provider stopped for this batch"
                print("Deferred", item.key, reason, flush=True)
                deferred += 1
                continue
            if resources(home)["disk"] < 1:
                raise Problem("Free at least 1 GiB on the state volume")
            try:
                exe, sandbox = prepare(home, args, cfg, run)
                if item.recover:
                    if not run.reclaim(managed=args.service):
                        continue
                elif not run.leave_queue(managed=args.service):
                    continue
            except Problem as exc:
                print("Deferred", item.key, exc, flush=True)
                deferred += 1
                continue
            claimed += 1
            print("Recover" if item.recover else "Dispatch", item.key, flush=True)
            try:
                status = execute(run, home, cfg, exe, sandbox, False)
            except DailyStop as exc:
                print("Paused", item.key, exc, flush=True)
                deferred += 1
                continue
            if run.state() == "REPAIR_PENDING":
                print("Awaiting repair approval", item.key, flush=True)
                deferred += 1
            elif status:
                failed += 1
                reasons = {r[0] for r in run.db.execute("SELECT reason FROM attempts")}
                if live and reasons & FATAL:
                    blocked.add(provider)
        finally:
            run.close()
    print(f"Queue batch finished · {claimed} claimed · {failed} failed · {deferred} deferred")
    return 1 if failed else (2 if deferred else 0)
