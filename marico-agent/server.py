"""FastAPI app: call list, call sessions, and the browser voice console.

Run:  python server.py        then open http://localhost:8000
"""
from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agent import logic
from agent.llm import ClaudeAgent, create_agent, llm_status
from agent import state as call_state
from agent.session import CallSession
from agent.store import LANG_CODES, load_store

ROOT = Path(__file__).resolve().parent
app = FastAPI(title="Marico AI Telecalling Agent")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
CALLS: dict = {}


def make_agent(session: CallSession):
    if os.environ.get("MARICO_FAKE_LLM") == "1":  # UI plumbing test only - scripted, not an agent
        from tests.fake_llm import FakeClient
        return ClaudeAgent(session, client=FakeClient())
    return create_agent(session)


def llm_error(e: Exception) -> HTTPException:
    """Map OpenAI-compatible (Gemini/Groq) and Anthropic SDK errors to readable HTTP errors."""
    name = type(e).__name__
    if isinstance(e, RuntimeError):
        return HTTPException(400, str(e))
    if name == "AuthenticationError":
        return HTTPException(401, "LLM API key rejected - check the key (.env locally, Environment Variables on Vercel).")
    if name == "RateLimitError":
        return HTTPException(429, "Free-tier rate limit reached (and no backup provider left). Wait a minute, "
                                  "or add a GROQ_API_KEY as backup.")
    if name == "APIConnectionError":
        return HTTPException(502, "Could not reach the LLM API - check the internet connection.")
    if hasattr(e, "status_code"):
        return HTTPException(502, f"LLM API error {e.status_code}: {getattr(e, 'message', e)}")
    raise e


class StartCall(BaseModel):
    retailer_id: str
    override_dnc: bool = False


class Say(BaseModel):
    text: str
    asr_confidence: float | None = None
    state_token: str | None = None


class Hangup(BaseModel):
    state_token: str | None = None


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/health")
def health():
    if os.environ.get("MARICO_FAKE_LLM") == "1":
        st = {"provider": "fake", "model": "SCRIPTED FAKE (plumbing test)", "credentials": True, "backup": None}
    else:
        st = llm_status()
    return st | {"languages": LANG_CODES}


@app.get("/api/calllist")
def calllist(all: bool = False):
    return logic.call_list(load_store(), include_not_due=all)


@app.get("/api/retailer/{rid}")
def retailer(rid: str):
    s = load_store()
    if rid not in s.retailers.index:
        raise HTTPException(404, "Unknown retailer")
    r = s.retailer(rid)
    return {"profile": {k: (v.item() if hasattr(v, "item") else v) for k, v in r.items()},
            "recommendations": logic.recommendations(s, rid)}


@app.get("/api/scenarios")
def scenarios():
    return load_store().scenarios.fillna("").to_dict(orient="records")


@app.post("/api/calls")
def start_call(body: StartCall):
    s = load_store()
    if body.retailer_id not in s.retailers.index:
        raise HTTPException(404, "Unknown retailer")
    if str(s.prefs.loc[body.retailer_id, "Do_Not_Call_Flag"]).lower() == "yes" and not body.override_dnc:
        raise HTTPException(409, "Retailer is flagged Do-Not-Call. The dialler will not place this call.")
    session = CallSession(s, body.retailer_id)
    try:
        agent = make_agent(session)
        text = agent.start()
    except HTTPException:
        raise
    except Exception as e:
        raise llm_error(e)
    CALLS[session.call_id] = agent
    return {"call_id": session.call_id, "agent_text": text, "state": session.state(), "events": session.events,
            "state_token": call_state.pack(agent)}


def _get(call_id: str, token: str | None = None):
    """In-memory when the same server instance handles the call; otherwise rebuilt from the signed
    token the browser sends back (serverless hosts such as Vercel spread turns across instances)."""
    if call_id in CALLS:
        return CALLS[call_id]
    if token:
        try:
            agent = call_state.unpack(token, load_store())
        except Exception as e:
            raise HTTPException(400, f"Could not restore the call: {e}")
        if agent.session.call_id != call_id:
            raise HTTPException(400, "Call state does not match this call")
        CALLS[call_id] = agent
        return agent
    raise HTTPException(404, "Unknown call (the server restarted) - start a new call")


@app.post("/api/calls/{call_id}/say")
def say(call_id: str, body: Say):
    agent = _get(call_id, body.state_token)
    if agent.session.ended:
        raise HTTPException(409, "Call has ended")
    n = len(agent.session.events)
    try:
        text = agent.reply(body.text, body.asr_confidence)
    except Exception as e:
        raise llm_error(e)
    return {"agent_text": text, "state": agent.session.state(), "events": agent.session.events[n:],
            "state_token": call_state.pack(agent)}


@app.post("/api/calls/{call_id}/hangup")
def hangup(call_id: str, body: Hangup | None = None):
    agent = _get(call_id, body.state_token if body else None)
    log = agent.finish() if not getattr(agent, "_logged", False) else None
    agent._logged = True
    return {"call_log": log, "state": agent.session.state()}


@app.get("/api/calls/{call_id}")
def get_call(call_id: str):
    agent = _get(call_id)
    return {"state": agent.session.state(), "events": agent.session.events, "transcript": agent.transcript,
            "usage": agent.usage}


if __name__ == "__main__":
    import sys
    if "--fake" in sys.argv:  # scripted plumbing-test client, no API key needed
        os.environ["MARICO_FAKE_LLM"] = "1"
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", 8000)))
