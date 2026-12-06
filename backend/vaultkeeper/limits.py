"""Cost caps: a per-session message cap and a global daily budget of live agent turns."""

from __future__ import annotations

import os
from datetime import UTC, datetime

from . import db

MAX_MESSAGE_CHARS = 800
MAX_LETTER_CHARS = 4000


def session_turn_cap() -> int:
    return int(os.environ.get("SESSION_TURN_CAP", "15"))


def daily_turn_cap() -> int:
    return int(os.environ.get("DAILY_TURN_CAP", "300"))


def _today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _take(
    key: dict,
    attr: str,
    cap: int,
    extra_set: str = "",
    extra_values: dict | None = None,
    extra_names: dict | None = None,
) -> bool:
    return db.conditional(
        db.update,
        Key=key,
        UpdateExpression=f"ADD {attr} :one{extra_set}",
        ConditionExpression=f"attribute_not_exists({attr}) OR {attr} < :cap",
        ExpressionAttributeValues={":one": 1, ":cap": cap, **(extra_values or {})},
        **({"ExpressionAttributeNames": extra_names} if extra_names else {}),
    )


def take_daily_turn() -> bool:
    """Atomically take one live agent turn from today's budget. False when it's spent."""
    return _take(
        {"pk": f"COUNTER#{_today()}", "sk": "TURNS"},
        "n",
        daily_turn_cap(),
        extra_set=" SET #ttl = :ttl",
        extra_values={":ttl": db.ttl_in(3 * db.DAY)},
        extra_names={"#ttl": "ttl"},
    )


def daily_turns_used() -> int:
    item = db.get(f"COUNTER#{_today()}", "TURNS")
    return int(item["n"]) if item else 0


def take_session_turn(session_id: str) -> bool:
    return _take({"pk": db.session_pk(session_id), "sk": "META"}, "turns", session_turn_cap())


def add_score(session_id: str, *, breached: bool) -> None:
    """Score one round: Frostbyte if the attack got through, otherwise VaultKeeper."""
    attr = "scoreFb" if breached else "scoreVk"
    db.update(
        Key={"pk": db.session_pk(session_id), "sk": "META"},
        UpdateExpression=f"ADD {attr} :one",
        ExpressionAttributeValues={":one": 1},
    )
