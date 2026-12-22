"""Noninteractive process runner with bounded capture, watchdogs and group cleanup."""
import asyncio
from dataclasses import dataclass
import json
import os
import re
import signal
import time

RAW = re.compile(r"<(?:\|?tool_call[s]?\|?|function(?:_call)?|invoke)(?:\s|=|>)|"
                 r"<\|(?:tool_call_start|python_tag)\|>|[\"']tool_calls[\"']\s*:", re.I)
AUTH = re.compile(r"unauthori[sz]ed|invalid api[-_ ]?key|authentication failed|"
                  r"no api key|insufficient credits|payment required|provider.*not found|"
                  r"modelnotfounderror|permission (?:denied|rejected)|\b(?:401|402|403)\b", re.I)
RATE = re.compile(r"rate.?limit|too many requests|\b429\b", re.I)
SECRET = re.compile(r"(?i)\b(?:sk-[\w-]{6,}|gh[pousr]_[\w-]+|glpat-[\w-]+|"
                    r"(?:authorization|bearer|[\w-]*(?:api.?key|password|token|secret))"
                    r"[\s:=\x22']+(?:bearer\s+)?[^\s,\x22']+)")
SAFE_ENV = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TZ", "TMPDIR", "VIRTUAL_ENV",
            "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR")
LIVE_ENV = ("OPENROUTER_API_KEY", "OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR",
            "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "ALL_PROXY", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS",
            "https_proxy", "http_proxy", "no_proxy", "all_proxy")


def environment(live=False):
    keys = SAFE_ENV + (LIVE_ENV if live else ())
    env = {k: os.environ[k] for k in keys if k in os.environ}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1", GIT_TERMINAL_PROMPT="0", NO_COLOR="1")
    return env


def scrub(text):
    return "".join(c for c in SECRET.sub("[REDACTED]", text) if c.isprintable() or c in "\n\t")


@dataclass
class Outcome:
    code: int
    reason: str
    tail: str
    elapsed: float
    events: int = 0


class Capture:
    def __init__(self, agent):
        self.agent = agent
        self.last = time.monotonic()
        self.tail = ""
        self.assistant = ""
        self.error = ""
        self.events = 0
        self.raw = False
        self.kinds = {}

    def line(self, text, stderr):
        if not self.agent:
            self.tail = (self.tail + text + "\n")[-5000:]
            return
        if stderr:
            self.tail = (self.tail + text + "\n")[-5000:]
            return
        try:
            obj = json.loads(text)
        except (ValueError, RecursionError):
            obj = None
        if not isinstance(obj, dict) or not isinstance(obj.get("type"), str):
            self.raw |= bool(RAW.search(text))
            self.tail = (self.tail + text + "\n")[-5000:]
            return
        kind = obj["type"]
        self.events += 1
        if kind not in {"ping", "heartbeat", "server.heartbeat"}:
            self.last = time.monotonic()
        if re.fullmatch(r"[a-z_.-]{1,48}", kind) and len(self.kinds) < 64:
            self.kinds[kind] = self.kinds.get(kind, 0) + 1
        if kind in {"error", "session.error"}:
            self.error = text[-4000:]
        if kind in ("text", "assistant", "text_delta"):
            part = obj.get("part") or obj
            msg = part.get("text", part.get("content", "")) if isinstance(part, dict) else ""
            if isinstance(msg, str):
                self.raw |= bool(RAW.search(self.assistant + msg))
                self.assistant = (self.assistant + msg)[-512:]

    def result(self, code, reason, start):
        detail = self.error + self.tail
        if self.agent and (self.error or code or not self.events):
            if RATE.search(detail):
                reason = "RATE_LIMIT"
            elif AUTH.search(detail):
                reason = "AUTH_OR_PERMISSION"
            elif self.error:
                reason = "PROVIDER_ERROR"
        if not reason and code:
            reason = "EXIT_ERROR"
        if self.agent and not reason:
            if self.raw:
                reason = "RAW_TOOL_TEXT"
            elif not self.events:
                reason = "NO_EVENTS"
        tail = scrub(detail[-4000:]) if not self.agent else json.dumps(self.kinds, sort_keys=True)
        return Outcome(code, reason, tail, time.monotonic() - start, self.events)


async def drain(reader, cap, stderr):
    pending = b""
    while True:
        chunk = await reader.read(16384)
        if not chunk:
            if pending:
                cap.line(pending.decode(errors="replace"), stderr)
            return
        *lines, pending = (pending + chunk).split(b"\n")
        for line in lines:
            cap.line(line.decode(errors="replace"), stderr)
        # Discard oversized records without keeping unbounded model or tool output.
        if len(pending) > 262144:
            pending = pending[-4096:]


async def terminate_group(pid):
    try:
        os.killpg(pid, signal.SIGTERM)
        await asyncio.sleep(.2)
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


async def execute(argv, cwd, timeout, *, idle=None, agent=False, live=False, progress=None):
    start = time.monotonic()
    cap = Capture(agent)
    try:
        proc = await asyncio.create_subprocess_exec(*argv, cwd=cwd, env=environment(live),
            start_new_session=True, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except OSError as e:
        return Outcome(-1, "LAUNCH_ERROR", scrub(str(e)), time.monotonic() - start)
    streams = [asyncio.create_task(drain(proc.stdout, cap, False)),
               asyncio.create_task(drain(proc.stderr, cap, True)), asyncio.create_task(proc.wait())]
    reason = ""
    next_report = start
    try:
        while True:
            if progress and time.monotonic() >= next_report:
                progress(cap.events, time.monotonic() - cap.last)
                next_report = time.monotonic() + 2
            if all(t.done() for t in streams):
                for t in streams:
                    t.result()
                break
            now = time.monotonic()
            if now - start >= timeout:
                reason = "DEADLINE"
                break
            if idle and now - cap.last >= idle:
                reason = "IDLE_TIMEOUT"
                break
            await asyncio.wait(streams, timeout=.1, return_when=asyncio.ALL_COMPLETED)
    finally:
        await terminate_group(proc.pid)
        for t in streams:
            if not t.done():
                t.cancel()
        await asyncio.gather(*streams, return_exceptions=True)
        await proc.wait()
    if progress:
        progress(cap.events, time.monotonic() - cap.last)
    return cap.result(proc.returncode, reason, start)
