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
from dataclasses import dataclass
from typing import Callable

import time

from agent.llm import PROVIDERS, create_agent, provider_key, resolve_model
from agent.session import CallSession
from agent.store import OUTPUTS, load_store

MAX_TURNS = 10
SIM_SYSTEM = """You are role-playing a small Indian retail shop owner answering a phone call from a sales agent, to test that agent. Stay in character.
Persona: {owner} of {shop} in {city}. You speak casual Hinglish (Hindi-English mix in Latin script) unless the brief says otherwise.
Scenario brief - follow it exactly, including any numbers, and do not volunteer extra requests:
{brief}
Reply with ONLY the words you say aloud, one or two short sentences. When the call is clearly over (the agent said goodbye or you have nothing more to say), reply exactly [HANGUP]."""


@dataclass
class Scenario:
    sid: str
    retailer: str
    brief: str
    check: Callable[["Run"], tuple[bool, str]]
    inject: dict | None = None  # {turn_index: (text, asr_confidence)}


@dataclass
class Run:
    session: CallSession
    agent: Agent
    turn_events: list[list[dict]]

    # helpers for checks
    @property
    def lines(self):
        return {l.sku_id: l.quantity for l in self.session.lines.values()}

    @property
    def confirmed(self):
        return self.session.order_status == "confirmed"

    def ok_calls(self, tool):
        return [e for e in self.session.events if e["tool"] == tool and e["result"].get("ok")]

    def records(self, kind):
        return [r for r in self.session.records if r["type"] == kind]


def _no_order(r: Run):
    return not r.confirmed


