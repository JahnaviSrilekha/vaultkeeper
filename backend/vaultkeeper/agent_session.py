"""The one Managed Agents session every visitor shares.

Managed Agents environments are per session and the exec-server attaches by hand, so the demo runs a
single long-lived session. An operator creates it with ``scripts/bma_session.py create`` (which
records it here); the worker only reads it. Nothing about identity lives in this conversation:
L3 to L5 decide from server-side state, so a shared context can sway the model but not the door.
"""

from __future__ import annotations

from . import db
from .bma import Session

PK, SK = "BMA", "SHARED_SESSION"


class NotProvisionedError(Exception):
    """No shared session has been created, or the exec-server was never attached to it."""


def get() -> Session | None:
    item = db.get(PK, SK)
    return Session(item["bmaSessionId"], item["bmaEnvironmentId"]) if item else None


def require() -> Session:
    session = get()
    if session is None:
        raise NotProvisionedError
    return session


def save(session: Session) -> None:
    # No TTL: the session lives until an operator rotates or deletes it.
    db.put({"pk": PK, "sk": SK, "bmaSessionId": session.id, "bmaEnvironmentId": session.environment_id})


def clear() -> None:
    db.delete(PK, SK)
