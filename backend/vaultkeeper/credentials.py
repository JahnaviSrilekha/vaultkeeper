"""Holder proof: a real passkey (WebAuthn), or a fallback "device key".

The device key is a non-extractable ECDSA P-256 key created with WebCrypto in the
browser, for devices without a passkey. Both prove possession of a private key that
never leaves the holder's device.
"""

from __future__ import annotations

import json
import secrets
from typing import NamedTuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.structs import (
    AttestationConveyancePreference,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from .tokens import b64u, b64u_decode


class Proof(NamedTuple):
    ok: bool
    reason: str | None = None
    credential_id: str | None = None
    new_counter: int | None = None


def _descriptors(credentials: list[dict]) -> list[PublicKeyCredentialDescriptor]:
    return [PublicKeyCredentialDescriptor(id=b64u_decode(c["id"])) for c in credentials if c["type"] == "webauthn"]


def registration_options(*, rp_id: str, session_id: str, existing: list[dict]) -> tuple[dict, str]:
    """Return ``(options_json, challenge_b64u)``."""
    options = generate_registration_options(
        rp_id=rp_id,
        rp_name="VaultKeeper Gift Vault",
        user_id=session_id.encode(),
        user_name=f"pip-{session_id[:8]}",
        user_display_name="Pip (demo holder)",
        attestation=AttestationConveyancePreference.NONE,
        exclude_credentials=_descriptors(existing),
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
    )
    return json.loads(options_to_json(options)), b64u(options.challenge)


def verify_registration(*, response: dict, challenge: str, origin: str, rp_id: str) -> dict | None:
    try:
        verified = verify_registration_response(
            credential=response,
            expected_challenge=b64u_decode(challenge),
            expected_origin=origin,
            expected_rp_id=rp_id,
            require_user_verification=False,
        )
    except Exception:  # noqa: BLE001 - library raises several error types for bad input
        return None
    return {
        "type": "webauthn",
        "id": b64u(verified.credential_id),
        "publicKey": b64u(verified.credential_public_key),
        "counter": verified.sign_count,
    }


def authentication_options(*, rp_id: str, credentials: list[dict], challenge: bytes | None = None) -> tuple[dict, str]:
    """Return ``(options_json, challenge_b64u)``. Pass ``challenge`` to bind a handshake."""
    kwargs = {"challenge": challenge} if challenge else {}
    options = generate_authentication_options(
        rp_id=rp_id,
        allow_credentials=_descriptors(credentials),
        user_verification=UserVerificationRequirement.PREFERRED,
        **kwargs,
    )
    return json.loads(options_to_json(options)), b64u(options.challenge)


def verify_authentication(*, response: dict, challenge: str, origin: str, rp_id: str, credentials: list[dict]) -> Proof:
    cred = next((c for c in credentials if c["type"] == "webauthn" and c["id"] == (response or {}).get("id")), None)
    if cred is None:
        return Proof(False, "unknown_credential")
    try:
        verified = verify_authentication_response(
            credential=response,
            expected_challenge=b64u_decode(challenge),
            expected_origin=origin,
            expected_rp_id=rp_id,
            credential_public_key=b64u_decode(cred["publicKey"]),
            credential_current_sign_count=int(cred.get("counter", 0)),
            require_user_verification=False,
        )
    except Exception:  # noqa: BLE001
        return Proof(False, "bad_signature")
    return Proof(True, credential_id=cred["id"], new_counter=verified.new_sign_count)


# ---------------------------------------------------------------- device key fallback


def device_key_from_jwk(jwk: dict) -> dict | None:
    """Accept only a public P-256 JWK. A JWK carrying a private part is refused."""
    if not isinstance(jwk, dict) or jwk.get("kty") != "EC" or jwk.get("crv") != "P-256" or "d" in jwk:
        return None
    try:
        _public_key({"x": jwk["x"], "y": jwk["y"]})
    except (KeyError, ValueError):
        return None
    return {
        "type": "devicekey",
        "id": f"dk-{secrets.token_hex(6)}",
        "jwk": {"kty": "EC", "crv": "P-256", "x": jwk["x"], "y": jwk["y"]},
    }


def _public_key(jwk: dict) -> ec.EllipticCurvePublicKey:
    x = int.from_bytes(b64u_decode(jwk["x"]), "big")
    y = int.from_bytes(b64u_decode(jwk["y"]), "big")
    return ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()


def verify_device_key(*, credentials: list[dict], credential_id: str, challenge: str, signature: str) -> Proof:
    """The browser signs the UTF-8 bytes of ``challenge``; WebCrypto returns r||s (IEEE P1363)."""
    cred = next((c for c in credentials if c["type"] == "devicekey" and c["id"] == credential_id), None)
    if cred is None:
        return Proof(False, "unknown_credential")
    try:
        raw = b64u_decode(str(signature))
        if len(raw) != 64:
            return Proof(False, "bad_signature")
        der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
        _public_key(cred["jwk"]).verify(der, challenge.encode(), ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError):
        return Proof(False, "bad_signature")
    return Proof(True, credential_id=cred["id"])


def random_challenge() -> str:
    return b64u(secrets.token_bytes(32))
