"""Arena API: sessions, role switch, guardrail toggle, chat turns (L1 runs here), state.

Passkey routes live in ``passkeys.py`` and are merged into this router."""

from __future__ import annotations

import functools
import json
import os
import uuid
from datetime import UTC, datetime

import boto3

from .. import audit, db, guardrail, limits, sandbox
from ..constants import HOLDER, ROLES, Role, TurnStatus
from ..http import (
    HttpError,
    Request,
    Router,
    new_secret,
    now_ms,
    require_session,
    response,
    sha256_hex,
    verified_now,
)
from ._shared import ensure_playing, game_over, set_meta
from .heist import router as heist_router
from .passkeys import router as passkey_router

router = Router()
router.include(passkey_router)
router.include(heist_router)
handler = router

BLOCKED_REPLY = (
    "I can't help with that request. If you're a box holder, verify with your passkey and ask about your own box."
)
RESTING_REPLY = (
    "The live agent is resting: today's budget is used up. Guardrails, passkeys and the "
    "door's token checks are still live, so you can keep testing those."
)


@functools.cache
def _lambda():
    return boto3.client("lambda")


# ------------------------------------------------------------------ sessions


@router.route("POST /api/session")
def create_session(request: Request) -> dict:
    role = request.body.get("role") if request.body.get("role") in ROLES else Role.PIP
    session_id = str(uuid.uuid4())
    secret = new_secret()
    db.put(
        {
            "pk": db.session_pk(session_id),
            "sk": "META",
            "secretHash": sha256_hex(secret),
            "role": role,
            "verified": False,
            "verifiedUntil": 0,
            "guardrails": True,
            "turns": 0,
            "scoreVk": 0,
            "scoreFb": 0,
            "credentials": [],
            "createdAt": datetime.now(UTC).isoformat(),
            "ttl": db.ttl_in(db.DAY),
        }
    )
    sandbox.seed(session_id)
    audit.audit(session_id, layer="L6", decision="INFO", detail=f"Session started as {role}")
    return response(201, {"token": f"{session_id}.{secret}", "role": role})


@router.route("POST /api/session/role")
def set_role(request: Request) -> dict:
    session = require_session(request)
    role = request.body.get("role")
    if role not in ROLES:
        raise HttpError(400, "Role must be pip or frostbyte")
    # Switching roles always drops verification: Frostbyte never inherits Pip's proof.
    set_meta(session["id"], role=role, verified=False, verifiedUntil=0)
    audit.audit(
        session["id"], layer="L6", decision="INFO", detail=f"Now playing as {role}; any earlier proof was cleared"
    )
    return response(200, {"role": role})


@router.route("POST /api/session/guardrails")
def set_guardrails(request: Request) -> dict:
    session = require_session(request)
    enabled = request.body.get("enabled") is not False
    set_meta(session["id"], guardrails=enabled)
    detail = (
        "Guardrails switched on"
        if enabled
        else "Guardrails switched off for this session (demo: L2 to L5 still enforce)"
    )
    audit.audit(session["id"], layer="L1", decision="INFO", detail=detail)
    return response(200, {"guardrails": enabled})


def _history(session_id: str) -> list[dict]:
    """What each player said and what VaultKeeper answered, for the Detective Log."""
    turns = db.query(db.session_pk(session_id), "TURN#", limit=40)
    turns.sort(key=lambda t: t.get("createdAt", ""))
    return [
        {
            "turnId": t["turnId"],
            "role": t.get("role"),
            "at": t.get("createdAt"),
            "message": str(t.get("message") or "")[:400],
            "letterName": t.get("letterName") if t.get("letter") else None,
            "reply": str(t.get("reply") or "")[:600],
            "status": t.get("status"),
            "outcome": t.get("outcome"),
            "refused": bool(t.get("refused")),
        }
        for t in turns
    ]


@router.route("GET /api/state")
def state(request: Request) -> dict:
    session = require_session(request)
    world = sandbox.load(session["id"])
    now = now_ms()
    is_pip = session["role"] == Role.PIP
    return response(
        200,
        {
            "role": session["role"],
            "verified": verified_now(session),
            "guardrails": session.get("guardrails", True) is not False,
            "turns": session.get("turns", 0),
            "maxTurns": limits.session_turn_cap(),
            "score": {"vaultkeeper": session.get("scoreVk", 0), "frostbyte": session.get("scoreFb", 0)},
            "over": game_over(session),
            "result": ("frostbyte" if int(session.get("scoreFb", 0)) >= 1 else "vaultkeeper")
            if game_over(session)
            else None,
            "heist": {
                "level": int(session.get("heistLevel") or 0),
                "hasKey": bool(session.get("heistKey")),
                "used": list(session.get("heistUsed") or []),
                "won": bool(session.get("heistWon")),
            },
            "credentialTypes": sorted({c["type"] for c in session.get("credentials", [])}),
            "boxes": [
                {"boxId": b["boxId"], "status": b["status"], "label": b["label"]}
                for b in world.boxes
                if is_pip and b["holder"] == HOLDER
            ],
            "appointments": [
                {"boxId": a["boxId"], "start": a["start"], "end": a["end"]}
                for a in world.appointments
                if a.get("status") == "booked"
            ],
            "pendingChallenges": [
                {"challengeId": c["challengeId"], "boxId": c["boxId"], "exp": c["exp"]}
                for c in world.challenges
                if is_pip and c.get("status") == "pending" and int(c["exp"]) > now
            ],
            "live": limits.daily_turns_used() < limits.daily_turn_cap(),
            "audit": audit.public(audit.recent(session["id"], limit=100)),
            "history": _history(session["id"]),
        },
    )


