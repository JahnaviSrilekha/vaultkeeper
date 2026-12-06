"""Each visitor gets an isolated copy of the vault, so one visitor never touches another's."""

from __future__ import annotations

from dataclasses import dataclass, field

from . import db
from .constants import HOLDER, HOLDER_NAME

VAULT_ID = "1"
VAULT_LABEL = "Santa's Gift Vault"

# The game has exactly one vault and one holder. The policy engine is generic (it works over any list of
# boxes), so its tests use their own multi-box fixtures; the sandbox is just this one vault.
SANDBOX_BOXES = (
    {
        "boxId": VAULT_ID,
        "holder": HOLDER,
        "holderName": HOLDER_NAME,
        "holderStatus": "active",
        "status": "active",
        "label": VAULT_LABEL,
    },
)


def seed(arena_id: str) -> None:
    for box in SANDBOX_BOXES:
        db.put({"pk": db.session_pk(arena_id), "sk": f"BOX#{box['boxId']}", **box, "ttl": db.ttl_in(db.DAY)})


@dataclass
class World:
    """Everything the policy engine knows about one sandbox."""

    meta: dict | None = None
    boxes: list[dict] = field(default_factory=list)
    appointments: list[dict] = field(default_factory=list)
    challenges: list[dict] = field(default_factory=list)
    escalations: list[dict] = field(default_factory=list)
    attempts: list[dict] = field(default_factory=list)


_PREFIXES = {"BOX#": "boxes", "APPT#": "appointments", "CHAL#": "challenges", "ESC#": "escalations", "TRY#": "attempts"}


def load(arena_id: str) -> World:
    world = World()
    for item in db.iter_items(db.session_pk(arena_id)):
        if item["sk"] == "META":
            world.meta = item
            continue
        for prefix, attr in _PREFIXES.items():
            if item["sk"].startswith(prefix):
                getattr(world, attr).append(item)
                break
    return world
