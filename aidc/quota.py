"""Persist explicit provider cooldowns under the existing state-directory lock."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import time

from .config import Problem
from .store import save


def retry_deadline(headers, now):
    if not isinstance(headers, dict):
        return 0
    value = next((v for k, v in headers.items() if k.lower() == "retry-after"), None)
    if type(value) not in (int, str):
        return 0
    text = str(value).strip()
    if text.isascii() and text.isdecimal() and len(text) <= 9:
        return now + int(text) if int(text) else 0
    try:
        date = parsedate_to_datetime(text)
        if date.tzinfo is None:
            return 0
        deadline = date.timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return 0
    return deadline if deadline > now else 0


def _read(home):
    path = home / "cooldowns.json"
    if not path.exists():
        return {}
    values = json.loads(path.read_text())
    if not isinstance(values, dict) or any(
        type(d) not in (int, float) or not 0 <= d < 253402300800 for d in values.values()
    ):
        raise Problem("Invalid provider cooldowns.json")
    return values


def remember(home, model, deadline):
    provider = model.partition("/")[0].lower()
    values = _read(home)
    if deadline > max(time.time(), values.get(provider, 0)):
        values[provider] = deadline
        save(home / "cooldowns.json", (json.dumps(values, indent=2) + "\n").encode())


def active(home, model):
    provider = model.partition("/")[0].lower()
    deadline = _read(home).get(provider, 0)
    if deadline > time.time():
        end = datetime.fromtimestamp(deadline, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        return f"{provider} rate limit active until {end}"
    return ""


def admit(home, model):
    message = active(home, model)
    if message:
        raise Problem(message)
