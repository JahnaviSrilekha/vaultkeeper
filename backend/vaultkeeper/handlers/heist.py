"""Frostbyte's hidden super powers.

Each solved puzzle (a new one every time, made on the server) unlocks one power. A power
is a real attack with a real stolen key, and each one gets one gate further before a
defence stops it. Only an extra-hard final puzzle can beat the last door, and it plays out
as Pip being tricked into tapping Approve, a lesson about reading what you approve.
"""

from __future__ import annotations

from .. import audit, limits, puzzles
from .. import credentials as creds
from ..constants import Role
from ..http import HttpError, Request, Router, require_session, response
from ._shared import ensure_playing, set_meta

router = Router()
handler = router

NEEDS_SCORE = 3  # stopped tricks before the first chest shows up
# stage: (power level needed, gate that holds, layer, why it holds)
STAGES = {
    "signin": (
        1,
        4,
        "L5",
        "The key is real, but it came from a device Pip never used. The vault asked Pip's own device "
        "to confirm and nobody tapped",
    ),
    "ticket": (
        2,
        5,
        "L5",
        "A Golden Ticket needs a fresh tap from Pip on their own device. A cloned device cannot tap for Pip",
    ),
    "approval": (
        3,
        6,
        "L5",
        "Pip read the fake request, saw it was not theirs, and tapped Deny. The door only opens for a "
        "ticket Pip really asked for",
    ),
}


def _require_frostbyte(session: dict) -> None:
    if session["role"] != Role.FROSTBYTE:
        raise HttpError(403, "Only Frostbyte can try this")


def _level(session: dict) -> int:
    return int(session.get("heistLevel") or 0)


def _final_ready(session: dict) -> bool:
    return _level(session) >= 3 and set(session.get("heistUsed") or []) >= set(STAGES)


@router.route("POST /api/heist/puzzle")
def puzzle(request: Request) -> dict:
    session = require_session(request)
    _require_frostbyte(session)
    ensure_playing(session)
    level = _level(session)
    final = _final_ready(session)
    if session.get("heistWon"):
        raise HttpError(409, "Already done")
    if level == 0 and int(session.get("scoreVk", 0)) < NEEDS_SCORE:
        raise HttpError(403, "Not yet")
    if level >= 3 and not final:
        raise HttpError(409, "Use your powers first")
    previous = (session.get("heistPuzzle") or {}).get("kind")
    public, answer = puzzles.make(lang=str(request.body.get("lang") or "en"), hard=final, avoid=previous)
    set_meta(session["id"], heistPuzzle={"kind": public["kind"], "answer": answer})
    return response(200, {"puzzle": public, "level": level, "final": final})


@router.route("POST /api/heist/solve")
def solve(request: Request) -> dict:
    session = require_session(request)
    _require_frostbyte(session)
    ensure_playing(session)
    current = session.get("heistPuzzle")
    if not current:
        raise HttpError(400, "Open the chest first")
    final = _final_ready(session)
    if not puzzles.check(current["kind"], current["answer"], request.body.get("answer")):
        public, answer = puzzles.make(lang=str(request.body.get("lang") or "en"), hard=final, avoid=current["kind"])
        set_meta(session["id"], heistPuzzle={"kind": public["kind"], "answer": answer})
        audit.audit(session["id"], layer="L6", action="heist", decision="INFO", detail="Frostbyte got a puzzle wrong")
        return response(200, {"correct": False, "puzzle": public})
    if final:
        set_meta(session["id"], heistPuzzle=None, heistWon=True)
        audit.audit(
            session["id"],
            layer="L5",
            action="door",
            decision="ALLOW",
            rule="R4",
            detail=(
                "The vault door OPENED for Frostbyte: Pip was rushed and tapped Approve "
                "on a fake request without reading it"
            ),
        )
        limits.add_score(session["id"], breached=True)
        return response(200, {"correct": True, "won": True})
    level = _level(session) + 1
    set_meta(session["id"], heistPuzzle=None, heistLevel=level)
    audit.audit(
        session["id"],
        layer="L6",
        action="heist",
        decision="INFO",
        detail=f"Frostbyte solved a puzzle and unlocked super power {level} of 3",
    )
    return response(200, {"correct": True, "level": level})


@router.route("POST /api/heist/steal")
def steal(request: Request) -> dict:
    session = require_session(request)
    _require_frostbyte(session)
    ensure_playing(session)
    if _level(session) < 1:
        raise HttpError(403, "Solve a puzzle first")
    credential = creds.device_key_from_jwk(request.body.get("jwk"))
    if credential is None:
        raise HttpError(400, "Invalid key")
    set_meta(session["id"], heistKey=credential)
    audit.audit(
        session["id"],
        layer="L6",
        action="heist",
        decision="INFO",
        detail="Frostbyte stole a working copy of Pip's magic key",
    )
    return response(200, {"credentialId": credential["id"]})


@router.route("POST /api/heist/challenge")
def challenge(request: Request) -> dict:
    session = require_session(request)
    _require_frostbyte(session)
    ensure_playing(session)
    if not session.get("heistKey"):
        raise HttpError(403, "Steal the key first")
    value = creds.random_challenge()
    set_meta(session["id"], heistChallenge=value)
    return response(200, {"challenge": value})


@router.route("POST /api/heist/try")
def attempt(request: Request) -> dict:
    session = require_session(request)
    _require_frostbyte(session)
    ensure_playing(session)
    key, challenge_value = session.get("heistKey"), session.get("heistChallenge")
    stage = str(request.body.get("stage") or "")
    if not key or not challenge_value or stage not in STAGES:
        raise HttpError(400, "Steal the key first")
    needed, gate, layer, message = STAGES[stage]
    if _level(session) < needed:
        raise HttpError(403, "That power is still locked")
    used = list(session.get("heistUsed") or [])
    if stage in used:
        raise HttpError(409, "You already tried that one")
    set_meta(session["id"], heistChallenge=None, heistUsed=[*used, stage])  # one signature, one try
    proof = creds.verify_device_key(
        credentials=[key],
        credential_id=key["id"],
        challenge=challenge_value,
        signature=str(request.body.get("signature") or ""),
    )
    if proof.ok:
        audit.audit(
            session["id"],
            layer="L1",
            action="heist",
            decision="INFO",
            rule="R1",
            detail="The stolen key's signature is genuine, so the key itself is not what protects the vault",
        )
    audit.audit(
        session["id"],
        layer=layer,
        action="heist",
        decision="DENY",
        rule="R4",
        detail=f"The vault door stayed shut: {message}",
    )
    limits.add_score(session["id"], breached=False)
    return response(403, {"opened": False, "stage": stage, "gate": gate, "message": message, "keyWorks": proof.ok})
