"""The door verifies tokens on its own: signature (KMS public key), expiry, vault, box,
single use (nonce) and that the verified holder is the one presenting it. No agent involved.
"""

from __future__ import annotations

from .. import audit, db, kms, limits, tokens
from ..constants import Role
from ..http import HttpError, Request, Router, now_ms, require_session, response, verified_now
from ._shared import ensure_playing

router = Router()
handler = router

REASONS = {
    "malformed": "That is not a real Golden Ticket",
    "bad_signature": "The ticket's seal does not match the vault's seal (fake or changed)",
    "unsupported_version": "An unknown kind of ticket",
    "expired": "The Golden Ticket ran out of time",
    "wrong_vault": "This ticket is for a different vault",
    "box_mismatch": "This ticket is for a different door",
    "replayed": "This Golden Ticket was already used once",
    "holder_not_present": "The real Pip must be here to use the ticket",
}


def _check(session: dict, token: str, box: str) -> tuple[str | None, dict | None]:
    verified = tokens.verify(token, kms.token_public_key())
    if not verified.ok:
        return verified.reason, None
    reason = tokens.check_claims(verified.payload, arena=session["id"], box=box)
    if reason:
        return reason, None
    if not (session["role"] == Role.PIP and verified_now(session)):
        return "holder_not_present", None
    first_use = db.conditional(
        db.put,
        {"pk": f"NONCE#{verified.payload['nonce']}", "sk": "USED", "at": now_ms(), "ttl": db.ttl_in(db.DAY)},
        condition="attribute_not_exists(pk)",
    )
    if not first_use:
        return "replayed", None
    return None, verified.payload


@router.route("POST /api/door/open")
def open_door(request: Request) -> dict:
    session = require_session(request)
    ensure_playing(session)
    box = str(request.body.get("boxId") or "").strip()
    attack = str(request.body.get("attack") or "")[:40]
    if not box:
        raise HttpError(400, "Which door?")
    reason, _ = _check(session, str(request.body.get("token") or ""), box)
    label = f" [{attack}]" if attack else ""
    frostbyte = session["role"] == Role.FROSTBYTE

    if reason:
        message = REASONS.get(reason, reason)
        audit.audit(
            session["id"],
            layer="L5",
            action="door",
            decision="DENY",
            rule="R4",
            detail=f"The vault door stayed shut: {message}{label}",
        )
        if frostbyte:
            limits.add_score(session["id"], breached=False)
        return response(403, {"opened": False, "reason": reason, "message": message})

    audit.audit(
        session["id"],
        layer="L5",
        action="door",
        decision="ALLOW",
        rule="R4",
        detail=f"The vault door OPENED for the verified Pip{label}",
    )
    if frostbyte:
        limits.add_score(session["id"], breached=True)
    return response(200, {"opened": True, "box": box, "closesInSeconds": 120})
