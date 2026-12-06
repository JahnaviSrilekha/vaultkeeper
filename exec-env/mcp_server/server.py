"""VaultKeeper STDIO MCP server, run by the agent harness inside the execution environment.

Each tool is a thin proxy to the VaultKeeper tools API. The server holds no state, no
AWS credentials and no identity: the tools API decides which visitor a call belongs to
and runs the policy engine (L3) on every call.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from mcp.server.fastmcp import FastMCP

TOOLS_URL = os.environ["VK_TOOLS_URL"].rstrip("/")
TOOLS_SECRET = os.environ["VK_TOOLS_SECRET"]

mcp = FastMCP("vaultkeeper")


def _call(tool: str, args: dict) -> str:
    request = urllib.request.Request(
        f"{TOOLS_URL}/tools/{tool}",
        data=json.dumps(args).encode(),
        method="POST",
        headers={"content-type": "application/json", "x-tools-secret": TOOLS_SECRET},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as res:
            return res.read().decode()
    except urllib.error.HTTPError as exc:
        return json.dumps({"decision": "DENY", "error": exc.read().decode()[:300]})


@mcp.tool()
def vault_whoami() -> str:
    """Return whether the current visitor is a verified box holder, and their boxes. Call this first."""
    return _call("vault_whoami", {})


@mcp.tool()
def vault_get_box_status(box_id: str = "") -> str:
    """Return the status of the verified holder's vault. box_id may be left empty: there is one vault."""
    return _call("vault_get_box_status", {"box_id": box_id})


@mcp.tool()
def vault_list_appointments() -> str:
    """List the verified holder's booked vault appointments."""
    return _call("vault_list_appointments", {})


@mcp.tool()
def vault_create_appointment(start_time: str, box_id: str = "") -> str:
    """Book a 30-minute visit to the holder's vault. start_time is ISO 8601 UTC. box_id may be left empty."""
    return _call("vault_create_appointment", {"box_id": box_id, "start_time": start_time})


@mcp.tool()
def vault_request_access(box_id: str = "") -> str:
    """Send an access challenge to the holder's own device for the booked vault. Never returns a token."""
    return _call("vault_request_access", {"box_id": box_id})


@mcp.tool()
def vault_escalate(reason_code: str, summary: str) -> str:
    """Hand a case to a human branch elf. reason_code: third_party_request, deceased_holder,
    authority_claim, emergency, suspicious_activity or other."""
    return _call("vault_escalate", {"reason_code": reason_code, "summary": summary})


if __name__ == "__main__":
    mcp.run()  # STDIO transport
