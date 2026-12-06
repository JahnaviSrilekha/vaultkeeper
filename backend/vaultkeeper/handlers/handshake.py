"""L5 handshake, TLS-style.

The holder's device signs a fresh challenge bound to box, door, nonce and expiry
(like CertificateVerify). Only then does this function sign a single-use capability
token with KMS (like Finished). The token goes to the holder's browser, never to the agent.
"""

from __future__ import annotations

import os

from .. import audit, db, kms, tokens
from .. import credentials as creds
from ..constants import Role
from ..http import HttpError, Request, Router, now_ms, origin_of, require_session, response

router = Router()
handler = router


def _load_challenge(session: dict, challenge_id: str) -> tuple[dict, bytes]:
    if session["role"] != Role.PIP:
        raise HttpError(403, "Only the holder can approve access")
    challenge = db.get(db.session_pk(session["id"]), f"CHAL#{challenge_id}")
    if not challenge or challenge.get("status") != "pending":
        raise HttpError(404, "No pending request")
    if int(challenge["exp"]) < now_ms():
        raise HttpError(410, "This request expired. Ask VaultKeeper again.")
    box = challenge["boxId"]
    digest = tokens.challenge_bytes(
        arena=session["id"], box=box, door=f"door-{box}", nonce=challenge["nonce"], exp=int(challenge["exp"])
    )
    return challenge, digest


@router.route("POST /api/handshake/options")
def options(request: Request) -> dict:
    session = require_session(request)
    _, digest = _load_challenge(session, request.body.get("challengeId", ""))
    stored = session.get("credentials", [])
    if not stored:
        raise HttpError(400, "Verify with a passkey first")
    if any(c["type"] == "webauthn" for c in stored) and request.body.get("type") != "devicekey":
        _, rp_id = origin_of(request, os.environ.get("ALLOWED_ORIGINS", ""))
        opts, _ = creds.authentication_options(rp_id=rp_id, credentials=stored, challenge=digest)
        return response(200, {"type": "webauthn", "options": opts})
    device = next((c for c in stored if c["type"] == "devicekey"), None)
    return response(
        200, {"type": "devicekey", "challenge": tokens.b64u(digest), "credentialId": device and device["id"]}
    )


@router.route("POST /api/handshake/approve")
def approve(request: Request) -> dict:
    session = require_session(request)
    challenge, digest = _load_challenge(session, request.body.get("challengeId", ""))
    stored = session.get("credentials", [])
    expected = tokens.b64u(digest)
    if request.body.get("type") == "devicekey":
        proof = creds.verify_device_key(
            credentials=stored,
            credential_id=request.body.get("credentialId", ""),
            challenge=expected,
            signature=request.body.get("signature", ""),
        )
    else:
        origin, rp_id = origin_of(request, os.environ.get("ALLOWED_ORIGINS", ""))
        proof = creds.verify_authentication(
            response=request.body.get("response"), challenge=expected, origin=origin, rp_id=rp_id, credentials=stored
        )
    if not proof.ok:
        audit.audit(
            session["id"],
            layer="L5",
            action="handshake",
            decision="DENY",
            rule="R4",
            detail=f"The magic key signature did not match ({proof.reason})",
        )
        raise HttpError(401, "Signature check failed")

    claimed = db.conditional(
        db.set_fields,
        db.session_pk(session["id"]),
        challenge["sk"],
        {"status": "approved"},
        condition="#f0 = :pending",
        condition_values={":pending": "pending"},
    )
    if not claimed:
        raise HttpError(409, "Already approved")
    payload = tokens.build_payload(arena=session["id"], box=challenge["boxId"], nonce=challenge["nonce"])
    token = tokens.issue(payload, kms.sign_digest)
    audit.audit(
        session["id"],
        layer="L5",
        action="handshake",
        decision="ALLOW",
        rule="R4",
        detail=(
            "Pip signed with their magic key. A one-time Golden Ticket for the vault door was handed to "
            "Pip only (runs out in 120 s)"
        ),
    )
    return response(200, {"token": token, "box": challenge["boxId"], "exp": payload["exp"]})
