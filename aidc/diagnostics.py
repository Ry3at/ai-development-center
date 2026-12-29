"""Non-generating runtime checks and public explanations of worker failures."""
import json
import math
import os
from pathlib import Path
import socket
import subprocess
import sys

EVENT_TYPES = frozenset({"step_start", "step_finish", "tool_use", "text", "text_delta", "assistant",
                         "reasoning", "error", "session.error", "heartbeat", "ping", "server.heartbeat"})

HINTS = {
    "REPAIR_LIMIT": "No remaining repair rounds or task attempts. Revise the plan before running again.",
    "TIME_LIMIT": "Execution time exhausted. The original project is unchanged.",
    "BEHAVIOR_FAILED": "Application check failed. Inspect the mission's behavior checks and repair attempts.",
    "RUNTIME_ERROR": "Check the isolated Python runtime, requirements-runtime.txt and data file limits.",
    "REVIEW_REJECTED": "Reviewer rejected the changes. Inspect the private review.json in the attempt folder.",
    "REVIEW_UNSUPPORTED": "Review requires a UTF-8 text diff up to 64 KiB. Split the work or review binary files manually.",
    "INVALID_REVIEW": "The reviewer did not return a valid decision.",
    "PROFILE_READ_ONLY": "OpenCode cannot write local data. Check its log, data and cache locations with doctor --runtime.",
    "STANDALONE_FAILED": "OpenCode's standalone server failed to start. Check local socket access and the OpenCode logs.",
    "NETWORK_UNAVAILABLE": "Check DNS, the network connection and any configured proxy before resubmitting.",
    "RATE_LIMIT": "Check the provider quota and retry time before resubmitting.",
    "AUTH_OR_PERMISSION": "Verify the provider connection, model access and OpenCode permissions.",
    "RAW_TOOL_TEXT": "The assistant printed a tool call. Its text was discarded without execution.",
    "NO_EVENTS": "The worker produced no JSON activity. Check the CLI and its event format.",
    "NO_CHANGE": "The worker produced no patch. Check its edit permissions and the task's target files.",
    "IDLE_TIMEOUT": "The worker stopped reporting activity. Inspect latency and permission prompts.",
    "DEADLINE": "The worker exceeded its total time budget.",
    "PROVIDER_ERROR": "OpenCode reported an unclassified error. Inspect the local OpenCode logs.",
    "EXIT_ERROR": "The worker exited unsuccessfully. Inspect its local logs.",
}


def _writable(path):
    while not path.exists() and path.parent != path:
        path = path.parent
    return os.access(path, os.W_OK)


def runtime_checks(model):
    # Check conventional OpenCode locations without opening any files or credentials.
    for key, default, suffix in (
        ("XDG_DATA_HOME", ".local/share", "opencode/log/opencode.log"),
        ("XDG_DATA_HOME", ".local/share", "opencode"),
        ("XDG_STATE_HOME", ".local/state", "opencode"),
        ("XDG_CACHE_HOME", ".cache", "opencode"),
    ):
        root = Path(os.environ.get(key) or Path.home() / default)
        path = root / suffix
        writable = _writable(path)
        yield f"{key}/{suffix}", writable, "writable" if writable else "write access unavailable"

    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen(1)
    except OSError:
        yield "Loopback listener", False, "local server unavailable"
    else:
        yield "Loopback listener", True, "permitted"

    if model.partition("/")[0].lower() != "openrouter":
        return
    if any(os.getenv(k) for k in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy")):
        yield "OpenRouter DNS", None, "proxy configured, skipping direct lookup"
        return
    # Bound DNS resolution even when the host resolver is hanging.
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-c",
             "import socket; socket.getaddrinfo('openrouter.ai', 443, type=socket.SOCK_STREAM)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        ok = result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    yield "OpenRouter DNS", ok, "resolved" if ok else "could not resolve openrouter.ai"


def check_runtime(model):
    success = True
    for name, result, detail in runtime_checks(model):
        print({True: "OK", False: "FAIL", None: "SKIP"}[result], name, "—", detail)
        if result is False:
            success = False
    print("No model request made. Provider authentication and model availability remain untested.")
    return success


def event_summary(path):
    """Format only known event counters and timings, including older job records."""
    try:
        if path.stat().st_size > 32768:
            return ""
        record = json.loads(path.read_bytes())
        if not isinstance(record, dict):
            return ""
        counts = json.loads(record.get("tail", "{}"))
        if not isinstance(counts, dict):
            return ""
    except (OSError, ValueError, TypeError, RecursionError):
        return ""
    fields = []
    latency = record.get("first_activity_seconds")
    if type(latency) in (float, int) and 0 <= latency < 86400 and math.isfinite(latency):
        fields.append(f"first activity {latency:.3f}s")
    for kind in sorted(EVENT_TYPES | {"other"}):
        count = counts.get(kind)
        if type(count) is int and 0 < count <= 2**63 - 1:
            fields.append(f"{kind}={count}")
    return "  ".join(fields)
