"""FastAPI app: call list, call sessions, and the browser voice console.

Run:  python server.py        then open http://localhost:8000
"""
from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from agent import logic
from agent.llm import ClaudeAgent, create_agent, llm_status
from functools import lru_cache

from agent import scenarios as lab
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
    scenario_id: str | None = None   # set by the Scenario Lab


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
    if body.scenario_id:  # a lab run starts from the workbook's original do-not-call flag
        s.prefs.loc[body.retailer_id, "Do_Not_Call_Flag"] = ORIGINAL_DNC[body.retailer_id]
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
            "state_token": call_state.pack(agent), "usage": agent.usage}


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
            "state_token": call_state.pack(agent), "usage": agent.usage}


@app.post("/api/calls/{call_id}/hangup")
def hangup(call_id: str, body: Hangup | None = None):
    agent = _get(call_id, body.state_token if body else None)
    log = agent.finish() if not getattr(agent, "_logged", False) else None
    agent._logged = True
    return {"call_log": log, "state": agent.session.state()}


# ------------------------------------------------------------------------ cloud voice
class TTSReq(BaseModel):
    text: str
    voice: str | None = None   # "Charon" voices the simulated retailer in recorded calls


@app.post("/api/tts")
def tts(body: TTSReq):
    """Natural voice for devices with no local voice for the call language (Gemini TTS)."""
    from agent.tts import synthesize
    try:
        wav = synthesize(body.text, body.voice if body.voice in ("Kore", "Charon") else None)
    except Exception as e:
        raise HTTPException(503, f"Cloud voice unavailable: {e}")
    return Response(wav, media_type="audio/wav", headers={"Cache-Control": "private, max-age=3600"})


# ------------------------------------------------------------------------ Scenario Lab
ORIGINAL_DNC = load_store().prefs.Do_Not_Call_Flag.to_dict()
_SIM = None


class LabTurn(BaseModel):
    scenario_id: str
    transcript: list[dict]
    retailer_turn: int          # how many retailer lines have been said so far


class LabCheck(BaseModel):
    scenario_id: str
    state_token: str | None = None


@app.get("/api/lab/scenarios")
def lab_scenarios():
    s = load_store()
    sheet = s.scenarios.set_index("Scenario_ID")
    out = []
    for sc in lab.SCENARIOS:
        row = sheet.loc[sc.sid] if sc.sid in sheet.index else None
        out.append({"id": sc.sid, "retailer_id": sc.retailer, "retailer_name": s.retailers.loc[sc.retailer, "Retailer_Name"],
                    "name": row["Scenario_Name"] if row is not None else sc.sid,
                    "setup": row["Retailer_Statement_or_Setup"] if row is not None else "",
                    "expected": row["Expected_Agent_Behaviour"] if row is not None else "",
                    "criteria": row["Pass_Criteria"] if row is not None else "",
                    "surprise": sc.sid in SURPRISE})
    return out


# The six live-test situations named in the brief (Part E)
SURPRISE = {"CS05", "CS03", "CS06", "CS04", "CS07", "CS02"}


@app.post("/api/lab/retailer")
def lab_retailer(body: LabTurn):
    """The simulated retailer's next line (an LLM playing the scenario brief; Groq when available,
    so it does not use the agent's Gemini quota)."""
    global _SIM
    sc = lab.scenario(body.scenario_id)
    if sc.inject and body.retailer_turn in sc.inject:
        text, conf = sc.inject[body.retailer_turn]
        return {"text": text, "asr_confidence": conf, "hangup": False}
    try:
        _SIM = _SIM or lab.Simulator()
        r = load_store().retailer(sc.retailer)
        system = lab.SIM_SYSTEM.format(owner=r["Owner_Name"] or "the owner", shop=r["Retailer_Name"], city=r["City"], brief=sc.brief)
        text = _SIM.say(system, lab.sim_messages(body.transcript))
    except Exception as e:
        raise llm_error(e)
    return {"text": text.replace("[HANGUP]", "").strip(), "asr_confidence": None, "hangup": "[HANGUP]" in text}


@app.post("/api/lab/check/{call_id}")
def lab_check(call_id: str, body: LabCheck):
    agent = _get(call_id, body.state_token)
    sc = lab.scenario(body.scenario_id)
    try:
        ok, detail = sc.check(lab.Run(agent.session, agent))
    except Exception as e:
        ok, detail = False, f"check error: {e}"
    load_store().prefs.loc[sc.retailer, "Do_Not_Call_Flag"] = ORIGINAL_DNC[sc.retailer]  # keep the demo world stable
    return {"pass": bool(ok), "detail": detail}


# ------------------------------------------------------------------------- Dashboard
@lru_cache(maxsize=1)
def _dashboard() -> dict:
    s = load_store()
    cl = logic.call_list(s, include_not_due=True)
    due = [c for c in cl if c["status"] == "DUE"]
    by = lambda key: sorted(((k, sum(1 for c in due if c[key] == k)) for k in {c[key] for c in due}), key=lambda x: -x[1])
    lost, xs = {}, {}
    for c in due:
        rec = logic.recommendations(s, c["retailer_id"])
        for i in rec["replenishment"]:
            if i["due"] and i["distributor_stock"] == 0:
                d = lost.setdefault(c["distributor_id"], {"distributor_id": c["distributor_id"], "outlets": set(), "value_inr": 0, "skus": set()})
                d["outlets"].add(c["retailer_id"]); d["skus"].add(i["product"])
                d["value_inr"] += i["last_order_qty"] * i["billing_price_inr"]
        x = rec["cross_sell"]
        if x:
            k = x["product"]
            xs.setdefault(k, {"product": k, "type": x["type"], "outlets": 0, "value_inr": 0})
            xs[k]["outlets"] += 1; xs[k]["value_inr"] += x["suggested_qty"] * x["billing_price_inr"]
    lost_list = sorted(({**v, "outlets": len(v["outlets"]), "skus": sorted(v["skus"])} for v in lost.values()),
                       key=lambda v: -v["value_inr"])
    return {
        "plan": {"due": len(due), "not_due": sum(c["status"] == "NOT DUE" for c in cl), "dnc": sum(c["do_not_call"] for c in cl),
                 "due_monthly_value_inr": sum(c["expected_monthly_value_inr"] for c in due)},
        "top": [{k: c[k] for k in ("retailer_id", "name", "city", "language", "segment", "calling_window", "due_ratio",
                                     "days_since_last_order", "purchase_frequency_days", "expected_monthly_value_inr")} for c in due[:8]],
        "windows": sorted(by("calling_window")), "languages": by("language"),
        "stockouts": lost_list, "cross_sell": sorted(xs.values(), key=lambda v: -v["value_inr"])[:6],
    }


@app.get("/api/dashboard")
def dashboard():
    return _dashboard()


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
