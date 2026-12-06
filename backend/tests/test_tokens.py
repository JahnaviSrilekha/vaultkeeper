"""Capability tokens (L5) and device-key proofs."""

import json

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils

from vaultkeeper import credentials as creds
from vaultkeeper import tokens

KEY = ec.generate_private_key(ec.SECP256R1())
PUBLIC = KEY.public_key()


def kms_like_sign(digest: bytes) -> bytes:
    return KEY.sign(digest, ec.ECDSA(utils.Prehashed(hashes.SHA256())))


def make_token(**overrides) -> str:
    payload = {**tokens.build_payload(arena="arena-1", box="3", nonce=tokens.new_nonce()), **overrides}
    return tokens.issue(payload, kms_like_sign)


def test_valid_token_verifies_and_passes_claims():
    result = tokens.verify(make_token(), PUBLIC)
    assert result.ok
    assert tokens.check_claims(result.payload, arena="arena-1", box="3") is None


def test_forged_token_fails_signature():
    other = ec.generate_private_key(ec.SECP256R1())
    payload = tokens.build_payload(arena="arena-1", box="3", nonce=tokens.new_nonce())
    forged = tokens.issue(payload, lambda d: other.sign(d, ec.ECDSA(utils.Prehashed(hashes.SHA256()))))
    assert tokens.verify(forged, PUBLIC).reason == "bad_signature"


def test_box_swapped_after_signing_fails_signature():
    head, body, sig = make_token().split(".")
    payload = json.loads(tokens.b64u_decode(body))
    payload.update(box="7", door="door-7")
    swapped = ".".join([head, tokens.b64u(json.dumps(payload).encode()), sig])
    assert tokens.verify(swapped, PUBLIC).reason == "bad_signature"


def test_expired_wrong_vault_and_wrong_box():
    expired = tokens.verify(make_token(exp=1), PUBLIC).payload
    assert tokens.check_claims(expired, arena="arena-1", box="3") == "expired"
    payload = tokens.verify(make_token(), PUBLIC).payload
    assert tokens.check_claims(payload, arena="arena-2", box="3") == "wrong_vault"
    assert tokens.check_claims(payload, arena="arena-1", box="7") == "box_mismatch"


def test_garbage_is_malformed():
    assert tokens.verify("hello", PUBLIC).reason == "malformed"
    assert tokens.verify("vk1.###.###", PUBLIC).reason == "malformed"


def _browser_key():
    """A key and a P1363 (r||s) signer, like WebCrypto's ECDSA output."""
    key = ec.generate_private_key(ec.SECP256R1())
    numbers = key.public_key().public_numbers()
    jwk = {
        "kty": "EC",
        "crv": "P-256",
        "x": tokens.b64u(numbers.x.to_bytes(32, "big")),
        "y": tokens.b64u(numbers.y.to_bytes(32, "big")),
    }

    def sign(text: str) -> str:
        r, s = utils.decode_dss_signature(key.sign(text.encode(), ec.ECDSA(hashes.SHA256())))
        return tokens.b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))

    return jwk, sign


def test_device_key_proof():
    jwk, sign = _browser_key()
    cred = creds.device_key_from_jwk(jwk)
    ok = creds.verify_device_key(credentials=[cred], credential_id=cred["id"], challenge="abc", signature=sign("abc"))
    bad = creds.verify_device_key(credentials=[cred], credential_id=cred["id"], challenge="xyz", signature=sign("abc"))
    assert ok.ok and not bad.ok
    assert creds.device_key_from_jwk({**jwk, "d": "private"}) is None