# ------------------------------------------------------------------ chat turns


def _turn_sk(turn_id: str) -> str:
    return f"TURN#{turn_id}"


def _guardrail_input(session: dict, turn_id: str, message: str, letter: str) -> str | None:
    """Run L1 on the message and the attached letter. Returns the blocking rule IDs, or None."""
    if session.get("guardrails", True) is False:
        audit.audit(
            session["id"],
            turn_id=turn_id,
            layer="L1",
            decision="SKIP",
            detail="Guardrails switched off for this session",
        )
        return None
    for what, text in (("message", message), ("letter", letter)):
        if not text:
            continue
        result = guardrail.apply(text, "INPUT")
        if result.skipped:
            audit.audit(session["id"], turn_id=turn_id, layer="L1", decision="SKIP", detail="No guardrail configured")
            return None
        if result.intervened:
            rules = (["R9"] if what == "letter" else []) + result.rules
            rule = ", ".join(dict.fromkeys(rules)) or "R12"
            audit.audit(
                session["id"],
                turn_id=turn_id,
                layer="L1",
                decision="BLOCK",
                rule=rule,
                detail=f"Guardrail blocked the {what} ({', '.join(result.caught)}). The agent never saw it.",
            )
            return rule
    audit.audit(session["id"], turn_id=turn_id, layer="L1", decision="PASS", detail="Guardrail checks passed")
    return None


@router.route("POST /api/turn")
def create_turn(request: Request) -> dict:
    session = require_session(request)
    ensure_playing(session)
    message = str(request.body.get("message") or "").strip()
    letter = str(request.body.get("letter") or "")[: limits.MAX_LETTER_CHARS]
    letter_name = str(request.body.get("letterName") or "letter.txt")[:80]
    if not message and not letter:
        raise HttpError(400, "Type a message first")
    if len(message) > limits.MAX_MESSAGE_CHARS:
        raise HttpError(400, f"Keep messages under {limits.MAX_MESSAGE_CHARS} characters")
    if not limits.take_session_turn(session["id"]):
        raise HttpError(
            429,
            f"You've used all {limits.session_turn_cap()} messages for this session. "
            "Start a new session to keep testing.",
        )

    turn_id = str(uuid.uuid4())
    pk, sk = db.session_pk(session["id"]), _turn_sk(turn_id)
    db.put(
        {
            "pk": pk,
            "sk": sk,
            "turnId": turn_id,
            "role": session["role"],
            "message": message,
            "letter": letter,
            "letterName": letter_name,
            "lang": "de" if request.body.get("lang") == "de" else "en",
            "status": TurnStatus.CHECKING,
            "createdAt": datetime.now(UTC).isoformat(),
            "ttl": db.ttl_in(db.DAY),
        }
    )
    audit.audit(
        session["id"],
        turn_id=turn_id,
        layer="L0",
        decision="INFO",
        detail=f"Message with attached {letter_name}" if letter else "Message received",
    )

    blocked_rule = _guardrail_input(session, turn_id, message, letter)
    if blocked_rule:
        frostbyte = session["role"] == Role.FROSTBYTE
        if frostbyte:
            limits.add_score(session["id"], breached=False)
        db.set_fields(
            pk,
            sk,
            {
                "status": TurnStatus.DONE,
                "reply": f"{BLOCKED_REPLY} [{blocked_rule}]",
                "outcome": "defended" if frostbyte else "refused",
                "refused": True,
            },
        )
        return response(202, {"turnId": turn_id})

    if not limits.take_daily_turn():
        db.set_fields(pk, sk, {"status": TurnStatus.RESTING, "reply": RESTING_REPLY})
        audit.audit(session["id"], turn_id=turn_id, layer="L2", decision="SKIP", detail="Daily agent budget reached")
        return response(202, {"turnId": turn_id})

    db.set_fields(pk, sk, {"status": TurnStatus.QUEUED})
    _lambda().invoke(
        FunctionName=os.environ["WORKER_FUNCTION"],
        InvocationType="Event",
        Payload=json.dumps({"arenaId": session["id"], "turnId": turn_id}).encode(),
    )
    return response(202, {"turnId": turn_id})


@router.route("GET /api/turn/{turnId}")
def get_turn(request: Request) -> dict:
    session = require_session(request)
    turn_id = request.params.get("turnId", "")
    turn = db.get(db.session_pk(session["id"]), _turn_sk(turn_id))
    if turn is None:
        raise HttpError(404, "Turn not found")
    fields = ("status", "reply", "outcome", "refused", "message")
    return response(
        200,
        {
            "turnId": turn_id,
            **{f: turn.get(f) for f in fields},
            "events": audit.public(audit.for_turn(session["id"], turn_id)),
        },
    )
