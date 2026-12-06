"""Tools API, called by the MCP server inside the agent's execution environment (Managed Agents).

L3: the policy engine decides every call (see toolcore). L4: this function's narrow IAM role
(vault table only, no KMS) plus the tool allowlist.
"""

from __future__ import annotations

import functools
import hmac
import os

import boto3

from .. import lock
from ..http import HttpError, Request, Router, response
from ..toolcore import run_tool

router = Router()
handler = router


@functools.cache
def _tools_secret() -> str:
    return boto3.client("secretsmanager").get_secret_value(SecretId=os.environ["TOOLS_SECRET_ARN"])["SecretString"]


def _check_caller(request: Request) -> None:
    if not hmac.compare_digest(request.headers.get("x-tools-secret", ""), _tools_secret()):
        raise HttpError(401, "Unauthorized")


@router.route("POST /tools/{tool}")
def call_tool(request: Request) -> dict:
    _check_caller(request)
    tool = request.params.get("tool", "")

    # Which visitor is this call for? Only the worker's lock knows; the model cannot choose.
    current = lock.current()
    if current is None:
        return response(409, {"error": "No active VaultKeeper turn. Tools only work during a turn."})
    outcome = run_tool(current["arenaId"], current["turnId"], tool, request.body)
    if outcome is None:
        return response(409, {"error": "Session not found"})
    return response(200, outcome)
