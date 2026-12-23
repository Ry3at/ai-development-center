"""Small, offline report. Never embed prompts, code, test output or credentials."""
from html import escape
from datetime import datetime, timezone

from .store import save
from .routing import model_for
from .diagnostics import HINTS

STYLE = """
*{box-sizing:border-box}
:root{color:#172d32;background:#f4f6f5;font:15px/1.5 system-ui,sans-serif}
body{max-width:980px;margin:auto;padding:44px 24px}
header,section,.summary{padding:24px 28px;background:white;border:1px solid #dfe6e4;border-radius:14px}
header{background:#11343a;color:white;border:0;padding:30px}
.eyebrow,dt,th{font-size:11px;letter-spacing:1.4px;font-weight:650;text-transform:uppercase}
.eyebrow{color:#a7ded1}
h1{font-size:clamp(23px,4vw,36px);line-height:1.17;letter-spacing:-.7px;margin:12px 0;overflow-wrap:anywhere}
h2{font-size:19px;margin:0 0 6px}
p{margin:4px 0;color:#52666c;font-size:14px}
header p{color:#c8dfdf;overflow-wrap:anywhere}
.summary{display:grid;grid-template-columns:repeat(4,1fr);margin:14px 0;gap:12px}
dd{font-size:25px;font-weight:600;margin:2px 0 0;letter-spacing:-.6px}
dt{color:#52666c}
section{margin-bottom:14px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;text-align:left;margin-top:12px}
td,th{padding:10px 8px;border-top:1px solid #e6ebea}
td:first-child,th:first-child{padding-left:0}
th{color:#52666c}
.small{font-size:13px;font-weight:550}
.mono,code{font:13px/1.5 ui-monospace,monospace}
.good{color:#04765d}
.bad{color:#a73423}
.warn{color:#93560a}
.track{height:13px;background:#edf2f2;position:relative;border-radius:5px}
.bar{top:0;height:100%;position:absolute;border-radius:4px;background:currentColor}
.timeline{width:49%}
.scroll{overflow:auto}
.hint{color:#476267;font-size:13px;margin:16px 0 4px}
footer{color:#52666c;font-size:13px;overflow-wrap:anywhere}
@media(max-width:640px){
body{padding:12px}header,section,.summary{padding:18px}.summary{grid-template-columns:1fr 1fr}
dd{font-size:22px}th,td{font-size:12px;padding:8px 4px}th{font-size:10px}
.timeline{min-width:100px} .mono{font-size:12px}
}
@media print{body{padding:0}section{break-inside:avoid}*{print-color-adjust:exact}}
"""


def color(reason):
    if reason in ("verified", "PASSED"):
        return "good"
    if reason in ("FAILED", "BLOCKED"):
        return "bad"
    return "warn"


def render(run):
    meta = run.meta()
    tasks = run.rows()
    assigned = run.assignments()
    roles = {t["id"]: t.get("role", "build") for t in meta["spec"]["tasks"]}
    events = list(run.db.execute("SELECT * FROM events ORDER BY seq"))
    attempts = list(run.db.execute("SELECT * FROM attempts ORDER BY start"))
    submitted = events[0]["ts"]
    start = next((e["ts"] for e in events if e["task"] is None and e["state"] == "PENDING"), submitted)
    wait = f" · Queue wait {max(0, start - submitted):.2f} s" if "queued_ns" in meta else ""
    total = max(0.001, events[-1]["ts"] - start)
    passed = sum(r["state"] == "PASSED" for r in tasks.values())
    retries = sum(r["n"] > 1 for r in attempts)
    label = "Offline simulation" if meta["mode"] == "demo" else "OpenCode · " + meta["model"]
    status = run.state()
    date = datetime.fromtimestamp(start, timezone.utc).strftime("%d %b %Y · %H:%M:%S UTC")
    html = [f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{escape(meta['spec']['title'])} | AIDC</title><style>{STYLE}</style></head>
<body><header><div class="eyebrow">AI Development Center &nbsp; / &nbsp; Run report</div>
<h1>{escape(meta['spec']['title'])}</h1><p>{escape(label)} &nbsp; · &nbsp; {date}{wait}</p></header>
<dl class="summary"><div><dt>Job status</dt><dd class="{color(status)}">{escape(status.title())}</dd></div>
<div><dt>Tasks passed</dt><dd>{passed} / {len(tasks)}</dd></div>
<div><dt>Retries</dt><dd>{retries}</dd></div><div><dt>Elapsed</dt><dd>{total:.2f} s</dd></div></dl>
<section><h2>Worker timeline</h2><p>Each bar includes the attempt and its verification, when performed.</p>
<div class="scroll"><table><thead><tr><th>Task</th><th>Try</th><th class="timeline">0 – {total:.2f} s</th>
<th>Time</th></tr></thead><tbody>"""]
    for row in attempts:
        elapsed = max(0, (row["end"] or events[-1]["ts"]) - row["start"])
        left = min(100, max(0, 100 * (row["start"] - start) / total))
        width = min(100 - left, max(.5, 100 * elapsed / total))
        html.append(f"""<tr><td class="mono">{escape(row['task'])}</td><td>{row['n']}</td>
<td><div class="track"><span class="bar {color(row['reason'])}" style="left:{left:.3f}%;width:{width:.3f}%"></span>
</div></td><td>{elapsed:.2f} s</td></tr>""")
    html.append("""</tbody></table></div><div class="hint"><b class="good">■ Verified</b>
 &nbsp; <b class="warn">■ Unverified</b> &nbsp; · &nbsp; Gaps include setup, waiting and integration checks.</div></section>
<section><h2>Attempt results</h2><div class="scroll"><table><thead><tr><th>Task</th><th>Try</th>
<th>Role</th><th>Model</th><th>Events</th><th>Outcome</th></tr></thead><tbody>""")
    for row in attempts:
        reason = row["reason"] or "Interrupted"
        role = assigned.get((row["task"], row["n"]), roles[row["task"]])
        html.append(f"""<tr><td class="mono">{escape(row['task'])}</td><td>{row['n']}</td>
<td>{escape(role)}</td><td>{escape(model_for(meta, role))}</td><td>{row['event_count']}</td>
<td class="small {color(reason)}">{escape(reason.replace('_',' ').capitalize())}</td></tr>""")
    hints = []
    if status == "FAILED":
        for row in attempts:
            if tasks[row["task"]]["state"] == "FAILED" and row["n"] == tasks[row["task"]]["tries"]:
                hint = HINTS.get(row["reason"])
                if hint and hint not in hints:
                    hints.append(hint)
    guidance = "".join(f'<p class="hint">{escape(hint)}</p>' for hint in hints)
    note = ("Review result.patch before applying it to the recorded revision." if status == "PASSED"
            else "No verified result was published. Inspect the event history before continuing.")
    html.append(f"""</tbody></table></div><p class="hint">{escape(events[-1]['note'])}</p>{guidance}</section>
<footer>{note}<br>Job <code>{escape(run.path.name)}</code> · Base <code>{escape(meta['base'][:12])}</code>
</footer></body></html>""")
    return "".join(html)


def write(run):
    path = run.path / "report.html"
    save(path, render(run).encode("utf-8"))
    return path
