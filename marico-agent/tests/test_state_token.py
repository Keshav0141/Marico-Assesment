"""Calls must survive being served by different (serverless) instances: the signed state token
rebuilds the agent, and a tampered token is rejected."""
import json
from types import SimpleNamespace as NS

import openai
import pytest
from fastapi.testclient import TestClient

import agent.store as store_mod


def _tc(i, name, args):
    return openai.types.chat.ChatCompletionMessageToolCall.model_validate(
        {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)},
         "extra_content": {"google": {"thought_signature": f"sig{i}"}}})


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(store_mod, "OUTPUTS", tmp_path)
    for k, v in {"GEMINI_API_KEY": "x", "GEMINI_MODEL": "m", "LLM_PROVIDER": "gemini", "LLM_BACKUP_PROVIDER": ""}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MARICO_FAKE_LLM", raising=False)
    script = [NS(content="Namaste Sharma ji!", tool_calls=None),
              NS(content=None, tool_calls=[_tc(1, "verify_identity", {"status": "confirmed"})]),
              NS(content="Ji, kitna bhejun?", tool_calls=None)]
    seen = []

    class Completions:
        def create(self, **kw):
            seen.append(kw)
            return NS(choices=[NS(message=script.pop(0))], usage=NS(prompt_tokens=1, completion_tokens=1))

    monkeypatch.setattr(openai, "OpenAI", lambda **kw: NS(chat=NS(completions=Completions())))
    import server
    server.CALLS.clear()
    return TestClient(server.app), server, seen


def test_call_survives_new_instance(client):
    c, server, seen = client
    r = c.post("/api/calls", json={"retailer_id": "R039"}).json()
    cid, token = r["call_id"], r["state_token"]
    server.CALLS.clear()                                   # next turn lands on a fresh instance
    r = c.post(f"/api/calls/{cid}/say", json={"text": "haan", "state_token": token}).json()
    assert r["state"]["identity"] == "confirmed" and r["agent_text"] == "Ji, kitna bhejun?"
    sent = [m for m in seen[-1]["messages"] if m.get("tool_calls")][0]
    assert sent["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "sig1"  # survived the token


def test_tampered_token_rejected(client):
    c, server, _ = client
    r = c.post("/api/calls", json={"retailer_id": "R039"}).json()
    server.CALLS.clear()
    body, sig = r["state_token"].rsplit(".", 1)
    bad = body[:-4] + ("AAAA" if not body.endswith("AAAA") else "BBBB") + "." + sig
    assert c.post(f"/api/calls/{r['call_id']}/say", json={"text": "haan", "state_token": bad}).status_code == 400
    assert c.post(f"/api/calls/{r['call_id']}/say", json={"text": "haan"}).status_code == 404
