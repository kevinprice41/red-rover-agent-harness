"""Stable identifiers for sessions, runs, plans, and attempts."""

from __future__ import annotations

import itertools
import threading
import uuid

_lock = threading.Lock()
_counters = {
    "ses": itertools.count(1),
    "run": itertools.count(1),
    "pln": itertools.count(1),
    "fct": itertools.count(1),
    "atm": itertools.count(1),
    "trn": itertools.count(1),
    "evr": itertools.count(1),
}


def new_id(prefix: str) -> str:
    with _lock:
        counter = _counters.setdefault(prefix, itertools.count(1))
        n = next(counter)
    return f"{prefix}_{n:02d}"


def new_uuid() -> str:
    return str(uuid.uuid4())
