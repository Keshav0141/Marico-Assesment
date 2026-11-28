"""Offline test of the free-tier (OpenAI-compatible) agent loop, incl. switching to the backup
provider when the primary free quota is exhausted. No network."""
import json
from types import SimpleNamespace as NS

import openai
import pytest

import agent.store as store_mod
from agent.llm import CompatAgent
from agent.session import CallSession
from agent.store import load_store


def _tc(i, name, args, extra=None):
    d = {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
    if extra:
        d["extra_content"] = extra
    return openai.types.chat.ChatCompletionMessageToolCall.model_validate(d)


def test_tool_loop_and_backup_switch(tmp_path, monkeypatch):
    monkeypatch.setattr(store_mod, "OUTPUTS", tmp_path)
    for k, v in {"GEMINI_API_KEY": "x", "GROQ_API_KEY": "y", "GEMINI_MODEL": "m", "GROQ_MODEL": "g"}.items():
        monkeypatch.setenv(k, v)
    script = [
        NS(content="Namaste ji!", tool_calls=None),
        NS(content=None, tool_calls=[_tc(1, "verify_identity", {"status": "confirmed"}, {"google": {"thought_signature": "s"}}),
                                     _tc(2, "get_account_context", {})]),
        NS(content="Pichhli baar 12 liye the.", tool_calls=None),
        "RATE",
        NS(content=None, tool_calls=[_tc(3, "set_order_line", {"sku_id": "P001", "quantity": 15, "spoken_unit": "bottle"})]),
        NS(content="15 add kar diya.", tool_calls=None),
    ]
    seen = []

    class Completions:
        def create(self, **kw):
            seen.append(kw)
            step = script.pop(0)
            if step == "RATE":
                raise openai.RateLimitError("quota", response=NS(status_code=429, headers={}, request=None), body=None)
            if step == "BUSY":
                raise openai.InternalServerError("high demand", response=NS(status_code=503, headers={}, request=None), body=None)
            return NS(choices=[NS(message=step)], usage=NS(prompt_tokens=1, completion_tokens=1))

    monkeypatch.setattr(openai, "OpenAI", lambda **kw: NS(chat=NS(completions=Completions())))
    a = CompatAgent(CallSession(load_store(), "R039"), "gemini", "groq")
    assert a.start() == "Namaste ji!"
    a.reply("haan bataiye")
    assert a.session.identity == "confirmed"
    a.reply("500 ml ke 15")
    assert a.provider == "groq" and a.session.lines["P001"].quantity == 15
    gem = [m for m in seen[2]["messages"] if m.get("tool_calls")][0]
    groq = [m for m in seen[-1]["messages"] if m.get("tool_calls")][0]
    assert "extra_content" in gem["tool_calls"][0]          # Gemini thought signature round-trips
    assert "extra_content" not in groq["tool_calls"][0]     # Groq gets plain OpenAI messages


def test_gemini_gets_placeholder_signature_for_other_models_calls(monkeypatch):
    """Gemini 3 rejects tool calls without a thought signature (HTTP 400) after a model switch."""
    for k, v in {"GEMINI_API_KEY": "x", "GEMINI_MODEL": "m"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(openai, "OpenAI", lambda **kw: NS(chat=NS(completions=None)))
    a = CompatAgent(CallSession(load_store(), "R039"), "gemini", "")
    a.messages = [{"role": "user", "content": "hi"},
                  {"role": "assistant", "content": "", "_by": "groq/g",
                   "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "verify_identity", "arguments": "{}"}}]}]
    tc = a._wire_messages()[-1]["tool_calls"][0]
    assert tc["extra_content"]["google"]["thought_signature"] == "skip_thought_signature_validator"


def test_overloaded_model_moves_to_backup(tmp_path, monkeypatch):
    """A 503 'model is experiencing high demand' must not fail the call: the next model takes the turn."""
    monkeypatch.setattr(store_mod, "OUTPUTS", tmp_path)
    for k, v in {"GEMINI_API_KEY": "x", "GROQ_API_KEY": "y", "GEMINI_MODEL": "m2", "GROQ_MODEL": "g2"}.items():
        monkeypatch.setenv(k, v)
    script = ["BUSY", NS(content="Namaste ji!", tool_calls=None)]

    class Completions:
        def create(self, **kw):
            step = script.pop(0)
            if step == "BUSY":
                raise openai.InternalServerError("high demand", response=NS(status_code=503, headers={}, request=None), body=None)
            return NS(choices=[NS(message=step)], usage=NS(prompt_tokens=1, completion_tokens=1))

    monkeypatch.setattr(openai, "OpenAI", lambda **kw: NS(chat=NS(completions=Completions())))
    a = CompatAgent(CallSession(load_store(), "R039"), "gemini", "groq")
    assert a.start() == "Namaste ji!" and a.provider == "groq"
