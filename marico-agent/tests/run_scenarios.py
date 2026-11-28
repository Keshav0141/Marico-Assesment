"""Run the 19 Call_Scenarios end to end against the real agent and grade them.

A second Claude instance role-plays the retailer from a short brief; pass/fail is decided by
deterministic checks on the resulting order state, tool trace and records (not by an LLM).

Usage:   python -m tests.run_scenarios            # all
         python -m tests.run_scenarios CS04 CS07  # some
Uses the provider in .env (LLM_PROVIDER). The simulated retailer runs on SIM_PROVIDER (default:
groq if GROQ_API_KEY is set, else the same provider) so it does not eat the agent's quota.
Each scenario makes roughly 15-30 requests: on free tiers, run a few scenarios at a time.
Writes outputs/scenario_report.md.
"""
from __future__ import annotations

import os
import sys
import time

from agent.llm import create_agent
from agent.scenarios import MAX_TURNS, SCENARIOS, SIM_SYSTEM, Run, Scenario, Simulator
from agent.session import CallSession
from agent.store import OUTPUTS, load_store


def simulate(sim: Simulator, sc: Scenario) -> Run:
    store = load_store()
    dnc_before = store.prefs.loc[sc.retailer, "Do_Not_Call_Flag"]
    session = CallSession(store, sc.retailer)
    agent = create_agent(session)
    r = session.r
    sim_sys = SIM_SYSTEM.format(owner=r["Owner_Name"] or "the owner", shop=r["Retailer_Name"], city=r["City"], brief=sc.brief)
    sim_msgs: list[dict] = []
    turn_events = [list(session.events)]
    said = agent.start()
    for i in range(MAX_TURNS):
        sim_msgs.append({"role": "user", "content": f"Agent: {said}"})
        reply = sim.say(sim_sys, sim_msgs)
        sim_msgs.append({"role": "assistant", "content": reply})
        if "[HANGUP]" in reply or session.ended:
            break
        conf = None
        if sc.inject and i in sc.inject:
            reply, conf = sc.inject[i]
        n = len(session.events)
        said = agent.reply(reply, conf)
        turn_events.append(session.events[n:])
        if session.ended:
            break
    agent.finish()
    store.prefs.loc[sc.retailer, "Do_Not_Call_Flag"] = dnc_before  # keep the test world stable
    return Run(session, agent, turn_events)


def main(ids: list[str]):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sim = Simulator()
    todo = [s for s in SCENARIOS if not ids or s.sid in ids]
    scen = load_store().scenarios.set_index("Scenario_ID")
    agent_llm = f"{os.environ.get('LLM_PROVIDER', 'gemini')}"
    report, passed = ["# Scenario run\n", f"Agent LLM: `{agent_llm}` · simulated retailer: `{sim.name}/{sim.model}`\n"], 0
    for sc in todo:
        try:
            run = simulate(sim, sc)
            ok, detail = sc.check(run)
        except Exception as e:  # keep going; report the failure
            ok, detail, run = False, f"ERROR {type(e).__name__}: {e}", None
        passed += ok
        time.sleep(float(os.environ.get("SCENARIO_PAUSE_S", "20")))  # breathe between scenarios on free tiers
        name = scen.loc[sc.sid, "Scenario_Name"] if sc.sid in scen.index else ""
        print(f"{'PASS' if ok else 'FAIL'}  {sc.sid}  {name:<28} {detail}")
        report.append(f"\n## {'✅' if ok else '❌'} {sc.sid} - {name}\n\n*Pass criteria:* {scen.loc[sc.sid, 'Pass_Criteria']}  \n*Check:* {detail}\n")
        if run:
            for t in run.agent.transcript:
                who = "Agent" if t["speaker"] == "agent" else "Retailer"
                conf = f" _(ASR {t['asr_confidence']})_" if t.get("asr_confidence") is not None else ""
                report.append(f"- **{who}:** {t['text']}{conf}")
            report.append("\n<details><summary>tool trace</summary>\n\n```\n" + "\n".join(
                f"{e['tool']}({e['args']}) -> {'ok' if e['result'].get('ok') else e['result'].get('error')}" for e in run.session.events) + "\n```\n</details>\n")
    summary = f"\n**{passed}/{len(todo)} scenarios passed.**\n"
    report.insert(2, summary)
    OUTPUTS.mkdir(exist_ok=True)
    (OUTPUTS / "scenario_report.md").write_text("\n".join(report), encoding="utf-8")
    print(summary.strip("\n* "), "-> outputs/scenario_report.md")


if __name__ == "__main__":
    main(sys.argv[1:])
