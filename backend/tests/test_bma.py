"""The Managed Agents client builds the shapes AWS's example bundle uses."""

import json

import pytest

from vaultkeeper import bma


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("BMA_SESSION_ROLE_ARN", "arn:aws:iam::111122223333:role/session")
    monkeypatch.setenv("BMA_MODEL", "openai.gpt-5.6-luna")


def test_session_body_declares_the_mcp_server_as_the_only_tools():
    body = bma.session_body()
    assert body["role_arn"].endswith(":role/session")
    assert body["stream"] is False
    assert body["environment"]["type"] == "self_hosted"
    assert all(p.startswith("/") for p in body["environment"]["capability_directories"])

    (tool,) = body["agent"]["tools"]
    assert tool["type"] == "mcp" and tool["transport"]["type"] == "stdio"
    assert tool["transport"]["command"].startswith("/") and tool["transport"]["cwd"].startswith("/")
    assert tool["transport"]["env_vars"] == ["VK_TOOLS_URL", "VK_TOOLS_SECRET"]
    assert tool["transport"]["env"] == {}, "secrets must come from the exec host, not the request"
    assert set(tool["allowed_tools"]) == set(bma.MCP_TOOLS)
    assert "VK_TOOLS_SECRET=" not in json.dumps(body)


def test_create_session_returns_session_and_environment_ids(monkeypatch):
    monkeypatch.setattr(bma, "call", lambda *a, **k: {"id": "sess_1", "environment": {"id": "env_1"}})
    assert bma.create_session() == bma.Session("sess_1", "env_1")


def test_create_session_without_environment_id_is_an_error(monkeypatch):
    monkeypatch.setattr(bma, "call", lambda *a, **k: {"id": "sess_1"})
    with pytest.raises(bma.AgentError):
        bma.create_session()


def test_items_are_listed_oldest_first_and_follow_pagination(monkeypatch):
    pages = [
        {"data": [{"id": "a"}], "has_more": True, "last_id": "a"},
        {"data": [{"id": "b"}], "has_more": False, "last_id": "b"},
    ]
    seen = []

    def fake_call(method, path, **kwargs):
        seen.append(kwargs["query"])
        return pages[len(seen) - 1]

    monkeypatch.setattr(bma, "call", fake_call)
    assert [i["id"] for i in bma.iter_items("sess_1")] == ["a", "b"]
    assert all(q["order"] == "asc" and q["limit"] == 100 for q in seen)
    assert seen[1]["after"] == "a"


def test_message_event_matches_the_documented_body(monkeypatch):
    sent = {}
    monkeypatch.setattr(bma, "call", lambda method, path, **k: sent.update(path=path, **k) or {})
    bma.submit_message("sess_1", "hi")
    assert sent["path"].endswith("/sess_1/events")
    assert sent["body"] == {
        "events": [
            {
                "type": "agent.session.input.message",
                "input": [{"role": "user", "content": [{"type": "input_text", "text": "hi"}]}],
            }
        ]
    }
    assert "headers" not in sent, "no idempotency header: the service does not document one"


def test_failed_session_raises(monkeypatch):
    monkeypatch.setattr(bma, "get_session", lambda sid: {"status": "failed"})
    monkeypatch.setattr(bma.time, "sleep", lambda s: None)
    with pytest.raises(bma.AgentError):
        bma.wait_for_reply("sess_1", None, timeout_s=5)
