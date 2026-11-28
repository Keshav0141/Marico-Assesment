"""Call session: order state machine + the tools the LLM can call.

Every hard business rule lives here in code, not in the prompt, so the model cannot talk
its way around it:
  * no account data before identity is confirmed            (CS15)
  * no quantity above distributor stock, no out-of-stock SKU   (CS03, CS13)
  * no guessed box/case conversion                             (CS07)
  * unusually large quantities need an explicit re-check       (CS18-style mishearing)
  * confirmation only after a read-back of the *current* order (CS04, CS17)
  * there is no discount tool at all                           (CS08)
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from . import logic
from .store import LANG_CODES, REF_DATE, Store, append_record

PIECE_WORDS = {"piece", "pieces", "bottle", "bottles", "pouch", "pouches", "pack", "packs", "packet", "sachet", "tube",
               "can", "jar", "unit", "units", "nos", "pcs", "pc",
               # common Indian-language words the model may pass through unchanged
               "पीस", "बोतल", "बॉटल", "पाउच", "पैकेट", "पैक", "नग", "bottal", "botal", "nag",
               "பாட்டில்", "பீஸ்", "பாக்கெட்", "బాటిల్", "ప్యాకెట్", "ಬಾಟಲ್", "ಪ್ಯಾಕೆಟ್", "বোতল", "প্যাকেট",
               "બોટલ", "પેકેટ", "ബോട്ടിൽ", "ପ୍ୟାକେଟ"}
UNIT_ALIASES = {"darjan": "dozen", "दर्जन": "dozen", "box_or_case": "box", "dabba": "box", "डब्बा": "box", "डिब्बा": "box",
                "पेटी": "box", "बॉक्स": "box", "कार्टन": "box", "பெட்டி": "box", "లీటర్": "litre", "लीटर": "litre",
                "லிட்டர்": "litre", "किलो": "kg"}


# Pack sizes said with a unit: "500 ml", "1 litre", "2kg", "500 एमएल". Volume vs weight is all the size check needs.
_SIZE = re.compile(r"\d+(?:\.\d+)?\s*(ml|millilitres?|ltrs?|litres?|liters?|l|gms?|grams?|g|kgs?|kilos?|"
                   r"एमएल|मिलीलीटर|मिली|लीटर|ग्राम|किलो)(?![a-z])")
_VOLUME = {"ml", "millilitre", "millilitres", "ltr", "ltrs", "litre", "litres", "liter", "liters", "l", "एमएल", "मिलीलीटर", "मिली", "लीटर"}


def size_kinds(text: str) -> set[str]:
    return {"volume" if u in _VOLUME else "weight" for u in _SIZE.findall((text or "").lower())}


@dataclass
class OrderLine:
    sku_id: str
    product: str
    pack_size: str
    selling_unit: str
    quantity: int
    unit_price_inr: int

    @property
    def value(self) -> int:
        return self.quantity * self.unit_price_inr


@dataclass
class CallSession:
    store: Store
    retailer_id: str
    call_id: str = field(default_factory=lambda: "CALL-" + uuid.uuid4().hex[:8].upper())
    started_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    identity: str = "unverified"            # unverified | confirmed | wrong_person
    language: str = ""
    lines: dict[str, OrderLine] = field(default_factory=dict)
    order_version: int = 0
    readback_version: int | None = None
    readback_turn: int = -1                 # retailer turn in which the order was last read back
    order_status: str = "open"              # open | confirmed
    order_record: dict | None = None
    cross_sell_offered: bool = False
    records: list[dict] = field(default_factory=list)   # callbacks, complaints, escalations ...
    events: list[dict] = field(default_factory=list)    # tool trace for the UI
    outcome: str | None = None
    ended: bool = False
    turn: int = 0                           # retailer turn number (0 = opening)
    not_owner_said: str | None = None       # this turn's words saying the speaker is not the owner (set by the agent loop)
    retailer_text: str = ""                 # this turn's retailer words (set by the agent loop), for the size check

    def __post_init__(self):
        self.r = self.store.retailer(self.retailer_id)
        self.distributor_id = self.r["Distributor_ID"]
        self.language = self.language or self.r["Preferred_Language"]

    # ------------------------------------------------------------------ public helpers
    def public_greeting_context(self) -> dict:
        """The ONLY retailer data the agent has before identity is confirmed."""
        return {"retailer_name": self.r["Retailer_Name"], "salutation": self.r["Salutation"],
                "owner_name": self.r["Owner_Name"], "preferred_language": self.r["Preferred_Language"],
                "city": self.r["City"]}

    def order_view(self) -> dict:
        lines = [{"sku_id": l.sku_id, "product": f"{l.product} {l.pack_size}", "quantity": l.quantity,
                  "selling_unit": l.selling_unit, "unit_price_inr": l.unit_price_inr, "line_value_inr": l.value}
                 for l in self.lines.values()]
        return {"lines": lines, "total_units": sum(l.quantity for l in self.lines.values()),
                "order_value_inr": sum(l.value for l in self.lines.values()), "status": self.order_status,
                "read_back_current": self.readback_version == self.order_version and bool(self.lines)}

    def state(self) -> dict:
        return {"call_id": self.call_id, "retailer_id": self.retailer_id, "distributor_id": self.distributor_id,
                "identity": self.identity, "language": self.language, "lang_code": LANG_CODES.get(self.language, "en-IN"),
                "order": self.order_view(), "order_record": self.order_record, "records": self.records,
                "outcome": self.outcome, "ended": self.ended}

    # ------------------------------------------------- (de)serialisation for serverless
    _FIELDS = ("call_id", "started_at", "identity", "language", "order_version", "readback_version", "order_status",
               "order_record", "cross_sell_offered", "records", "events", "outcome", "ended", "turn",
               "readback_turn")

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in self._FIELDS}
        d["retailer_id"] = self.retailer_id
        d["lines"] = [vars(l) for l in self.lines.values()]
        return d

    @classmethod
    def from_dict(cls, store: Store, d: dict) -> "CallSession":
        s = cls(store, d["retailer_id"], **{k: d[k] for k in cls._FIELDS if k in d})
        s.lines = {l["sku_id"]: OrderLine(**l) for l in d.get("lines", [])}
        return s

    # ---------------------------------------------------------------------- dispatcher
    def run_tool(self, name: str, args: dict) -> dict:
        fn = getattr(self, f"t_{name}", None)
        if fn is None:
            res = {"ok": False, "error": f"Unknown tool {name}"}
        else:
            try:
                res = fn(**(args or {}))
            except TypeError as e:
                res = {"ok": False, "error": f"Bad arguments: {e}"}
        self.events.append({"tool": name, "args": args, "result": res, "turn": self.turn})
        return res

    def _need_identity(self) -> dict | None:
        if self.identity != "confirmed":
            return {"ok": False, "error": "IDENTITY_NOT_CONFIRMED",
                    "instruction": "Do not discuss account details, purchase history or orders until the person "
                                   "confirms they are the named retailer (call verify_identity)."}
        return None

    def _need_open(self) -> dict | None:
        if self.order_status == "confirmed":
            return {"ok": False, "error": "ORDER_ALREADY_CONFIRMED",
                    "instruction": "This order is already placed. Changes after confirmation need a human sales rep - "
                                   "offer escalate_to_human."}
        return None

    # --------------------------------------------------------------------------- tools
    def t_verify_identity(self, status: str) -> dict:
        if status not in ("confirmed", "wrong_person", "unsure"):
            return {"ok": False, "error": "status must be confirmed | wrong_person | unsure"}
        if status == "confirmed" and self.not_owner_said:
            # Privacy is enforced in code: someone who says they are the owner's son, wife or staff is not the owner.
            return {"ok": False, "error": "SPEAKER_SAID_NOT_OWNER", "heard": self.not_owner_said,
                    "instruction": "The person said they are not the owner. Call verify_identity('wrong_person'), reveal NO "
                                   "account or order details, ask when the owner can be reached, and end politely."}
        self.identity = "confirmed" if status == "confirmed" else ("wrong_person" if status == "wrong_person" else "unverified")
        if status == "wrong_person":
            return {"ok": True, "instruction": "Apologise, do NOT reveal any account or order details, you may ask "
                                               "when the owner is reachable, then end_call(outcome='wrong_person')."}
        return {"ok": True, "identity": self.identity}

    def t_get_account_context(self) -> dict:
        if (e := self._need_identity()):
            return e
        rec = logic.recommendations(self.store, self.retailer_id)
        r = self.r
        # Compact payload: free-tier models have tight tokens-per-minute limits.
        items = []
        for i in rec["replenishment"]:
            it = {"sku": i["sku_id"], "product": i["product"], "unit": i["selling_unit"], "rate_inr": i["billing_price_inr"],
                  "last_qty": i["last_order_qty"], "suggested_qty": i["suggested_qty"], "stock": i["distributor_stock"],
                  "due": i["due"]}
            if i.get("alternatives"):
                it["OUT_OF_STOCK_alternatives"] = [a["sku_id"] + " " + a["product"] for a in i["alternatives"]]
            items.append(it)
        xs = rec["cross_sell"]
        return {
            "ok": True,
            "retailer": {"name": r["Retailer_Name"], "salutation": r["Salutation"], "outlet_type": r["Outlet_Type"],
                         "preferred_brands": r["Preferred_Brands"], "order_cycle_days": int(r["Purchase_Frequency_Days"])},
            "lead_with_skus": rec["core_items"],
            "history": items,
            "cross_sell": ({"sku": xs["sku_id"], "product": xs["product"], "suggested_qty": xs["suggested_qty"],
                            "rate_inr": xs["billing_price_inr"], "reason": xs["reason"]} if xs else None),
        }

    def t_search_products(self, query: str) -> dict:
        res = self.store.search(query, self.distributor_id)
        if not res:
            return {"ok": True, "matches": [], "note": "Nothing in the Marico catalogue matches. Do not invent products."}
        return {"ok": True, "matches": res,
                "note": "If more than one pack size matches what the retailer said, ask which one before adding."
                if len(res) > 1 else ""}

    def t_check_stock(self, sku_id: str) -> dict:
        p = self.store.product(sku_id)
        if not p:
            return {"ok": False, "error": f"Unknown SKU {sku_id}"}
        units, status = self.store.stock(self.distributor_id, sku_id)
        out = {"ok": True, **self.store.catalogue_entry(sku_id, self.distributor_id)}
        if units == 0:
            out["alternatives"] = logic.alternatives(self.store, sku_id, self.distributor_id)
        return out

    def _size_mismatch(self, p: dict) -> dict | None:
        """The retailer named only volume sizes ("500 ml") but this SKU is sold by weight ("500 g"), or the
        reverse, and did not name the product: the agent has picked the wrong item. Seen live: 'Parachute
        500 ml ke 15' written as Saffola Oats 500 g right after the agent had asked about oats."""
        said = size_kinds(self.retailer_text)
        mine = "volume" if p["Pack_Size_Unit"] == "ml" else "weight"
        if not said or mine in said:
            return None
        words = set(re.findall(r"[a-z]{4,}", self.retailer_text.lower()))
        if words & set(re.findall(r"[a-z]{4,}", p["Product_Name"].lower())):
            return None                       # they named this product, so trust the agent's choice
        return {"ok": False, "error": "SIZE_MISMATCH", "heard": self.retailer_text[:160],
                "instruction": f"The retailer gave {' and '.join(sorted(said))} sizes, but {p['SKU_ID']} "
                               f"({p['Product_Name']} {p['Pack_Size']}) is sold by {mine}. Use search_products to "
                               f"find the item that matches the size they said, or ask which product they mean."}

    def t_set_order_line(self, sku_id: str, quantity: float, spoken_unit: str = "piece",
                         confirm_large: bool = False) -> dict:
        """Add or REPLACE the quantity for one SKU (changing 10 -> 15 sets 15, never 25)."""
        if (e := self._need_identity()) or (e := self._need_open()):
            return e
        p = self.store.product(sku_id)
        if not p:
            return {"ok": False, "error": f"Unknown SKU {sku_id}. Use search_products."}
        if (e := self._size_mismatch(p)):
            return e
        unit = (spoken_unit or "piece").strip().lower()
        unit = UNIT_ALIASES.get(unit, unit)
        note = None
        if unit in PIECE_WORDS or unit == p["Selling_Unit"].lower():
            pieces = quantity
        elif unit in ("dozen", "darjan"):
            pieces = quantity * 12
            note = f"{quantity:g} dozen = {pieces:g} {p['Selling_Unit'].lower()}s"
        elif unit in ("box", "boxes", "case", "cases", "carton", "cartons", "peti", "patti", "outer"):
            return {"ok": False, "error": "NEEDS_CLARIFICATION",
                    "instruction": f"The product master has no case-pack size for {sku_id}. Do NOT guess. Ask how many "
                                   f"{p['Selling_Unit'].lower()}s they want in total."}
        elif unit in ("litre", "liter", "ltr", "l", "kg", "kilo", "ml", "g", "gram"):
            base = {"litre": 1000, "liter": 1000, "ltr": 1000, "l": 1000, "kg": 1000, "kilo": 1000,
                    "ml": 1, "g": 1, "gram": 1}[unit]
            pieces = quantity * base / float(p["Pack_Size_Value"])
            if abs(pieces - round(pieces)) > 1e-6:
                return {"ok": False, "error": "NEEDS_CLARIFICATION",
                        "instruction": f"{quantity:g} {unit} is not a whole number of {p['Pack_Size']} packs. Ask the "
                                       f"retailer how many {p['Selling_Unit'].lower()}s."}
            note = (f"Interpreted {quantity:g} {unit} as {int(round(pieces))} x {p['Pack_Size']} "
                    f"{p['Selling_Unit'].lower()}s - say this back explicitly")
        else:
            return {"ok": False, "error": "NEEDS_CLARIFICATION",
                    "instruction": f"Unit '{spoken_unit}' is not understood. Ask for the number of {p['Selling_Unit'].lower()}s."}
        if abs(pieces - round(pieces)) > 1e-6 or pieces <= 0:
            return {"ok": False, "error": "INVALID_QUANTITY", "instruction": "Quantity must be a positive whole number of units."}
        pieces = int(round(pieces))

        units, status = self.store.stock(self.distributor_id, sku_id)
        if units == 0:
            return {"ok": False, "error": "OUT_OF_STOCK", "stock_status": status,
                    "alternatives": logic.alternatives(self.store, sku_id, self.distributor_id),
                    "instruction": "Explain it is unavailable at the distributor right now. Offer at most one relevant "
                                   "in-stock alternative, without pressure. Never add this SKU."}
        if pieces > units:
            return {"ok": False, "error": "EXCEEDS_STOCK", "requested": pieces, "available_units": units,
                    "instruction": f"Only {units} available. Ask whether to take {units} now (rest can follow later) "
                                   f"or change the quantity. Do not add more than {units}."}
        h = self.store.history_for(self.retailer_id).set_index("SKU_ID")
        if sku_id in h.index:  # usual per-order quantity
            row, F = h.loc[sku_id], int(self.r["Purchase_Frequency_Days"])
            typical = max(int(row.Last_Order_Qty), int(row.Previous_Order_Qty), float(row.Avg_Monthly_Qty) * F / 30)
        else:
            typical = 15
        if pieces > 3 * typical and not confirm_large:
            return {"ok": False, "error": "UNUSUALLY_LARGE", "requested": pieces, "usual": round(typical),
                    "instruction": f"{pieces} is much more than their usual ~{round(typical)}. Repeat the number back to "
                                   "make sure you heard right; if they confirm, call again with confirm_large=true."}
        prev = self.lines.get(sku_id)
        self.lines[sku_id] = OrderLine(sku_id, p["Product_Name"], p["Pack_Size"], p["Selling_Unit"], pieces,
                                       int(p["Distributor_Billing_Price_INR"]))
        self.order_version += 1
        out = {"ok": True, "action": "updated" if prev else "added",
               "line": {"sku_id": sku_id, "product": f"{p['Product_Name']} {p['Pack_Size']}", "quantity": pieces,
                        "previous_quantity": prev.quantity if prev else None},
               "order_value_inr": self.order_view()["order_value_inr"],
               "instruction": "Recorded exactly as the retailer said; do not try to change this quantity."}
        if note:
            out["note"] = note
        if status == "Low stock":
            out["stock_note"] = f"Low stock at distributor ({units} left)"
        return out

    def t_remove_order_line(self, sku_id: str) -> dict:
        if (e := self._need_identity()) or (e := self._need_open()):
            return e
        if sku_id not in self.lines:
            return {"ok": False, "error": f"{sku_id} is not in the order"}
        del self.lines[sku_id]
        self.order_version += 1
        return {"ok": True, "removed": sku_id, "order": self.order_view()}

    def t_read_back_order(self) -> dict:
        if (e := self._need_identity()):
            return e
        if not self.lines:
            return {"ok": False, "error": "EMPTY_ORDER"}
        self.readback_version = self.order_version
        self.readback_turn = self.turn
        return {"ok": True, "order": self.order_view(),
                "instruction": "Read every line (product, pack size, quantity) and the total value to the retailer, "
                               "then ask for an explicit yes before calling confirm_order."}

    def t_confirm_order(self, retailer_confirmation_quote: str) -> dict:
        if (e := self._need_identity()) or (e := self._need_open()):
            return e
        if not self.lines:
            return {"ok": False, "error": "EMPTY_ORDER"}
        if self.readback_version != self.order_version:
            return {"ok": False, "error": "READ_BACK_REQUIRED",
                    "instruction": "The order changed after the last read-back (or was never read back). Call "
                                   "read_back_order, read the full order again and get a fresh yes."}
        if self.turn <= self.readback_turn:
            return {"ok": False, "error": "WAIT_FOR_RETAILER",
                    "instruction": "You read the order back in this same turn. Stop and wait for the retailer's own "
                                   "answer; never assume or write their reply. Do not say the order is placed."}
        for l in self.lines.values():  # re-validate against stock at commit time
            units, _ = self.store.stock(self.distributor_id, l.sku_id)
            if l.quantity > units:
                return {"ok": False, "error": "EXCEEDS_STOCK", "sku_id": l.sku_id, "available_units": units}
        view = self.order_view()
        rec = {
            "order_id": "SO-" + uuid.uuid4().hex[:10].upper(), "call_id": self.call_id,
            "retailer_id": self.retailer_id, "retailer_name": self.r["Retailer_Name"],
            "distributor_id": self.distributor_id, "order_date": REF_DATE.isoformat(),
            "channel": "AI_TELECALL", "language": self.language,
            "lines": [{"line_no": i + 1, **ln} for i, ln in enumerate(view["lines"])],
            "total_units": view["total_units"], "order_value_inr": view["order_value_inr"],
            "pricing_basis": "Distributor_Billing_Price_INR", "currency": "INR",
            "confirmation_status": "CONFIRMED_BY_RETAILER", "retailer_confirmation_quote": retailer_confirmation_quote,
            "stock_snapshot_date": "2026-11-20",
        }
        self.order_status, self.order_record = "confirmed", append_record("orders", rec)
        return {"ok": True, "order_id": rec["order_id"], "order_value_inr": rec["order_value_inr"],
                "instruction": "Thank them in one short sentence and call end_call(outcome='order_placed')."}

    def t_note_cross_sell(self, sku_id: str, accepted: bool) -> dict:
        self.cross_sell_offered = True
        return {"ok": True, "instruction": "Do not offer another cross-sell on this call." if not accepted else "Add it with set_order_line."}

    def _record(self, kind: str, payload: dict) -> dict:
        rec = append_record(kind, {"call_id": self.call_id, "retailer_id": self.retailer_id,
                                   "distributor_id": self.distributor_id, **payload})
        self.records.append({"type": kind, **rec})
        return rec

    def t_schedule_callback(self, requested_time: str, reason: str, callback_by: str = "ai_agent") -> dict:
        rec = self._record("callbacks", {"requested_time": requested_time, "reason": reason, "callback_by": callback_by,
                                         "preferred_window": self.r["Preferred_Calling_Window"], "status": "SCHEDULED"})
        return {"ok": True, "callback_id": rec["call_id"] + "-CB", "instruction": "Confirm the time back to them and close politely. Do not push an order."}

    def t_log_complaint(self, issue_type: str, details: str, related_order: str = "last order") -> dict:
        rec = self._record("complaints", {"issue_type": issue_type, "details": details, "related_order": related_order,
                                          "status": "OPEN", "routed_to": "Distributor sales rep / customer care"})
        self._record("escalations", {"reason": f"Complaint: {issue_type}", "priority": "high", "status": "OPEN"})
        return {"ok": True, "ticket_id": "CMP-" + uuid.uuid4().hex[:6].upper(),
                "instruction": "Acknowledge and apologise, give the ticket id, say a sales rep will follow up. Do not "
                               "promise refunds, credits or replacements. Then ask if they still want to place today's order."}

    def t_escalate_to_human(self, reason: str, priority: str = "normal") -> dict:
        rec = self._record("escalations", {"reason": reason, "priority": priority, "status": "OPEN",
                                           "assigned_to": "Area sales representative"})
        return {"ok": True, "instruction": "Tell them a sales representative will call back (offer a time) - never obstruct."}

    def t_set_do_not_call(self, retailer_words: str) -> dict:
        self._record("dnc_updates", {"do_not_call": True, "retailer_words": retailer_words})
        self.store.prefs.loc[self.retailer_id, "Do_Not_Call_Flag"] = "Yes"
        return {"ok": True, "instruction": "Confirm they will not be called again, thank them, end the call."}

    def t_log_market_insight(self, insight: str, competitor_brand: str = "", marico_brand: str = "") -> dict:
        self._record("market_insights", {"insight": insight, "competitor_brand": competitor_brand, "marico_brand": marico_brand,
                                         "city": self.r["City"]})
        return {"ok": True}

    def t_switch_language(self, language: str) -> dict:
        lang = language.strip().title()
        if lang not in LANG_CODES:
            return {"ok": False, "error": f"Supported: {', '.join(LANG_CODES)}"}
        self.language = lang
        return {"ok": True, "language": lang, "lang_code": LANG_CODES[lang]}

    def t_end_call(self, outcome: str, summary: str) -> dict:
        valid = {"order_placed", "callback_scheduled", "no_order", "escalated", "wrong_person", "do_not_call", "complaint_logged"}
        if outcome not in valid:
            return {"ok": False, "error": f"outcome must be one of {sorted(valid)}"}
        if outcome == "order_placed" and self.order_status != "confirmed":
            return {"ok": False, "error": "No confirmed order. Confirm it first or pick another outcome."}
        self.outcome, self.ended = outcome, True
        return {"ok": True, "instruction": "The call has ended. If you have not said goodbye yet, say one short "
                                           "goodbye; otherwise say nothing more."}

    def call_log(self, transcript: list[dict], usage: dict) -> dict:
        return append_record("call_logs", {
            "call_id": self.call_id, "retailer_id": self.retailer_id, "distributor_id": self.distributor_id,
            "started_at": self.started_at, "outcome": self.outcome, "language_end": self.language,
            "order_id": (self.order_record or {}).get("order_id"),
            "draft_discarded": bool(self.lines) and self.order_status != "confirmed",
            "cross_sell_offered": self.cross_sell_offered, "records": [r["type"] for r in self.records],
            "turns": len(transcript), "transcript": transcript, "usage": usage})


