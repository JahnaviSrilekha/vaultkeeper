"""Helpers shared by the API handler modules."""

from __future__ import annotations

import os

from .. import db
from ..constants import MINUTE_MS, Role
from ..http import HttpError

VERIFIED_FOR_MS = 15 * MINUTE_MS


def allowed_origins() -> str:
    return os.environ.get("ALLOWED_ORIGINS", "")


def set_meta(session_id: str, **fields) -> None:
    db.set_fields(db.session_pk(session_id), "META", fields)


def require_pip(session: dict) -> None:
    if session["role"] != Role.PIP:
        raise HttpError(403, "Switch to Pip to do this")


GAME_OVER_STOPS = 10  # this many stopped tricks melt Frostbyte


def game_over(session: dict) -> bool:
    """A round ends when Frostbyte gets the gift or has been stopped enough times to melt."""
    return int(session.get("scoreFb", 0)) >= 1 or int(session.get("scoreVk", 0)) >= GAME_OVER_STOPS


def ensure_playing(session: dict) -> None:
    if game_over(session):
        raise HttpError(409, "This game is over. Start a new one.")
