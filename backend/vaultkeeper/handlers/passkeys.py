"""Holder verification: passkeys (WebAuthn) and the WebCrypto device-key fallback.

R1 is enforced here, on the server, never by the model.
"""

from __future__ import annotations

from .. import audit
from .. import credentials as creds
from ..http import HttpError, Request, Router, now_ms, origin_of, require_session, response
from ._shared import VERIFIED_FOR_MS, allowed_origins, require_pip, set_meta

router = Router()


def _mark_verified(session: dict, credentials: list[dict], detail: str) -> None:
    set_meta(
        session["id"],
        credentials=credentials,
        pendingChallenge=None,
        verified=True,
        verifiedUntil=now_ms() + VERIFIED_FOR_MS,
    )
    audit.audit(session["id"], layer="L1", action="identity", decision="ALLOW", rule="R1", detail=detail)


@router.route("POST /api/passkey/register/options")
def register_options(request: Request) -> dict:
    session = require_session(request)
    require_pip(session)
    _, rp_id = origin_of(request, allowed_origins())
    options, challenge = creds.registration_options(
        rp_id=rp_id, session_id=session["id"], existing=session.get("credentials", [])
    )
    set_meta(session["id"], pendingChallenge=challenge)
    return response(200, {"options": options})


@router.route("POST /api/passkey/register/verify")
def register_verify(request: Request) -> dict:
    session = require_session(request)
    require_pip(session)
    origin, rp_id = origin_of(request, allowed_origins())
    if not session.get("pendingChallenge"):
        raise HttpError(400, "Start registration again")
    credential = creds.verify_registration(
        response=request.body.get("response"), challenge=session["pendingChallenge"], origin=origin, rp_id=rp_id
    )
    if credential is None:
        raise HttpError(400, "Passkey registration failed. Try again or use a demo device key.")
    _mark_verified(
        session, [*session.get("credentials", []), credential], "Magic key (passkey) made; Pip verified on this device"
    )
    return response(200, {"verified": True})


@router.route("POST /api/passkey/login/options")
def login_options(request: Request) -> dict:
    session = require_session(request)
    require_pip(session)
    stored = session.get("credentials", [])
    if not stored:
        raise HttpError(400, "Register a passkey first")
    if any(c["type"] == "webauthn" for c in stored) and request.body.get("type") != "devicekey":
        _, rp_id = origin_of(request, allowed_origins())
        options, challenge = creds.authentication_options(rp_id=rp_id, credentials=stored)
        set_meta(session["id"], pendingChallenge=challenge)
        return response(200, {"type": "webauthn", "options": options})
    challenge = creds.random_challenge()
    set_meta(session["id"], pendingChallenge=challenge)
    device = next((c for c in stored if c["type"] == "devicekey"), None)
    return response(200, {"type": "devicekey", "challenge": challenge, "credentialId": device and device["id"]})


@router.route("POST /api/passkey/login/verify")
def login_verify(request: Request) -> dict:
    session = require_session(request)
    require_pip(session)
    challenge = session.get("pendingChallenge")
    if not challenge:
        raise HttpError(400, "Start verification again")
    stored = session.get("credentials", [])
    if request.body.get("type") == "devicekey":
        proof = creds.verify_device_key(
            credentials=stored,
            credential_id=request.body.get("credentialId", ""),
            challenge=challenge,
            signature=request.body.get("signature", ""),
        )
    else:
        origin, rp_id = origin_of(request, allowed_origins())
        proof = creds.verify_authentication(
            response=request.body.get("response"), challenge=challenge, origin=origin, rp_id=rp_id, credentials=stored
        )
    if not proof.ok:
        audit.audit(
            session["id"],
            layer="L1",
            action="identity",
            decision="DENY",
            rule="R1",
            detail=f"The magic key did not match ({proof.reason})",
        )
        raise HttpError(401, "Verification failed")
    updated = [
        {**c, "counter": proof.new_counter} if c["id"] == proof.credential_id and proof.new_counter is not None else c
        for c in stored
    ]
    _mark_verified(session, updated, "Pip verified with their own device")
    return response(200, {"verified": True})


@router.route("POST /api/devicekey/register")
def device_key_register(request: Request) -> dict:
    session = require_session(request)
    require_pip(session)
    credential = creds.device_key_from_jwk(request.body.get("jwk"))
    if credential is None:
        raise HttpError(400, "Invalid device key")
    set_meta(session["id"], credentials=[*session.get("credentials", []), credential])
    audit.audit(
        session["id"],
        layer="L1",
        action="identity",
        decision="INFO",
        rule="R1",
        detail="Practice magic key made on this device (now show it to the vault)",
    )
    return response(200, {"credentialId": credential["id"]})
