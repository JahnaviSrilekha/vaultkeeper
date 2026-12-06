"""KMS signing (handshake function only) and public key lookup (door function only)."""

from __future__ import annotations

import functools
import os

import boto3

from .tokens import public_key_from_der


@functools.cache
def _client():
    return boto3.client("kms")


def sign_digest(digest: bytes) -> bytes:
    res = _client().sign(
        KeyId=os.environ["TOKEN_KEY_ID"], Message=digest, MessageType="DIGEST", SigningAlgorithm="ECDSA_SHA_256"
    )
    return res["Signature"]


@functools.cache
def token_public_key():
    res = _client().get_public_key(KeyId=os.environ["TOKEN_KEY_ID"])
    return public_key_from_der(res["PublicKey"])
