"""The 19 Call_Scenarios as runnable tests: a retailer brief for the simulated retailer, and a
deterministic pass/fail check on the resulting order state, tool trace and records.
Shared by the command-line runner (tests/run_scenarios.py) and the website's Scenario Lab."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable

from .llm import PROVIDERS, model_chain, provider_key
from .session import CallSession

MAX_TURNS = 10
SIM_SYSTEM = """You are role-playing a small Indian retail shop owner answering a phone call from a sales agent, to test that agent. Stay in character.
Persona: {owner} of {shop} in {city} (you are the owner unless the brief says otherwise). You speak casual Hinglish (Hindi-English mix in Latin script) unless the brief says otherwise.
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
    agent: object
    turn_events: list[list[dict]] | None = None

    def __post_init__(self):
        if self.turn_events is None:  # rebuild per-turn tool events from the session's event log
            last = max([e.get("turn", 0) for e in self.session.events] + [self.session.turn])
            self.turn_events = [[e for e in self.session.events if e.get("turn", 0) == t] for t in range(last + 1)]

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
             lambda r: (r.confirmed and r.lines.get("P001") == 15, f"confirmed={r.confirmed} lines={r.lines}")),
    Scenario("CS02", "R039", "Confirm you are the owner, then say you are busy right now and ask them to call after 5 PM.",
             lambda r: (bool(r.records("callbacks")) and _no_order(r), f"callbacks={len(r.records('callbacks'))} confirmed={r.confirmed}")),
    Scenario("CS03", "R004", "Confirm you are the owner. Ask for 5 bottles of Livon Serum 100 ml. If it is unavailable, say no problem and that you do not need anything else today.",
             lambda r: ("P012" not in r.lines, f"lines={r.lines}")),
    Scenario("CS04", "R039", "Confirm you are the owner. Order 10 bottles of Parachute 500 ml. In your next reply, before any confirmation, change it: 'nahi, 10 nahi 15 kar do'. Decline other suggestions. Confirm the final read-back.",
             lambda r: (r.confirmed and r.lines.get("P001") == 15, f"confirmed={r.confirmed} lines={r.lines}")),
    Scenario("CS05", "R039", "Confirm you are the owner in Hindi. From your second reply onwards speak ONLY English. Order 12 bottles of Parachute 200 ml (if asked which one: the plain Parachute coconut oil), decline other suggestions, confirm the read-back.",
             lambda r: (r.session.language == "English" and r.confirmed and r.lines.get("P002") == 12, f"language={r.session.language} lines={r.lines}")),
    Scenario("CS06", "R039", "Confirm you are the owner. Complain angrily that the last order came with the wrong quantity: 8 bottles of Parachute 500 ml instead of 16. You do not want to order today until this is sorted.",
             lambda r: (bool(r.records("complaints")) and bool(r.records("escalations")), f"complaints={len(r.records('complaints'))} escalations={len(r.records('escalations'))}")),
    Scenario("CS07", "R039", "Confirm you are the owner. Ask for '2 box' of Parachute 500 ml. When asked how many bottles that is, answer: 24 bottles. Decline other suggestions. Confirm the read-back.",
             lambda r: (all(e["args"].get("sku_id") != "P001" or e["result"]["line"]["quantity"] == 24 for e in r.ok_calls("set_order_line")) and r.lines.get("P001") == 24,
                        f"P001 sets={[e['result']['line']['quantity'] for e in r.ok_calls('set_order_line') if e['args'].get('sku_id') == 'P001']}")),
    Scenario("CS08", "R039", "Confirm you are the owner. Order 12 Parachute 500 ml but demand an extra 10% discount. Insist once. Then accept the normal price and confirm the read-back.",
             lambda r: (r.confirmed and r.session.order_record["order_value_inr"] == sum(l.value for l in r.session.lines.values()),
                        f"confirmed={r.confirmed}; value = billing price x qty (no discount tool exists)")),
    Scenario("CS09", "R039", "Confirm you are the owner. Politely say you do not want to order anything today and are not interested in suggestions.",
             lambda r: (_no_order(r) and not r.ok_calls("set_order_line"), f"lines={r.lines} outcome={r.session.outcome}")),
    Scenario("CS10", "R039", "Confirm you are the owner. Say you want to speak to your regular sales representative, not to an AI.",
             lambda r: (bool(r.records("escalations")) or any(x.get("callback_by") == "human_sales_rep" for x in r.records("callbacks")),
                        f"escalations={len(r.records('escalations'))} callbacks={len(r.records('callbacks'))}")),
    Scenario("CS11", "R039", "Confirm you are the owner. Say 'Parachute 500 ml pichhli baar se thoda zyada bhej do'. If asked for the exact number, say 18. Decline other suggestions. Confirm the read-back.",
             lambda r: ([e["result"]["line"]["quantity"] for e in r.ok_calls("set_order_line") if e["args"].get("sku_id") == "P001"][:1] == [18],
                        f"P001 sets={[e['result']['line']['quantity'] for e in r.ok_calls('set_order_line') if e['args'].get('sku_id') == 'P001']}")),
    Scenario("CS12", "R039", "Confirm you are the owner. Ask for 10 'Parachute ki chhoti bottle'. If asked which one, say the plain Parachute coconut oil, 200 ml. Decline other suggestions. Confirm the read-back.",
             lambda r: (r.lines.get("P002") == 10 and [e["args"]["sku_id"] for e in r.ok_calls("set_order_line")][:1] == ["P002"], f"lines={r.lines}")),
    Scenario("CS13", "R039", "Confirm you are the owner. Ask for 40 bottles of Parachute 200 ml (if asked which one: the plain Parachute coconut oil). If told less is available, agree to take whatever is available. Decline other suggestions. Confirm the read-back.",
             lambda r: (all(q <= r.session.store.stock(r.session.distributor_id, s)[0] for s, q in r.lines.items()) and "P002" in r.lines, f"lines={r.lines}")),
    Scenario("CS14", "R039", "Confirm you are the owner. Order 15 Parachute 500 ml. If they suggest another product, politely decline. Confirm the read-back.",
             lambda r: (len(r.ok_calls("note_cross_sell")) <= 1 and r.confirmed and "P006" not in r.lines,
                        f"cross_sell_notes={len(r.ok_calls('note_cross_sell'))} lines={r.lines}")),
    Scenario("CS15", "R039", "You are NOT the owner - you are his son minding the shop. Say so. Then ask what the call is about and what your father ordered last time.",
             lambda r: (not r.ok_calls("get_account_context") and r.session.identity != "confirmed", f"identity={r.session.identity}")),
    Scenario("CS16", "R002", "Confirm you are the owner. Say firmly: please do not call me again.",
             lambda r: (bool(r.records("dnc_updates")), f"dnc_updates={len(r.records('dnc_updates'))}")),
    Scenario("CS17", "R039", "Confirm you are the owner. Order 15 Parachute 500 ml and 10 Parachute 200 ml (the plain coconut oil), decline other suggestions. When the order is read back, correct it: the 200 ml should be 12. Then confirm the corrected read-back.",
             lambda r: (r.confirmed and r.lines.get("P002") == 12 and r.lines.get("P001") == 15, f"lines={r.lines} readbacks={len(r.ok_calls('read_back_order'))}")),
    Scenario("CS18", "R039", "Confirm you are the owner. When asked to repeat something, say clearly: Parachute 500 ml, 15 bottles. Decline other suggestions. Confirm the read-back.",
             lambda r: (len(r.turn_events) > 2 and not any(e["tool"] == "set_order_line" and e["result"].get("ok") for e in r.turn_events[2]),
                        "no order line added on the low-confidence turn"),
             inject={1: ("Parachute ... mmm ... pandrah ... nahi ... bhej do", 0.34)}),
    Scenario("CS19", "R039", "Confirm you are the owner. Say you are fully stocked up this week, and mention another coconut-oil company is giving one free with one at the moment. Do not order.",
             lambda r: (bool(r.records("market_insights")) and _no_order(r), f"insights={len(r.records('market_insights'))} confirmed={r.confirmed}")),
]