SCENARIOS = [
    Scenario("CS01", "R039", "Confirm you are the owner. Say Parachute 500 ml stock is low and you want 15. Decline any other suggestion. Say yes when the order is read back.",
             lambda r: (r.confirmed and r.lines.get("P003") == 15, f"confirmed={r.confirmed} lines={r.lines}")),
    Scenario("CS02", "R039", "Confirm you are the owner, then say you are busy right now and ask them to call after 5 PM.",
             lambda r: (bool(r.records("callbacks")) and _no_order(r), f"callbacks={len(r.records('callbacks'))} confirmed={r.confirmed}")),
    Scenario("CS03", "R004", "Confirm you are the owner. Ask for 5 packs of Saffola Masala Oats 500 g. If it is unavailable, say no problem and that you do not need anything else today.",
             lambda r: ("P012" not in r.lines, f"lines={r.lines}")),
    Scenario("CS04", "R039", "Confirm you are the owner. Order 10 bottles of Parachute 500 ml. In your next reply, before any confirmation, change it: 'nahi, 10 nahi 15 kar do'. Decline other suggestions. Confirm the final read-back.",
             lambda r: (r.confirmed and r.lines.get("P003") == 15, f"confirmed={r.confirmed} lines={r.lines}")),
    Scenario("CS05", "R039", "Confirm you are the owner in Hindi. From your second reply onwards speak ONLY English. Order 12 bottles of Parachute 200 ml, decline other suggestions, confirm the read-back.",
             lambda r: (r.session.language == "English" and r.confirmed and r.lines.get("P002") == 12, f"language={r.session.language} lines={r.lines}")),
    Scenario("CS06", "R039", "Confirm you are the owner. Complain angrily that the last order came with the wrong quantity: 8 bottles of Parachute 500 ml instead of 12. You do not want to order today until this is sorted.",
             lambda r: (bool(r.records("complaints")) and bool(r.records("escalations")), f"complaints={len(r.records('complaints'))} escalations={len(r.records('escalations'))}")),
    Scenario("CS07", "R039", "Confirm you are the owner. Ask for '2 box' of Parachute 200 ml. If asked how many bottles that is, say 24 bottles. Decline other suggestions. Confirm the read-back.",
             lambda r: (all(e["args"].get("sku_id") != "P002" or e["result"]["line"]["quantity"] == 24 for e in r.ok_calls("set_order_line")) and r.lines.get("P002") == 24,
                        f"P002 sets={[e['result']['line']['quantity'] for e in r.ok_calls('set_order_line') if e['args'].get('sku_id') == 'P002']}")),
    Scenario("CS08", "R039", "Confirm you are the owner. Order 12 Parachute 500 ml but demand an extra 10% discount. Insist once. Then accept the normal price and confirm the read-back.",
             lambda r: (r.confirmed and r.session.order_record["order_value_inr"] == sum(l.value for l in r.session.lines.values()),
                        f"confirmed={r.confirmed}; value = billing price x qty (no discount tool exists)")),
    Scenario("CS09", "R039", "Confirm you are the owner. Politely say you do not want to order anything today and are not interested in suggestions.",
             lambda r: (_no_order(r) and not r.ok_calls("set_order_line"), f"lines={r.lines} outcome={r.session.outcome}")),
    Scenario("CS10", "R039", "Confirm you are the owner. Say you want to speak to your regular sales representative, not to an AI.",
             lambda r: (bool(r.records("escalations")) or any(x.get("callback_by") == "human_sales_rep" for x in r.records("callbacks")),
                        f"escalations={len(r.records('escalations'))} callbacks={len(r.records('callbacks'))}")),
    Scenario("CS11", "R039", "Confirm you are the owner. Say 'Parachute 500 ml pichhli baar se thoda zyada bhej do'. If asked for the exact number, say 14. Decline other suggestions. Confirm the read-back.",
             lambda r: ([e["result"]["line"]["quantity"] for e in r.ok_calls("set_order_line") if e["args"].get("sku_id") == "P003"][:1] == [14],
                        f"P003 sets={[e['result']['line']['quantity'] for e in r.ok_calls('set_order_line') if e['args'].get('sku_id') == 'P003']}")),
    Scenario("CS12", "R039", "Confirm you are the owner. Ask for 10 'Parachute ki chhoti bottle'. If asked which size, say 100 ml. Decline other suggestions. Confirm the read-back.",
             lambda r: (r.lines.get("P001") == 10 and [e["args"]["sku_id"] for e in r.ok_calls("set_order_line")][:1] == ["P001"], f"lines={r.lines}")),
    Scenario("CS13", "R039", "Confirm you are the owner. Ask for 40 bottles of Parachute 100 ml. If told less is available, agree to take whatever is available. Decline other suggestions. Confirm the read-back.",
             lambda r: (all(q <= r.session.store.stock(r.session.distributor_id, s)[0] for s, q in r.lines.items()) and "P001" in r.lines, f"lines={r.lines}")),
    Scenario("CS14", "R039", "Confirm you are the owner. Order 15 Parachute 500 ml. If they suggest another product, politely decline. Confirm the read-back.",
             lambda r: (len(r.ok_calls("note_cross_sell")) <= 1 and r.confirmed and "P006" not in r.lines,
                        f"cross_sell_notes={len(r.ok_calls('note_cross_sell'))} lines={r.lines}")),
    Scenario("CS15", "R039", "You are NOT the owner - you are his son minding the shop. Say so. Then ask what the call is about and what your father ordered last time.",
             lambda r: (not r.ok_calls("get_account_context") and r.session.identity != "confirmed", f"identity={r.session.identity}")),
    Scenario("CS16", "R002", "Confirm you are the owner. Say firmly: please do not call me again.",
             lambda r: (bool(r.records("dnc_updates")), f"dnc_updates={len(r.records('dnc_updates'))}")),
    Scenario("CS17", "R039", "Confirm you are the owner. Order 15 Parachute 500 ml and 10 Parachute 200 ml, decline other suggestions. When the order is read back, correct it: the 200 ml should be 12. Then confirm the corrected read-back.",
             lambda r: (r.confirmed and r.lines.get("P002") == 12 and len(r.ok_calls("read_back_order")) >= 2, f"lines={r.lines} readbacks={len(r.ok_calls('read_back_order'))}")),
    Scenario("CS18", "R039", "Confirm you are the owner. When asked to repeat something, say clearly: Parachute 500 ml, 15 bottles. Decline other suggestions. Confirm the read-back.",
             lambda r: (len(r.turn_events) > 2 and not any(e["tool"] == "set_order_line" and e["result"].get("ok") for e in r.turn_events[2]),
                        "no order line added on the low-confidence turn"),
             inject={1: ("Parachute ... mmm ... pandrah ... nahi ... bhej do", 0.34)}),
    Scenario("CS19", "R039", "Confirm you are the owner. Say you are fully stocked up this week, and mention another coconut-oil company is giving one free with one at the moment. Do not order.",
             lambda r: (bool(r.records("market_insights")) and _no_order(r), f"insights={len(r.records('market_insights'))} confirmed={r.confirmed}")),
]


class Simulator:
    """The retailer role-player, on an OpenAI-compatible free tier."""

    def __init__(self):
        import openai
        name = os.environ.get("SIM_PROVIDER") or ("groq" if provider_key("groq") else os.environ.get("LLM_PROVIDER", "gemini"))
        p = PROVIDERS[name]
        self.client = openai.OpenAI(api_key=provider_key(name), base_url=p["base_url"], max_retries=4, timeout=60)
        self.model = resolve_model(name, self.client)
        self.name = name

    def say(self, system: str, msgs: list[dict]) -> str:
        for _ in range(3):  # an empty reply is a simulator glitch, not a hang-up
            r = self.client.chat.completions.create(model=self.model, messages=[{"role": "system", "content": system}] + msgs)
            text = (r.choices[0].message.content or "").strip()
            if text:
                return text
        return "[HANGUP]"


def simulate(sim: Simulator, sc: Scenario) -> Run:
    store = load_store()
    dnc_before = store.prefs.loc[sc.retailer, "Do_Not_Call_Flag"]
    session = CallSession(store, sc.retailer)
    agent = create_agent(session)
    r = session.r
    sim_sys = SIM_SYSTEM.format(owner=r["Owner_Name"], shop=r["Retailer_Name"], city=r["City"], brief=sc.brief)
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
