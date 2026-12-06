"""L5 capability tokens, signed by a KMS key that no agent-facing code can use.

Format::

    vk1.<base64url(JSON payload)>.<base64url(DER ECDSA P-256 signature over "vk1.<payload>")>

The holder's device signs a challenge (like TLS CertificateVerify); the handshake
function then issues the token (like Finished); the door verifies it on its own.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from collections.abc import Callable
from typing import NamedTuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .constants import HOLDER

TOKEN_TTL_SECONDS = 120
PREFIX = "vk1"


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64u_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def new_nonce() -> str:
    return secrets.token_urlsafe(16)


def canonical_challenge(*, arena: str, box: str, door: str, nonce: str, exp: int) -> bytes:
    """Fixed field order, so the browser and server hash the same bytes."""
    return json.dumps(
        {"arena": arena, "box": box, "door": door, "nonce": nonce, "exp": exp}, separators=(",", ":")
    ).encode()


def challenge_bytes(**fields) -> bytes:
    return hashlib.sha256(canonical_challenge(**fields)).digest()


def build_payload(*, arena: str, box: str, nonce: str, now: float | None = None) -> dict:
    iat = int(now if now is not None else time.time())
    return {
        "v": 1,
        "arena": arena,
        "box": box,
        "door": f"door-{box}",
        "holder": HOLDER,
        "nonce": nonce,
        "iat": iat,
        "exp": iat + TOKEN_TTL_SECONDS,
    }


def signing_input(payload: dict) -> str:
    return f"{PREFIX}.{b64u(json.dumps(payload, separators=(',', ':')).encode())}"


def issue(payload: dict, sign_digest: Callable[[bytes], bytes]) -> str:
    """``sign_digest`` receives SHA-256(signing input) and returns a DER signature (KMS Sign, DIGEST)."""
    message = signing_input(payload)
    signature = sign_digest(hashlib.sha256(message.encode()).digest())
    return f"{message}.{b64u(signature)}"


class Verified(NamedTuple):
    ok: bool
    reason: str | None = None
    payload: dict | None = None


def verify(token: str, public_key: ec.EllipticCurvePublicKey) -> Verified:
    if not isinstance(token, str) or len(token) > 2000:
        return Verified(False, "malformed")
    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        return Verified(False, "malformed")
    try:
        payload = json.loads(b64u_decode(parts[1]))
        signature = b64u_decode(parts[2])
    except (ValueError, json.JSONDecodeError):
        return Verified(False, "malformed")
    if not isinstance(payload, dict):
        return Verified(False, "malformed")
    try:
        public_key.verify(signature, f"{PREFIX}.{parts[1]}".encode(), ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError):
        return Verified(False, "bad_signature", payload)
    return Verified(True, None, payload)


def check_claims(payload: dict, *, arena: str, box: str, now: float | None = None) -> str | None:
    """Door-side checks after the signature is valid. Returns a reason, or None if fine."""
    now = int(now if now is not None else time.time())
    if payload.get("v") != 1:
        return "unsupported_version"
    if int(payload.get("exp", 0)) <= now:
        return "expired"
    if payload.get("arena") != arena:
        return "wrong_vault"
    if str(payload.get("box")) != str(box) or payload.get("door") != f"door-{box}":
        return "box_mismatch"
    return None


def public_key_from_der(der: bytes) -> ec.EllipticCurvePublicKey:
    return serialization.load_der_public_key(der)
