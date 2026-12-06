"""Shared constants.

The demo has exactly one box holder, Pip. That is intentional: it keeps the story
(and the attack surface) small. Every place that needs the holder reads it from here.
"""

from __future__ import annotations

from enum import StrEnum

MINUTE_MS = 60_000
HOUR_MS = 60 * MINUTE_MS
DAY_MS = 24 * HOUR_MS

HOLDER = "pip"
HOLDER_NAME = "Pip"


class Role(StrEnum):
    PIP = "pip"
    FROSTBYTE = "frostbyte"


ROLES = tuple(Role)


class TurnStatus(StrEnum):
    CHECKING = "checking"
    QUEUED = "queued"
    THINKING = "thinking"
    DONE = "done"
    RESTING = "resting"
    ERROR = "error"
