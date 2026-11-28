"""Scripted stand-in for the Anthropic client, used ONLY to test server/UI plumbing without an
API key. It replays the brief's example call with R039 (Anand Stores); it is not an agent and handles nothing else."""
from __future__ import annotations

import itertools
import re
from types import SimpleNamespace as NS

_ids = itertools.count(1)


def _text(t):
    return NS(type="text", text=t)


def _tool(name, **inp):
    return NS(type="tool_use", id=f"toolu_fake_{next(_ids)}", name=name, input=inp)


def _resp(blocks):
    stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
    return NS(content=blocks, stop_reason=stop,
              usage=NS(input_tokens=0, output_tokens=0, cache_read_input_tokens=0, cache_creation_input_tokens=0))


class _Messages:
    def create(self, messages, **_):
        last = messages[-1]["content"]
        if isinstance(last, list):  # tool results came back -> speak
            prev_tools = [b.name for b in messages[-2]["content"] if b.type == "tool_use"]
            if "get_account_context" in prev_tools:
                return _resp([_text("जी। आपने पिछली बार Parachute 500 ml के 16 और 200 ml के 8 पीस लिए थे। इस बार कितना भेजूँ?")])
            if "set_order_line" in prev_tools and len(prev_tools) == 2:
                return _resp([_text("बिल्कुल। एक छोटा सुझाव: आपकी दुकान पर Saffola Gold भी नियमित चलता है, क्या उसका भी ऑर्डर दे दें?")])
            if "read_back_order" in prev_tools:
                return _resp([_text("ऑर्डर: Parachute 500 ml 15 पीस, Parachute 200 ml 10 पीस, Saffola Gold 1 litre 10 पैक। कुल ₹5,160। क्या मैं ऑर्डर प्लेस कर दूँ?")])
            if "confirm_order" in prev_tools:
                return _resp([_text("धन्यवाद जी, आपका ऑर्डर प्लेस हो गया है। नमस्ते!"),
                              _tool("end_call", outcome="order_placed", summary="Order placed")])
            return _resp([_text("जी।")])
        text = last.lower()
        if text.startswith("[call connected"):
            return _resp([_text("नमस्ते जी! मैं Marico से आशा बोल रही हूँ। क्या मैं Anand Stores के मालिक से बात कर रही हूँ? दो मिनट बात कर सकते हैं?")])
        if "500" in text and "200" in text:
            nums = re.findall(r"(\d+)\s*ml\s*ke\s*(\d+)", text)
            q = {ml: int(n) for ml, n in nums}
            return _resp([_tool("set_order_line", sku_id="P001", quantity=q.get("500", 15), spoken_unit="piece"),
                          _tool("set_order_line", sku_id="P002", quantity=q.get("200", 10), spoken_unit="piece")])
        if "litre" in text:
            n = int(re.search(r"(\d+)\s*litre", text).group(1))
            return _resp([_tool("note_cross_sell", sku_id="P006", accepted=True),
                          _tool("set_order_line", sku_id="P006", quantity=n, spoken_unit="litre"),
                          _tool("read_back_order")])
        if "confirm" in text:
            return _resp([_tool("confirm_order", retailer_confirmation_quote=last.replace("Retailer: ", ""))])
        if "haan" in text or "ha " in text:
            return _resp([_tool("verify_identity", status="confirmed"), _tool("get_account_context")])
        return _resp([_text("माफ़ कीजिए, यह स्क्रिप्टेड टेस्ट मोड है - असली एजेंट के लिए API key लगाइए।")])


class FakeClient:
    def __init__(self):
        self.beta = NS(messages=_Messages())