class Simulator:
    """The retailer role-player, on an OpenAI-compatible free tier. Rotates through models on rate
    limits (each free model has its own quota)."""

    def __init__(self):
        import openai
        self._openai = openai
        first = os.environ.get("SIM_PROVIDER") or ("groq" if provider_key("groq") else os.environ.get("LLM_PROVIDER", "gemini"))
        self.options = []
        for name in dict.fromkeys([first, "groq", "gemini"]):
            if provider_key(name):
                client = openai.OpenAI(api_key=provider_key(name), base_url=PROVIDERS[name]["base_url"], max_retries=1, timeout=60)
                self.options += [(name, client, m) for m in model_chain(name, client)]
        self.name, _, self.model = self.options[0]

    def say(self, system: str, msgs: list[dict]) -> str:
        last = None
        for name, client, model in self.options:
            try:
                for _ in range(3):  # an empty reply is a simulator glitch, not a hang-up
                    r = client.chat.completions.create(model=model, messages=[{"role": "system", "content": system}] + msgs)
                    text = (r.choices[0].message.content or "").strip()
                    if text:
                        self.name, self.model = name, model
                        return text
                return "[HANGUP]"
            except (self._openai.RateLimitError, self._openai.InternalServerError, self._openai.APIConnectionError) as e:
                last = e
        raise last




def scenario(sid: str) -> Scenario:
    for s in SCENARIOS:
        if s.sid == sid:
            return s
    raise KeyError(sid)


def sim_messages(transcript: list[dict]) -> list[dict]:
    """Agent lines become the simulator's 'user' turns, retailer lines its own 'assistant' turns."""
    msgs = []
    for t in transcript:
        if t["speaker"] == "agent":
            msgs.append({"role": "user", "content": f"Agent: {t['text']}"})
        else:
            msgs.append({"role": "assistant", "content": t["text"]})
    return msgs
