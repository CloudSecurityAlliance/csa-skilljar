"""Shared by both backends: check a request's address, and wait out a brief refusal of a read.

One place for both, because a check that each call site has to remember is one that the next
call site forgets.
"""
from __future__ import annotations

import math
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

# RFC 3986's unreserved characters. Skilljar ids are letters and digits, and hostnames add
# `.` and `-`, so nothing legitimate needs percent-encoding - and refusing is clearer than
# encoding a value that cannot be an id.
_SEGMENT = r"[A-Za-z0-9._~-]+"

# Only reads are repeated. A write is not, even after a 429: a bulk write may have been
# partly carried out before it was cut off, and there is no key to stop a second copy.
_RETRY = frozenset({429, 502, 503, 504})
_TRIES = 3
# The longest one call may spend waiting in total. A tool that sits silent for minutes
# looks hung; past this the caller is told how long to wait instead.
_MAX_WAIT_SECONDS = 20.0

_sleep = time.sleep


def check_path(path: str, template: str) -> None:
    """Refuse a path that is not `template` with a plain id in each placeholder.

    httpx resolves `..` before sending, so an id of `x/../../users` would reach another
    endpoint with our credential attached. The value is not repeated in the message: it may
    be somebody's email address in the wrong argument.
    """
    pattern = re.sub(r"\\{[^/]*?\\}", lambda _: _SEGMENT, re.escape(template))
    if not re.fullmatch(pattern, path) or {".", ".."} & set(path.split("/")):
        raise ValueError(
            f"a value given for {template} is not a Skilljar id: only letters, digits and "
            f"the characters . _ ~ - are allowed")


def retry_after(response: Any) -> float | None:
    """Seconds Skilljar asked us to wait, or None when it did not say in a way we can read."""
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except ValueError:
            return None
        if when.tzinfo is None:     # the older date forms carry no zone; HTTP dates are UTC
            when = when.replace(tzinfo=UTC)
        return max(0.0, (when - datetime.now(UTC)).total_seconds())
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def send_read(call: Callable[[], Any]) -> Any:
    """Make a read, repeating it after a brief refusal. Returns the last response."""
    waited = 0.0
    attempt = 1
    while True:
        response = call()
        if response.status_code not in _RETRY or attempt == _TRIES:
            return response
        asked = retry_after(response)
        delay = float(attempt) if asked is None else asked
        if waited + delay > _MAX_WAIT_SECONDS:
            return response
        _sleep(delay)
        waited += delay
        attempt += 1


def wait_message(response: Any) -> str | None:
    """What to say when Skilljar is limiting us or gave a time to come back, else None."""
    status = response.status_code
    asked = retry_after(response) if status in _RETRY else None
    if status != 429 and asked is None:
        return None
    what = ("is limiting requests from this organization" if status == 429
            else "is temporarily unavailable")
    wait = "a minute or two" if asked is None else f"{math.ceil(asked)} seconds"
    return f"Skilljar {what} (HTTP {status}). Wait {wait}, then try again."


def without_nulls(value: Any) -> Any:
    """`value` with every null field left out.

    Skilljar writes null for "not set": an unfinished enrollment has `completed_at: null`.
    Our results say the same by leaving the field out, and one null in a field promised as
    text makes the whole call fail with no reason given (#160).
    """
    if isinstance(value, dict):
        return {k: without_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [without_nulls(v) for v in value]
    return value
