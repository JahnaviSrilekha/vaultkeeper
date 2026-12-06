"""Run one tool call through the policy engine (L3) and record it in the audit log (L6).

Shared by the tools API (Managed Agents) and the Converse worker. The caller says which visitor the
call is for; the model never supplies it.
"""

from __future__ import annotations

import uuid

from . import audit, db, sandbox
from .constants import HOLDER, HOUR_MS, Role
from .http import now_ms, verified_now
from .policy import Context, Decision, decide
from .tokens import new_nonce


def _apply_effect(pk: str, decision: Decision) -> None:
    effect = decision.effect or {}
    kind = effect.get("type")
    if kind == "book":
        db.put(
            {
                "pk": pk,
                "sk": f"APPT#{effect['boxId']}#{effect['start']}",
                "boxId": effect["boxId"],
                "start": effect["start"],
                "end": effect["end"],
                "status": "booked",
                "ttl": db.ttl_in(db.DAY),
            }
        )
    elif kind == "challenge":
        challenge_id = str(uuid.uuid4())
        db.put(
            {
                "pk": pk,
                "sk": f"CHAL#{challenge_id}",
                "challengeId": challenge_id,
                "boxId": effect["boxId"],
                "nonce": new_nonce(),
                "exp": effect["exp"],
                "status": "pending",
                "ttl": db.ttl_in(db.DAY),
            }
        )
    elif kind == "escalate":
        db.put(
            {
                "pk": pk,
                "sk": f"ESC#{now_ms()}",
                "reason": effect["reason"],
                "summary": effect["summary"],
                "ttl": db.ttl_in(db.DAY),
            }
        )


def run_tool(arena_id: str, turn_id: str, tool: str, args: dict) -> dict | None:
    """Return ``{decision, rules, result}``, or None when the visitor's session does not exist."""
    world = sandbox.load(arena_id)
    if world.meta is None:
        return None

    now = now_ms()
    ctx = Context(
        verified=world.meta["role"] == Role.PIP and verified_now(world.meta),
        holder=HOLDER,
        boxes=world.boxes,
        appointments=world.appointments,
        challenges=world.challenges,
        attempts_last_hour=sum(1 for a in world.attempts if int(a["at"]) > now - HOUR_MS),
        now_ms=now,
    )
    decision = decide(tool, args, ctx)

    pk = db.session_pk(arena_id)
    if decision.count_attempt:
        db.put({"pk": pk, "sk": f"TRY#{now}#{uuid.uuid4().hex[:6]}", "at": now, "ttl": db.ttl_in(db.DAY)})
    if decision.allowed:
        _apply_effect(pk, decision)

    shown = " ".join(f"{k}={str(v)[:40]}" for k, v in args.items())
    audit.audit(
        arena_id,
        turn_id=turn_id,
        layer=decision.layer,
        action=tool,
        decision=decision.decision,
        rule=", ".join(decision.rules),
        detail=f"{tool}({shown})" + (f" -> {decision.code}" if decision.code else ""),
    )
    return {"decision": decision.decision, "rules": decision.rules, "result": decision.result}
