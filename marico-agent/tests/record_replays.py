"""Record real calls for the website's replay player ("Watch a demo call", and the fallback when the
free AI quota is used up).

Each showcase call is run end to end through the real server code with the real LLM, a simulated
retailer on the other end, and saved turn by turn (agent text, order state and tool events exactly as
the API returned them). Then both sides are voiced with Gemini TTS and saved as small WAV files.

    python -m tests.record_replays            # record calls that are missing, then voice them
    python -m tests.record_replays --only sharma-reorder --force
    python -m tests.record_replays --audio-only

Output: static/replays/<id>.json and static/replays/<id>/NN-agent.wav / NN-retailer.wav
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np

from agent.config import load_env

load_env()

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from agent import scenarios as lab  # noqa: E402
from agent.llm import llm_status  # noqa: E402
from agent.store import load_store  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "static" / "replays"
AGENT_VOICE, RETAILER_VOICE = "Kore", "Charon"
RATE = 16000  # 16 kHz mono is plenty for phone speech and keeps the files small

SHOWCASE = [
    {"id": "stock-and-english", "retailer": "R039",
     "title": "Asks for more than the distributor has, then switches to English",
     "shows": ["Caps the order at live stock", "Switches language mid-call", "Final read-back in English"],
     "brief": "Reply in Hindi: confirm you are the owner and ask for 40 bottles of Parachute 200 ml. If told less is "
              "available, agree to take whatever is available. From your next reply onwards speak ONLY English. "
              "If the agent asks about any other product, say clearly: 'No, nothing else today, only the 200 ml.' "
              "Confirm the read-back.",
     "want": lambda st: st["order"]["status"] == "confirmed" and st["language"] == "English" and len(st["order"]["lines"]) == 1},
    {"id": "regular-reorder", "retailer": "R039",
     "title": "A regular reorder, and the cross-sell",
     "shows": ["Verifies the owner", "Recommends from purchase history", "One relevant cross-sell", "Reads back, then confirms"],
     "brief": "Confirm you are the owner and that you have two minutes. For the first two items the agent asks about, "
              "take the same quantity as last time (say the number). Then say 'bas, itna hi' (that's all). When the agent "
              "suggests one more product, accept it with the quantity they suggest. Say yes when the order is read back. "
              "Stay on the call until the agent has confirmed the order.",
     "want": lambda st: st["order"]["status"] == "confirmed" and len(st["order"]["lines"]) >= 2},
    {"id": "complaint-callback", "retailer": "R039",
     "title": "An unhappy retailer: complaint, then call me later",
     "shows": ["Logs a complaint ticket", "Offers to take an order once, no pressure", "Books a callback time"],
     "brief": "Confirm you are the owner. Complain that the last order came with 8 bottles of Parachute 500 ml "
              "instead of 16. After the agent responds, say you are busy now and ask them to call after 5 PM. Do not order.",
     "want": lambda st: any(r["type"] == "complaints" for r in st["records"]) and any(r["type"] == "callbacks" for r in st["records"])},
]


def record(spec: dict, client: TestClient, sim: lab.Simulator) -> dict:
    r = client.post("/api/calls", json={"retailer_id": spec["retailer"]})
    r.raise_for_status()
    first = r.json()
    token, call_id = first["state_token"], first["call_id"]
    frames = [{"agent": first["agent_text"], "state": first["state"], "events": first["events"]}]
    transcript = [{"speaker": "agent", "text": first["agent_text"]}]
    ret = load_store().retailer(spec["retailer"])
    system = lab.SIM_SYSTEM.format(owner=ret["Owner_Name"] or "the owner", shop=ret["Retailer_Name"], city=ret["City"], brief=spec["brief"])
    for _ in range(lab.MAX_TURNS):
        line = sim.say(system, lab.sim_messages(transcript))
        if "[HANGUP]" in line:
            print("  (retailer hung up)")
            break
        for wait in (0, 30, 60):  # free tiers hiccup (429/502); give them a moment and retry the turn
            time.sleep(wait)
            r = client.post(f"/api/calls/{call_id}/say", json={"text": line, "state_token": token})
            if r.status_code == 200:
                break
            print(f"  ! agent turn failed ({r.status_code}: {r.json().get('detail')}), retrying")
        r.raise_for_status()
        j = r.json()
        token = j["state_token"]
        frames.append({"retailer": line, "agent": j["agent_text"], "state": j["state"], "events": j["events"]})
        transcript += [{"speaker": "retailer", "text": line}, {"speaker": "agent", "text": j["agent_text"]}]
        print(f"  R: {line}\n  A: {j['agent_text']}")
        if j["state"]["ended"]:
            break
    end = client.post(f"/api/calls/{call_id}/hangup", json={"state_token": token}).json()
    st = llm_status()
    return {"id": spec["id"], "title": spec["title"], "shows": spec["shows"], "retailer_id": spec["retailer"],
            "recorded": date.today().isoformat(), "model": f"{st['provider']} · {st['model']}",
            "frames": frames, "final_state": end["state"]}


def _resample(wav: bytes) -> bytes:
    """24 kHz 16-bit PCM WAV from Gemini -> 16 kHz (light low-pass, then linear interpolation)."""
    rate = struct.unpack("<I", wav[24:28])[0]
    pcm = np.frombuffer(wav[44:], dtype="<i2").astype(np.float32)
    if rate != RATE:
        pcm = np.convolve(pcm, np.ones(3) / 3, mode="same")
        x = np.arange(0, len(pcm), rate / RATE)
        pcm = np.interp(x, np.arange(len(pcm)), pcm)
    out = np.clip(pcm, -32768, 32767).astype("<i2").tobytes()
    from agent.tts import _wav
    return _wav(out, RATE)


def voice(rep: dict) -> int:
    from agent.tts import synthesize
    folder = OUT / rep["id"]
    folder.mkdir(parents=True, exist_ok=True)
    missing = 0
    for i, f in enumerate(rep["frames"]):
        for side, v in (("retailer", RETAILER_VOICE), ("agent", AGENT_VOICE)):
            text = f.get(side)
            if not text:
                continue
            path = folder / f"{i:02d}-{side}.wav"
            if not path.exists():
                for wait in (0, 40, 70):  # TTS free tier is a few requests per minute
                    time.sleep(wait)
                    try:
                        path.write_bytes(_resample(synthesize(text, v)))
                        break
                    except Exception as e:
                        err = e
                else:  # still no quota: the player voices this line live instead
                    print(f"  ! no audio for frame {i} {side}: {err}")
                    missing += 1
                    continue
                time.sleep(6)
            f[side + "_audio"] = f"/static/replays/{rep['id']}/{path.name}"
    return missing


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--audio-only", action="store_true")
    ap.add_argument("--index-only", action="store_true", help="only rebuild index.json")
    ap.add_argument("--tries", type=int, default=2)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    client, sim = TestClient(server.app), None
    index = []
    for spec in SHOWCASE:
        path = OUT / f"{spec['id']}.json"
        selected = not a.only or a.only == spec["id"]
        if selected and not a.audio_only and not a.index_only and (a.force or not path.exists()):
            sim = sim or lab.Simulator()
            for attempt in range(1, a.tries + 1):
                print(f"[{spec['id']}] recording, attempt {attempt}")
                rep = record(spec, client, sim)
                if spec["want"](rep["final_state"]):
                    break
                print(f"[{spec['id']}] did not show what it should, retrying")
            else:
                print(f"[{spec['id']}] kept the last attempt; check it by hand")
            path.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        if not path.exists():
            continue
        rep = json.loads(path.read_text(encoding="utf-8"))
        rep["title"], rep["shows"] = spec["title"], spec["shows"]   # labels follow the script, not the old file
        if selected and not a.index_only:
            print(f"[{spec['id']}] voicing")
            missing = voice(rep)
            print(f"[{spec['id']}] {'all audio saved' if not missing else f'{missing} clips without audio'}")
        path.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        index.append({"id": rep["id"], "title": rep["title"], "shows": rep["shows"], "retailer_id": rep["retailer_id"],
                      "recorded": rep["recorded"], "model": rep["model"], "turns": len(rep["frames"]),
                      "unvoiced": sum(1 for f in rep["frames"] for k in ("agent", "retailer") if f.get(k) and not f.get(k + "_audio"))})
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"index: {len(index)} replays")
    return 0


if __name__ == "__main__":
    sys.exit(main())
