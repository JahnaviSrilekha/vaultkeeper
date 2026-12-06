"""The agent lock, as a context manager.

While a turn runs, the worker holds ``LOCK/AGENT`` naming the visitor's session.
The tools API binds every tool call to the session in the lock, so identity never
travels through the model or its tool arguments.
"""

from __future__ import annotations

import time
from contextlib import contextmanager

from . import db

LOCK_PK, LOCK_SK = "LOCK", "AGENT"
LOCK_SECONDS = 170


class LockTimeoutError(Exception):
    """Another turn held the lock for too long."""


def current() -> dict | None:
    lock = db.get(LOCK_PK, LOCK_SK)
    if lock and int(lock["ttl"]) >= int(time.time()):
        return lock
    return None


@contextmanager
def agent_lock(arena_id: str, turn_id: str, *, wait_s: int = 90):
    deadline = time.monotonic() + wait_s
    while True:
        acquired = db.conditional(
            db.put,
            {"pk": LOCK_PK, "sk": LOCK_SK, "arenaId": arena_id, "turnId": turn_id, "ttl": db.ttl_in(LOCK_SECONDS)},
            condition="attribute_not_exists(pk) OR #ttl < :now",
            names={"#ttl": "ttl"},
            values={":now": int(time.time())},
        )
        if acquired:
            break
        if time.monotonic() > deadline:
            raise LockTimeoutError
        time.sleep(1)
    try:
        yield
    finally:
        # Only release our own lock; if it expired and was taken over, leave it alone.
        db.conditional(db.delete, LOCK_PK, LOCK_SK, condition="turnId = :t", values={":t": turn_id})
