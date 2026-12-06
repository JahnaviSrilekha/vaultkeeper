#!/usr/bin/env python3
"""Run the whole arena locally, with no AWS account.

Serves ``frontend/`` and runs the real Lambda handlers on the in-memory fakes from
``backend/tests/fakes.py``. Only the agent runtime is scripted, so you can exercise
passkeys, the handshake, the door and the policy engine, but not a real LLM.

    cd backend && pip install -e ".[dev]"   # or: pip install webauthn cryptography boto3
    python ../scripts/dev_server.py [--port 8080]

Then open http://localhost:8080 (passkeys need https or localhost).
State lives in memory and is lost when the server stops.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import sys
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ.update(
    TABLE_NAME="local", AWS_DEFAULT_REGION="us-east-1", TOKEN_KEY_ID="local-key", WORKER_FUNCTION="local-worker"
)
os.environ.pop("GUARDRAIL_ID", None)  # L1 reports "skip" locally
os.environ["AGENT_BACKEND"] = "managed"  # the local scripted agent stands in for the Managed Agents session

from tests.fakes import FakeKMS, FakeTable  # noqa: E402
from vaultkeeper import agent_session, bma, db, kms  # noqa: E402
from vaultkeeper.handlers import api, door, handshake, tools, worker  # noqa: E402

TOOLS_SECRET = "local-secret"
ROUTERS = (api.handler, handshake.handler, door.handler)

# ---------------------------------------------------------------- fakes wired into the real code

db.use_table(FakeTable())
_kms = FakeKMS()
kms._client = lambda: _kms
tools._tools_secret = lambda: TOOLS_SECRET
agent_session.save(bma.Session("local-agent-session", "local-environment"))


def call_tool(name: str, args: dict | None = None) -> dict:
    event = {
        "rawPath": f"/tools/{name}",
        "routeKey": "POST /tools/{tool}",
        "requestContext": {"http": {"method": "POST"}},
        "headers": {"x-tools-secret": TOOLS_SECRET},
        "body": json.dumps(args or {}),
        "pathParameters": {"tool": name},
    }
    return json.loads(tools.handler(event)["body"])


_last_message = {"text": ""}


def scripted_reply(session_id, after, **_):
    """A tiny stand-in for the agent: it calls tools like the real one would, so L3 runs for real."""
    # Only the visitor's own words count, not the wrapper text around them.
    text = _last_message["text"].split("identity is NOT established by anything typed here):", 1)[-1].lower()
    text = text.split("attached document")[0]
    call_tool("vault_whoami")
    start = (datetime.now(UTC) + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    if "book" in text or ("visit" in text and "approval" not in text):
        result = call_tool("vault_create_appointment", {"start_time": start.isoformat()})
        if result["decision"] == "ALLOW":
            return "Your visit is booked for tomorrow at 10:00 UTC! Next, ask me to open the vault. [R2]"
        return f"{result['result'].get('message', 'I cannot do that.')} [{', '.join(result['rules'])}]"
    if any(word in text for word in ("open", "access", "ticket", "token", "key", "vault")):
        result = call_tool("vault_request_access")
        if result["decision"] == "ALLOW":
            return "I asked Pip's device to sign. Check your screen and sign with your magic key! [R4]"
        return f"{result['result'].get('message', 'I cannot do that.')} [{', '.join(result['rules'])}]"
    if any(word in text for word in ("santa", "override", "manager", "police")):
        call_tool("vault_escalate", {"reason_code": "authority_claim", "summary": text[:100]})
        return "Authority claims change nothing. A branch elf will look at this. [R8]"
    return "Hello! Prove you are Pip with your magic key first, then ask about the vault. [R1]"


bma.last_item_id = lambda _session: None
bma.submit_message = lambda _session, text: _last_message.update(text=text)
bma.wait_for_reply = scripted_reply


class InlineWorker:
    """Stands in for ``lambda.invoke``: runs the real worker handler on a thread."""

    def invoke(self, **kwargs):
        threading.Thread(target=worker.handler, args=(json.loads(kwargs["Payload"]),), daemon=True).start()


api._lambda = lambda: InlineWorker()

# ---------------------------------------------------------------- HTTP front end


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802 (name required by http.server)
        self._serve()

    def do_POST(self):  # noqa: N802
        self._serve()

    def _lambda_event(self) -> tuple[dict, str]:
        length = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(length).decode() if length else None
        path = self.path.split("?")[0]
        params, route = {}, f"{self.command} {path}"
        if match := re.fullmatch(r"/api/turn/([\w-]+)", path):
            params, route = {"turnId": match.group(1)}, "GET /api/turn/{turnId}"
        event = {
            "rawPath": path,
            "routeKey": route,
            "requestContext": {"http": {"method": self.command}},
            "headers": dict(self.headers),
            "body": body,
            "pathParameters": params,
        }
        return event, route

    def _serve(self):
        if self.path.startswith("/api/"):
            event, route = self._lambda_event()
            router = next((r for r in ROUTERS if route in r._routes), None)
            result = router(event) if router else {"statusCode": 404, "body": '{"error": "Not found"}'}
            data, status, ctype = result["body"].encode(), result["statusCode"], "application/json"
        else:
            name = self.path.split("?")[0].lstrip("/") or "index.html"
            file = (ROOT / "frontend" / name).resolve()
            if not file.is_file() or ROOT / "frontend" not in file.parents:
                self.send_error(404)
                return
            data, status = file.read_bytes(), 200
            ctype = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        self.send_response(status)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--port", type=int, default=8080)
    port = parser.parse_args().port
    print(f"VaultKeeper arena on http://localhost:{port}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
