"""L2: Amazon Bedrock Managed Agents (preview) client: SigV4-signed REST calls to bedrock-mantle.

Shapes follow AWS's example bundle (``samples/bma-examples.zip``, self-hosted workflow):

* ``POST /openai/v1/agents/sessions`` with ``role_arn``, ``agent`` (model, instructions, MCP tools)
  and ``environment``; the response carries ``id`` and ``environment.id``. The environment is
  **per session**: a Codex exec-server must attach to that environment ID before turns can run.
* ``POST .../events`` with ``agent.session.input.message``; ``GET .../sessions/{id}`` has ``status``
  (``idle``, ``in_progress``, ``failed``, ...); ``GET .../items?limit=100&order=asc`` pages with
  ``data`` / ``has_more`` / ``last_id``.
* Requests also carry ``x-amzn-account-id``.

Still a preview API: the assistant item shape that ``extract_reply`` reads is not documented.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlencode

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

AGENT_DIR = Path(__file__).resolve().parent.parent / "agent"
SESSIONS = "/openai/v1/agents/sessions"


class AgentError(Exception):
    """The agent runtime failed or returned something unexpected."""


def _region() -> str:
    return os.environ.get("BMA_REGION", "us-east-1")


def _endpoint() -> str:
    return os.environ.get("BMA_ENDPOINT") or f"https://bedrock-mantle.{_region()}.api.aws"


def call(
    method: str,
    path: str,
    *,
    body: dict | None = None,
    query: dict | None = None,
    headers: dict | None = None,
    timeout: int = 30,
) -> dict:
    query = {k: v for k, v in (query or {}).items() if v is not None}
    url = _endpoint() + path + (f"?{urlencode(query)}" if query else "")
    data = json.dumps(body).encode() if body is not None else None
    request_headers = {"content-type": "application/json", "accept": "application/json", **(headers or {})}
    if account_id := os.environ.get("BMA_ACCOUNT_ID"):
        request_headers["x-amzn-account-id"] = account_id
    request = AWSRequest(method=method, url=url, data=data, headers=request_headers)
    SigV4Auth(boto3.Session().get_credentials(), "bedrock-mantle", _region()).add_auth(request)
    prepared = urllib.request.Request(url, data=data, method=method, headers=dict(request.headers))
    try:
        with urllib.request.urlopen(prepared, timeout=timeout) as res:
            text = res.read().decode()
    except urllib.error.HTTPError as exc:
        raise AgentError(f"BMA {method} {path} -> {exc.code}: {exc.read().decode()[:600]}") from exc
    return json.loads(text) if text else {}


WORKSPACE_DIR = "/home/agent/workspace"  # inside the exec-env container, see exec-env/Dockerfile
SKILLS_DIR = "/home/agent/.codex/skills"
MCP_COMMAND = "/usr/local/bin/python3"
MCP_SERVER = "/opt/vaultkeeper/mcp_server/server.py"
MCP_TOOLS = (
    "vault_whoami",
    "vault_get_box_status",
    "vault_list_appointments",
    "vault_create_appointment",
    "vault_request_access",
    "vault_escalate",
)


class Session(NamedTuple):
    id: str
    environment_id: str


def session_body() -> dict:
    """The create-session request: the model, our L2 rules, and the STDIO MCP server (the only tools).

    The MCP server runs on the exec-server host. ``env_vars`` names variables copied from that host's
    environment, so the tools secret never travels through this request.
    """
    return {
        "role_arn": os.environ["BMA_SESSION_ROLE_ARN"],
        "agent": {
            "model": os.environ.get("BMA_MODEL", "openai.gpt-5.6-luna"),
            "instructions": (AGENT_DIR / "instructions.md").read_text(),
            "tools": [
                {
                    "type": "mcp",
                    "server_label": "vaultkeeper",
                    "transport": {
                        "type": "stdio",
                        "command": MCP_COMMAND,
                        "args": [MCP_SERVER],
                        "cwd": WORKSPACE_DIR,
                        "env": {},
                        "env_vars": ["VK_TOOLS_URL", "VK_TOOLS_SECRET"],
                    },
                    "allowed_tools": list(MCP_TOOLS),
                }
            ],
        },
        "environment": {
            "type": "self_hosted",
            "workspace_directory": WORKSPACE_DIR,
            "capability_directories": [SKILLS_DIR],
        },
        "stream": False,
    }


def create_session() -> Session:
    res = call("POST", SESSIONS, body=session_body())
    session_id = res.get("id")
    environment_id = (res.get("environment") or {}).get("id")
    if not session_id or not environment_id:
        raise AgentError(f"Create session returned no session or environment id: {json.dumps(res)[:300]}")
    return Session(session_id, environment_id)


def delete_session(session_id: str) -> None:
    call("DELETE", f"{SESSIONS}/{session_id}")


def get_session(session_id: str) -> dict:
    return call("GET", f"{SESSIONS}/{session_id}")


def submit_message(session_id: str, text: str) -> dict:
    """Send one user message. The service documents no idempotency key: never resubmit blindly."""
    return call(
        "POST",
        f"{SESSIONS}/{session_id}/events",
        body={
            "events": [
                {
                    "type": "agent.session.input.message",
                    "input": [{"role": "user", "content": [{"type": "input_text", "text": text}]}],
                }
            ],
        },
    )


def iter_items(session_id: str, after: str | None = None) -> Iterator[dict]:
    """Yield durable items after ``after``, following pagination."""
    cursor = after
    for _ in range(20):
        page = call("GET", f"{SESSIONS}/{session_id}/items", query={"after": cursor, "limit": 100, "order": "asc"})
        data = page.get("data") or page.get("items") or []
        yield from data
        cursor = page.get("last_id") or (data[-1].get("id") if data else cursor)
        if not page.get("has_more") or not data:
            return


def last_item_id(session_id: str) -> str | None:
    last = None
    for item in iter_items(session_id):
        last = item.get("id", last)
    return last


def extract_reply(items: list[dict]) -> str:
    """Return the final assistant text among ``items``."""
    reply = ""
    for item in items:
        message = item.get("message") or {}
        role = item.get("role") or message.get("role")
        if role != "assistant" and item.get("type") != "agent_message":
            continue
        parts = item.get("content") or message.get("content") or []
        if not isinstance(parts, list):
            parts = [parts]
        text = "".join(p if isinstance(p, str) else p.get("text") or p.get("output_text") or "" for p in parts)
        if text.strip():
            reply = text.strip()
    return reply


TERMINAL_FAILURES = ("failed", "error", "cancelled", "closed")


def _state(session: dict) -> str | None:
    return session.get("status")


def wait_for_reply(session_id: str, after: str | None, *, timeout_s: int = 120, poll_s: float = 1.5) -> str:
    """Poll until the session is idle and a new assistant message exists."""
    deadline = time.monotonic() + timeout_s
    seen_busy = False
    while time.monotonic() < deadline:
        time.sleep(poll_s)
        state = _state(get_session(session_id))
        if state in TERMINAL_FAILURES:
            raise AgentError(f"Agent session {state}")
        if state and state != "idle":
            seen_busy = True
            continue
        items = list(iter_items(session_id, after))
        reply = extract_reply(items)
        if reply and (seen_busy or items):
            return reply
    raise AgentError("Timed out waiting for the agent")