# ------------------------------------------------------------------------- tool schemas
def _t(name, desc, props=None, required=None):
    return {"name": name, "description": desc,
            "input_schema": {"type": "object", "properties": props or {}, "required": required or []}}


TOOLS = [
    _t("verify_identity", "Record whether the person on the line is the named retailer/owner. Call as soon as they "
       "confirm or deny. Account data stays locked until status=confirmed.",
       {"status": {"type": "string", "enum": ["confirmed", "wrong_person", "unsure"]}}, ["status"]),
    _t("get_account_context", "After identity is confirmed: retailer profile, purchase history with suggested quantities "
       "(already capped to distributor stock), core items to discuss, and the ONE approved cross-sell/upsell."),
    _t("search_products", "Search the Marico catalogue (brand, product, pack size). Returns price, selling unit and live "
       "distributor stock. Use for any product/price/pack question and to resolve vague names like 'small bottle'.",
       {"query": {"type": "string"}}, ["query"]),
    _t("check_stock", "Distributor stock for one SKU (plus alternatives if out of stock).",
       {"sku_id": {"type": "string"}}, ["sku_id"]),
    _t("set_order_line", "Add a SKU to the draft order or REPLACE its quantity (a change from 10 to 15 => quantity 15). "
       "Pass the number and the unit exactly as the retailer said it (piece/bottle/pouch, dozen, box/case, litre, kg). "
       "The tool converts dozens and litres, refuses box/case (no case-pack data), enforces stock, and flags unusually "
       "large numbers.",
       {"sku_id": {"type": "string"}, "quantity": {"type": "number"},
        "spoken_unit": {"type": "string", "enum": ["piece", "dozen", "box_or_case", "litre", "ml", "kg", "g"],
                        "description": "The unit the retailer used, normalised to English: piece (bottle/pouch/pack/packet/"
                                       "sachet/nag), dozen, box_or_case (box/case/carton/peti/dabba), litre, ml, kg, g"},
        "confirm_large": {"type": "boolean", "description": "true only after the retailer re-confirmed an unusually large number"}},
       ["sku_id", "quantity", "spoken_unit"]),
    _t("remove_order_line", "Remove a SKU from the draft order.", {"sku_id": {"type": "string"}}, ["sku_id"]),
    _t("read_back_order", "Get the full current order to read back to the retailer. Required before confirm_order, and "
       "again after any change."),
    _t("confirm_order", "Place the order in the distributor OMS. Only after read_back_order and an explicit yes from the "
       "retailer to that read-back.",
       {"retailer_confirmation_quote": {"type": "string", "description": "The retailer's words of confirmation"}},
       ["retailer_confirmation_quote"]),
    _t("note_cross_sell", "Record that the single cross-sell/upsell was offered and whether it was accepted.",
       {"sku_id": {"type": "string"}, "accepted": {"type": "boolean"}}, ["sku_id", "accepted"]),
    _t("schedule_callback", "Create a callback task (retailer busy, wants a later call, or asked for a human).",
       {"requested_time": {"type": "string", "description": "As said, e.g. 'today after 5 PM'"},
        "reason": {"type": "string"},
        "callback_by": {"type": "string", "enum": ["ai_agent", "human_sales_rep"]}}, ["requested_time", "reason"]),
    _t("log_complaint", "Log a complaint (wrong/short/damaged delivery, billing error, quality) and open a high-priority "
       "escalation to the sales rep.",
       {"issue_type": {"type": "string", "enum": ["wrong_quantity", "wrong_product", "damaged", "late_delivery", "billing", "quality", "other"]},
        "details": {"type": "string"}, "related_order": {"type": "string"}}, ["issue_type", "details"]),
    _t("escalate_to_human", "Hand over to a human sales representative (explicit request, discount/credit negotiation, "
       "anger, repeated misunderstanding, anything outside your scope).",
       {"reason": {"type": "string"}, "priority": {"type": "string", "enum": ["normal", "high"]}}, ["reason"]),
    _t("set_do_not_call", "Retailer asked not to be called again. Records the do-not-call flag.",
       {"retailer_words": {"type": "string"}}, ["retailer_words"]),
    _t("log_market_insight", "Record useful market intelligence (competitor promotion, price, new demand).",
       {"insight": {"type": "string"}, "competitor_brand": {"type": "string"}, "marico_brand": {"type": "string"}}, ["insight"]),
    _t("switch_language", "Switch the speaking language (and the speech recogniser) when the retailer changes language.",
       {"language": {"type": "string", "enum": list(LANG_CODES)}}, ["language"]),
    _t("end_call", "End the call with an outcome after the goodbye is due.",
       {"outcome": {"type": "string", "enum": ["order_placed", "callback_scheduled", "no_order", "escalated",
                                                "wrong_person", "do_not_call", "complaint_logged"]},
        "summary": {"type": "string"}}, ["outcome", "summary"]),
]
