"""HTTP plumbing for API Gateway HTTP API (payload v2) handlers.

Routes are registered with a decorator, the "proxy decorator" pattern from
Expert Python Programming: handlers declare their route next to their code.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

from . import db

logger = logging.getLogger("vaultkeeper")
logger.setLevel(logging.INFO)

SESSION_ID_PATTERN = re.compile(r"^[0-9a-f-]{36}$")


class HttpError(Exception):
    """An error with an HTTP status and a message safe to show the user."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class Request:
    method: str
    path: str
    route_key: str
    headers: dict[str, str]
    params: dict[str, str] = field(default_factory=dict)
    body: dict[str, Any] = field(default_factory=dict)


def _default(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    raise TypeError(f"Not JSON serializable: {type(value).__name__}")


def to_json(value: Any) -> str:
    return json.dumps(value, default=_default)


def response(status: int, body: Any) -> dict:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": to_json(body),
    }


def parse_event(event: dict) -> Request:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded") and raw:
        raw = base64.b64decode(raw).decode("utf-8")
    if len(raw) > 20_000:
        raise HttpError(413, "Request too large")
    try:
        body = json.loads(raw) if raw else {}
    except json.JSONDecodeError as exc:
        raise HttpError(400, "Invalid JSON") from exc
    if not isinstance(body, dict):
        raise HttpError(400, "Expected a JSON object")
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    return Request(
        method=method,
        path=path,
        route_key=event.get("routeKey") or f"{method} {path}",
        headers={k.lower(): v for k, v in (event.get("headers") or {}).items()},
        params=event.get("pathParameters") or {},
        body=body,
    )


class Router:
    """Collects ``@router.route("POST /api/x")`` handlers and dispatches events to them."""

    def __init__(self) -> None:
        self._routes: dict[str, Callable[[Request], dict]] = {}

    def route(self, route_key: str):
        def register(func):
            self._routes[route_key] = func
            return func

        return register

    def include(self, other: Router) -> None:
        """Merge another router's routes into this one."""
        self._routes.update(other._routes)

    def __call__(self, event: dict, context=None) -> dict:
        try:
            request = parse_event(event)
            handler = self._routes.get(request.route_key) or self._routes.get(f"{request.method} {request.path}")
            if handler is None:
                raise HttpError(404, "Not found")
            return handler(request)
        except HttpError as exc:
            return response(exc.status, {"error": exc.message})
        except Exception:  # noqa: BLE001 - last line of defence, logged with traceback
            logger.exception("Unhandled error")
            return response(500, {"error": "Something went wrong. Try again."})


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def new_secret() -> str:
    return secrets.token_urlsafe(24)


def require_session(request: Request) -> dict:
    """Authenticate ``x-arena-session: <id>.<secret>``. Only the secret's hash is stored."""
    session_id, _, secret = request.headers.get("x-arena-session", "").partition(".")
    if not SESSION_ID_PATTERN.match(session_id) or not secret:
        raise HttpError(401, "Start a session first")
    session = db.get(db.session_pk(session_id), "META")
    if session is None:
        raise HttpError(401, "Your session expired. Start a new one.")
    if not hmac.compare_digest(session["secretHash"], sha256_hex(secret)):
        raise HttpError(401, "Invalid session")
    session["id"] = session_id
    return session


def now_ms() -> int:
    return int(time.time() * 1000)


def verified_now(session: dict) -> bool:
    return bool(session.get("verified")) and int(session.get("verifiedUntil", 0)) > now_ms()


def origin_of(request: Request, allowed_origins: str = "") -> tuple[str, str]:
    """Return ``(origin, rp_id)`` for WebAuthn.

    CloudFront domains are on the public suffix list, so the full host is the RP ID.
    Set ``ALLOWED_ORIGINS`` once you know your domain.
    """
    origin = request.headers.get("origin", "")
    allowed = [o.strip() for o in allowed_origins.split(",") if o.strip()]
    if allowed and origin not in allowed:
        raise HttpError(403, "Origin not allowed")
    if not re.match(r"^https://[a-z0-9.-]+$", origin, re.I) and not re.match(r"^http://localhost(:\d+)?$", origin):
        raise HttpError(403, "A secure (https) origin is required for passkeys")
    return origin, urlparse(origin).hostname
