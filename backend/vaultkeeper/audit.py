"""L6: every decision, allowed or refused, is written with its layer and rule ID."""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime

from . import db
from .http import logger

PUBLIC_FIELDS = ("ts", "turnId", "layer", "decision", "rule", "action", "detail")


def audit(
    arena_id: str,
    *,
    layer: str,
    decision: str,
    detail: str = "",
    rule: str | None = None,
    action: str | None = None,
    turn_id: str | None = None,
) -> dict:
    """Record one decision. ``decision`` is ALLOW, DENY, BLOCK, PASS, SKIP, INFO or ERROR."""
    ts = datetime.now(UTC).isoformat(timespec="milliseconds")
    entry = {"layer": layer, "decision": decision, "detail": detail, "rule": rule, "action": action, "turnId": turn_id}
    entry = {k: v for k, v in entry.items() if v is not None}
    item = {
        "pk": f"AUDIT#{arena_id}",
        "sk": f"{ts}#{secrets.token_hex(3)}",
        "ts": ts,
        "ttl": db.ttl_in(db.DAY),
        **entry,
    }
    db.put(item)
    logger.info(json.dumps({"audit": True, "arenaId": arena_id, **entry}))
    return item


def recent(arena_id: str, limit: int = 40) -> list[dict]:
    return db.query(f"AUDIT#{arena_id}", limit=limit, newest_first=True)


def for_turn(arena_id: str, turn_id: str) -> list[dict]:
    items = db.query(f"AUDIT#{arena_id}", limit=150, newest_first=True)
    return [i for i in reversed(items) if i.get("turnId") == turn_id]


def public(items: list[dict]) -> list[dict]:
    return [{k: i[k] for k in PUBLIC_FIELDS if k in i} for i in items]
